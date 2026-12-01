# -*- coding: utf-8 -*-
"""世软店：点「从后台同步机台信息」，看弹窗有没有 10 台机。"""
import os

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8912"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
os.makedirs(OUT, exist_ok=True)

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token','hq');"
                        "localStorage.setItem('cwsj_token_v1','hq');")
    pg = ctx.new_page()
    pg.set_default_timeout(30000)
    pg.goto(BASE + "/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(2600)
    pg.evaluate("""() => {
        const rows = [...document.querySelectorAll('#shopBody tr')];
        const r = rows.find(x => x.innerText.includes('纯玩世界欢乐中心'));
        [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""")
    pg.wait_for_timeout(3000)
    pg.click("#btnBdSync")
    for _ in range(20):
        pg.wait_for_timeout(1500)
        if pg.evaluate("() => !!document.querySelector('.dlg__t')"):
            break
    info = pg.evaluate("""() => {
        const t = [...document.querySelectorAll('table')].pop();
        const rows = t ? [...t.querySelectorAll('tbody tr')].map(r => r.innerText.replace(/\\s+/g, ' ').trim()) : [];
        return {title: (document.querySelector('.dlg__t') || {}).textContent || '',
                desc: (document.querySelector('.dlg__d') || {}).textContent || '',
                n: rows.length, rows: rows.slice(0, 5)}; }""")
    print("弹窗标题:", info["title"])
    print("说明:", info["desc"])
    print("行数:", info["n"])
    for r in info["rows"]:
        print("   ", r)
    pg.screenshot(path=os.path.join(OUT, "sync_dialog_ST02.png"))
    br.close()
