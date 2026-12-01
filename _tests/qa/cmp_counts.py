# -*- coding: utf-8 -*-
"""两套库副本的行数对比。"""
import sqlite3

TABS = ("shops", "units", "comms", "readings", "card_daily", "machine_daily", "audit", "photos")

for tag, db in (("正式副本", r"_tests\qa\inst3\data\meter.db"),
                ("stg副本", r"_tests\qa\inst2\data\meter.db")):
    c = sqlite3.connect(db)
    have = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
    out = {}
    for t in TABS:
        out[t] = c.execute("select count(*) from %s" % t).fetchone()[0] if t in have else "-"
    print(tag, out)
    c.close()
