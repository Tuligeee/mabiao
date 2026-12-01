# -*- coding: utf-8 -*-
"""stg 新 UI 复检：选一家有机台的店，看填写页 / 核对页 / 手机底部 tab。"""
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

# 找一台有 20 台机的店
b = requests.get(BASE + "api/bootstrap", headers=H, timeout=30).json()
pick = None
for s in b.get("shops") or []:
    u = requests.get(BASE + "api/units", headers=H, params={"shop_id": s["id"]}, timeout=30).json()
    n = len(u.get("units") or [])
    if n >= 5:
        pick = s
        print("用这家店:", s["name"], "机台", n)
        break

errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for name, vp, mob in (("stg2_1440", {"width": 1440, "height": 900}, False),
                          ("stg2_390", {"width": 390, "height": 844}, True)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mob, has_touch=mob)
        tkj = json.dumps(tk)
        # 直接把门店写进 localStorage，省掉点选
        ctx.add_init_script(
            "localStorage.setItem('meter_token', %s);"
            "localStorage.setItem('cwsj_token_v1', %s);"
            "localStorage.setItem('meter_shop', %s);" % (tkj, tkj, json.dumps(pick["id"])))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(name + " " + str(e)[:160]))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2500)
        pg.screenshot(path=os.path.join(OUT, name + "_fill.png"))

        # 点底部 tab 或顶部 nav 进核对
        sel = ".tabbar__b[data-view=recon]" if mob else ".nav__item[data-view=recon]"
        try:
            pg.locator(sel).first.click(timeout=8000)
            pg.wait_for_timeout(1800)
            pg.screenshot(path=os.path.join(OUT, name + "_recon.png"))
            print(name, "核对页 OK")
        except Exception as e:
            print(name, "切核对失败:", str(e)[:100])
        ctx.close()
    br.close()

print("JS 错误:", errs if errs else "无")
