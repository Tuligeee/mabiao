# -*- coding: utf-8 -*-
"""诊断：正式版滁州 11-30 核对页为什么抓不到状态元素。"""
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
errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 1000}, locale="zh-CN",
                         device_scale_factor=2)
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.on("response", lambda r: print("HTTP", r.status, r.url.split("meter/")[-1][:60]) if "/api/recon" in r.url else None)
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2400)
    picked = pg.evaluate("""() => {
        const items = [...document.querySelectorAll('#shopPop li,#shopPop [role=option]')];
        return items.length;
    }""")
    print("下拉项:", picked)
    pg.click("#shopBtn")
    pg.wait_for_timeout(600)
    ok = pg.evaluate("""() => {
        const it = [...document.querySelectorAll('#shopPop li,#shopPop [role=option]')]
          .find(el => (el.innerText || '').indexOf('滁州') >= 0);
        if (!it) return 'no item';
        it.click();
        return it.innerText.trim().slice(0, 24);
    }""")
    print("选店:", ok)
    pg.wait_for_timeout(2200)
    pg.evaluate("() => { S.day = '2026-11-30'; setView('recon'); }")
    pg.wait_for_timeout(9000)
    info = pg.evaluate("""() => ({
        shop: (document.getElementById('shopVal') || {}).textContent,
        day: (document.getElementById('dayVal') || {}).textContent,
        lede: (document.getElementById('reconLede') || {}).textContent,
        rows: document.querySelectorAll('#reconBody tr').length,
        sts: document.querySelectorAll('#reconBody .st').length,
        empty: !(document.getElementById('reconEmpty') || {}).hidden,
    })""")
    print(json.dumps(info, ensure_ascii=False))
    pg.screenshot(path=os.path.join(OUT, "status_tone.png"))
    print("JS 错误:", errs if errs else "无")
    br.close()
