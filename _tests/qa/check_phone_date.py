# -*- coding: utf-8 -*-
"""手机实测：日期选择在不在、保存/提交按钮在不在。"""
import base64
import hashlib
import hmac
import json
import os
import time

from playwright.sync_api import sync_playwright

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
BASE = "https://mancado.cn/cwsj/meter-stg/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint():
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": "HQ01", "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


tk = json.dumps(mint())
errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN",
                         device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.add_init_script(
        "localStorage.setItem('meter_token', %s);"
        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2200)
    pg.click("#shopBtn")
    pg.wait_for_timeout(400)
    pg.evaluate("""(n) => {
        const it = [...document.querySelectorAll('#shopPop li,#shopPop [role=option]')]
          .find(el => (el.innerText || '').indexOf(n) >= 0);
        if (it) it.click();
    }""", "纯玩世界鄂州吾悦店")
    pg.wait_for_timeout(1800)
    pg.evaluate("""() => {
        const k = [...document.querySelectorAll('#kindList .kind')].find(x => !x.disabled);
        if (k) k.click();
    }""")
    pg.wait_for_timeout(2200)
    info = pg.evaluate("""() => {
        const vis = (id) => { const e = document.getElementById(id); return !!(e && e.offsetParent); };
        return {
            day: (document.getElementById('dayVal') || {}).textContent,
            dayVisible: vis('dayPick'),
            saveVisible: vis('btnSave'),
            submitVisible: vis('btnSubmit'),
            saveTxt: (document.getElementById('btnSave') || {}).textContent,
            submitTxt: (document.getElementById('btnSubmit') || {}).textContent,
            hint: (document.getElementById('saveHint') || {}).textContent,
        };
    }""")
    print(json.dumps(info, ensure_ascii=False))
    pg.screenshot(path=os.path.join(OUT, "mob_entry_final.png"))
    # 滚到底看按钮
    pg.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    pg.wait_for_timeout(600)
    pg.screenshot(path=os.path.join(OUT, "mob_entry_bottom.png"))
    print("JS 错误:", errs if errs else "无")
    br.close()
