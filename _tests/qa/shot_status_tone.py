# -*- coding: utf-8 -*-
"""截图看状态色：滁州 30 号（有误差黄 / 缺卡头灰 / 正常绿）。"""
import base64
import hashlib
import hmac
import json
import os
import time

from playwright.sync_api import sync_playwright

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
BASE = "https://mancado.cn/cwsj/meter/"   # 正式库有滁州真实数据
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
    pg.wait_for_timeout(2200)
    pg.click("#shopBtn")
    pg.wait_for_timeout(500)
    pg.evaluate("""(n) => {
        const it = [...document.querySelectorAll('#shopPop li,#shopPop [role=option]')]
          .find(el => (el.innerText || '').indexOf(n) >= 0);
        if (it) it.click();
    }""", "滁州")
    pg.wait_for_timeout(2000)
    pg.evaluate("() => { S.day = '2026-11-30'; setView('recon'); }")
    pg.wait_for_timeout(2600)
    info = pg.evaluate("""() => {
        const sts = [...document.querySelectorAll('#reconBody .st')].map(s => s.textContent.trim() + '/' + s.dataset.tone);
        const tally = {};
        sts.forEach(x => { tally[x] = (tally[x] || 0) + 1; });
        return tally;
    }""")
    print("状态分布:", json.dumps(info, ensure_ascii=False))
    pg.screenshot(path=os.path.join(OUT, "status_tone.png"))
    br.close()
