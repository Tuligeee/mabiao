# -*- coding: utf-8 -*-
"""逐屏截图：把所有页面都过一遍，供人工核对。"""
import os

from playwright.sync_api import sync_playwright

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_design"))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
url = "file:///" + os.path.join(BASE, "码表核对-原型.html").replace("\\", "/")

errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])

    # 手机：填写 / 单台 / 核对
    ctx = br.new_context(viewport={"width": 460, "height": 900}, locale="zh-CN",
                         device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append("手机 " + str(e)[:160]))
    pg.goto(url, wait_until="domcontentloaded")
    pg.wait_for_timeout(350)
    pg.screenshot(path=os.path.join(OUT, "v1_m_fill.png"))
    pg.click('[data-fill="0"]')
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "v2_m_one.png"))
    pg.click("[data-act=backList]")
    pg.wait_for_timeout(250)
    pg.click("[data-tab=recon]")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "v3_m_recon.png"))
    ctx.close()

    # 电脑：门店三屏 + 抽屉
    ctx = br.new_context(viewport={"width": 1400, "height": 900}, locale="zh-CN",
                         device_scale_factor=2)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append("电脑 " + str(e)[:160]))
    pg.goto(url, wait_until="domcontentloaded")
    pg.wait_for_timeout(300)
    pg.click("#devDesktop")
    pg.wait_for_timeout(200)
    pg.screenshot(path=os.path.join(OUT, "v4_d_fill.png"))
    pg.click("[data-tab=recon]")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "v5_d_recon.png"))
    pg.click("[data-row='1']")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "v6_d_recon_open.png"))
    pg.click("[data-tab=settings]")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "v7_d_settings.png"))
    pg.click("#btnLogs")
    pg.wait_for_timeout(400)
    pg.screenshot(path=os.path.join(OUT, "v8_d_drawer.png"))
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)

    # 总部：概览 / 门店对账 / 机台
    pg.click("#roleHq")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "v9_hq_overview.png"))
    pg.click("[data-tab=shop]")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "v10_hq_shop.png"))
    pg.click("[data-sub=machines]")
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(OUT, "v11_hq_machines.png"))
    ctx.close()
    br.close()

print("JS 错误:", errs if errs else "无")
print("截图 11 张完成")
