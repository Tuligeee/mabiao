# -*- coding: utf-8 -*-
"""看填写页表格化的效果：找一家有推币机的店，切到录入页截图。"""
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


def mint():
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": "HQ01", "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


H = {"Authorization": "Bearer " + mint()}
b = requests.get(BASE + "api/bootstrap", headers=H, timeout=30).json()
best = None
for sh in b["shops"]:
    k = requests.get(BASE + "api/kinds", headers=H,
                     params={"shop_id": sh["id"], "day": b.get("today")}, timeout=30).json()
    for kk in k.get("kinds", []):
        if kk["units"]:
            print("店 %s / %s %d 台" % (sh["name"], kk["name"], kk["units"]))
            if kk["kind"] == "pusher" and (not best or kk["units"] > best[2]):
                best = (sh["name"], kk["kind"], kk["units"], sh["id"])
print("推币机最多的店:", best)

errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for name, vp, mob in (("ent_1440", {"width": 1440, "height": 950}, False),
                          ("ent_390", {"width": 390, "height": 844}, True)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mob, has_touch=mob)
        tkj = json.dumps(mint())
        ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                            "localStorage.setItem('cwsj_token_v1', %s);" % (tkj, tkj))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(name + " " + str(e)[:150]))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2000)
        # 选店
        if best:
            try:
                pg.click("#shopBtn", timeout=6000)
                pg.wait_for_timeout(400)
                pg.get_by_text(best[0][:6], exact=False).first.click(timeout=6000)
                pg.wait_for_timeout(2000)
            except Exception as e:
                print(name, "切店失败", str(e)[:70])
            # 选推币机
            try:
                pg.get_by_text("推币机", exact=False).first.click(timeout=6000)
                pg.wait_for_timeout(2200)
            except Exception as e:
                print(name, "点推币机失败", str(e)[:70])
        pg.screenshot(path=os.path.join(OUT, name + ".png"))
        ctx.close()
    br.close()
print("JS 错误:", errs if errs else "无")
