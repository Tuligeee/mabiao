# -*- coding: utf-8 -*-
"""用拦截的样本数据验证操作记录列表渲染（不往 stg 写任何数据）。"""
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

SAMPLE = {"rows": [
    {"id": 31, "ts": "2026-11-29T21:14:07", "shop_id": "x", "day": "2026-11-29",
     "unit_id": 12, "field": "in_r", "old_v": 758500, "new_v": 758516,
     "note": "编辑", "name": "凤凰城 P1", "actor": "店长-小王"},
    {"id": 30, "ts": "2026-11-29T21:05:33", "shop_id": "x", "day": "2026-11-29",
     "unit_id": 13, "field": "out_r", "old_v": None, "new_v": 1120,
     "note": "补填", "name": "凤凰城 P2", "actor": "店长-小王"},
    {"id": 29, "ts": "2026-11-28T09:41:02", "shop_id": "x", "day": "2026-11-28",
     "unit_id": None, "field": "machine", "old_v": None, "new_v": None,
     "note": "从宝点同步机台信息", "name": None, "actor": "总部-运营"},
]}


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint():
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": "HQ01", "t": "hq", "exp": int(time.time()) + 3600},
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
    pg.route("**/api/audit*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps(SAMPLE, ensure_ascii=False)))
    pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2200)
    pg.evaluate("() => setView('settings')")
    pg.wait_for_timeout(2200)
    pg.evaluate("""() => {
        const tr = [...document.querySelectorAll('#shopBody tr')]
          .find(t => (t.innerText || '').indexOf('鄂州') >= 0);
        const b = [...tr.querySelectorAll('button')].find(x => /机台/.test(x.innerText));
        b.click();
    }""")
    pg.wait_for_timeout(2400)
    pg.evaluate("() => document.getElementById('btnAudit').click()")
    pg.wait_for_timeout(1500)
    info = pg.evaluate("""() => ({
        items: document.querySelectorAll('.alist__i').length,
        first: [...document.querySelectorAll('.alist__i')].slice(0, 2)
          .map(x => x.innerText.replace(/\\n/g, ' | ')),
    })""")
    print(json.dumps(info, ensure_ascii=False, indent=1))
    pg.screenshot(path=os.path.join(OUT, "audit_drawer_data.png"))
    print("JS 错误:", errs if errs else "无")
    br.close()
