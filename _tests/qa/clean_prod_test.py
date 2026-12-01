# -*- coding: utf-8 -*-
"""把正式库里刚建的两台自检机台彻底删掉。"""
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
c = sqlite3.connect('/opt/meter/data/meter.db'); c.row_factory = sqlite3.Row
sid = c.execute("SELECT id FROM shops WHERE name LIKE '%嘻哈卡卡%'").fetchone()[0]
ids = [r["id"] for r in c.execute("SELECT id FROM units WHERE shop_id=? AND name LIKE '部署自检-%'", (sid,))]
for uid in ids:
    c.execute("DELETE FROM comms WHERE unit_id=?", (uid,))
    c.execute("DELETE FROM comm_owner WHERE unit_id=?", (uid,))
    c.execute("DELETE FROM readings WHERE unit_id=?", (uid,))
    c.execute("DELETE FROM units WHERE id=?", (uid,))
mids = [r[0] for r in c.execute("SELECT id FROM machines WHERE shop_id=? AND name LIKE '部署自检-%'", (sid,))]
for mid in mids:
    c.execute("DELETE FROM machines WHERE id=?", (mid,))
c.commit()
print("删码表位", len(ids), "个、机台", len(mids), "台")
for t in ("machines","units","comms","readings","photos"):
    print("  %-9s %s" % (t, c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]))
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
