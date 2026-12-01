# -*- coding: utf-8 -*-
"""总部：概览 → 门店（对账）→ 机台管理。"""
import os

from playwright.sync_api import sync_playwright

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_design"))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
url = "file:///" + os.path.join(BASE, "码表核对-原型.html").replace("\\", "/")

errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1400, "height": 920}, locale="zh-CN",
                         device_scale_factor=2)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.goto(url, wait_until="domcontentloaded")
    pg.wait_for_timeout(400)
    pg.click("#devDesktop")
    pg.wait_for_timeout(200)
    pg.click("#roleHq")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "hq_overview_b.png"))

    pg.click('[data-tab="shop"]')
    pg.wait_for_timeout(350)
    pg.screenshot(path=os.path.join(OUT, "hq_shop_recon.png"))

    pg.click("[data-sub=machines]")
    pg.wait_for_timeout(350)
    pg.screenshot(path=os.path.join(OUT, "hq_shop_machines.png"))
    print("JS 错误:", errs if errs else "无")
    br.close()
print("done")
