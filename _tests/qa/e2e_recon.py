# -*- coding: utf-8 -*-
"""核对页复检：筛选三档 / 区间标签 / 缺数状态 / 表格样式。"""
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
    for name, vp, mob in (("rec_1440", {"width": 1440, "height": 950}, False),
                          ("rec_390", {"width": 390, "height": 844}, True)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mob, has_touch=mob)
        tkj = json.dumps(mint())
        ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                            "localStorage.setItem('cwsj_token_v1', %s);" % (tkj, tkj))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(name + " " + str(e)[:150]))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2200)
        pg.click("#shopBtn")
        pg.wait_for_timeout(500)
        pg.evaluate("""(n) => {
            const it = [...document.querySelectorAll('#shopPop li,#shopPop [role=option]')]
              .find(el => (el.innerText||'').indexOf(n) >= 0);
            if (it) it.click();
        }""", SHOP)
        pg.wait_for_timeout(2000)

        # 进核对
        sel = ".tabbar__b[data-view=recon]" if mob else ".nav__item[data-view=recon]"
        pg.locator(sel).first.click(timeout=8000)
        pg.wait_for_timeout(2200)
        info = pg.evaluate("""() => ({
            lede: (document.getElementById('reconLede')||{}).textContent,
            filters: [...document.querySelectorAll('#reconFilter .seg__b')]
              .map(b => b.innerText.replace(/\\n/g,' ')),
            rows: document.querySelectorAll('#reconBody tr').length,
            gaps: [...document.querySelectorAll('.recon-win--bad')].map(x=>x.innerText),
            empty: (document.getElementById('reconEmpty')||{}).hidden === false
        })""")
        print(name, json.dumps(info, ensure_ascii=False))
        pg.screenshot(path=os.path.join(OUT, name + ".png"))

        # 切「全部」
        try:
            pg.evaluate("""() => {
                const b = [...document.querySelectorAll('#reconFilter .seg__b')]
                  .find(x => (x.innerText||'').indexOf('全部') >= 0);
                if (b) b.click();
            }""")
            pg.wait_for_timeout(1200)
            pg.screenshot(path=os.path.join(OUT, name + "_all.png"))
        except Exception as e:
            print(name, "切全部失败", str(e)[:60])
        ctx.close()
    br.close()
print("JS 错误:", errs if errs else "无")
