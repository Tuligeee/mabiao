# -*- coding: utf-8 -*-
"""看一眼改完之后核对页/录入页长什么样（本机 8912 的实例）。"""
import os

from playwright.sync_api import sync_playwright

BASE = os.environ.get("METER_LOCAL") or "http://127.0.0.1:8912"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
os.makedirs(OUT, exist_ok=True)

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token','hq');"
                        "localStorage.setItem('cwsj_token_v1','hq');")
    pg = ctx.new_page()
    pg.set_default_timeout(25000)
    for kind, label in (("pusher", "推币机"), ("pachinko", "弹珠机")):
        pg.goto(BASE + "/#recon", wait_until="domcontentloaded")
        pg.wait_for_timeout(2600)
        if kind == "pachinko":
            pg.click('#reconKind .seg__b[data-kind="pachinko"]')
            pg.wait_for_timeout(2000)
        info = pg.evaluate("""() => ({
            lede: (document.getElementById('reconLede')||{}).innerText,
            meta: (document.getElementById('fMeta')||{}).innerText,
            rows: [...document.querySelectorAll('#reconBody tr')].slice(0, 14)
                .map(r => (r.innerText||'').replace(/\\s+/g,' ').trim().slice(0, 90)),
            n: document.querySelectorAll('#reconBody tr:not(.recon-group)').length})""")
        print("\n=== 核对页 %s ===" % label)
        print("  ", info["lede"], "|", info["meta"], "| 行", info["n"])
        for r in info["rows"]:
            print("   ", r)
        pg.screenshot(path=os.path.join(OUT, "after_fix_recon_%s.png" % kind), full_page=True)

    pg.goto(BASE + "/#home", wait_until="domcontentloaded")
    pg.wait_for_timeout(2000)
    for name in ("推币机", "弹珠机"):
        pg.goto(BASE + "/#home", wait_until="domcontentloaded")
        pg.wait_for_timeout(1800)
        for c in pg.query_selector_all("#kindList .kind"):
            if name in (c.inner_text() or "") and not c.is_disabled():
                c.click()
                break
        pg.wait_for_timeout(2200)
        info = pg.evaluate("""() => ({
            lede: (document.getElementById('entryLede')||{}).innerText,
            cards: [...document.querySelectorAll('#entryList li.lrow')].slice(0, 6)
                .map(r => (r.innerText||'').replace(/\\s+/g,' ').trim().slice(0, 80)),
            n: document.querySelectorAll('#entryList li.lrow').length})""")
        print("\n=== 录入页 %s（%d 行）===" % (info["lede"], info["n"]))
        for c in info["cards"]:
            print("   ", c)
        pg.screenshot(path=os.path.join(OUT, "after_fix_entry_%s.png" % name), full_page=True)
    br.close()
