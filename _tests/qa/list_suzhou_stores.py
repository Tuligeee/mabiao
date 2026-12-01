# -*- coding: utf-8 -*-
"""列出任务平台苏州的四家店（含 payload 里的品牌名）。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sqlite3, json
c = sqlite3.connect('/opt/cwsj/data/cwsj.db'); c.row_factory = sqlite3.Row
for r in c.execute("SELECT id,name,city,account,payload_json FROM stores WHERE city LIKE '%苏州%' OR name LIKE '%苏州%' ORDER BY id"):
    p = {}
    try:
        p = json.loads(r["payload_json"] or "{}")
    except Exception:
        pass
    print("%-6s %-12s account=%-10s brand=%-22s" % (r["id"], r["name"], r["account"], p.get("brand") or "-"))
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
