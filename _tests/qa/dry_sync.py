# -*- coding: utf-8 -*-
"""dry-run：后台认为的机台清单 vs 平台现状（只读，不写库）。

用法：python _tests/qa/dry_sync.py ST02 7
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.join(REPO, "app")
sys.path.insert(0, APP)
os.environ["METER_QUIET"] = "1"

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inst", "data", "meter.db")

import server as S  # noqa: E402

S.DB = DB

import backend_sync as B  # noqa: E402

CODE = sys.argv[1] if len(sys.argv) > 1 else "ST02"
DAYS = int(sys.argv[2]) if len(sys.argv) > 2 else 7

with S.conn() as c:
    row = c.execute("SELECT * FROM shops WHERE code=?", (CODE,)).fetchone()
if not row:
    print("没有这家店:", CODE)
    sys.exit(1)
sid = row["id"]
print("门店：%s %s（%s）  窗口 %d 天" % (row["code"], row["name"], row["provider"], DAYS))

plan = B.machines_from_backend(sid, DAYS)
print("后台给的机台 %d 台 / 卡头 %d 个；其中 %d 个卡头没拿到 P 位"
      % (len(plan["machines"]), sum(len(m["comms"]) for m in plan["machines"]),
         len(plan["missing_pos"])))
for m in plan["machines"][:12]:
    print("   %-22s %-8s %s" % (m["name"], m["kind"],
                                ", ".join("%s%s" % (c["comm"], "(%s)" % c["pos"] if c["pos"] else "(缺P)")
                                          for c in m["comms"])))
if len(plan["machines"]) > 12:
    print("   …… 另外 %d 台" % (len(plan["machines"]) - 12))

d = B.diff_against_db(sid, plan)
print("\n与平台现状比：库里 %d 个码表位" % d["db_units"])
print("  新卡头（库里没有） %d：%s" % (len(d["new_comms"]), d["new_comms"][:8]))
print("  卡头换机台        %d：%s" % (len(d["moved"]), d["moved"][:8]))
print("  P 位会变          %d：%s" % (len(d["pos_shift"]), d["pos_shift"][:8]))
print("  库里有后台没有     %d：%s" % (len(d["db_only"]), d["db_only"][:8]))
print("  缺 P 位           %d：%s" % (len(d["missing_pos"]), d["missing_pos"][:8]))
