# -*- coding: utf-8 -*-
"""验证：核对页新样式 + 点一行展开这台机全部指标。"""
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
    for name, vp, mob in (("x_1440", {"width": 1440, "height": 950}, False),
                          ("x_390", {"width": 390, "height": 844}, True)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mob, has_touch=mob)
        ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                            "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(name + " " + str(e)[:150]))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2200)
        pg.click("#shopBtn")
        pg.wait_for_timeout(400)
        pg.evaluate("""(n) => {
            const it = [...document.querySelectorAll('#shopPop li,#shopPop [role=option]')]
              .find(el => (el.innerText || '').indexOf(n) >= 0);
            if (it) it.click();
        }""", "纯玩世界鄂州吾悦店")
        pg.wait_for_timeout(1600)
        sel = ".tabbar__b[data-view=recon]" if mob else ".nav__item[data-view=recon]"
        pg.locator(sel).first.click(timeout=8000)
        pg.wait_for_timeout(2200)

        # 切「弹珠机」（有更多指标），再点第一行
        pg.evaluate("""() => {
            const b = [...document.querySelectorAll('#reconKind .seg__b')]
              .find(x => (x.innerText || '').indexOf('弹珠机') >= 0);
            if (b) b.click();
        }""")
        pg.wait_for_timeout(2000)
        pg.screenshot(path=os.path.join(OUT, name + "_recon_new.png"))

        clicked = pg.evaluate("""() => {
            const tr = [...document.querySelectorAll('#reconBody tr')]
              .find(t => !t.classList.contains('recon-group'));
            if (!tr) return 'NO_ROW';
            tr.click();
            return 'CLICKED';
        }""")
        pg.wait_for_timeout(800)
        info = pg.evaluate("""() => ({
            details: document.querySelectorAll('#reconBody .recon-detail').length,
            items: [...document.querySelectorAll('#reconBody .rdl__row')].slice(0, 8)
              .map(x => x.innerText.replace(/\\n/g, '=')),
        })""")
        print(name, clicked, json.dumps(info, ensure_ascii=False))
        pg.screenshot(path=os.path.join(OUT, name + "_recon_open.png"))
        ctx.close()
    br.close()
print("JS 错误:", errs if errs else "无")
