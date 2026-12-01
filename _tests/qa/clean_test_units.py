# -*- coding: utf-8 -*-
"""看 retire 有没有生效，并把测试机台从 stg 彻底清掉。"""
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
c = sqlite3.connect('/opt/meter-stg/data/meter.db'); c.row_factory = sqlite3.Row
sid = c.execute("SELECT id FROM shops WHERE name LIKE '%嘻哈卡卡%'").fetchone()[0]
rows = [dict(r) for r in c.execute("SELECT id,name,active FROM units WHERE shop_id=?", (sid,))]
print("清空前:", rows)
ids = [r["id"] for r in rows if r["name"].startswith("测试机台-")]
for uid in ids:
    c.execute("DELETE FROM comms WHERE unit_id=?", (uid,))
    c.execute("DELETE FROM comm_owner WHERE unit_id=?", (uid,))
    c.execute("DELETE FROM units WHERE id=?", (uid,))
mids = [r[0] for r in c.execute("SELECT id FROM machines WHERE shop_id=? AND name LIKE '测试机台-%'", (sid,))]
for mid in mids:
    c.execute("DELETE FROM machines WHERE id=?", (mid,))
c.commit()
print("删了码表位", len(ids), "个，机台", len(mids), "台")
print("清空后:", [dict(r) for r in c.execute("SELECT id,name,active FROM units WHERE shop_id=?", (sid,))])
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
