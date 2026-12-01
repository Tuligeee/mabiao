# -*- coding: utf-8 -*-
"""点一遍原型，抓各状态截图并报 JS 错误。"""
import os

from playwright.sync_api import sync_playwright

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_design"))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
url = "file:///" + os.path.join(BASE, "码表核对-原型.html").replace("\\", "/")

errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1400, "height": 950}, locale="zh-CN",
                         device_scale_factor=2)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.goto(url, wait_until="domcontentloaded")
    pg.wait_for_timeout(500)
    pg.screenshot(path=os.path.join(OUT, "proto_1_store_mobile.png"))

    pg.click("[data-act=startFill]")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "proto_2_fill_list.png"))

    pg.click('[data-fill="2"]')
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "proto_3_fill_one.png"))

    pg.click("#devDesktop")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "proto_4_store_desktop.png"))

    pg.click("[data-tab=settings]")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "proto_5_store_settings.png"))

    pg.click("#btnLogs")
    pg.wait_for_timeout(400)
    pg.screenshot(path=os.path.join(OUT, "proto_6_drawer.png"))
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)

    pg.click("#roleHq")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "proto_7_hq.png"))

    print("JS 错误:", errs if errs else "无")
    br.close()
print("done")
