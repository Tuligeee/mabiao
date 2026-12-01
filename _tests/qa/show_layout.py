# -*- coding: utf-8 -*-
"""看修完之后的机台/码表位/卡头落点，以及空壳是不是已经停用。"""
import collections
import os
import sqlite3
import sys

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inst2", "data", "meter.db")
c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row

for code, kw in (("ST10", ["凤凰城", "可乐风暴", "法老也疯狂", "碧海传说"]),
                 ("ST07", ["凤凰城", "天使之约", "城堡精灵"])):
    sid = c.execute("SELECT id FROM shops WHERE code=?", (code,)).fetchone()["id"]
    print("\n=== %s ===" % code)
    for name in kw:
        m = c.execute("SELECT * FROM machines WHERE shop_id=? AND name=?", (sid, name)).fetchone()
        if not m:
            print("  没有机台", name)
            continue
        us = list(c.execute("SELECT id,name,pos,active FROM units WHERE machine_id=? ORDER BY pos,id",
                            (m["id"],)))
        print("  [%s] shared=%s active=%s" % (m["name"], m["shared"], m["active"]))
        for u in us:
            cs = [r["comm_id"] + ("(" + (r["console_no"] or "-") + ")")
                  for r in c.execute("SELECT comm_id, console_no FROM comms WHERE unit_id=?", (u["id"],))]
            print("     pos=%s active=%s %-16s comms=%s" % (u["pos"], u["active"], u["name"], cs))

    shells = list(c.execute("""SELECT name,active,pos,machine_id FROM units u WHERE shop_id=?
        AND NOT EXISTS(SELECT 1 FROM comms m WHERE m.unit_id=u.id)
        AND NOT EXISTS(SELECT 1 FROM readings r WHERE r.unit_id=u.id)""", (sid,)))
    print("  空壳 %d 个：" % len(shells), [(s["name"], "active=%s" % s["active"]) for s in shells])
