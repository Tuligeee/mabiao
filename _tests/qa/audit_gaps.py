# -*- coding: utf-8 -*-
"""盘一遍 stg 现状：概览近7天、操作记录、手机端可见页面。"""
import base64
import hashlib
import hmac
import json
import time

import requests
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
H = {"Authorization": "Bearer " + tk}

# 1) 后端有没有 7 天聚合
r = requests.get(BASE + "api/overview", headers=H, params={"days": 7}, timeout=30)
print("overview?days=7 →", r.status_code, list(r.json().keys()))

# 2) audit 有没有数据
for shop in requests.get(BASE + "api/bootstrap", headers=H, timeout=30).json()["shops"]:
    a = requests.get(BASE + "api/audit", headers=H, params={"shop_id": shop["id"]}, timeout=30).json()
    if a.get("rows"):
        print("audit 有数据:", shop["name"], len(a["rows"]))
        break
else:
    print("audit: 所有店都是 0 条")

tkj = json.dumps(tk)
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    # 3) 手机端能看到哪些页面
    ctx = br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                         has_touch=True, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tkj, tkj))
    pg = ctx.new_page()
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2200)
    info = pg.evaluate("""() => ({
        tabs: [...document.querySelectorAll('.tabbar__b')].map(b => b.textContent.trim()),
        navHidden: getComputedStyle(document.querySelector('.nav')).display,
        views: ['home','entry','recon','overview','settings']
          .map(v => v + ':' + (document.getElementById('view-' + v) ? '存在' : '无')),
        day: (document.getElementById('dayVal') || {}).textContent,
    })""")
    print("手机端:", json.dumps(info, ensure_ascii=False))
    # 4) 概览近7天列
    ctx2 = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
    ctx2.add_init_script("localStorage.setItem('meter_token', %s);"
                         "localStorage.setItem('cwsj_token_v1', %s);" % (tkj, tkj))
    p2 = ctx2.new_page()
    p2.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    p2.wait_for_timeout(2400)
    p2.evaluate("() => setView('overview')")
    p2.wait_for_timeout(2600)
    ov = p2.evaluate("""() => ({
        hdr: [...document.querySelectorAll('.ov-table th')].map(t => t.textContent),
        firstRow: (document.querySelector('#ovBody tr') || {}).innerText,
    })""")
    print("概览:", json.dumps(ov, ensure_ascii=False))
    br.close()
