# -*- coding: utf-8 -*-
"""验：点同步后弹窗是否立刻出现并显示「正在拉取… x/y 台」。"""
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


with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN",
                         record_video_dir=os.path.join(OUT, "video"),
                         record_video_size={"width": 1440, "height": 900})
    tk = json.dumps(mint())
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.set_default_timeout(40000)
    pg.goto("https://mancado.cn/cwsj/meter-stg/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    pg.evaluate("""() => {
        const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes('鄂州'));
        [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""")
    pg.wait_for_timeout(2200)
    t0 = time.time()
    pg.click("#btnBdSync", force=True)
    seen = []
    for _ in range(40):
        pg.wait_for_timeout(500)
        txt = pg.evaluate("""() => {
            const d = [...document.querySelectorAll('.dlg__d')];
            return d.length ? d[d.length - 1].textContent.trim() : ''; }""")
        if txt and txt not in seen:
            seen.append(txt)
            print("%5.1fs  %s" % (time.time() - t0, txt[:70]))
        if pg.evaluate("() => document.querySelectorAll('table tbody tr').length > 3"):
            break
    rows = pg.evaluate("() => document.querySelectorAll('table tbody tr').length")
    print("表格行数:", rows, "| 总耗时 %.1fs" % (time.time() - t0))
    pg.screenshot(path=os.path.join(OUT, "async_sync_dialog.png"))
    br.close()
