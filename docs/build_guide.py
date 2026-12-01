# -*- coding: utf-8 -*-
"""把 docs/店长使用说明.html 导出 A4 PDF，并逐页截 PNG 供校对。

用法：
    & "C:\\Users\\Tuilge\\.workbuddy\\binaries\\python\\envs\\default\\Scripts\\python.exe" docs\\build_guide.py
"""
import os
import sys

from playwright.sync_api import sync_playwright

DOCS = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(DOCS, "店长使用说明-简版.html")
PDF = os.path.join(DOCS, "店长使用说明.pdf")
SHOTS = os.path.join(DOCS, "_guide")


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    url = "file:///" + SRC.replace("\\", "/")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(
            viewport={"width": 1280, "height": 1400},
            device_scale_factor=2,
            locale="zh-CN",
        )
        page = ctx.new_page()
        page.goto(url, wait_until="load")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(700)

        pages = page.query_selector_all("section.page")
        for i, el in enumerate(pages, 1):
            out = os.path.join(SHOTS, "p%02d.png" % i)
            el.screenshot(path=out)
        print("pages:", len(pages))

        page.pdf(
            path=PDF,
            format="A4",
            print_background=True,
            margin={"top": "0", "bottom": "0", "left": "0", "right": "0"},
            prefer_css_page_size=True,
        )
        print("pdf:", PDF, os.path.getsize(PDF))
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
