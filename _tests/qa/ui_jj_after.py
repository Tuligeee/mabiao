# -*- coding: utf-8 -*-
"""stg 上验：鲸舰店同步弹窗还剩几台（应该是 18 左右，不是 67）。"""
import base64
import hashlib
import hmac
import json
import os
import time

from playwright.sync_api import sync_playwright

STG = "https://mancado.cn/cwsj/meter-stg"
SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid="HQ01"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    msg = h + b"." + p
    return (msg + b"." + b64(hmac.new(SECRET.encode(), msg, hashlib.sha256).digest())).decode()


with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
    tk = json.dumps(mint())
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.set_default_timeout(40000)
    for name in ("夹机同学苏州大悦城店", "夹机同学-浏阳天虹店"):
        pg.goto(STG + "/#settings", wait_until="domcontentloaded")
        pg.wait_for_timeout(3200)
        pg.evaluate("""(nm) => {
            const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes(nm));
            if (r) [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""", name)
        pg.wait_for_timeout(2500)
        pg.click("#btnBdSync")
        for _ in range(24):
            pg.wait_for_timeout(1500)
            if pg.evaluate("() => !!document.querySelector('.dlg__t')"):
                break
        info = pg.evaluate("""() => {
            const t = [...document.querySelectorAll('table')].pop();
            const rows = t ? [...t.querySelectorAll('tbody tr')].map(r => r.innerText.replace(/\\s+/g,' ').trim()) : [];
            return {desc: (document.querySelector('.dlg__d') || {}).textContent || '',
                    groups: rows.filter(r => /台$/.test(r)).slice(0, 4),
                    total: rows.length}; }""")
        print("%s\n   说明: %s\n   分组: %s\n   行数: %d"
              % (name, info["desc"], info["groups"], info["total"]))
        pg.screenshot(path=os.path.join(OUT, "stg_jj_after_%s.png" % name[:6]))
    br.close()
