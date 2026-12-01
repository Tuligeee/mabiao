# -*- coding: utf-8 -*-
"""stg 上把鄂州店从零跑一遍：同步机台 → 连同步3次看是否漂 → 填一天数 → 提交。

全程录屏 + 打时间戳日志，最后逐条判断是否符合系统逻辑。
"""
import base64
import datetime
import hashlib
import hmac
import json
import os
import sys
import time

import requests
from playwright.sync_api import sync_playwright

STG = "https://mancado.cn/cwsj/meter-stg"
SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
HERE = os.path.dirname(os.path.abspath(__file__))
VID = os.path.join(HERE, "shots", "video")
SHOT = os.path.join(HERE, "shots")
LOG = os.path.join(HERE, "shots", "e2e_ezhou.log")
os.makedirs(VID, exist_ok=True)
SHOP = "纯玩世界鄂州吾悦店"

lines = []


def log(msg, ok=None):
    t = datetime.datetime.now().strftime("%H:%M:%S")
    mark = "" if ok is None else ("  [符合]" if ok else "  [不符合]")
    row = "%s %s%s" % (t, msg, mark)
    print(row)
    lines.append(row)


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid="HQ01"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


def api(path, **qs):
    return requests.get(STG + path, headers={"Authorization": "Bearer " + mint()},
                        params=qs, timeout=120).json()


with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN",
                         record_video_dir=VID, record_video_size={"width": 1440, "height": 900})
    tk = json.dumps(mint())
    ctx.add_init_script("localStorage.setItem('meter_token', %s);"
                        "localStorage.setItem('cwsj_token_v1', %s);" % (tk, tk))
    pg = ctx.new_page()
    pg.set_default_timeout(40000)

    # 1. 设置页
    pg.goto(STG + "/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    n = pg.evaluate("() => document.querySelectorAll('#shopBody tr').length")
    log("打开设置页，门店列表 %d 行" % n, n >= 17)

    # 2. 进鄂州的机台页
    pg.evaluate("""(nm) => {
        const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes(nm));
        [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""", SHOP)
    pg.wait_for_timeout(2500)
    log("进入「%s」的机台页" % SHOP, True)
    pg.screenshot(path=os.path.join(SHOT, "e2e_01_empty_machines.png"))

    # 3. 第一次同步
    def dismiss(tag=""):
        """有新店引导遮罩就关掉，否则点不动按钮。"""
        info = pg.evaluate("""() => {
            const s = document.querySelector('.scrim');
            if (!s) return '';
            const t = (s.innerText || '').replace(/\\s+/g, ' ').slice(0, 90);
            const b = [...s.querySelectorAll('button')]
                      .find(x => /知道|关闭|稍后|跳过|好的|开始/.test(x.innerText));
            if (b) b.click();
            return t; }""")
        if info:
            log("%s关掉引导遮罩：「%s」" % (tag, info), True)
            pg.wait_for_timeout(1200)
        return info

    dismiss()

    def sync_once(tag):
        dismiss(tag)
        pg.click("#btnBdSync", force=True)
        pg.wait_for_timeout(1200)
        for _ in range(30):
            pg.wait_for_timeout(1500)
            if pg.evaluate("() => !!document.querySelector('.dlg__t')"):
                break
        desc = pg.evaluate("() => (document.querySelector('.dlg__d')||{}).textContent || ''")
        rows = pg.evaluate("""() => {
            const t = [...document.querySelectorAll('table')].pop();
            return t ? t.querySelectorAll('tbody tr').length : 0; }""")
        pg.screenshot(path=os.path.join(SHOT, "e2e_sync_%s.png" % tag))
        log("%s：弹窗显示「%s」，列表 %d 行" % (tag, desc.strip(), rows), rows > 0)
        pg.evaluate("""() => {
            const m = document.querySelector('thead input[type=checkbox]');
            if (m && !m.checked) m.click(); }""")
        pg.wait_for_timeout(300)
        pg.evaluate("""() => {
            const ok = [...document.querySelectorAll('button')]
              .find(b => b.innerText.trim() === '同步' && b.offsetParent);
            if (ok) ok.click(); }""")
        pg.wait_for_timeout(6000)
        return desc, rows

    desc1, rows1 = sync_once("第1次")
    pg.wait_for_timeout(1500)
    pg.screenshot(path=os.path.join(SHOT, "e2e_02_after_sync1.png"))

    # 4. 同步后看库里的结构
    d = api("/api/bootstrap")
    sid = [s for s in d["shops"] if s["name"] == SHOP][0]["id"]
    units = api("/api/units", shop_id=sid)["units"]
    pusher = [u for u in units if (u.get("kind") or "pusher") == "pusher"]
    pach = [u for u in units if u.get("kind") == "pachinko"]
    log("同步后：码表位 %d（推币 %d / 弹珠 %d）" % (len(units), len(pusher), len(pach)), len(units) > 0)

    poss = [(u["name"], u.get("pos"), [c.get("console_no") for c in (u.get("comms") or [])])
            for u in pusher]
    log("推币机前 6 个码表位：" + json.dumps(poss[:6], ensure_ascii=False), True)

    def layout_sig():
        us = api("/api/units", shop_id=sid)["units"]
        return sorted((u["name"], u.get("pos"),
                       tuple(sorted(str(c.get("comm")) for c in (u.get("comms") or []))))
                      for u in us if u.get("active", True))

    sig1 = layout_sig()

    # 5. 再同步两次，看是否漂
    pg.goto(STG + "/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(2500)
    pg.evaluate("""(nm) => {
        const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes(nm));
        [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""", SHOP)
    pg.wait_for_timeout(2000)
    sync_once("第2次")
    sig2 = layout_sig()
    pg.goto(STG + "/#settings", wait_until="domcontentloaded")
    pg.wait_for_timeout(2500)
    pg.evaluate("""(nm) => {
        const r = [...document.querySelectorAll('#shopBody tr')].find(x => x.innerText.includes(nm));
        [...r.querySelectorAll('button,a')].find(b => /机台/.test(b.innerText)).click(); }""", SHOP)
    pg.wait_for_timeout(2000)
    sync_once("第3次")
    sig3 = layout_sig()
    log("三次同步结构一致：%s / %s" % (sig1 == sig2, sig2 == sig3), sig1 == sig2 == sig3)
    if sig1 != sig2:
        diff = [x for x in sig1 if x not in sig2][:4]
        log("  第1→2次差异：" + json.dumps(diff, ensure_ascii=False, default=str), False)

    # 6. 填一天数
    day = api("/api/bootstrap")["edit_day"]
    ent = api("/api/entry", shop_id=sid, day=day, kind="pusher")
    log("进入录入页当天=%s，行数=%d" % (day, len(ent["rows"])), len(ent["rows"]) > 0)
    pg.goto(STG + "/#home", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    pg.screenshot(path=os.path.join(SHOT, "e2e_03_entry.png"))
    filled = pg.evaluate("""() => {
        const rows = [...document.querySelectorAll('#entryList li.lrow')];
        let n = 0;
        rows.slice(0, 2).forEach(r => {
            const ins = [...r.querySelectorAll('input')];
            if (ins[0]) { ins[0].value = '1234567'; ins[0].dispatchEvent(new Event('input',{bubbles:true})); }
            if (ins[1]) { ins[1].value = '1000000'; ins[1].dispatchEvent(new Event('input',{bubbles:true})); }
            n += 1; });
        return n; }""")
    log("在录入页填了 %d 行（入 1,234,567 / 出 1,000,000）" % filled, filled >= 1)
    pg.wait_for_timeout(500)
    pg.screenshot(path=os.path.join(SHOT, "e2e_04_filled.png"))
    pg.evaluate("""() => {
        const b = [...document.querySelectorAll('button')]
          .find(x => /提交/.test(x.innerText) && x.offsetParent);
        if (b) b.click(); }""")
    pg.wait_for_timeout(5000)
    pg.screenshot(path=os.path.join(SHOT, "e2e_05_submitted.png"))

    after = api("/api/entry", shop_id=sid, day=day, kind="pusher")["rows"]
    got = [r for r in after if r.get("in_r") or r.get("out_r")]
    log("提交后读回：%d 行有数 %s" % (len(got), json.dumps(
        [(r["name"], r.get("in_r"), r.get("out_r")) for r in got[:3]], ensure_ascii=False)),
        len(got) >= 1)

    rec = api("/api/recon", shop_id=sid, day=day, kind="pusher")
    poss = [r.get("poss") for r in rec["rows"]]
    flat = [p for x in poss for p in (x or []) if p]
    dup = len(flat) != len(set(flat))
    log("核对页 %d 行，P 位 %s，重复=%s" % (len(rec["rows"]), sorted(set(flat)), dup), not dup)
    pg.goto(STG + "/#recon", wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    pg.screenshot(path=os.path.join(SHOT, "e2e_06_recon.png"))

    video = pg.video.path() if pg.video else ""
    br.close()

with open(LOG, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print("\n日志:", LOG)
print("录像:", video)
