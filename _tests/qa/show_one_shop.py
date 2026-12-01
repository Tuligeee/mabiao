# -*- coding: utf-8 -*-
"""看某店某几台机现在的码表位与卡头。"""
import sqlite3
import sys

DB = r"_tests\qa\inst2\data\meter.db"
CODE = sys.argv[1] if len(sys.argv) > 1 else "ST10"
NAMES = sys.argv[2:] or ["凤凰城", "法老也疯狂", "碧海传说", "可乐风暴"]

c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
sid = c.execute("SELECT id FROM shops WHERE code=?", (CODE,)).fetchone()["id"]
for m in c.execute("SELECT id,name,shared,active FROM machines WHERE shop_id=?", (sid,)):
    if m["name"] not in NAMES:
        continue
    print("[%s] shared=%s active=%s" % (m["name"], m["shared"], m["active"]))
    for u in c.execute("SELECT id,name,pos,active FROM units WHERE machine_id=? ORDER BY pos,id",
                       (m["id"],)):
        cs = [(r["comm_id"], r["console_no"]) for r in
              c.execute("SELECT comm_id,console_no FROM comms WHERE unit_id=?", (u["id"],))]
        print("   %-16s pos=%s active=%s %s" % (u["name"], u["pos"], u["active"], cs))
