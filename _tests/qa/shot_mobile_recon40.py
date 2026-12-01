# -*- coding: utf-8 -*-
"""手机核对（40 台店）：默认态 / 展开某台 / 展开对得上的。"""
import os

from playwright.sync_api import sync_playwright

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_design"))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
url = "file:///" + os.path.join(BASE, "码表核对-原型.html").replace("\\", "/")

errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 460, "height": 900}, locale="zh-CN",
                         device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    pg.goto(url, wait_until="domcontentloaded")
    pg.wait_for_timeout(400)
    pg.click("[data-tab=recon]")
    pg.wait_for_timeout(400)
    pg.screenshot(path=os.path.join(OUT, "mob_recon_40.png"))

    pg.click('[data-row="1"]')
    pg.wait_for_timeout(350)
    pg.screenshot(path=os.path.join(OUT, "mob_recon_40_open.png"))

    pg.click("[data-act=toggleSame]")
    pg.wait_for_timeout(350)
    pg.screenshot(path=os.path.join(OUT, "mob_recon_40_same.png"))
    print("JS 错误:", errs if errs else "无")
    br.close()
print("done")
