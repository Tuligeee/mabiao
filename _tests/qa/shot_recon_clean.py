# -*- coding: utf-8 -*-
"""截干净版核对页：表格态 + 点行弹出原因面板态。"""
import os

from playwright.sync_api import sync_playwright

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_design"))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
url = "file:///" + os.path.join(BASE, "码表核对-原型.html").replace("\\", "/")

errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1400, "height": 980}, locale="zh-CN",
                         device_scale_factor=2)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    pg.goto(url, wait_until="domcontentloaded")
    pg.wait_for_timeout(400)
    pg.click("#devDesktop")
    pg.wait_for_timeout(150)
    pg.click("[data-tab=recon]")
    pg.wait_for_timeout(350)
    pg.screenshot(path=os.path.join(OUT, "recon_clean_1.png"))

    pg.click('[data-row="1"]')
    pg.wait_for_timeout(350)
    pg.screenshot(path=os.path.join(OUT, "recon_clean_2.png"))
    print("JS 错误:", errs if errs else "无")
    br.close()
print("done")
