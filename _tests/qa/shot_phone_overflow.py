# -*- coding: utf-8 -*-
"""手机视口截图：看横向溢出到底溢出在哪。"""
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
os.makedirs(OUT, exist_ok=True)


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid="HQ01"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


def widest(pg):
    return pg.evaluate("""() => {
        const vw = document.documentElement.clientWidth;
        const bad = [];
        document.querySelectorAll('body *').forEach((el) => {
            const r = el.getBoundingClientRect();
            if (r.width > vw + 1 && r.height > 8) {
                bad.push({tag: el.tagName, cls: (el.className || '').toString().slice(0, 40),
                          w: Math.round(r.width), right: Math.round(r.right)});
            }
        });
        bad.sort((a, b) => b.w - a.w);
        return {vw, scrollW: document.documentElement.scrollWidth, bad: bad.slice(0, 6)};
    }""")


with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN",
                         device_scale_factor=2, is_mobile=True, has_touch=True)
    tk = json.dumps(mint())
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.set_default_timeout(40000)

    # 选鄂州店（40 台机、有读数）
    pg.goto("https://mancado.cn/cwsj/meter-stg/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    pg.evaluate("""() => {
        const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes('鄂州'));
        if (r) [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""")
    pg.wait_for_timeout(2000)
    pg.goto("https://mancado.cn/cwsj/meter-stg/#recon", wait_until="domcontentloaded")
    pg.wait_for_timeout(3500)
    info = widest(pg)
    print("核对页 视口=%s 文档宽=%s 溢出=%s px" % (info["vw"], info["scrollW"],
                                               info["scrollW"] - info["vw"]))
    for b in info["bad"]:
        print("   超宽元素:", b)
    pg.screenshot(path=os.path.join(OUT, "phone_recon.png"), full_page=False)
    pg.screenshot(path=os.path.join(OUT, "phone_recon_right.png"), full_page=True)

    pg.goto("https://mancado.cn/cwsj/meter-stg/#overview", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    info = widest(pg)
    print("\n总览页 文档宽=%s 溢出=%s px" % (info["scrollW"], info["scrollW"] - info["vw"]))
    for b in info["bad"]:
        print("   超宽元素:", b)
    pg.screenshot(path=os.path.join(OUT, "phone_overview.png"))
    br.close()
