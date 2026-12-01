# -*- coding: utf-8 -*-
"""复检：点真正的机台行，展开卡片应紧跟该行，并且数值与行一致。"""
import base64
import hashlib
import hmac
import json
import os
import time

from playwright.sync_api import sync_playwright

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
BASE = "https://mancado.cn/cwsj/meter-stg/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint():
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": "HQ01", "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


tk = json.dumps(mint())
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                         has_touch=True, locale="zh-CN", device_scale_factor=2)
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: print("PAGEERROR", str(e)[:150]))
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2000)
    pg.click("#shopBtn")
    pg.wait_for_timeout(400)
    pg.evaluate("""(n) => {
        const it = [...document.querySelectorAll('#shopPop li,#shopPop [role=option]')]
          .find(el => (el.innerText || '').indexOf(n) >= 0);
        if (it) it.click();
    }""", "纯玩世界鄂州吾悦店")
    pg.wait_for_timeout(1500)
    pg.locator(".tabbar__b[data-view=recon]").first.click(timeout=8000)
    pg.wait_for_timeout(2000)
    pg.evaluate("""() => {
        const b = [...document.querySelectorAll('#reconKind .seg__b')]
          .find(x => (x.innerText || '').indexOf('弹珠机') >= 0);
        if (b) b.click();
    }""")
    pg.wait_for_timeout(1800)
    out = pg.evaluate("""() => {
        const tr = [...document.querySelectorAll('#reconBody tr')]
          .find(t => t.__row && !t.classList.contains('recon-detail'));
        if (!tr) return { err: 'no data row' };
        const before = tr.innerText.replace(/\\n/g, ' | ').slice(0, 40);
        tr.querySelector('td').click();
        const det = tr.nextElementSibling;
        return {
            clicked: before,
            nextIsDetail: !!(det && det.classList.contains('recon-detail')),
            items: det ? [...det.querySelectorAll('.rdl__row')]
                .map(x => x.innerText.replace(/\\n/g, '=')) : [],
        };
    }""")
    print(json.dumps(out, ensure_ascii=False, indent=1)[:900])
    pg.wait_for_timeout(400)
    pg.screenshot(path=os.path.join(OUT, "phone_detail_final.png"))
    br.close()
