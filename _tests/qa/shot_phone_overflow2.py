# -*- coding: utf-8 -*-
"""切到鄂州店，再量手机端核对页的横向溢出。"""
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


def probe(pg):
    return pg.evaluate("""() => {
        const vw = document.documentElement.clientWidth;
        const bad = [];
        document.querySelectorAll('body *').forEach((el) => {
            const r = el.getBoundingClientRect();
            if (r.width > vw + 1 && r.height > 8) {
                bad.push({tag: el.tagName, cls: (el.className || '').toString().slice(0, 30),
                          w: Math.round(r.width), right: Math.round(r.right)});
            }
        });
        bad.sort((a, b) => b.w - a.w);
        return {vw, scrollW: document.documentElement.scrollWidth, bad: bad.slice(0, 8),
                rows: document.querySelectorAll('#reconBody tr').length,
                tableW: (document.querySelector('table') || {}).scrollWidth || 0};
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
    pg.goto("https://mancado.cn/cwsj/meter-stg/#home", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    # 用顶部门店下拉切到鄂州
    pg.click("#shopBtn")
    pg.wait_for_timeout(600)
    ok = pg.evaluate("""() => {
        const it = [...document.querySelectorAll('#shopPop li, #shopPop button, #shopPop a')]
                   .find(x => x.innerText.includes('鄂州'));
        if (!it) return 'not found';
        it.click(); return 'clicked'; }""")
    print("切店:", ok)
    pg.wait_for_timeout(3500)
    pg.goto("https://mancado.cn/cwsj/meter-stg/#recon", wait_until="domcontentloaded")
    pg.wait_for_timeout(4000)
    info = probe(pg)
    print("核对页 视口=%s 文档宽=%s 溢出=%s 行数=%s 表格宽=%s"
          % (info["vw"], info["scrollW"], info["scrollW"] - info["vw"],
             info["rows"], info["tableW"]))
    for b in info["bad"]:
        print("   超宽:", b)
    pg.screenshot(path=os.path.join(OUT, "phone_recon_ezhou.png"), full_page=False)
    br.close()
