# -*- coding: utf-8 -*-
"""验证导航 + 点行展开（含上币/下分合计）。"""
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


def mint(uid="HQ01", kind="hq"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": kind, "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


tk = json.dumps(mint())
errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN",
                         device_scale_factor=2)
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2200)

    nav = pg.evaluate("""() => [...document.querySelectorAll('.nav__item')]
        .map(b => b.textContent + (b.hidden ? '(hidden)' : ''))""")
    print("导航:", nav)

    pg.click("#shopBtn")
    pg.wait_for_timeout(400)
    pg.evaluate("""(n) => {
        const it = [...document.querySelectorAll('#shopPop li,#shopPop [role=option]')]
          .find(el => (el.innerText || '').indexOf(n) >= 0);
        if (it) it.click();
    }""", "纯玩世界鄂州吾悦店")
    pg.wait_for_timeout(1600)
    pg.locator(".nav__item[data-view=recon]").first.click()
    pg.wait_for_timeout(2200)
    pg.screenshot(path=os.path.join(OUT, "n_recon.png"))

    res = pg.evaluate("""() => {
        const tr = [...document.querySelectorAll('#reconBody tr')]
          .find(t => !t.classList.contains('recon-group'));
        if (!tr) return { err: 'no row' };
        tr.querySelector('td').click();
        const det = document.querySelector('#reconBody .recon-detail');
        return {
            opened: !!det,
            items: det ? [...det.querySelectorAll('.rdl__row')]
                .map(x => x.innerText.replace(/\\n/g, ' = ')) : [],
        };
    }""")
    print("展开:", json.dumps(res, ensure_ascii=False))
    pg.wait_for_timeout(500)
    pg.screenshot(path=os.path.join(OUT, "n_recon_open.png"))
    print("JS 错误:", errs if errs else "无")
    br.close()
