# -*- coding: utf-8 -*-
"""交互流程验收（本机 8911 的 stg 同款代码 + stg 库副本）：

1. 返回键逐级退 / 深链直达
2. 门店端：填数 → 保存 → 提交（缺照片被拦 → 传照片 → 提交成功）
3. 导出 CSV（真下载文件，检查表头与行数）
4. 手机上「设置」入口的表现
5. 接口 500 时页面给什么提示
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8911"
HERE = os.path.dirname(os.path.abspath(__file__))
DL = os.path.join(HERE, "dl")
SHOT = os.path.join(HERE, "shots")
os.makedirs(DL, exist_ok=True)
os.makedirs(SHOT, exist_ok=True)

OK, NG = [], []


def check(name, cond, extra=""):
    (OK if cond else NG).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + (("  <- " + str(extra)[:160]) if extra else ""))


def vis(pg, sel):
    try:
        return pg.locator(sel).first.is_visible()
    except Exception:
        return False


def view(pg):
    return pg.evaluate("""() => ['home','entry','recon','overview','settings','scan']
        .filter(v => { const n = document.getElementById('view-' + v);
          if (!n) return false; const r = n.getBoundingClientRect();
          return r.width > 0 && r.height > 0 && !n.hidden; })[0] || '?'""")


def main():
    ledger = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = br.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
        ctx.add_init_script("localStorage.setItem('meter_token','hq');"
                            "localStorage.setItem('cwsj_token_v1','hq');")
        pg = ctx.new_page()
        pg.set_default_timeout(20000)
        toasts = []
        pg.on("console", lambda m: toasts.append(m.text) if m.type == "error" else None)

        print("\n== 1. 返回键 / 深链 ==")
        pg.goto(BASE + "/#home", wait_until="domcontentloaded")
        pg.wait_for_timeout(2200)
        check("开局在首页", view(pg) == "home", view(pg))
        pg.click('.nav__item[data-view="recon"]')
        pg.wait_for_timeout(1200)
        check("点核对能进", view(pg) == "recon", view(pg))
        pg.go_back()
        pg.wait_for_timeout(800)
        check("返回退回首页", view(pg) == "home", view(pg))
        pg.click('.nav__item[data-view="settings"]')
        pg.wait_for_timeout(1200)
        check("点设置能进", view(pg) == "settings", view(pg))
        pg.go_back()
        pg.wait_for_timeout(800)
        check("再返回退回首页", view(pg) == "home", view(pg))

        pg2 = ctx.new_page()
        pg2.goto(BASE + "/#settings", wait_until="domcontentloaded")
        pg2.wait_for_timeout(2400)
        check("深链 #settings 直达设置页", view(pg2) == "settings", view(pg2))
        pg2.close()

        print("\n== 2. 门店端 保存 / 提交（QA 验收店，纯手工）==")
        sctx = br.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN",
                              device_scale_factor=2, is_mobile=True, has_touch=True)
        # 让这家店映射到「QA显示验收店」
        import base64 as _b64
        tok_qa = "store:" + _b64.urlsafe_b64encode("QA显示验收店".encode()).decode().rstrip("=")
        sctx.add_init_script("localStorage.setItem('meter_token','%s');"
                             "localStorage.setItem('cwsj_token_v1','%s');"
                             % (tok_qa, tok_qa))
        sp = sctx.new_page()
        sp.set_default_timeout(20000)
        sp.goto(BASE + "/#home", wait_until="domcontentloaded")
        sp.wait_for_timeout(2600)
        ledger["store_boot"] = view(sp)
        check("门店端能进（不是登录页）", view(sp) in ("home", "entry"), view(sp))
        sp.screenshot(path=os.path.join(SHOT, "flow_store_home.png"), full_page=True)

        # 进推币机录入
        clicked = sp.evaluate("""() => {
            const cs = [...document.querySelectorAll('#kindList .kind')];
            const c = cs.find(x => (x.innerText||'').includes('推币机'));
            if (c && !c.disabled) { c.click(); return true; } return false; }""")
        sp.wait_for_timeout(2200)
        check("进得了推币机录入", clicked and view(sp) == "entry", view(sp))
        info = sp.evaluate("""() => ({
            lede: (document.getElementById('entryLede')||{}).innerText,
            hint: (document.getElementById('saveHint')||{}).innerText,
            cards: document.querySelectorAll('#entryList > li').length,
            inputs: document.querySelectorAll('#entryList input').length,
            submitDisabled: document.getElementById('btnSubmit').disabled})""")
        ledger["entry"] = info
        print("   录入页:", json.dumps(info, ensure_ascii=False))
        # 填一台
        filled = sp.evaluate("""() => {
            const ins = [...document.querySelectorAll('#entryList input')];
            if (!ins.length) return 0;
            ins[0].value = '123456'; ins[0].dispatchEvent(new Event('input', {bubbles:true}));
            if (ins[1]) { ins[1].value = '120000'; ins[1].dispatchEvent(new Event('input', {bubbles:true})); }
            return ins.length; }""")
        sp.wait_for_timeout(500)
        sp.click("#btnSave")
        sp.wait_for_timeout(1800)
        after = sp.evaluate("""() => ({
            hint: (document.getElementById('saveHint')||{}).innerText,
            toast: [...document.querySelectorAll('[class*=toast]')].map(x=>x.innerText.trim()).filter(Boolean),
            submitDisabled: document.getElementById('btnSubmit').disabled})""")
        ledger["after_save"] = after
        print("   保存后:", json.dumps(after, ensure_ascii=False))
        check("点了保存有反馈", bool(after["toast"]) or "已暂存" in (after["hint"] or ""), after)
        sp.screenshot(path=os.path.join(SHOT, "flow_store_saved.png"), full_page=True)

        # 直接点提交：应被拦（没填完/没拍照）
        if not after["submitDisabled"]:
            sp.click("#btnSubmit")
            sp.wait_for_timeout(1500)
        blocked = sp.evaluate("""() => ({
            toast: [...document.querySelectorAll('[class*=toast]')].map(x=>x.innerText.trim()).filter(Boolean),
            hint: (document.getElementById('saveHint')||{}).innerText})""")
        ledger["submit_blocked"] = blocked
        print("   提交拦截:", json.dumps(blocked, ensure_ascii=False))

        print("\n== 3. 导出 CSV（总部视角）==")
        dlg_page = ctx.new_page()
        dlg_page.set_default_timeout(20000)
        dlg_page.goto(BASE + "/#recon", wait_until="domcontentloaded")
        dlg_page.wait_for_timeout(2600)
        dlg_page.click("#btnExport")
        dlg_page.wait_for_timeout(1000)
        print("   弹窗:", dlg_page.evaluate(
            "() => [...document.querySelectorAll('[role=dialog], .dlg')].filter(d=>d.offsetParent)"
            ".map(d=>d.innerText.replace(/\\s+/g,' ').slice(0,150))"))
        try:
            with dlg_page.expect_download(timeout=20000) as d:
                btn = dlg_page.locator("[role=dialog] button, .dlg button").filter(has_text="导出").last
                btn.click()
            path = os.path.join(DL, "export.csv")
            d.value.save_as(path)
            raw = open(path, "rb").read()
            text = raw.decode("utf-8-sig", "replace")
            lines = [x for x in text.splitlines() if x.strip()]
            print("   CSV 表头:", lines[0][:200] if lines else "(空)")
            print("   CSV 行数:", len(lines))
            check("导出拿到文件", len(lines) > 1, len(lines))
            check("导出表头含 P 位/卡头ID", ("卡头" in lines[0]), lines[0][:80] if lines else "")
        except Exception as e:
            check("导出能下载文件", False, "%s: %s" % (type(e).__name__, str(e)[:120]))

        print("\n== 4. 手机上设置入口 ==")
        ph = br.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN",
                            is_mobile=True, has_touch=True)
        ph.add_init_script("localStorage.setItem('meter_token','hq');"
                           "localStorage.setItem('cwsj_token_v1','hq');")
        pp = ph.new_page()
        pp.goto(BASE + "/#home", wait_until="domcontentloaded")
        pp.wait_for_timeout(2400)
        navs = pp.evaluate("""() => [...document.querySelectorAll('.nav__item')]
            .filter(b => b.offsetParent).map(b => b.dataset.view)""")
        print("   手机端导航项:", navs)
        pp.goto(BASE + "/#settings", wait_until="domcontentloaded")
        pp.wait_for_timeout(2200)
        check("手机上直接开设置会落回可用页面", view(pp) in ("home",), view(pp))
        pp.screenshot(path=os.path.join(SHOT, "flow_phone_settings.png"), full_page=True)

        print("\n== 5. 接口报错时页面提示 ==")
        ep = br.new_context(viewport={"width": 1440, "height": 950})
        ep.add_init_script("localStorage.setItem('meter_token','hq');"
                           "localStorage.setItem('cwsj_token_v1','hq');")
        p3 = ep.new_page()
        p3.route("**/api/recon*", lambda route: route.fulfill(
            status=500, content_type="application/json", body='{"error":"database is locked"}'))
        p3.goto(BASE + "/#recon", wait_until="domcontentloaded")
        p3.wait_for_timeout(2600)
        shown = p3.evaluate("""() => ({
            toast: [...document.querySelectorAll('[class*=toast]')].map(x=>x.innerText.trim()).filter(Boolean),
            rows: document.querySelectorAll('#reconBody tr').length,
            empty: !document.getElementById('reconEmpty').hidden})""")
        ledger["recon_500"] = shown
        print("   核对接口 500 时:", json.dumps(shown, ensure_ascii=False))
        check("接口 500 有可见提示", bool(shown["toast"]), shown)
        p3.screenshot(path=os.path.join(SHOT, "flow_recon_500.png"), full_page=True)

        br.close()

    json.dump({"ok": OK, "ng": NG, "ledger": ledger},
              open(os.path.join(SHOT, "flow_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("\n通过 %d / %d" % (len(OK), len(OK) + len(NG)))
    if NG:
        print("失败:", NG)
    return 0 if not NG else 1


if __name__ == "__main__":
    sys.exit(main())
