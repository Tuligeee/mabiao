# -*- coding: utf-8 -*-
"""看机台行的计算样式：为什么卡头会折到第二行。"""
import base64
import hashlib
import hmac
import json
import time

from playwright.sync_api import sync_playwright

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")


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
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.goto("https://mancado.cn/cwsj/meter-stg/", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(1900)
    pg.evaluate("() => setView('settings')")
    pg.wait_for_timeout(1900)
    pg.evaluate("""() => {
        const tr = [...document.querySelectorAll('#shopBody tr')]
          .find(t => (t.innerText || '').indexOf('鄂州') >= 0);
        const b = [...tr.querySelectorAll('button')].find(x => /机台/.test(x.innerText));
        b.click();
    }""")
    pg.wait_for_timeout(2400)
    print(pg.evaluate("""() => {
        const m = document.querySelector('#unitList .machine');
        const cs = getComputedStyle(m);
        const kids = [...m.children].map(k => {
            const r = k.getBoundingClientRect();
            return k.className + ' ' + Math.round(r.width) + 'x' + Math.round(r.height)
              + ' @' + Math.round(r.left) + ',' + Math.round(r.top);
        });
        return {
            display: cs.display, cols: cs.gridTemplateColumns, dir: cs.flexDirection,
            parentDisplay: getComputedStyle(m.parentElement).display,
            parentCols: getComputedStyle(m.parentElement).gridTemplateColumns,
            w: Math.round(m.getBoundingClientRect().width), kids: kids,
        };
    }"""))
    br.close()
