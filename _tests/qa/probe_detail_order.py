# -*- coding: utf-8 -*-
"""确认展开卡片在 DOM 里的位置：是否紧跟被点的那台机。"""
import base64
import hashlib
import hmac
import json
import time

from playwright.sync_api import sync_playwright

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")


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
                         has_touch=True, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.goto("https://mancado.cn/cwsj/meter-stg/", wait_until="domcontentloaded", timeout=60000)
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
        const rows = [...document.querySelectorAll('#reconBody tr')];
        const idx = rows.findIndex(t => !t.classList.contains('recon-group'));
        const tr = rows[idx];
        tr.querySelector('td').click();
        const after = [...document.querySelectorAll('#reconBody tr')];
        return {
            clickedText: (tr.innerText || '').slice(0, 30).replace(/\\n/g, ' | '),
            seq: after.slice(Math.max(0, idx - 1), idx + 3).map(t =>
                t.classList.contains('recon-detail') ? 'DETAIL'
                  : t.classList.contains('recon-group') ? 'GROUP'
                    : (t.innerText || '').slice(0, 18).replace(/\\n/g, ' ')),
        };
    }""")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    br.close()
