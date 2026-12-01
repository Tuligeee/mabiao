# -*- coding: utf-8 -*-
"""世软门店：统一预览长什么样（直接调函数，不起服务）。"""
import os
import sqlite3
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "app"))
os.environ["METER_QUIET"] = "1"

import server as S  # noqa: E402

S.DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inst", "data", "meter.db")

import backend_sync as B  # noqa: E402

c = sqlite3.connect(S.DB)
c.row_factory = sqlite3.Row
sid = c.execute("SELECT id FROM shops WHERE code='ST02'").fetchone()["id"]
print("库里 ST02 码表位：", c.execute("SELECT COUNT(*) FROM units WHERE shop_id=? AND active=1",
                                      (sid,)).fetchone()[0], "个")
c.close()

d = B.preview_rows(sid, 7)
print("provider=%s  后台机台 %d 台  拿到 P 位 %d 个"
      % (d["provider"], d["devices"], d["pos_have"]))
for r in d["rows"]:
    print("   %-14s %-8s %-7s %s"
          % (r["name"], r["kind"], r["status"],
             ", ".join("%s%s" % (x, "(%s)" % p if p else "") for x, p in zip(r["comms"], r["pos"]))))
print("\n后台没有的本地机台：", [o["name"] for o in d["orphan"]])
