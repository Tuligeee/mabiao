# -*- coding: utf-8 -*-
"""截图看：删除按钮是红的、弹窗文案是否精简、确认按钮是否红色。"""
import base64
import hashlib
import hmac
import json
import os
import sys
import time

import requests
from playwright.sync_api import sync_playwright

sys.path.insert(0, r"_tests\qa")
SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid="HQ01"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


B = "https://mancado.cn/cwsj/meter-stg"
H = {"Authorization": "Bearer " + mint("HQ01")}
requests.post(B + "/api/manage/delete-hint", headers=H, json={"enabled": True}, timeout=30)

d = requests.get(B + "/api/bootstrap", headers=H, timeout=60).json()
man = [x for x in d["shops"] if (x.get("provider") or "") == "manual"][0]
for u in requests.get(B + "/api/units", headers=H, params={"shop_id": man["id"]},
                      timeout=60).json()["units"]:
    if u["name"].startswith("删除测试-"):
        requests.post(B + "/api/manage/machine/delete", headers=H,
                      json={"shop_id": man["id"], "machine_id": u.get("machine_id") or 0},
                      timeout=60)
name = "删除测试-%d" % (int(time.time()) % 10000)
requests.post(B + "/api/manage/unit/save", headers=H, timeout=60,
              json={"shop_id": man["id"], "name": name, "kind": "pusher", "comms": "",
                    "strict": True})

tk = json.dumps(mint())
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.goto(B + "/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    pg.evaluate("""() => {
        const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes('嘻哈卡卡'));
        [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""")
    pg.wait_for_timeout(3000)
    color = pg.evaluate("""(nm) => {
        const card = [...document.querySelectorAll('#unitList .machine')].find(c => c.innerText.includes(nm));
        const b = [...card.querySelectorAll('button')].find(x => x.innerText.trim() === '删除');
        const cs = getComputedStyle(b);
        return {text: b.innerText, color: cs.color, border: cs.borderColor}; }""", name)
    print("删除按钮样式:", color)
    pg.screenshot(path=os.path.join(OUT, "del_btn_red.png"))

    pg.evaluate("""(nm) => {
        const card = [...document.querySelectorAll('#unitList .machine')].find(c => c.innerText.includes(nm));
        [...card.querySelectorAll('button')].find(b => b.innerText.trim() === '删除').click(); }""", name)
    pg.wait_for_timeout(1200)
    dlg = pg.evaluate("""() => {
        const d = document.querySelector('.dlg');
        if (!d) return null;
        const ok = [...d.querySelectorAll('.dlg__acts button')].find(b => b.innerText.trim() === '删除');
        return {title: d.querySelector('.dlg__t').innerText,
                body: d.querySelector('.dlg__d').innerText,
                cb: !!d.querySelector('.dlg__cb input'),
                okColor: ok ? getComputedStyle(ok).backgroundColor : null}; }""")
    print("弹窗:", dlg)
    pg.screenshot(path=os.path.join(OUT, "del_dialog_new.png"))
    br.close()

# 清理
for u in requests.get(B + "/api/units", headers=H, params={"shop_id": man["id"]},
                      timeout=60).json()["units"]:
    if u["name"].startswith("删除测试-"):
        requests.post(B + "/api/manage/machine/delete", headers=H,
                      json={"shop_id": man["id"], "machine_id": u.get("machine_id") or 0},
                      timeout=60)
print("清理完成")
