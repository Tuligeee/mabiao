# -*- coding: utf-8 -*-
"""在 stg 上用真数据看新 UI：造 token → 打开页面 → 截图（手机+电脑）。"""
import base64
import hashlib
import hmac
import json
import os
import time

import requests
from playwright.sync_api import sync_playwright

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
BASE = "https://mancado.cn/cwsj/meter-stg/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid="HQ01", kind="hq"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": kind, "exp": int(time.time()) + 7200},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


tk = mint()
H = {"Authorization": "Bearer " + tk}

# 真实数据体检（先确认库里有东西可看）
b = requests.get(BASE + "api/bootstrap", headers=H, timeout=30).json()
shops = b.get("shops") or []
print("门店数:", len(shops))
target = None
for s in shops:
    u = requests.get(BASE + "api/units", headers=H, params={"shop_id": s["id"]}, timeout=30).json()
    n = len(u.get("units") or [])
    if n:
        target = (s, n)
        print("有数据的店:", s["name"], n, "台")
        if n >= 5:
            break
if not target:
    print("!! 库里没有机台，页面会是空态")

errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for name, vp, mob in (("stg_new_1440", {"width": 1440, "height": 900}, False),
                          ("stg_new_390", {"width": 390, "height": 844}, True)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mob, has_touch=mob)
        tkj = json.dumps(tk)
        ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                            "localStorage.setItem('cwsj_token_v1', %s);" % (tkj, tkj))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2500)
        pg.screenshot(path=os.path.join(OUT, name + ".png"))
        # 切到核对看看
        try:
            pg.click('[data-view="recon"]')
            pg.wait_for_timeout(1200)
            pg.screenshot(path=os.path.join(OUT, name + "_recon.png"))
        except Exception as e:
            print("点核对失败:", str(e)[:80])
        ctx.close()
    br.close()

print("JS 错误:", errs if errs else "无")
