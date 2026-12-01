# -*- coding: utf-8 -*-
"""把任务平台的「苏州四店(ST21)」绑到码表「夹机同学盛泽天虹店」。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sqlite3
for label, db in (("正式", "/opt/meter/data/meter.db"), ("测试", "/opt/meter-stg/data/meter.db")):
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    tgt = c.execute("SELECT id,name FROM shops WHERE name LIKE '%盛泽%'").fetchone()
    if not tgt:
        print(label, "没有盛泽店，跳过"); continue
    for key in ("ST21", "苏州四店"):
        c.execute("INSERT OR REPLACE INTO shop_map(cwsj_key,shop_id) VALUES(?,?)", (key, tgt["id"]))
    c.commit()
    print("%s 绑定: ST21 / 苏州四店 -> %s (%s)" % (label, tgt["name"], tgt["id"]))
    for r in c.execute("SELECT cwsj_key, shop_id FROM shop_map"):
        print("   ", r["cwsj_key"], "->", r["shop_id"])
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
