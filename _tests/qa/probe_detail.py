# -*- coding: utf-8 -*-
"""探针：确认行数据在不在、展开函数本身能不能造出内容。"""
import base64
import hashlib
import hmac
import json
import time

from playwright.sync_api import sync_playwright

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
BASE = "https://mancado.cn/cwsj/meter-stg/"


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
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: print("PAGEERROR", str(e)[:200]))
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
    pg.locator(".nav__item[data-view=recon]").first.click()
    pg.wait_for_timeout(2000)
    out = pg.evaluate("""() => {
        const keys = Object.keys(S._rowByUid || {});
        const tr = [...document.querySelectorAll('#reconBody tr')]
          .find(t => !t.classList.contains('recon-group'));
        let built = null, err = null;
        try {
            const dl = reconRowDetail(S._rowByUid[tr.dataset.uid]);
            built = dl ? dl.innerText.replace(/\\n/g, ' = ') : null;
        } catch (e) { err = String(e); }
        return { uidRows: keys.length, trUid: tr ? tr.dataset.uid : null,
                 hasFn: typeof reconRowDetail, built: built, err: err };
    }""")
    print(json.dumps(out, ensure_ascii=False)[:800])
    br.close()
