# -*- coding: utf-8 -*-
"""验：空店铺（纯手工店）设置页出现「+ 新增一台」，点了能进新增面板。"""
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
    pg.goto("https://mancado.cn/cwsj/meter-stg/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    pg.evaluate("""() => {
        const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes('嘻哈卡卡'));
        [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""")
    pg.wait_for_timeout(3000)
    info = pg.evaluate("""() => {
        const btns = [...document.querySelectorAll('#unitList button')].map(b => b.innerText.trim());
        return {text: (document.getElementById('unitList') || {}).innerText.slice(0, 80),
                btns}; }""")
    print("空态文字:", info["text"].replace("\n", " | "))
    print("空态按钮:", info["btns"])
    pg.screenshot(path=os.path.join(OUT, "empty_shop_add.png"))
    # 点一下看是否进新增面板
    clicked = pg.evaluate("""() => {
        const b = [...document.querySelectorAll('#unitList button')].find(x => /新增/.test(x.innerText));
        if (!b) return 'no btn';
        b.click(); return 'clicked'; }""")
    pg.wait_for_timeout(1500)
    panel = pg.evaluate("""() => {
        const t = (document.getElementById('unitList') || {}).innerText || '';
        return t.slice(0, 120); }""")
    print("点击:", clicked, "| 之后:", panel.replace("\n", " | ")[:100])
    br.close()
