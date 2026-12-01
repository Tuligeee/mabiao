# -*- coding: utf-8 -*-
"""端到端验：设置页点「删除」→ 弹窗带「以后不再提醒」→ 确认后机台真的没了。"""
import base64
import hashlib
import hmac
import json
import os
import time

from playwright.sync_api import sync_playwright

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


tk = json.dumps(mint())
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.set_default_timeout(40000)
    pg.on("pageerror", lambda e: print("  pageerror:", str(e)[:120]))

    # 先用接口建一台测试机（手工店），再用界面删
    import requests
    B = "https://mancado.cn/cwsj/meter-stg"
    H = {"Authorization": "Bearer " + mint("HQ01")}
    d = requests.get(B + "/api/bootstrap", headers=H, timeout=60).json()
    man = [x for x in d["shops"] if (x.get("provider") or "") == "manual"][0]
    name = "删除测试-%d" % (int(time.time()) % 10000)
    r = requests.post(B + "/api/manage/unit/save", headers=H, timeout=60,
                      json={"shop_id": man["id"], "name": name, "kind": "pusher",
                            "comms": "", "strict": True})
    print("建机台:", r.status_code, r.text[:80])

    pg.goto("https://mancado.cn/cwsj/meter-stg/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    pg.evaluate("""() => {
        const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes('嘻哈卡卡'));
        [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""")
    pg.wait_for_timeout(3000)
    btns = pg.evaluate("""() => [...document.querySelectorAll('#unitList .machine button')]
        .map(b => b.innerText.trim())""")
    print("机台卡片按钮:", sorted(set(btns)))

    # 点删除
    pg.evaluate("""(nm) => {
        const card = [...document.querySelectorAll('#unitList .machine')]
          .find(c => c.innerText.includes(nm));
        [...card.querySelectorAll('button')].find(b => b.innerText.trim() === '删除').click(); }""",
                name)
    pg.wait_for_timeout(1200)
    dlg = pg.evaluate("""() => {
        const d = document.querySelector('.dlg');
        if (!d) return null;
        return {title: (d.querySelector('.dlg__t') || {}).innerText,
                body: (d.querySelector('.dlg__d') || {}).innerText.slice(0, 90),
                cb: !!d.querySelector('.dlg__cb input'),
                cbText: (d.querySelector('.dlg__cb') || {}).innerText}; }""")
    print("弹窗:", dlg)
    pg.screenshot(path=os.path.join(OUT, "delete_dialog.png"))

    # 勾选「以后不再提醒」→ 确认
    pg.evaluate("""() => { const c = document.querySelector('.dlg__cb input');
        if (c) c.checked = true; }""")
    pg.evaluate("""() => [...document.querySelectorAll('.dlg__acts button')]
        .find(b => b.innerText.trim() === '删除').click()""")
    pg.wait_for_timeout(2500)
    left = requests.get(B + "/api/units", headers=H, params={"shop_id": man["id"]},
                        timeout=60).json()["units"]
    print("删除后该店机台:", [u["name"] for u in left])
    print("提醒开关:", requests.get(B + "/api/manage/delete-hint", headers=H, timeout=60).json())
    br.close()
