# -*- coding: utf-8 -*-
"""界面验收：每个视图单开一个页面（避免 hash 同文档导航不重载），桌面 + 手机各一遍。

用法：
    python ui_sweep2.py local
    python ui_sweep2.py stg
    python ui_sweep2.py stg --store ST10
"""
import base64
import hashlib
import hmac
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "shots")
SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
STG = "https://mancado.cn/cwsj/meter-stg"
LOCAL = "http://127.0.0.1:8911"


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid="HQ01"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": "store" if uid.startswith("ST") else "hq",
                        "exp": int(time.time()) + 3 * 3600}, separators=(",", ":")).encode())
    msg = h + b"." + p
    return (msg + b"." + b64(hmac.new(SECRET.encode(), msg, hashlib.sha256).digest())).decode()


PROBE = r"""
() => {
  const out = {};
  const vis = (n) => { if (!n) return false; const r = n.getBoundingClientRect();
    const st = getComputedStyle(n); return r.width > 0 && r.height > 0 &&
      st.visibility !== 'hidden' && st.display !== 'none'; };
  out.hash = location.hash;
  out.views = ['home','entry','recon','overview','settings','scan']
      .filter(v => vis(document.getElementById('view-' + v)));
  const bad = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walker.nextNode())) {
    const p = n.parentElement;
    if (!p || !vis(p) || p.closest('[hidden]')) continue;
    const t = (n.nodeValue || '').trim();
    if (t && /\b(NaN|undefined|Infinity|null)\b/.test(t)) bad.push(p.className + ' :: ' + t.slice(0, 50));
  }
  out.badText = bad.slice(0, 15);
  const doc = document.documentElement;
  out.overflowDoc = doc.scrollWidth - doc.clientWidth;
  out.overflow = [];
  document.querySelectorAll('body *').forEach((e) => {
    if (!vis(e) || e.closest('.scanner')) return;
    if (e.scrollWidth > e.clientWidth + 2 && e.clientWidth > 0) {
      const cs = getComputedStyle(e);
      if (cs.overflowX === 'auto' || cs.overflowX === 'scroll') return;
      out.overflow.push((e.tagName + '.' + (e.className || '')).slice(0, 42)
        + ' ' + e.clientWidth + '<' + e.scrollWidth);
    }
  });
  out.overflow = out.overflow.slice(0, 10);
  out.tables = [];
  document.querySelectorAll('table').forEach((tb) => {
    if (!vis(tb)) return;
    const head = tb.tHead ? [...tb.tHead.rows[0].cells].map(c => c.innerText.trim()) : [];
    const rows = tb.tBodies[0] ? [...tb.tBodies[0].rows].filter(r => !r.classList.contains('recon-group')) : [];
    const mismatch = rows.filter(r => r.cells.length && r.cells.length !== head.length)
      .map(r => r.cells.length + '/' + head.length + ' ' + (r.cells[0].innerText || '').slice(0, 20));
    const cols = head.map((h, i) => {
      let dash = 0, empty = 0, seen = 0;
      rows.forEach(r => { const c = r.cells[i]; if (!c) return; seen++;
        const t = (c.innerText || '').trim(); if (t === '-') dash++; else if (!t) empty++; });
      return {h, seen, dash, empty};
    }).filter(c => c.seen && (c.dash === c.seen || c.empty === c.seen));
    out.tables.push({headers: head, rows: rows.length, mismatch: mismatch.slice(0, 6),
      deadCols: cols.map(c => c.h + (c.dash === c.seen ? '：整列「-」' : '：整列空白')
        + '(' + c.seen + '行)')});
  });
  out.reconRows = [...document.querySelectorAll('#reconBody tr:not(.recon-group)')].slice(0, 6)
    .map(r => [...r.cells].map(c => (c.innerText || '').replace(/\s+/g, ' ').trim()).join(' | '));
  out.reconGroups = [...document.querySelectorAll('#reconBody tr.recon-group')].slice(0, 6)
    .map(r => (r.innerText || '').replace(/\s+/g, ' ').trim());
  const t = (id) => { const x = document.getElementById(id); return x && vis(x) ? (x.innerText || '').replace(/\s+/g,' ').slice(0, 150) : null; };
  out.key = {reconLede: t('reconLede'), fDiff: t('fDiff'), fMeta: t('fMeta'),
             entryLede: t('entryLede'), prog: t('progText'), progHint: t('progHint'),
             saveHint: t('saveHint'), note: t('noteT'), noteD: t('noteD'),
             ovLede: t('ovLede'), ovDiff: t('ovDiff'), ovMeta: t('ovMeta'),
             unitTitle: t('unitTitle'), shopVal: t('shopVal'), dayVal: t('dayVal'),
             conn: t('connText'), bootErr: t('bootErr')};
  out.counts = {reconRows: document.querySelectorAll('#reconBody tr:not(.recon-group)').length,
                entryCards: document.querySelectorAll('#entryList > li').length,
                shops: document.querySelectorAll('#shopBody tr').length,
                machineCards: document.querySelectorAll('#unitList > *').length,
                dlg: document.querySelectorAll('[role=dialog], .dlg').length};
  out.dlgText = [...document.querySelectorAll('[role=dialog], .dlg')]
    .filter(vis).map(d => (d.innerText || '').replace(/\s+/g, ' ').slice(0, 300));
  out.toast = [...document.querySelectorAll('[class*=toast]')]
    .filter(vis).map(d => (d.innerText || '').trim());
  return out;
}
"""

VIEWS = [
    ("home", "/#home", None, 2000),
    ("entry_pusher", "/#home", "kind:推币机", 2600),
    ("entry_pachinko", "/#home", "kind:弹珠机", 2600),
    ("recon_pusher", "/#recon", None, 2600),
    ("recon_pachinko", "/#recon", "seg:pachinko", 2600),
    ("overview", "/#overview", None, 2600),
    ("settings_shops", "/#settings", None, 2600),
    ("settings_machines", "/#settings", "openShop", 3000),
    ("dialog_export", "/#recon", "export", 2000),
    ("dialog_reason", "/#recon", "reason", 2000),
    ("viewer_photo", "/#recon", "photo", 2400),
]


def act(pg, what):
    if not what:
        return
    if what.startswith("kind:"):
        name = what.split(":", 1)[1]
        for c in pg.query_selector_all("#kindList .kind"):
            if name in (c.inner_text() or "") and c.is_visible() and c.is_enabled():
                c.click()
                pg.wait_for_timeout(1800)
                return
        raise RuntimeError("找不到机型卡片 " + name)
    if what.startswith("seg:"):
        k = what.split(":", 1)[1]
        b = pg.query_selector('#reconKind .seg__b[data-kind="%s"]' % k)
        if b:
            b.click()
            pg.wait_for_timeout(1800)
        return
    if what == "openShop":
        b = pg.query_selector("#shopBody tr .btn")
        if b:
            b.click()
            pg.wait_for_timeout(2200)
        return
    if what == "export":
        b = pg.query_selector("#btnExport")
        if b:
            b.click()
            pg.wait_for_timeout(1500)
        return
    if what == "reason":
        b = pg.query_selector("#reconBody .reason__chip")
        if b:
            b.click()
            pg.wait_for_timeout(1200)
        return
    if what == "photo":
        b = pg.query_selector('#reconBody .pic-chip[data-has="true"]')
        if b:
            b.click()
            pg.wait_for_timeout(1500)
        return


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "stg"
    store = sys.argv[sys.argv.index("--store") + 1] if "--store" in sys.argv else None
    base = STG if target == "stg" else LOCAL
    tok = "hq" if target == "local" else mint(store or "HQ01")
    tag = target + ("_" + (store or "") if store else "")
    os.makedirs(OUT, exist_ok=True)
    ledger = {}

    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        for res, vp in (("desktop", {"width": 1440, "height": 950}),
                        ("phone", {"width": 390, "height": 844})):
            ctx = br.new_context(viewport=vp, ignore_https_errors=True, locale="zh-CN",
                                 device_scale_factor=2 if res == "phone" else 1)
            ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                                "localStorage.setItem('cwsj_token_v1', %s);"
                                % (json.dumps(tok), json.dumps(tok)))
            for label, path, what, wait in VIEWS:
                pg = ctx.new_page()
                pg.set_default_timeout(25000)
                msgs, errs, net = [], [], []
                pg.on("console", lambda m: msgs.append(m.type + ": " + m.text[:120])
                      if m.type in ("error", "warning") else None)
                pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
                pg.on("response", lambda r: net.append("%s %s" % (r.status, r.url.split("/api/")[-1][:60]))
                      if r.status >= 400 and "/api/" in r.url else None)
                try:
                    pg.goto(base + path, wait_until="domcontentloaded")
                    pg.wait_for_timeout(wait)
                    act(pg, what)
                    pg.wait_for_timeout(1000)
                    data = pg.evaluate(PROBE)
                except Exception as e:
                    data = {"error": "%s: %s" % (type(e).__name__, str(e)[:160])}
                    try:
                        data.update(pg.evaluate(PROBE))
                    except Exception:
                        pass
                shot = os.path.join(OUT, "%s_%s_%s.png" % (tag, label, res))
                try:
                    pg.screenshot(path=shot, full_page=True)
                except Exception as e:
                    shot = "截图失败 " + str(e)[:60]
                data.update(console=msgs[:8], pageerrors=errs[:6], net4xx=net[:8], shot=shot)
                ledger["%s@%s" % (label, res)] = data
                pg.close()

                print("\n--- %s [%s] 视图=%s 行=%s" % (label, res, data.get("views"), data.get("counts")))
                k = {x: y for x, y in (data.get("key") or {}).items() if y}
                print("  文案:", json.dumps(k, ensure_ascii=False)[:420])
                if data.get("reconGroups"):
                    print("  组头:", data["reconGroups"])
                for r in (data.get("reconRows") or [])[:4]:
                    print("  行:", r)
                if data.get("dlgText"):
                    print("  弹窗:", data["dlgText"])
                if data.get("toast"):
                    print("  toast:", data["toast"])
                for key in ("badText", "overflow", "net4xx", "pageerrors", "console", "error"):
                    if data.get(key):
                        print("  %s: %s" % (key, data[key]))
                for tb in data.get("tables") or []:
                    if tb.get("mismatch") or tb.get("deadCols"):
                        print("  表:", tb.get("headers"), "行", tb.get("rows"),
                              "错位", tb.get("mismatch"), "死列", tb.get("deadCols"))
                if data.get("overflowDoc"):
                    print("  文档横向溢出:", data["overflowDoc"])
            ctx.close()
        br.close()

    p = os.path.join(OUT, tag + "_report.json")
    json.dump(ledger, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\n完整结果:", p)


if __name__ == "__main__":
    main()
