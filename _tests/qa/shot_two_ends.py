# -*- coding: utf-8 -*-
"""截两端预览：门店端 390、总部端 1440。"""
import os

from playwright.sync_api import sync_playwright

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_design"))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")

jobs = [
    ("门店端-预览.html", "store_preview", {"width": 430, "height": 1000}, True),
    ("总部端-预览.html", "hq_preview", {"width": 1500, "height": 1000}, False),
]

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for fname, out, vp, is_mobile in jobs:
        url = "file:///" + os.path.join(BASE, fname).replace("\\", "/")
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=is_mobile, has_touch=is_mobile)
        pg = ctx.new_page()
        pg.goto(url, wait_until="domcontentloaded")
        pg.wait_for_timeout(700)
        pg.screenshot(path=os.path.join(OUT, out + ".png"), full_page=True)
        info = pg.evaluate("""() => ({vw: document.documentElement.clientWidth,
                                       sw: document.documentElement.scrollWidth,
                                       sh: document.documentElement.scrollHeight})""")
        print(out, info, "横向溢出", info["sw"] - info["vw"])
        ctx.close()
    br.close()
print("done")
