# -*- coding: utf-8 -*-
"""在几种手机宽度下量横向溢出，定位到底哪里超宽。"""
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


def probe(pg):
    return pg.evaluate("""() => {
        const vw = document.documentElement.clientWidth;
        const bad = [];
        document.querySelectorAll('body *').forEach((el) => {
            const r = el.getBoundingClientRect();
            if (r.width > vw + 1 && r.height > 8) {
                bad.push([el.tagName, (el.className || '').toString().slice(0, 26),
                          Math.round(r.width), Math.round(r.right)]);
            }
        });
        bad.sort((a, b) => b[2] - a[2]);
        return {vw, sw: document.documentElement.scrollWidth, bad: bad.slice(0, 5)};
    }""")


tk = json.dumps(mint())
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for w in (360, 375, 390, 414):
        ctx = br.new_context(viewport={"width": w, "height": 800}, locale="zh-CN",
                             is_mobile=True, has_touch=True)
        ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                            "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
        pg = ctx.new_page()
        pg.goto("https://mancado.cn/cwsj/meter-stg/#home", wait_until="domcontentloaded")
        pg.wait_for_timeout(2600)
        info = probe(pg)
        print("宽 %d → 视口 %s 文档 %s 溢出 %d px  %s"
              % (w, info["vw"], info["sw"], info["sw"] - info["vw"], info["bad"]))
        if w == 375:
            pg.screenshot(path=os.path.join(OUT, "phone_375_home.png"))
        ctx.close()
    br.close()
