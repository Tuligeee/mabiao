# -*- coding: utf-8 -*-
"""看设置页：门店列表 → 进店 → 机台行。"""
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
    for name, vp, mob in (("set_1440", {"width": 1440, "height": 950}, False),
                          ("set_390", {"width": 390, "height": 844}, True)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mob, has_touch=mob)
        ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                            "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(name + " " + str(e)[:150]))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2300)
        pg.evaluate("() => setView('settings')")
        pg.wait_for_timeout(2500)
        shops = pg.evaluate("() => document.querySelectorAll('#shopBody tr').length")
        print(name, "门店行:", shops)
        pg.screenshot(path=os.path.join(OUT, name + "_shops.png"))

        # 进第一家门店
        opened = pg.evaluate("""() => {
            const btn = [...document.querySelectorAll('#shopBody button')][0];
            if (!btn) return 'NO_BTN';
            btn.click();
            return 'CLICKED';
        }""")
        pg.wait_for_timeout(2600)
        info = pg.evaluate("""() => ({
            machines: document.querySelectorAll('#unitList .machine').length,
            rows: [...document.querySelectorAll('#unitList .machine')].slice(0, 3)
              .map(x => x.innerText.replace(/\\n/g, ' | ').slice(0, 60)),
            firstRowH: (document.querySelector('#unitList .machine') || {}).offsetHeight,
        })""")
        print(name, opened, json.dumps(info, ensure_ascii=False)[:280])
        pg.screenshot(path=os.path.join(OUT, name + "_units.png"))
        ctx.close()
    br.close()
print("JS 错误:", errs if errs else "无")
