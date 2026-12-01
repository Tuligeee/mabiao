# -*- coding: utf-8 -*-
"""端到端验：手工店只填机台名、不填卡头，点保存能不能建出来。"""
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
    ctx = br.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.set_default_timeout(40000)
    pg.on("pageerror", lambda e: print("  pageerror:", str(e)[:120]))
    pg.goto("https://mancado.cn/cwsj/meter-stg/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    pg.evaluate("""() => {
        const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes('嘻哈卡卡'));
        [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""")
    pg.wait_for_timeout(3000)
    print("提示行:", pg.evaluate("""() => {
        const h = [...document.querySelectorAll('.add-panel__hint')].map(x => x.innerText.trim());
        return h.join(' | '); }"""))
    pg.click("#unitList button:has-text('新增')")
    pg.wait_for_timeout(1200)
    pg.fill(".add-form input.input", "手工-测试A")
    pg.click(".add-form__acts button")
    pg.wait_for_timeout(2500)
    toast = pg.evaluate("""() => { const t = document.querySelector('.toast');
        return t ? t.innerText.trim() : ''; }""")
    print("保存后提示:", toast)
    rows = pg.evaluate("""() => [...document.querySelectorAll('#unitList .machine')]
        .map(x => x.innerText.split('\\n')[0].trim()).slice(0, 5)""")
    print("机台列表:", rows)
    pg.screenshot(path=os.path.join(OUT, "manual_add_ok.png"))
    br.close()
