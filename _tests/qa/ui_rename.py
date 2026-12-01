# -*- coding: utf-8 -*-
"""在真实页面上改名：设置 → 机台 → 编辑 → 改名 → 保存，确认只剩一台。"""
import json
import os

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8912"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
    ctx.add_init_script("localStorage.setItem('meter_token','hq');"
                        "localStorage.setItem('cwsj_token_v1','hq');")
    pg = ctx.new_page()
    pg.set_default_timeout(25000)
    pg.goto(BASE + "/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(2600)
    pg.evaluate("""() => {
        const rows = [...document.querySelectorAll('#shopBody tr')];
        const r = rows.find(x => x.innerText.includes('纯玩世界鄂州吾悦店'));
        if (r) r.querySelector('.btn').click();
    }""")
    pg.wait_for_timeout(2600)
    html = pg.evaluate("""() => {
        const first = document.querySelector('#unitList > *');
        return first ? first.outerHTML.slice(0, 600) : '(空)'; }""")
    print("第一张机台卡结构：\n", html)

    # 找「碧海传说-改名」那张卡，点编辑
    clicked = pg.evaluate("""() => {
        const cards = [...document.querySelectorAll('#unitList > *')];
        const c = cards.find(x => x.innerText.includes('碧海传说-改名'));
        if (!c) return '找不到卡片';
        const b = [...c.querySelectorAll('button')].find(x => x.innerText.trim() === '编辑');
        if (!b) return '找不到编辑按钮：' + c.innerText.slice(0, 80);
        b.click(); return 'ok'; }""")
    print("点编辑：", clicked)
    pg.wait_for_timeout(1500)

    dumped = pg.evaluate("""() => {
        const inp = [...document.querySelectorAll('#unitList input')].filter(i => i.offsetParent);
        return inp.map(i => ({cls: i.className, val: i.value})); }""")
    print("编辑里的输入框：", json.dumps(dumped, ensure_ascii=False)[:400])

    ok = pg.evaluate("""() => {
        const inps = [...document.querySelectorAll('#unitList input')].filter(i => i.offsetParent);
        if (!inps.length) return '没有输入框';
        inps[0].value = '碧海传说-改名2';
        inps[0].dispatchEvent(new Event('input', {bubbles: true}));
        const save = [...document.querySelectorAll('#unitList button')]
            .find(b => b.innerText.trim() === '保存' && b.offsetParent);
        if (!save) return '没有保存按钮';
        save.click(); return 'clicked'; }""")
    print("点保存：", ok)
    pg.wait_for_timeout(2800)

    res = pg.evaluate("""() => {
        const cards = [...document.querySelectorAll('#unitList > *')];
        const hit = cards.filter(c => c.innerText.includes('碧海传说-改名2'));
        const old = cards.filter(c => /碧海传说-改名(\\s|$|P)/.test(c.innerText) &&
                                     !c.innerText.includes('改名2'));
        return {cards: cards.length, newName: hit.length, oldLeft: old.length,
                toast: [...document.querySelectorAll('[class*=toast]')].map(x => x.innerText.trim()).filter(Boolean),
                titles: cards.map(c => (c.innerText || '').split('\\n')[0].trim()).slice(0, 12)}; }""")
    print("保存后：", json.dumps(res, ensure_ascii=False))
    pg.screenshot(path=os.path.join(OUT, "rename_ui_after.png"), full_page=True)
    br.close()

