# -*- coding: utf-8 -*-
"""手机端：核对页（切到 26 号有数据）+ 导出弹窗，量溢出并截图。"""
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
                bad.push([el.tagName, (el.className || '').toString().slice(0, 26),
                          Math.round(r.width), Math.round(r.right)]);
            }
        });
        bad.sort((a, b) => b[2] - a[2]);
        return {vw, sw: document.documentElement.scrollWidth, bad: bad.slice(0, 5),
                rows: document.querySelectorAll('#reconBody tr').length}; }""")


tk = json.dumps(mint())
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN",
                         device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.set_default_timeout(40000)

    # 切鄂州
    pg.goto("https://mancado.cn/cwsj/meter-stg/#home", wait_until="domcontentloaded")
    pg.wait_for_timeout(2600)
    pg.click("#shopBtn")
    pg.wait_for_timeout(600)
    pg.evaluate("""() => { const it = [...document.querySelectorAll('#shopPop li,#shopPop button')]
        .find(x => x.innerText.includes('鄂州')); if (it) it.click(); }""")
    pg.wait_for_timeout(3000)

    # 核对页 + 切日期到 26 号
    pg.goto("https://mancado.cn/cwsj/meter-stg/#recon", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    changed = pg.evaluate("""() => {
        const inp = document.querySelector('input[type=date], #dayInput, #dayPick');
        if (!inp) return 'no input';
        inp.value = '2026-11-26';
        inp.dispatchEvent(new Event('change', {bubbles: true}));
        inp.dispatchEvent(new Event('input', {bubbles: true}));
        return 'set'; }""")
    print("切日期:", changed)
    pg.wait_for_timeout(4000)
    info = probe(pg)
    print("核对页(26号) 视口=%s 文档=%s 溢出=%d 行=%d %s"
          % (info["vw"], info["sw"], info["sw"] - info["vw"], info["rows"], info["bad"]))
    pg.screenshot(path=os.path.join(OUT, "phone_recon_26.png"))

    # 导出弹窗
    opened = "no btn"
    try:
        pg.click("#btnExport", timeout=5000)
        opened = "clicked"
    except Exception:
        opened = "click failed"
    pg.wait_for_timeout(1500)
    info2 = probe(pg)
    print("导出弹窗 %s | 视口=%s 文档=%s 溢出=%d %s"
          % (opened, info2["vw"], info2["sw"], info2["sw"] - info2["vw"], info2["bad"]))
    pg.screenshot(path=os.path.join(OUT, "phone_export_dlg.png"))
    br.close()
