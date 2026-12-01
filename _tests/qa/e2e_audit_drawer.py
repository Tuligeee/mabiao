# -*- coding: utf-8 -*-
"""验证操作记录抽屉：进机台页 → 点「操作记录」→ 抽屉打开。"""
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
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN",
                         device_scale_factor=2)
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2200)
    pg.evaluate("() => setView('settings')")
    pg.wait_for_timeout(2200)
    pg.evaluate("""() => {
        const tr = [...document.querySelectorAll('#shopBody tr')]
          .find(t => (t.innerText || '').indexOf('嘻哈卡卡') >= 0);
        const b = [...tr.querySelectorAll('button')].find(x => /机台/.test(x.innerText));
        b.click();
    }""")
    pg.wait_for_timeout(2600)
    pg.evaluate("() => document.getElementById('btnAudit').click()")
    pg.wait_for_timeout(1800)
    info = pg.evaluate("""() => ({
        open: !!document.querySelector('.drawer'),
        title: (document.querySelector('.drawer__t') || {}).textContent,
        sub: (document.querySelector('.drawer__sub') || {}).textContent,
        items: document.querySelectorAll('.alist__i').length,
        empty: (document.querySelector('.drawer .empty__t') || {}).textContent,
    })""")
    print(json.dumps(info, ensure_ascii=False))
    pg.screenshot(path=os.path.join(OUT, "audit_drawer_real.png"))
    print("JS 错误:", errs if errs else "无")
    br.close()
