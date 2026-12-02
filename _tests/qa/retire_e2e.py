# -*- coding: utf-8 -*-
"""机台「停用 / 启用」端到端回归：真点按钮 → 看行变灰 → 查库。

用法（先把 _tests/qa/retire/runner.py 起在 8911）：
    python _tests/qa/retire_e2e.py
"""
import sqlite3
import sys
import time

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8933/#settings"
DB = r"C:\Users\Tuilge\Desktop\码表线上化\_tests\qa\retire\data\meter.db"
SHOP = "慢车道-苏州龙湖店"
MACHINE = "城堡精灵"

fails = []


def check(name, ok, detail=""):
    print(("  PASS  " if ok else "  FAIL  ") + name + (("  | " + str(detail)) if detail else ""))
    if not ok:
        fails.append(name)


def db_state():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    rows = db.execute(
        "SELECT id,active,to_day FROM units WHERE machine_id=("
        "SELECT id FROM machines WHERE name=? AND shop_id=("
        "SELECT id FROM shops WHERE name=?))", (MACHINE, SHOP)).fetchall()
    db.close()
    return [dict(r) for r in rows]


def row_state(page):
    tr = page.locator('#unitList tr.mtr[data-key="%s"]' % MACHINE)
    tr.wait_for(state="visible", timeout=15000)
    return {
        "off": tr.get_attribute("data-off"),
        "btn": tr.locator(".act-on").inner_text().strip(),
        "meta": tr.locator(".etbl__meta").inner_text().strip(),
    }


def main():
    before = db_state()
    print("库初始状态:", before)

    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script("localStorage.setItem('meter_token','dev-token')")
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(URL, wait_until="domcontentloaded")
        page.wait_for_selector("#shopBody tr", timeout=15000)

        page.locator("#shopBody tr", has_text=SHOP).locator("button", has_text="机台").click()
        st0 = row_state(page)
        print("点之前:", st0)
        check("初始是启用态（按钮=停用）", st0["btn"] == "停用" and not st0["off"], st0)

        # ---- 点「停用」----
        page.locator('#unitList tr.mtr[data-key="%s"] .act-on' % MACHINE).click()
        page.wait_for_selector(".dlg .btn--primary", timeout=8000)
        dlg_title = page.locator(".dlg__t").inner_text()
        print("确认框:", dlg_title)
        page.locator(".dlg .btn--primary").click()
        page.wait_for_timeout(1200)
        st1 = row_state(page)
        print("停用后:", st1)
        toast = page.locator("#toast").inner_text() if page.locator("#toast").count() else ""
        print("提示:", toast)
        after = db_state()
        print("库:", after)

        check("行变成已停用（灰行 + 已停用）", st1["off"] == "true" and "已停用" in st1["meta"], st1)
        check("按钮变成「启用」", st1["btn"] == "启用", st1["btn"])
        check("提示说已停用", "已停用" in toast, toast)
        check("库里 active=0", all(r["active"] == 0 for r in after), after)
        check("库里记了停用日", all(r["to_day"] for r in after), after)

        # ---- 再点「启用」----
        page.locator('#unitList tr.mtr[data-key="%s"] .act-on' % MACHINE).click()
        page.wait_for_selector(".dlg .btn--primary", timeout=8000)
        page.locator(".dlg .btn--primary").click()
        page.wait_for_timeout(1200)
        st2 = row_state(page)
        back = db_state()
        print("启用后:", st2, back)
        check("行恢复启用", not st2["off"] and st2["btn"] == "停用", st2)
        check("库里 active=1", all(r["active"] == 1 for r in back), back)
        check("停用日清空", all(r["to_day"] is None for r in back), back)
        check("无 JS 报错", not errs, errs)

        page.screenshot(path=r"C:\Users\Tuilge\Desktop\码表线上化\_tmp\retire_after.png")
        b.close()

    print("\n结果:", "全部通过" if not fails else "失败 %d 项: %s" % (len(fails), fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
