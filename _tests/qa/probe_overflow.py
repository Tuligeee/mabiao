# -*- coding: utf-8 -*-
"""找出手机上把页面撑宽到 408px 的元素。"""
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
    pg.wait_for_timeout(2200)
    out = pg.evaluate("""() => {
        const bad = [];
        document.querySelectorAll('body *').forEach((el) => {
            const r = el.getBoundingClientRect();
            if (r.width > 395 || r.right > 396) {
                const cs = getComputedStyle(el);
                if (cs.position === 'fixed') return;
                bad.push({
                    tag: el.tagName, cls: (el.className || '').toString().slice(0, 40),
                    w: Math.round(r.width), right: Math.round(r.right),
                });
            }
        });
        return bad.slice(0, 12);
    }""")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    br.close()
