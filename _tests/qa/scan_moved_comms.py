# -*- coding: utf-8 -*-
"""只读：全库扫一遍，哪些店的卡头位子被自动改过（comm_owner 里挪过位的）。"""
import json

import paramiko

CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))

PY = '''
import sqlite3, json
db = sqlite3.connect("/opt/meter/data/meter.db")
db.row_factory = sqlite3.Row
def q(sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]

out = {}
# 每个卡头的归属历史条数
hist = q("""
  SELECT o.comm_id, count(*) n, min(o.from_day) first_day,
         (SELECT unit_id FROM comm_owner x WHERE x.comm_id=o.comm_id
          ORDER BY from_day DESC LIMIT 1) cur_unit,
         (SELECT unit_id FROM comm_owner y WHERE y.comm_id=o.comm_id
          ORDER BY from_day ASC LIMIT 1) old_unit,
         s.name shop
  FROM comm_owner o
  JOIN units u ON u.id = (SELECT unit_id FROM comm_owner z WHERE z.comm_id=o.comm_id ORDER BY from_day LIMIT 1)
  JOIN shops s ON s.id = u.shop_id
  GROUP BY o.comm_id
""")
moved = [h for h in hist if h["n"] > 1 and h["cur_unit"] != h["old_unit"]]
by_shop = {}
for m in moved:
    by_shop.setdefault(m["shop"], []).append(m)
out["shops"] = {k: len(v) for k, v in sorted(by_shop.items(), key=lambda x: -len(x[1]))}
out["total_comms"] = len(hist)
out["moved_comms"] = len(moved)
out["samples"] = [
    {"shop": k, "comm": v[0]["comm_id"], "n": v[0]["n"]} for k, v in list(by_shop.items())[:8]
]
print(json.dumps(out, ensure_ascii=False, indent=1))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_pf.py", "w") as f:
    f.write(PY)
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_pf.py", timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace")[:2000])
c.close()
