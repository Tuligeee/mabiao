# -*- coding: utf-8 -*-
"""探针：手机底部 tab 的计算样式与命中测试。"""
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
    ctx = br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                         has_touch=True, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.goto("https://mancado.cn/cwsj/meter-stg/", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    out = pg.evaluate("""() => {
        const t = document.getElementById('tabbar');
        const cs = getComputedStyle(t);
        const r = t.getBoundingClientRect();
        const cx = r.left + r.width / 2;
        const cy = r.top + r.height / 2;
        const top = document.elementFromPoint(cx, cy);
        const app = document.querySelector('.app');
        const ma = document.querySelector('.main');
        return {
            display: cs.display, z: cs.zIndex, pos: cs.position,
            rect: [Math.round(r.top), Math.round(r.height)],
            hit: top ? top.tagName + '.' + (top.className || '') : null,
            appZ: app ? getComputedStyle(app).zIndex : null,
            mainZ: ma ? getComputedStyle(ma).zIndex : null,
            mainPos: ma ? getComputedStyle(ma).position : null,
            y: cy,
        };
    }""")
    print(json.dumps(out, ensure_ascii=False))
    br.close()
