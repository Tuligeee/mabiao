# -*- coding: utf-8 -*-
"""只读：看 comm_owner（槽位/归属历史）里这 5 个卡头到底记了什么。"""
import json

import paramiko

CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))
SID = "437258ee-0380-4917-8761-aad379361ec7"
COMMS = ["319064", "319722", "319902", "320218", "319514", "320244", "320187", "319325"]

PY = '''
import sqlite3, json
db = sqlite3.connect("/opt/meter/data/meter.db")
db.row_factory = sqlite3.Row
def q(sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]
out = {}
out["comm_owner_cols"] = [d[1] for d in db.execute("PRAGMA table_info(comm_owner)").fetchall()]
out["owner_rows"] = q("SELECT * FROM comm_owner WHERE comm_id IN (%s) ORDER BY comm_id, from_day" % ",".join("?"*len(COMMS)), COMMS)
out["comms_now"] = q("SELECT comm_id, unit_id, console_no, updated_at FROM comms WHERE comm_id IN (%s)" % ",".join("?"*len(COMMS)), COMMS)
print(json.dumps(out, ensure_ascii=False, indent=1))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_pa.py", "w") as f:
    f.write(PY.replace("SID", repr(SID)).replace("COMMS", repr(COMMS)))
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_pa.py", timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
