# -*- coding: utf-8 -*-
"""诊断：首页机型卡为什么显示 0 —— 抓 console + /api/kinds 响应。"""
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


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint():
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": "HQ01", "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


tk = mint()
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
    tkj = json.dumps(tk)
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tkj, tkj))
    pg = ctx.new_page()
    pg.on("console", lambda m: print("CONSOLE", m.type, m.text[:160]))
    pg.on("pageerror", lambda e: print("PAGEERROR", str(e)[:200]))

    def on_resp(r):
        if "/api/kinds" in r.url or "/api/bootstrap" in r.url:
            try:
                body = r.text()[:300]
            except Exception:
                body = "<no body>"
            print("RESP", r.status, r.url.split("meter-stg")[-1][:60], body)
    pg.on("response", on_resp)

    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3000)
    info = pg.evaluate("""() => ({
        shop: (document.getElementById('shopVal')||{}).textContent,
        cards: [...document.querySelectorAll('#kindList .kind')].map(k => k.innerText.replace(/\\n/g,' | ')),
        jsver: [...document.querySelectorAll('script[src]')].map(s=>s.getAttribute('src'))
    })""")
    print("页面状态:", json.dumps(info, ensure_ascii=False, indent=1))
    br.close()
