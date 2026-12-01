# -*- coding: utf-8 -*-
"""找出门店行里的按钮文案，点「机台」进机台页。"""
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
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN",
                         device_scale_factor=2)
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2000)
    pg.evaluate("() => setView('settings')")
    pg.wait_for_timeout(2200)
    print("按钮:", pg.evaluate("""() => [...document.querySelectorAll('#shopBody button')]
        .slice(0, 8).map(b => b.innerText.trim() + '|' + b.className)"""))
    print("行内链接:", pg.evaluate("""() => [...document.querySelectorAll('#shopBody a')]
        .slice(0, 5).map(a => a.innerText.trim())"""))
    clicked = pg.evaluate("""() => {
        const tr = [...document.querySelectorAll('#shopBody tr')]
          .find(t => (t.innerText || '').indexOf('鄂州') >= 0)
          || document.querySelector('#shopBody tr');
        if (!tr) return 'no row';
        const b = [...tr.querySelectorAll('button, a')]
          .find(x => /机台/.test(x.innerText || ''));
        if (!b) return 'no machine button: ' + tr.innerText.replace(/\\n/g, '|').slice(0, 60);
        b.click();
        return 'clicked ' + (b.innerText || '').trim();
    }""")
    print(clicked)
    pg.wait_for_timeout(2600)
    info = pg.evaluate("""() => ({
        machines: document.querySelectorAll('#unitList .machine').length,
        sample: [...document.querySelectorAll('#unitList .machine')].slice(0, 3)
          .map(x => x.innerText.replace(/\\n/g, ' | ').slice(0, 50)),
        rowH: (document.querySelector('#unitList .machine') || {}).offsetHeight,
    })""")
    print(json.dumps(info, ensure_ascii=False)[:400])
    pg.screenshot(path=os.path.join(OUT, "set_1440_units.png"))
    br.close()
