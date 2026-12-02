# -*- coding: utf-8 -*-
"""只读：搬位子会牵连的照片 / 备注 / 冻结记录。"""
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
slots = [r["id"] for r in q("SELECT id FROM units WHERE shop_id=? AND name LIKE '%动力火车%'", (SID,))]
ph = ",".join("?"*len(slots))
out = {}
out["photos_cols"] = [d[1] for d in db.execute("PRAGMA table_info(photos)").fetchall()]
out["photos_29"] = q("SELECT unit_id, count(*) n FROM photos WHERE unit_id IN (%s) GROUP BY unit_id" % ph, slots) if "unit_id" in out["photos_cols"] else "no unit_id"
out["notes_cols"] = [d[1] for d in db.execute("PRAGMA table_info(recon_notes)").fetchall()]
out["notes"] = q("SELECT * FROM recon_notes WHERE shop_id=? AND day='2026-11-29'" % (), (SID,))
out["frozen"] = q("SELECT * FROM recon_frozen WHERE shop_id=? AND day='2026-11-29'", (SID,))
print(json.dumps(out, ensure_ascii=False, indent=1))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_pd.py", "w") as f:
    f.write(PY.replace("SID", repr(SID)))
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_pd.py", timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace")[:1800])
c.close()
