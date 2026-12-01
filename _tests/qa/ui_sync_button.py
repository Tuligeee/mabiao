# -*- coding: utf-8 -*-
"""点进 世软店 / 鲸舰店的机台页，看同步按钮叫什么、是否可见。"""
import os

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8912"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
os.makedirs(OUT, exist_ok=True)
SHOPS = [("ST02", "纯玩世界欢乐中心"), ("ST05", "夹机同学苏州大悦城店")]

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token','hq');"
                        "localStorage.setItem('cwsj_token_v1','hq');")
    pg = ctx.new_page()
    pg.set_default_timeout(25000)
    for code, name in SHOPS:
        pg.goto(BASE + "/#settings", wait_until="domcontentloaded")
        pg.wait_for_timeout(2600)
        clicked = pg.evaluate("""(nm) => {
            const rows = [...document.querySelectorAll('#shopBody tr')];
            const r = rows.find(x => x.innerText.includes(nm));
            if (!r) return 'no row';
            const btn = [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText));
            if (!btn) return 'no btn: ' + r.innerText.slice(0, 60);
            btn.click();
            return 'ok'; }""", name)
        pg.wait_for_timeout(3200)
        info = pg.evaluate("""() => {
            const vis = (x) => !!(x && !x.hidden && x.offsetParent !== null);
            const b = document.getElementById('btnBdSync'), j = document.getElementById('btnJjSync');
            return {bd: b ? b.textContent.trim() : null, bdVis: vis(b),
                    jj: j ? j.textContent.trim() : null, jjVis: vis(j),
                    head: (document.body.innerText.match(/^(.*)$/m) || [''])[0],
                    machines: document.querySelectorAll('#unitList > *').length}; }""")
        print("%s %s | 点进机台: %s | 按钮「%s」可见=%s | 旧按钮可见=%s | 机台卡片 %d"
              % (code, name, clicked, info["bd"], info["bdVis"], info["jjVis"], info["machines"]))
        pg.screenshot(path=os.path.join(OUT, "sync_btn_%s.png" % code))
    br.close()
