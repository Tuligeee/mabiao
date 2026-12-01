# -*- coding: utf-8 -*-
"""验：手机上核对页没有「导出表格」，桌面上还在。"""
import base64
import hashlib
import hmac
import json
import os
import time

from playwright.sync_api import sync_playwright

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid="HQ01"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


tk = json.dumps(mint())
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for label, vp in (("phone", {"width": 390, "height": 844}), ("desktop", {"width": 1440, "height": 900})):
        ctx = br.new_context(viewport=vp, locale="zh-CN",
                             is_mobile=(label == "phone"), has_touch=(label == "phone"))
        ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                            "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
        pg = ctx.new_page()
        pg.goto("https://mancado.cn/cwsj/meter-stg/#recon", wait_until="domcontentloaded")
        pg.wait_for_timeout(3500)
        info = pg.evaluate("""() => {
            const b = document.getElementById('btnExport');
            return {exists: !!b, hidden: b ? b.hidden : null,
                    visible: !!(b && !b.hidden && b.offsetParent !== null)}; }""")
        print("%s: 导出按钮存在=%s 隐藏=%s 可见=%s" % (label, info["exists"], info["hidden"], info["visible"]))
        pg.screenshot(path=os.path.join(OUT, "export_btn_%s.png" % label))
        ctx.close()
    br.close()
