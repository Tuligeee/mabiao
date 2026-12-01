# -*- coding: utf-8 -*-
"""查：备份库里有哪些非宝点门店（世软/鲸舰/手工），现在缺了哪几家。"""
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
bak = sqlite3.connect('/opt/meter-stg/data/meter.db.bak-20261127-004804')
bak.row_factory = sqlite3.Row
cur = sqlite3.connect('/opt/meter-stg/data/meter.db')
cur.row_factory = sqlite3.Row
old = {r["name"]: dict(r) for r in bak.execute("SELECT * FROM shops")}
now = {r["name"] for r in cur.execute("SELECT name FROM shops")}
print("备份里门店 %d 家，现在 %d 家" % (len(old), len(now)))
print("\n== 备份里有、现在没有的：")
for name, d in old.items():
    if name not in now:
        print("  %-28s provider=%-8s jj_shop_id=%-10s jj_base=%s"
              % (name, d.get("provider"), d.get("jj_shop_id"), d.get("jj_base")))
print("\n== 现在有、备份里没有的（新宝点店）：")
for name in sorted(now - set(old)):
    print("  ", name)
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
