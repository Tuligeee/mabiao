# -*- coding: utf-8 -*-
"""打印某店推币机的机台/码表位。"""
import sqlite3
import sys

DB = r"_tests\qa\inst2\data\meter.db"
CODE = sys.argv[1] if len(sys.argv) > 1 else "ST10"

c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
sid = c.execute("SELECT id FROM shops WHERE code=?", (CODE,)).fetchone()["id"]
for m in c.execute("SELECT id,name,shared,active FROM machines WHERE shop_id=? "
                   "AND kind='pusher' ORDER BY name", (sid,)):
    us = list(c.execute("SELECT id,name,pos,active,code FROM units WHERE machine_id=? "
                        "ORDER BY pos,id", (m["id"],)))
    print("[%s] shared=%s units=%d" % (m["name"], m["shared"], len(us)))
    for u in us:
        cs = [r["comm_id"] for r in c.execute(
            "SELECT comm_id FROM comms WHERE unit_id=?", (u["id"],))]
        print("    %-18s pos=%s active=%s code=%s comms=%s"
              % (u["name"], u["pos"], u["active"], u["code"], cs))
