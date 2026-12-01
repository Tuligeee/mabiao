# -*- coding: utf-8 -*-
"""验证概览新口径 + 换日期会不会刷新。"""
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
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2400)
    pg.evaluate("() => setView('overview')")
    pg.wait_for_timeout(3200)
    a = pg.evaluate("""() => ({
        lede: (document.getElementById('ovLede') || {}).textContent,
        stats: [...document.querySelectorAll('#ovStats .ov-stat')].map(x => x.innerText.replace(/\\n/g, ' ')),
        firstRow: (document.querySelector('#ovBody tr') || {}).innerText,
        task: (document.querySelector('.ov-task') || {}).innerText,
    })""")
    print("当天:", json.dumps(a, ensure_ascii=False))
    pg.screenshot(path=os.path.join(OUT, "ov_fixed.png"))

    # 换日期：点日期按钮 → 选前一天
    pg.evaluate("() => document.getElementById('dayBtn').click()")
    pg.wait_for_timeout(700)
    picked = pg.evaluate("""() => {
        const days = [...document.querySelectorAll('#dayPop button, #dayPop [data-day]')];
        const esc = days.find(d => /28/.test(d.textContent || '') || /2026-11-28/.test(d.dataset.day || ''));
        if (!esc) return 'no day btn: ' + days.length;
        (esc.dataset.day ? esc : esc).click();
        return 'clicked ' + (esc.textContent || esc.dataset.day).trim();
    }""")
    print("选日期:", picked)
    pg.wait_for_timeout(2600)
    b = pg.evaluate("""() => ({
        day: (document.getElementById('dayVal') || {}).textContent,
        lede: (document.getElementById('ovLede') || {}).textContent,
        stats: [...document.querySelectorAll('#ovStats .ov-stat')].map(x => x.innerText.replace(/\\n/g, ' ')),
    })""")
    print("换日期后:", json.dumps(b, ensure_ascii=False))
    print("JS 错误:", errs if errs else "无")
    br.close()
