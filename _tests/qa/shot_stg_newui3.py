# -*- coding: utf-8 -*-
"""stg 复检 v3：用门店选择器切到有 20 台机的店，分别截 填写 / 核对。"""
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
SHOP = "浏阳天虹"


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid="HQ01", kind="hq"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": kind, "exp": int(time.time()) + 7200},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


tk = mint()
errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for name, vp, mob in (("stg3_1440", {"width": 1440, "height": 900}, False),
                          ("stg3_390", {"width": 390, "height": 844}, True)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mob, has_touch=mob)
        tkj = json.dumps(tk)
        ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                            "localStorage.setItem('cwsj_token_v1', %s);" % (tkj, tkj))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(name + " " + str(e)[:160]))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2200)

        # 切店：打开下拉 → 点含「浏阳天虹」的项
        try:
            pg.click("#shopBtn", timeout=8000)
            pg.wait_for_timeout(500)
            pg.get_by_text(SHOP, exact=False).first.click(timeout=8000)
            pg.wait_for_timeout(2200)
            print(name, "已切店 →", SHOP)
        except Exception as e:
            print(name, "切店失败:", str(e)[:90])

        pg.screenshot(path=os.path.join(OUT, name + "_fill.png"))

        sel = ".tabbar__b[data-view=recon]" if mob else ".nav__item[data-view=recon]"
        try:
            pg.locator(sel).first.click(timeout=8000)
            pg.wait_for_timeout(2000)
            pg.screenshot(path=os.path.join(OUT, name + "_recon.png"))
        except Exception as e:
            print(name, "切核对失败:", str(e)[:90])
        ctx.close()
    br.close()

print("JS 错误:", errs if errs else "无")
