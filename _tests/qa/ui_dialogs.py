# -*- coding: utf-8 -*-
"""补测：设置页弹窗 / 二维码打印页 / 扫码页 / 首次确认 的显示与交互。"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8911"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "shots")
os.makedirs(OUT, exist_ok=True)
QA = "qa-shop-1"
ledger = {}

PROBE = r"""
() => {
  const vis = n => { if (!n) return false; const r = n.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && !n.hidden; };
  const dlg = [...document.querySelectorAll('[role=dialog], .dlg, .scrim')].filter(vis);
  const out = {dlgs: dlg.map(d => ({cls: d.className,
      text: (d.innerText || '').replace(/\s+/g, ' ').slice(0, 400),
      rect: (r => ({w: Math.round(r.width), h: Math.round(r.height)}))(d.getBoundingClientRect())})),
    docOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    focus: document.activeElement ? (document.activeElement.className || document.activeElement.tagName) : null};
  const bad = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = w.nextNode())) {
    const p = n.parentElement; if (!p || !vis(p)) continue;
    const t = (n.nodeValue || '').trim();
    if (t && /\b(NaN|undefined|Infinity)\b/.test(t)) bad.push(p.className + ' :: ' + t.slice(0, 50));
  }
  out.badText = bad.slice(0, 10);
  const ov = [];
  document.querySelectorAll('body *').forEach(e => {
    if (!vis(e)) return;
    if (e.scrollWidth > e.clientWidth + 2 && e.clientWidth > 0) {
      const cs = getComputedStyle(e);
      if (cs.overflowX === 'auto' || cs.overflowX === 'scroll') return;
      ov.push((e.tagName + '.' + (e.className || '')).slice(0, 40) + ' ' + e.clientWidth + '<' + e.scrollWidth);
    }
  });
  out.overflow = ov.slice(0, 8);
  return out;
}
"""


def snap(pg, name, res):
    pg.wait_for_timeout(900)
    d = pg.evaluate(PROBE)
    d["shot"] = os.path.join(OUT, "dlg_%s_%s.png" % (name, res))
    try:
        pg.screenshot(path=d["shot"], full_page=True)
    except Exception as e:
        d["shot"] = "fail " + str(e)[:60]
    print("\n--- %s [%s] ---" % (name, res))
    print("  弹窗:", json.dumps(d["dlgs"], ensure_ascii=False)[:500])
    for k in ("badText", "overflow"):
        if d.get(k):
            print("  %s: %s" % (k, d[k]))
    if d.get("docOverflow"):
        print("  文档横向溢出:", d["docOverflow"])
    print("  焦点:", d.get("focus"))
    ledger[name + "@" + res] = d


def main():
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        for res, vp in (("desktop", {"width": 1440, "height": 950}),
                        ("phone", {"width": 390, "height": 844})):
            ctx = br.new_context(viewport=vp, locale="zh-CN", is_mobile=(res == "phone"),
                                 has_touch=(res == "phone"))
            ctx.add_init_script("localStorage.setItem('meter_token','hq');"
                                "localStorage.setItem('cwsj_token_v1','hq');")
            pg = ctx.new_page()
            pg.set_default_timeout(20000)

            # 1) 扫码页
            pg.goto(BASE + "/#scan", wait_until="domcontentloaded")
            pg.wait_for_timeout(2200)
            snap(pg, "scan_view", res)

            # 2) 设置 → 机台列表（QA 店）
            pg.goto(BASE + "/#settings", wait_until="domcontentloaded")
            pg.wait_for_timeout(2200)
            pg.evaluate("""() => {
                const rows = [...document.querySelectorAll('#shopBody tr')];
                const r = rows.find(x => x.innerText.includes('QA显示验收店'));
                if (r) r.querySelector('.btn').click();
            }""")
            pg.wait_for_timeout(2000)
            snap(pg, "settings_qa_machines", res)

            # 3) 新增机台（推币机）
            clicked = pg.evaluate("""() => {
                const h = [...document.querySelectorAll('h2,h3,.machine__h,.add-h')]
                  .find(x => x.innerText.includes('推币机') || x.innerText.includes('弹珠机'));
                const btn = [...document.querySelectorAll('button')]
                  .find(b => b.innerText.trim() === '+ 新增');
                if (btn) { btn.click(); return true; } return false; }""")
            if clicked:
                pg.wait_for_timeout(1200)
                snap(pg, "add_machine_form", res)

            # 4) 二维码打印页
            pg.goto(BASE + "/qr?shop_id=" + QA, wait_until="domcontentloaded")
            pg.wait_for_timeout(2600)
            d = pg.evaluate("""() => ({labels: document.querySelectorAll('.qr, .qr-label, .label').length,
                imgs: document.querySelectorAll('img').length,
                text: (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,300),
                docOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth})""")
            p = os.path.join(OUT, "qr_page_%s.png" % res)
            try:
                pg.screenshot(path=p, full_page=True)
            except Exception as e:
                p = str(e)[:60]
            print("\n--- qr_page [%s] ---\n  %s\n  截图 %s" % (res, json.dumps(d, ensure_ascii=False), p))
            ledger["qr_page@" + res] = dict(d, shot=p)

            # 5) 首次确认弹窗（把 units_confirmed 清空后打开录入）
            ctx2 = br.new_context(viewport=vp, locale="zh-CN")
            ctx2.add_init_script("localStorage.setItem('meter_token','hq');")
            p2 = ctx2.new_page()
            p2.goto(BASE + "/#entry", wait_until="domcontentloaded")
            p2.wait_for_timeout(2400)
            snap(p2, "entry_confirm_or_list", res)
            ctx2.close()
            ctx.close()
        br.close()
    json.dump(ledger, open(os.path.join(OUT, "dialog_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("\n结果:", os.path.join(OUT, "dialog_report.json"))


if __name__ == "__main__":
    main()
