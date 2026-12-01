# -*- coding: utf-8 -*-
"""编辑完 docs/*.html 后，重新导出 A4 PDF。

用法（需要 Playwright + Chromium）：
    python docs/build_pdf.py
"""
import os
from playwright.sync_api import sync_playwright

DOCS = os.path.dirname(os.path.abspath(__file__))
JOBS = [
    ("店长使用教程.html", "店长使用教程.pdf"),
    ("系统介绍.html", "系统介绍.pdf"),
]

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    pg = br.new_context(viewport={"width": 900, "height": 1200},
                        locale="zh-CN").new_page()
    for src, pdf in JOBS:
        url = "file:///" + os.path.join(DOCS, src).replace("\\", "/")
        pg.goto(url, wait_until="load")
        pg.wait_for_timeout(1000)
        out = os.path.join(DOCS, pdf)
        pg.pdf(path=out, format="A4", print_background=True,
               margin={"top": "14mm", "bottom": "14mm", "left": "13mm", "right": "13mm"})
        print("已导出", out)
    br.close()
