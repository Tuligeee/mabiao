# -*- coding: utf-8 -*-
"""只读：滁州 动力火车-1/-2 十个位子 11-27~11-30 的读数分布。"""
import json

import paramiko

CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))
SID = "437258ee-0380-4917-8761-aad379361ec7"

PY = '''
import sqlite3, json
db = sqlite3.connect("/opt/meter/data/meter.db")
db.row_factory = sqlite3.Row
def q(sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]
out = {}
out["reading_cols"] = [d[1] for d in db.execute("PRAGMA table_info(readings)").fetchall()]
out["units"] = q("SELECT id, name, pos, active, machine_id FROM units WHERE shop_id=? AND name LIKE '%动力火车%' ORDER BY name", (SID,))
uids = [u["id"] for u in out["units"]]
out["readings"] = q("SELECT unit_id, day, in_r, out_r FROM readings WHERE shop_id=? AND day>='2026-11-27' AND unit_id IN (%s) ORDER BY day, unit_id" % ",".join("?"*len(uids)), [SID] + uids)
out["owner"] = q("SELECT comm_id, unit_id, from_day, to_day FROM comm_owner WHERE shop_id=? AND comm_id IN (SELECT comm_id FROM comms WHERE unit_id IN (%s)) ORDER BY comm_id, from_day" % ",".join("?"*len(uids)), [SID] + uids)
print(json.dumps(out, ensure_ascii=False, indent=1))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_pb.py", "w") as f:
    f.write(PY.replace("SID", repr(SID)))
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_pb.py", timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace")[:3500])
c.close()
