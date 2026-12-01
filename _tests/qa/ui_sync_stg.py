# -*- coding: utf-8 -*-
"""在 stg 上确认：世软/鲸舰 店的设置页出现「从后台同步机台信息」。"""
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


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid="HQ01"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": "hq", "exp": int(time.time()) + 3 * 3600},
                       separators=(",", ":")).encode())
    msg = h + b"." + p
    return (msg + b"." + b64(hmac.new(SECRET.encode(), msg, hashlib.sha256).digest())).decode()


OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
SHOPS = [("世软", "纯玩世界欢乐中心"), ("鲸舰", "夹机同学苏州大悦城店")]

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
    tk = json.dumps(mint())
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.set_default_timeout(30000)
    for label, name in SHOPS:
        pg.goto(STG + "/#settings", wait_until="domcontentloaded")
        pg.wait_for_timeout(3500)
        rows = pg.evaluate("() => [...document.querySelectorAll('#shopBody tr')].length")
        ok = pg.evaluate("""(nm) => {
            const rows = [...document.querySelectorAll('#shopBody tr')];
            const r = rows.find(x => x.innerText.includes(nm));
            if (!r) return 'no row';
            const b = [...r.querySelectorAll('button,a')].find(x => /机台/.test(x.innerText));
            if (!b) return 'no btn';
            b.click(); return 'ok'; }""", name)
        pg.wait_for_timeout(3000)
        info = pg.evaluate("""() => {
            const vis = (x) => !!(x && !x.hidden && x.offsetParent !== null);
            const b = document.getElementById('btnBdSync'), j = document.getElementById('btnJjSync');
            return {bd: b ? b.textContent.trim() : null, bdVis: vis(b), jjVis: vis(j)}; }""")
        print("%s店 | 门店行数 %d | 进入机台: %s | 按钮「%s」可见=%s | 旧按钮可见=%s"
              % (label, rows, ok, info["bd"], info["bdVis"], info["jjVis"]))
        pg.screenshot(path=os.path.join(OUT, "stg_sync_%s.png" % label))
    br.close()
