# -*- coding: utf-8 -*-
"""只读：319722 的 P 位从哪来，29/30 两天分别长什么样。"""
import json

import paramiko

CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))
SID = "437258ee-0380-4917-8761-aad379361ec7"
COMMS = ["319064", "319722", "319902", "320218", "319514"]

PY = '''
import sqlite3, json
db = sqlite3.connect("/opt/meter/data/meter.db")
db.row_factory = sqlite3.Row
def q(sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]
out = {}
out["units"] = q("SELECT id, name, shared FROM units WHERE shop_id=? AND name LIKE '%动力火车%' ORDER BY name", (SID,))
out["comms"] = q("SELECT comm_id, unit_id, console_no, updated_at FROM comms WHERE comm_id IN (%s)" % ",".join("?"*len(COMMS)), COMMS)
for day in ("2026-11-29", "2026-11-30"):
    out["cards_" + day] = q("SELECT comm_id, up_native, down_total FROM card_daily "
                            "WHERE shop_id=? AND day=? AND comm_id IN (%s)" % ",".join("?"*len(COMMS)),
                            [SID, day] + COMMS)
print(json.dumps(out, ensure_ascii=False, indent=1))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
body = PY.replace("SID", repr(SID)).replace("COMMS", repr(COMMS))
with sftp.file("/tmp/_p9.py", "w") as f:
    f.write(body)
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_p9.py", timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
