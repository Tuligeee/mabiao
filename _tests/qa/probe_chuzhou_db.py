# -*- coding: utf-8 -*-
"""在正式服务器上只读查滁州店的卡头数据情况。"""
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
out["tables"] = [r["name"] for r in q("SELECT name FROM sqlite_master WHERE type='table'")]
out["card_daily"] = q("SELECT day, count(*) n, count(DISTINCT comm_id) c FROM card_daily "
                      "WHERE shop_id=? AND day>='2026-11-24' GROUP BY day ORDER BY day", (SID,))
out["comms_n"] = q("SELECT count(*) n FROM comms WHERE shop_id=?", (SID,))
out["comms_sample"] = q("SELECT comm_id, console_no, unit_id FROM comms WHERE shop_id=? LIMIT 6", (SID,))
out["own_sample"] = q("SELECT comm_id, unit_id, from_day, to_day FROM comm_own WHERE shop_id=? LIMIT 6", (SID,))
out["readings_1129"] = q("SELECT count(*) n FROM readings WHERE shop_id=? AND day='2026-11-29'", (SID,))
print(json.dumps(out, ensure_ascii=False, indent=1))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_probe2.py", "w") as f:
    f.write(PY.replace("SID", repr(SID)))
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_probe2.py", timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace")[:2500])
c.close()
