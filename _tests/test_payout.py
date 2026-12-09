# -*- coding: utf-8 -*-
"""推币机核对页 · 返奖率（码表下币 ÷ 码表上币）测试 + 截图

用真 server.py 在临时库造两台推币机（一台 20%、一台 60%），
再用无头 Chrome 打开真 index.html + app.js 渲染核对页，检查：
  1. 推币机表头有「返奖率」，位置在「误差」后面；
  2. 20% 那行正常显示，60% 那行带「不正常」且标红；
  3. 页头汇总 = 整店下币合计 ÷ 上币合计，超区间标「不正常」；
  4. 弹珠机不显示返奖率；
  5. 导出 CSV 里也有返奖率列（页面/文件同源）。
另外顺手截两张图（电脑 / 手机）供人工核对。

用法：python _tests/test_payout.py [--shot]
"""
import base64
import csv
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
sys.path.insert(0, str(APP))

TMP = ROOT / "_tests" / "_rundir" / ("payout_" + uuid.uuid4().hex[:8])
TMP.mkdir(parents=True, exist_ok=True)
SHOT = "--shot" in sys.argv

import server as S                                        # noqa: E402

S.DB = TMP / "payout.db"
S.init_db()

PAGE_ASSETS = ["index.html", "app.js", "app.css", "ui.js", "theme.css", "tokens.css"]

fails = []


def eq(got, want, msg):
    if got != want:
        fails.append("%s：实际 %r，应为 %r" % (msg, got, want))


def ok(cond, msg):
    if not cond:
        fails.append(msg)


def mk_shop(name, provider="manual"):
    sid = str(uuid.uuid4())
    with S.conn() as c:
        c.execute("INSERT INTO shops(id,name,created_at,provider,group_name) VALUES(?,?,?,?,?)",
                  (sid, name, S.now(), provider, "测试集团"))
    S.ensure_codes()
    return sid


def mk_unit(shop_id, name, kind, brand=None):
    with S.conn() as c:
        cur = c.execute(
            "INSERT INTO units(shop_id,name,kind,brand,from_day,active,team) "
            "VALUES(?,?,?,?,'1970-01-01',1,?)", (shop_id, name, kind, brand, brand))
        uid = cur.lastrowid
    S.ensure_codes()
    return uid


def readings(shop_id, uid, day, **kw):
    S.save_readings(shop_id, day, [dict(unit_id=uid, **kw)])


def card_day(sid, uid, comm, day, up, down_qty):
    """宝点卡头一天：上币 up、下票 down_qty（老行没有三路拆分，按蓝票÷10 折）。"""
    with S.conn() as c:
        c.execute("INSERT OR REPLACE INTO comms(comm_id,unit_id,updated_at) VALUES(?,?,?)",
                  (comm, uid, S.now()))
        S.comm_owner_set(c, comm, uid, sid, "1970-01-01")
        c.execute("INSERT OR REPLACE INTO card_daily(shop_id,day,comm_id,up_native,up_give,"
                  "up_a,up_b,down_qty,fetched_at) VALUES(?,?,?,?,0,0,0,?,?)",
                  (sid, day, comm, up, down_qty, S.now()))


def build_pusher():
    sid = mk_shop("测试店-返奖率")
    a = mk_unit(sid, "凤凰城", "pusher")
    b = mk_unit(sid, "可乐风暴", "pusher")
    # 凤凰城：上币 5000、下票 40000÷10=4000 → 下票占 80%，返奖率 100−80 = 20%（正常）
    card_day(sid, a, "C701", "2026-11-24", 5000, 40000)
    readings(sid, a, "2026-11-23", in_r=1000, out_r=0)
    readings(sid, a, "2026-11-24", in_r=6000, out_r=4000)
    # 可乐风暴：上币 5000、下票 75000÷10=7500 → 占 150%，返奖率 100−150 = −50%（不正常）
    card_day(sid, b, "C702", "2026-11-24", 5000, 75000)
    readings(sid, b, "2026-11-23", in_r=1000, out_r=0)
    readings(sid, b, "2026-11-24", in_r=6000, out_r=7500)
    day = "2026-11-24"
    return {"shop": sid, "day": day, "kind": "pusher",
            "single": S.recon(sid, day, "pusher"),
            "range": S.api_recon_range({"shop_id": [sid], "kind": ["pusher"],
                                        "from": ["2026-11-23"], "to": [day]})}


def build_pachinko():
    sid = mk_shop("测试店-弹珠")
    S.save_brand_flags({"brand": "萌力", "mode": "bead_card", "unit": "bead", "per_coin": None})
    u = mk_unit(sid, "萌力双胞胎弹珠机-001", "pachinko", "萌力")
    readings(sid, u, "2026-11-23", p_tokens=100, p_cards=10)
    readings(sid, u, "2026-11-24", p_tokens=160, p_cards=25)
    day = "2026-11-24"
    return {"shop": sid, "day": day, "kind": "pachinko",
            "single": S.recon(sid, day, "pachinko"),
            "range": S.api_recon_range({"shop_id": [sid], "kind": ["pachinko"],
                                        "from": ["2026-11-23"], "to": [day]})}


def make_html(push, pach):
    work = TMP / "web"
    work.mkdir(exist_ok=True)
    for f in PAGE_ASSETS:
        shutil.copy2(APP / f, work / f)

    me = {"type": "store", "name": "测试店", "cwsj_name": "测试店", "bound": True,
          "shop": {"id": push["shop"], "name": "测试店"}}
    boot = {"shop_id": push["shop"],
            "shops": [{"id": push["shop"], "name": "测试店", "provider": "manual"}],
            "units": [], "baodian_ok": False, "edit_day": push["day"],
            "today": push["day"], "units_confirmed": "2026-01-01",
            "brand": None, "brand_flags": {}}
    boot_p = dict(boot, shop_id=pach["shop"],
                  shops=[{"id": pach["shop"], "name": "测试店", "provider": "manual"}])
    data = {
        "/api/me": me,
        "/api/bootstrap": boot,
        "/api/bootstrap?shop_id=" + pach["shop"]: boot_p,
        "/api/recon/range": push["range"],
        "/api/recon": push["single"],
    }
    keys = sorted(data.keys(), key=len, reverse=True)

    stub = """
<script>
window.__DATA__ = /*DATA*/;
window.__FIX__ = /*FIX*/;
(function(){
  var keys = /*KEYS*/;
  window.fetch = function(url){
    var p = String(url);
    for (var i = 0; i < keys.length; i++) {
      if (p.indexOf(keys[i]) >= 0) {
        return Promise.resolve(new Response(JSON.stringify(window.__DATA__[keys[i]]),
          {status: 200, headers: {'Content-Type': 'application/json'}}));
      }
    }
    return Promise.resolve(new Response('{}',
      {status: 200, headers: {'Content-Type': 'application/json'}}));
  };
})();
</script>
""".replace("/*DATA*/", json.dumps(data, ensure_ascii=False)) \
   .replace("/*KEYS*/", json.dumps(keys)) \
   .replace("/*FIX*/", json.dumps([push, pach], ensure_ascii=False))

    runner = """
<script>
function snap(fx) {
  S.role = 'store';
  S.shops = [{id: fx.shop, name: '测试店'}];
  S.shopId = fx.shop;
  S.day = fx.day;
  S.kind = fx.kind;
  S.recon = fx.single;
  renderRecon();
  try { setView('recon'); } catch (e) { /* 截不到图不影响断言 */ }
  var head = [].map.call(document.querySelectorAll('#reconHead th'),
    function (x) { return x.textContent.trim(); });
  var rows = [].map.call(document.querySelectorAll('#reconBody tr'), function (tr) {
    if (/recon-group|recon-sep/.test(tr.className)) return null;
    var cells = [].map.call(tr.children, function (td) {
      return {t: td.textContent.trim(), tone: td.dataset.tone || '', label: td.dataset.label || ''};
    });
    return cells;
  }).filter(Boolean);
  var wrap = document.getElementById('fPayWrap');
  return {
    head: head, rows: rows,
    payHidden: wrap.hidden,
    pay: (document.getElementById('fPay') || {}).textContent,
    payTone: (document.getElementById('fPay') || {}).dataset
      ? (document.getElementById('fPay').dataset.tone || '') : '',
    payMeta: (document.getElementById('fPayMeta') || {}).textContent,
    csv: buildReconCsv(fx.range, fx.kind === 'pachinko')
  };
}
setTimeout(function () {
  var out;
  try {
    out = {pach: snap(window.__FIX__[1]), pusher: snap(window.__FIX__[0])};
  } catch (e) {
    out = {err: String(e.message || e) + '\\n' + String(e.stack || '')};
  }
  var pre = document.createElement('pre');
  pre.id = '__out';
  pre.textContent = btoa(unescape(encodeURIComponent(JSON.stringify(out))));
  document.body.appendChild(pre);
}, 1500);
</script>
"""
    html = (work / "index.html").read_text(encoding="utf-8")
    html = html.replace("</head>", stub + "</head>", 1)
    html = html.replace("</body>", runner + "</body>", 1)
    (work / "test.html").write_text(html, encoding="utf-8")
    return work / "test.html"


def run_chrome(path, extra=None):
    cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
           "--allow-file-access-from-files", "--virtual-time-budget=10000",
           "--dump-dom"]
    if extra:
        cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
               "--allow-file-access-from-files", "--virtual-time-budget=6000"] + extra
    cmd.append("file:///" + str(path).replace("\\", "/"))
    out = subprocess.run(cmd, capture_output=True, timeout=180)
    return out.stdout.decode("utf-8", "replace")


def main():
    push = build_pusher()
    pach = build_pachinko()
    page = make_html(push, pach)

    dom = run_chrome(page)
    m = re.search(r'<pre id="__out">(.*?)</pre>', dom, re.S)
    if not m:
        print("没拿到测试输出；DOM 末尾：\n" + dom[-1500:])
        return 1
    out = json.loads(base64.b64decode(m.group(1).strip()).decode("utf-8"))
    if "err" in out:
        print("页面脚本报错：", out["err"])
        return 1

    pus, pac = out["pusher"], out["pach"]
    if "-v" in sys.argv:
        print("推币机表头:", pus["head"])
        for r in pus["rows"]:
            print("行:", [(c["label"], c["t"], c["tone"]) for c in r])

    # 1. 表头
    ok("返奖率" in pus["head"], "推币机表头没有「返奖率」：%r" % (pus["head"],))
    if "返奖率" in pus["head"] and "误差" in pus["head"]:
        eq(pus["head"].index("返奖率"), pus["head"].index("误差") + 1,
           "返奖率应紧跟在误差后面")

    # 2. 单行：20% 正常；-50% 那行返奖率标红、状态也写「返奖率异常」（不能一边不正常一边正常）
    def cell(prefix):
        for r in pus["rows"]:
            for c in r:
                if c["label"] == "返奖率" and c["t"].startswith(prefix):
                    return c
        return None

    a = cell("20.0%")
    ok(a is not None, "找不到 20% 那行的返奖率格")
    if a:
        eq(a["t"], "20.0%", "20% 那行返奖率")
        eq(a["tone"], "", "20% 那行返奖率不该标红")
    b = cell("-50.0%")
    ok(b is not None, "找不到 -50% 那行的返奖率格")
    if b:
        eq(b["t"], "-50.0%", "-50% 那行返奖率")
        eq(b["tone"], "bad", "-50% 那行返奖率应标红")

    def status_of(prefix):
        for r in pus["rows"]:
            for c in r:
                if c["label"] == "返奖率" and c["t"].startswith(prefix):
                    for x in r:
                        if x["label"] == "状态":
                            return x["t"]
        return None

    s_a, s_b = status_of("20.0%"), status_of("-50.0%")
    ok(s_a in ("正常", "正常看明细"), "正常那行状态不对：%r" % (s_a,))
    ok("返奖率异常" in (s_b or ""), "超区间那行状态应写返奖率异常：%r" % (s_b,))

    # 3. 页头汇总 = 100% − (4000+7500)/(5000+5000) = −15%，超区间
    eq(pus["pay"], "-15.0%", "全店返奖率")
    eq(pus["payMeta"], "不正常", "全店返奖率应标不正常")
    eq(pus["payTone"], "bad", "全店返奖率应标红")
    eq(pus["payHidden"], False, "推币机不该藏起返奖率")

    # 4. 弹珠机不显示
    eq(pac["payHidden"], True, "弹珠机应藏起返奖率")

    # 5. 导出 CSV 也有这一列，值跟页面同（不带「不正常」）
    rows = list(csv.reader(io.StringIO(pus["csv"])))
    ok("返奖率" in rows[0], "CSV 表头没有返奖率：%r" % (rows[0],))
    if "返奖率" in rows[0]:
        k = rows[0].index("返奖率")
        vals = {r[1]: r[k] for r in rows[1:] if len(r) > k}
        eq(vals.get("凤凰城"), "20.0%", "CSV 凤凰城返奖率")
        eq(vals.get("可乐风暴"), "-50.0%", "CSV 可乐风暴返奖率")

    if SHOT:
        # 截图放 TMP 外面，跑完清理临时库时不会被一起删掉
        shots = TMP.parent / "payout-shots"
        shots.mkdir(exist_ok=True)
        for tag, extra in (("desk", ["--window-size=1440,900"]),
                           ("phone", ["--window-size=390,1100"])):
            shot = shots / ("payout-%s.png" % tag)
            run_chrome(page, extra + ["--screenshot=" + str(shot)])
            print("截图：", shot)

    if fails:
        print("FAIL 返奖率")
        for f in fails:
            print("   -", f)
        return 1
    print("PASS 返奖率：行内 %s / %s，汇总 %s %s，弹珠机隐藏，CSV 同源"
          % (a["t"] if a else "-", b["t"] if b else "-", pus["pay"], pus["payMeta"]))
    shutil.rmtree(TMP, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
