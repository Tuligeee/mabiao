# -*- coding: utf-8 -*-
"""看一眼宝点设备档案的原始字段，找「机台大类」。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys, sqlite3, json
sys.path.insert(0, "/opt/meter-stg")
import server as S
row = S.conn().execute("SELECT id FROM shops ORDER BY name").fetchone()
sid = row["id"]
shop = S.shop_of(S.shop_row(sid))
bd = S.baodian(sid)
j = bd.post("/terminals/terminal/getlist",
            {"page": 0, "limit": 300, "filters": [], "sort": "desc",
             "sortField": "deviceOrderBy"}, shop)
rows = j.get("listData") or []
print("条数", len(rows))
r = rows[0]
for k, v in r.items():
    print("  %-24s %s" % (k, str(v)[:70]))
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=180)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
