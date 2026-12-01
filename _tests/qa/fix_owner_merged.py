# -*- coding: utf-8 -*-
"""合并后 26 号核对页看不到卡头：归属历史还指着旧码表位。

把这两台机的卡头归属改成「从很早以前就归合并后的那一个码表位」。
"""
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
c = sqlite3.connect('/opt/meter-stg/data/meter.db')
c.row_factory = sqlite3.Row
sid = c.execute("SELECT id FROM shops WHERE name LIKE '%鄂州%'").fetchone()[0]
for m in c.execute("SELECT id,name FROM machines WHERE shop_id=? AND shared=1", (sid,)):
    u = c.execute("SELECT id,name FROM units WHERE machine_id=? AND active=1", (m["id"],)).fetchone()
    comms = [r[0] for r in c.execute("SELECT comm_id FROM comms WHERE unit_id=?", (u["id"],))]
    for cid in comms:
        c.execute("DELETE FROM comm_owner WHERE comm_id=?", (cid,))
        c.execute("INSERT INTO comm_owner(comm_id,unit_id,shop_id,from_day,to_day) "
                  "VALUES(?,?,?,'1970-01-01',NULL)", (cid, u["id"], sid))
    print("修归属:", m["name"], "->", u["name"], comms)
c.commit()
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
