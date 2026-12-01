# -*- coding: utf-8 -*-
"""端到端验证：切店 → 首页机型卡刷新 → 进填写页看表格化。"""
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
SHOP = "纯玩世界鄂州吾悦店"


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint():
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": "HQ01", "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for name, vp, mob in (("e2e_1440", {"width": 1440, "height": 950}, False),
                          ("e2e_390", {"width": 390, "height": 844}, True)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mob, has_touch=mob)
        tkj = json.dumps(mint())
        ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                            "localStorage.setItem('cwsj_token_v1', %s);" % (tkj, tkj))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(name + " " + str(e)[:150]))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2500)

        # 点门店下拉，从 pop 里精确点「纯玩世界鄂州吾悦店」
        pg.click("#shopBtn")
        pg.wait_for_timeout(600)
        picked = pg.evaluate("""(name) => {
            const items = [...document.querySelectorAll('#shopPop li, #shopPop [role=option], #shopPop button')];
            const hit = items.find(el => (el.innerText || '').indexOf(name) >= 0);
            if (!hit) return 'NOT_FOUND:' + items.length;
            hit.click();
            return 'OK';
        }""", SHOP)
        print(name, "选店结果:", picked)
        pg.wait_for_timeout(2500)

        state = pg.evaluate("""() => ({
            shop: (document.getElementById('shopVal') || {}).textContent,
            cards: [...document.querySelectorAll('#kindList .kind')].map(k => k.innerText.replace(/\\n/g, ' | '))
        })""")
        print(name, "首页:", json.dumps(state, ensure_ascii=False))
        pg.screenshot(path=os.path.join(OUT, name + "_home.png"))

        # 进推币机
        ok = pg.evaluate("""() => {
            const k = [...document.querySelectorAll('#kindList .kind')].find(x => !x.disabled);
            if (!k) return 'NO_ENABLED_KIND';
            k.click();
            return 'CLICKED';
        }""")
        print(name, "进机型:", ok)
        pg.wait_for_timeout(2500)
        rows = pg.evaluate("() => document.querySelectorAll('#entryList .lrow').length")
        print(name, "填写页行数:", rows)
        pg.screenshot(path=os.path.join(OUT, name + "_entry.png"))
        ctx.close()
    br.close()
print("JS 错误:", errs if errs else "无")
