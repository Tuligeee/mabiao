# -*- coding: utf-8 -*-
"""端到端：核对页选「码表清零」→ 码表改按今天读数算，填写页同步

依赖 _tests/qa/run_reset_ui.py 起的本机实例（8912，临时库）。
断言走页面里的 S.recon / S.entry（和服务端同一份数），再核对 DOM 文案。
"""
import json
import os

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8912"
HERE = os.path.dirname(os.path.abspath(__file__))
SHOT = os.path.join(HERE, "shots")
os.makedirs(SHOT, exist_ok=True)

OK, NG = [], []


def check(name, cond, extra=""):
    (OK if cond else NG).append(name)
    print(("  PASS " if cond else "  FAIL ") + name
          + (("  <- " + str(extra)[:200]) if extra and not cond else ""))


Q_ROW = """(uid) => {
  const rs = (S.recon && S.recon.rows) || [];
  const r = rs.find(x => String(x.unit_id) === String(uid));
  return r ? {status: r.status, meter: r.meter, head: r.head, diff: r.diff,
              reset: r.reset, reason: r.reason, reason_note: r.reason_note} : null;
}"""

Q_ENTRY = """(uid) => {
  const rs = (S.entry || []);
  const r = rs.find(x => String(x.unit_id) === String(uid));
  return r ? {reset: r.reset, in_r: r.in_r, out_r: r.out_r, prev_in: r.prev_in} : null;
}"""

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    for tag, vp, mob in (("desk", {"width": 1440, "height": 950}, False),
                         ("phone", {"width": 390, "height": 844}, True)):
        ctx = br.new_context(viewport=vp, locale="zh-CN", device_scale_factor=2,
                             is_mobile=mob, has_touch=mob)
        ctx.add_init_script("localStorage.setItem('meter_token','hq');"
                            "localStorage.setItem('cwsj_token_v1','hq');")
        pg = ctx.new_page()
        pg.set_default_timeout(20000)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
        pg.goto(BASE + "/#recon", wait_until="domcontentloaded")
        pg.wait_for_timeout(3000)

        uid = pg.evaluate("() => (S.recon && S.recon.rows && S.recon.rows[0] || {}).unit_id")
        # 两个视口共用一份库：每次先清掉上一轮填的原因，回到「读数倒退」的初始态
        pg.evaluate("""async (uid) => {
            await api('/api/recon/note', {shop_id: S.shopId, day: S.day,
                                          unit_id: uid, reason: '', note: ''});
            await loadRecon();
        }""", uid)
        pg.wait_for_timeout(800)
        print("\n[%s] uid=%s day=%s" % (tag, uid, pg.evaluate("() => S.day")))

        # 1) 现状：读数倒退
        r0 = pg.evaluate(Q_ROW, uid)
        print("  选原因前:", json.dumps(r0, ensure_ascii=False))
        check(tag + " 初始状态=码表比昨天小", r0 and r0["status"] == "码表比昨天小", r0)
        check(tag + " 初始码表收币=-900", r0 and r0["meter"] == -900, r0)

        # 2) 打开原因弹窗，确认有「码表清零」，点它看提示
        pg.locator("tr[data-uid='%s'] .reason__add" % uid).first.click()
        pg.wait_for_timeout(400)
        opts = pg.evaluate("""() => [...document.querySelectorAll('.dlg .reason-opt')]
            .map(b => b.innerText.trim())""")
        print("  原因选项:", opts)
        check(tag + " 有「码表清零」选项", "码表清零" in opts, opts)
        check(tag + " 还剩「换码表」选项", "换码表" in opts, opts)
        check(tag + " 老的合并选项已拆开", "换码表或归零重计" not in opts, opts)
        pg.locator(".dlg .reason-opt", has_text="码表清零").first.click()
        pg.wait_for_timeout(250)
        hint_vis = pg.evaluate("""() => {
            const h = document.querySelector('.dlg__hint');
            return h ? {hidden: h.hidden, text: h.innerText.trim()} : null; }""")
        print("  提示:", json.dumps(hint_vis, ensure_ascii=False))
        check(tag + " 选归零后出现算法提示", hint_vis and not hint_vis["hidden"]
              and "不减上次" in hint_vis["text"], hint_vis)
        pg.screenshot(path=os.path.join(SHOT, "reset_dialog_%s.png" % tag), full_page=True)

        # 3) 保存 → 页面应重新取数
        pg.locator(".dlg .btn--primary").first.click()
        pg.wait_for_timeout(2500)
        r1 = pg.evaluate(Q_ROW, uid)
        print("  保存后:", json.dumps(r1, ensure_ascii=False))
        check(tag + " reset=True", r1 and r1["reset"] is True, r1)
        check(tag + " 码表收币=100（今天读数）", r1 and r1["meter"] == 100, r1)
        check(tag + " 误差=500-100=400", r1 and r1["diff"] == 400, r1)
        check(tag + " 不再报读数倒退", r1 and r1["status"] != "码表比昨天小", r1)
        chip = pg.locator("tr[data-uid='%s'] .reason__chip" % uid).first.inner_text()
        check(tag + " 原因列显示码表清零", "码表清零" in chip, chip)
        pg.screenshot(path=os.path.join(SHOT, "recon_after_%s.png" % tag), full_page=True)

        # 4) 填写页：差按清零算，状态已保存
        pg.evaluate("() => setView('entry')")
        pg.wait_for_timeout(2500)
        e = pg.evaluate(Q_ENTRY, uid)
        print("  填写页:", json.dumps(e, ensure_ascii=False))
        check(tag + " 填写页 reset=True", e and e["reset"] is True, e)
        # 桌面表格和手机卡片都在 DOM 里，取当前可见的那个
        dif = pg.evaluate("""(uid) => {
            const els = [...document.querySelectorAll("[data-unit='" + uid + "'] .js-dif")];
            const el = els.find(x => x.offsetParent !== null) || els[0];
            return el ? el.innerText.trim() : '(none)'; }""", uid)
        st = pg.evaluate("""(uid) => {
            const els = [...document.querySelectorAll("[data-unit='" + uid + "'] .js-st")];
            const el = els.find(x => x.offsetParent !== null) || els[0];
            return el ? el.innerText.trim() : '(none)'; }""", uid)
        print("  差:", dif, "| 状态:", st)
        check(tag + " 填写页差=100", "100" in dif, dif)
        check(tag + " 填写页标明码表清零", "码表清零" in dif, dif)
        check(tag + " 填写页状态=已保存", "已保存" in st, st)
        pg.screenshot(path=os.path.join(SHOT, "entry_after_%s.png" % tag), full_page=True)

        check(tag + " 无 JS 报错", not errs, errs)
        ctx.close()
    br.close()

print("\n结果：%d 项，通过 %d，失败 %d" % (len(OK) + len(NG), len(OK), len(NG)))
if NG:
    for x in NG:
        print("  FAIL:", x)
    raise SystemExit(1)
print("全部通过")
