# -*- coding: utf-8 -*-
"""查两个环境里还有哪些非宝点门店（世软/鲸舰/手工）。"""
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
for label, db in (("正式", "/opt/meter/data/meter.db"), ("测试", "/opt/meter-stg/data/meter.db")):
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    rows = [dict(r) for r in c.execute(
        "SELECT name, COALESCE(provider,'baodian') p, jj_shop_id, jj_base FROM shops "
        "WHERE COALESCE(provider,'baodian') <> 'baodian' ORDER BY name")]
    total = c.execute("SELECT COUNT(*) FROM shops").fetchone()[0]
    print("== %s  门店 %d 家，非宝点 %d 家" % (label, total, len(rows)))
    for r in rows:
        print("   %-30s %-8s %s %s" % (r["name"], r["p"], r["jj_shop_id"] or "", r["jj_base"] or ""))
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
