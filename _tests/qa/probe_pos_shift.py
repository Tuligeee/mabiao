# -*- coding: utf-8 -*-
"""只读：查 319722 这个卡头的 P 位来源，为什么 29 号是 P3、30 号变 P2。"""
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
out["comms"] = q("SELECT comm_id, unit_id, console_no, device, updated_at FROM comms WHERE comm_id IN (%s)" % ",".join("?"*len(COMMS)), COMMS)
out["cards_1129"] = q("SELECT comm_id, day, up_nati, down_nati FROM card_daily WHERE shop_id=? AND day='2026-11-29' AND comm_id IN (%s)" % ",".join("?"*len(COMMS)), [SID] + COMMS)
out["cards_1130"] = q("SELECT comm_id, day, up_nati, down_nati FROM card_daily WHERE shop_id=? AND day='2026-11-30' AND comm_id IN (%s)" % ",".join("?"*len(COMMS)), [SID] + COMMS)
try:
    out["card_daily_schema"] = [d[1] for d in db.execute("PRAGMA table_info(card_daily)").fetchall()]
except Exception as e:
    out["card_daily_schema"] = str(e)
print(json.dumps(out, ensure_ascii=False, indent=1))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_p7.py", "w") as f:
    f.write(PY.replace("SID", repr(SID)).replace("COMMS", repr(COMMS)))
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_p7.py", timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace")[:2600])
c.close()
