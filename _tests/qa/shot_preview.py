# -*- coding: utf-8 -*-
"""截改版预览：手机 390 + 桌面 1440。"""
import os

from playwright.sync_api import sync_playwright

P = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_design",
                 "码表核对-改版预览.html")
P = os.path.abspath(P)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
url = "file:///" + P.replace("\\", "/")

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for label, vp, mobile in (("preview_phone", {"width": 390, "height": 844}, True),
                              ("preview_desktop", {"width": 1440, "height": 900}, False)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mobile, has_touch=mobile)
        pg = ctx.new_page()
        pg.goto(url, wait_until="domcontentloaded")
        pg.wait_for_timeout(600)
        pg.screenshot(path=os.path.join(OUT, label + ".png"))
        # 溢出检查
        info = pg.evaluate("""() => ({vw: document.documentElement.clientWidth,
                                       sw: document.documentElement.scrollWidth})""")
        print(label, info, "溢出", info["sw"] - info["vw"])
        ctx.close()
    br.close()
print("done")
