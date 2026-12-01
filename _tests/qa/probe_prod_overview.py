# -*- coding: utf-8 -*-
"""只读排查：正式版概览为什么看起来没数据。"""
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
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN",
                         device_scale_factor=2)
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)[:200]))
    pg.on("console", lambda m: errs.append("CONSOLE " + m.text[:160]) if m.type == "error" else None)
    pg.on("response", lambda r: errs.append("HTTP %s %s" % (r.status, r.url.split("meter/")[-1][:50]))
          if "/api/overview" in r.url else None)

    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    pg.evaluate("() => setView('overview')")
    pg.wait_for_timeout(4000)
    info = pg.evaluate("""() => ({
        day: (document.getElementById('dayVal') || {}).textContent,
        title: (document.getElementById('ovTitle') || {}).textContent,
        lede: (document.getElementById('ovLede') || {}).textContent,
        stats: [...document.querySelectorAll('#ovStats .ov-stat')].map(x => x.innerText.replace(/\\n/g, ' ')),
        rows: document.querySelectorAll('#ovBody tr').length,
        firstRow: (document.querySelector('#ovBody tr') || {}).innerText,
        tasks: document.querySelectorAll('.ov-task').length,
    })""")
    print(json.dumps(info, ensure_ascii=False, indent=1)[:900])
    print("事件:", errs[:8] if errs else "无")
    pg.screenshot(path=os.path.join(OUT, "prod_overview.png"))
    br.close()
