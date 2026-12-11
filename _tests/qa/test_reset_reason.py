# -*- coding: utf-8 -*-
"""码表「码表清零/换码表」原因 → 当天按今天读数算（不减上次）

覆盖：
  1. 没填原因：读数倒退 → 码表按负增量算，状态「码表比昨天小」
  2. 原因选「码表清零」：增量 = 今天读数，跟卡头正常比，状态不再报倒退
  3. 原因改回普通原因：算法恢复，读数倒退重新暴露
  4. 原因选「换码表」：同样按今天读数算
  5. 老原因「换码表或归零重计」不自动归零（老数据可能已被人工改成差额）
  6. 老的总部标记 unit_resets 仍然生效
  7. 填写页（entry_view）带出 reset 标记
  8. 区间核对（recon_span）明细行不带归零标记，合计照样对
"""
import os
import sys
import tempfile
import uuid
from datetime import date, timedelta
from pathlib import Path

APP = os.environ.get("METER_APP") or str(Path(__file__).resolve().parent.parent.parent / "app")
sys.path.insert(0, APP)
TMP = tempfile.mkdtemp(prefix="meter_reset_")

import server as S  # noqa: E402

S.DB = Path(TMP) / "test.db"
S.init_db()

SHOP = "qa-reset-" + uuid.uuid4().hex[:6]
DAY = date.today().isoformat()
YDAY = (date.today() - timedelta(days=1)).isoformat()
D2 = (date.today() - timedelta(days=2)).isoformat()
COMM = "9900" + uuid.uuid4().hex[:6]

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print("  %s %s%s" % ("PASS" if cond else "FAIL", name,
                        "" if cond else "  ← %s" % (detail,)))


def setup():
    with S.conn() as c:
        c.execute("INSERT INTO shops(id,name,provider,created_at,code) VALUES(?,?,?,?,?)",
                  (SHOP, "QA归零店", "baodian", S.now(), "QA-R"))
        cur = c.execute("INSERT INTO units(shop_id,name,team,shared,active,kind) "
                        "VALUES(?,?,?,0,1,?)", (SHOP, "测试推币机", "推币机", "pusher"))
        uid = cur.lastrowid
        c.execute("INSERT INTO comms(comm_id,unit_id,console_no,updated_at) "
                  "VALUES(?,?,?,?)", (COMM, uid, "P1", S.now()))
        c.execute("INSERT INTO comm_owner(comm_id,unit_id,shop_id,from_day,to_day) "
                  "VALUES(?,?,?,?,NULL)", (COMM, uid, SHOP, "2020-01-01"))
        # 前天 9000/8000 → 昨天 10000/9000 → 今天 200/100：读数倒退，不减上次会算出负增量
        c.execute("INSERT INTO readings(shop_id,unit_id,day,in_r,out_r,updated_at) "
                  "VALUES(?,?,?,?,?,?)", (SHOP, uid, D2, 9000, 8000, S.now()))
        c.execute("INSERT INTO readings(shop_id,unit_id,day,in_r,out_r,updated_at) "
                  "VALUES(?,?,?,?,?,?)", (SHOP, uid, YDAY, 10000, 9000, S.now()))
        c.execute("INSERT INTO readings(shop_id,unit_id,day,in_r,out_r,updated_at) "
                  "VALUES(?,?,?,?,?,?)", (SHOP, uid, DAY, 200, 100, S.now()))
        # 今天卡头：上币 500、没下分
        c.execute("INSERT INTO card_daily(shop_id,day,comm_id,up_native,up_give,up_a,up_b,"
                  "down_qty,fetched_at) VALUES(?,?,?,?,?,0,0,?,?)",
                  (SHOP, DAY, COMM, 500, 0, 0, S.now()))
        c.execute("INSERT INTO card_fetch(shop_id,day,ok,rows,fetched_at) VALUES(?,?,1,1,?)",
                  (SHOP, DAY, S.now()))
    return uid


def row(uid):
    d = S.recon(SHOP, DAY)
    return next((r for r in d["rows"] if r["unit_id"] == uid), None)


def entry(uid):
    d = S.entry_view(SHOP, DAY)
    return next((r for r in d["rows"] if r["unit_id"] == uid), None)


def set_reason(uid, reason):
    S.recon_note(SHOP, DAY, uid, reason, "")


uid = setup()

print("\n[一] 没填原因：读数倒退照旧暴露")
r = row(uid)
check("状态=码表比昨天小", r and r["status"] == "码表比昨天小", r and r["status"])
check("码表收币为负增量", r and r["meter"] == -900, r and r["meter"])
check("reset=False", r and r["reset"] is False, r and r["reset"])

print("\n[二] 原因选「码表清零」：增量直接取今天读数")
set_reason(uid, "码表清零")
r = row(uid)
check("reset=True", r and r["reset"] is True, r and r["reset"])
check("码表上币=200（今天读数）", r and r["meter_in"] == 200, r and r["meter_in"])
check("码表下币=100（今天读数）", r and r["meter_out"] == 100, r and r["meter_out"])
check("码表收币=100", r and r["meter"] == 100, r and r["meter"])
check("误差=500-100=400", r and r["diff"] == 400, r and r["diff"])
check("不再报读数倒退", r and r["status"] != "码表比昨天小", r and r["status"])

e = entry(uid)
check("填写页带 reset=True", e and e["reset"] is True, e and e["reset"])
check("填写页仍保留上次读数（供对照）", e and e["prev_in"] == 10000, e and e["prev_in"])

print("\n[三] 原因改成普通原因：算法恢复")
set_reason(uid, "机器故障没走系统")
r = row(uid)
check("reset=False", r and r["reset"] is False, r and r["reset"])
check("码表收币回到 -900", r and r["meter"] == -900, r and r["meter"])
check("状态回到码表比昨天小", r and r["status"] == "码表比昨天小", r and r["status"])

print("\n[四] 原因选「换码表」：同样按今天读数算")
set_reason(uid, "换码表")
r = row(uid)
check("reset=True", r and r["reset"] is True, r and r["reset"])
check("码表收币=100", r and r["meter"] == 100, r and r["meter"])

print("\n[五] 老原因「换码表或归零重计」不自动归零")
set_reason(uid, "换码表或归零重计")
r = row(uid)
check("reset=False", r and r["reset"] is False, r and r["reset"])
check("码表收币仍为 -900", r and r["meter"] == -900, r and r["meter"])

print("\n[六] 老的总部标记 unit_resets 仍然生效")
set_reason(uid, "")
S.unit_reset_set(uid, DAY, True)
r = row(uid)
check("reset=True", r and r["reset"] is True, r and r["reset"])
check("码表收币=100", r and r["meter"] == 100, r and r["meter"])
S.unit_reset_set(uid, DAY, False)
r = row(uid)
check("取消后 reset=False", r and r["reset"] is False, r and r["reset"])

print("\n[七] 区间核对：合计照算，明细行不带归零标")
set_reason(uid, "码表清零")
sp = S.recon_span(SHOP, YDAY, DAY)
srow = next((x for x in sp["rows"] if x["unit_id"] == uid), None)
# 昨天增量 0（10000−9000 − (9000−8000)），今天归零后 100 → 区间合计 100
check("区间码表合计=100", srow and srow["meter"] == 100, srow and srow["meter"])
check("区间行 reset=False", srow and srow["reset"] is False, srow and srow["reset"])

fails = [x for x in RESULTS if not x[1]]
print("\n结果：%d 项，通过 %d，失败 %d" % (len(RESULTS), len(RESULTS) - len(fails), len(fails)))
if fails:
    for x in fails:
        print("  FAIL:", x[0], x[2])
    sys.exit(1)
print("全部通过")
