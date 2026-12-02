# -*- coding: utf-8 -*-
"""实测三种状态在页面上的真实颜色（不是看代码，是读 computed style）。"""
import base64
import hashlib
import hmac
import json
import os
import time

from playwright.sync_api import sync_playwright

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
BASE = "https://mancado.cn/cwsj/meter/"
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
    ctx = br.new_context(viewport={"width": 1440, "height": 1000}, locale="zh-CN",
                         device_scale_factor=2)
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2400)
    pg.click("#shopBtn")
    pg.wait_for_timeout(600)
    pg.evaluate("""() => {
        const it = [...document.querySelectorAll('#shopPop li,#shopPop [role=option]')]
          .find(el => (el.innerText || '').indexOf('滁州') >= 0);
        if (it) it.click();
    }""")
    pg.wait_for_timeout(2000)
    pg.evaluate("() => { S.day = '2026-11-30'; setView('recon'); }")
    pg.wait_for_timeout(9000)
    out = pg.evaluate("""() => {
        const seen = {};
        document.querySelectorAll('#reconBody .st').forEach(el => {
            const t = el.textContent.trim();
            if (seen[t]) return;
            const cs = getComputedStyle(el);
            const dot = el.querySelector('.st__dot');
            seen[t] = {
                tone: el.dataset.tone || '(none)',
                color: cs.color,
                dot: dot ? getComputedStyle(dot).backgroundColor : null,
            };
        });
        return seen;
    }""")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    pg.screenshot(path=os.path.join(OUT, "status_colors.png"))
    br.close()
