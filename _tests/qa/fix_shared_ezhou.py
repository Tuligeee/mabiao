# -*- coding: utf-8 -*-
"""凤凰城/法老也疯狂 的机台被标成了「共用一块表」(shared=1)，
录入页因此只显示 1 行，只保存了 1 条读数，核对页另外几行自然没有码表收币。

按现在的规则（默认一 P 位一码表），把它们改回 shared=0。
"""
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
c = sqlite3.connect('/opt/meter-stg/data/meter.db')
c.row_factory = sqlite3.Row
sid = c.execute("SELECT id FROM shops WHERE name LIKE '%鄂州%'").fetchone()[0]
for m in c.execute("SELECT id,name,shared FROM machines WHERE shop_id=?", (sid,)):
    if m["shared"]:
        print("改回独立码表:", m["name"], "shared 1 -> 0")
        c.execute("UPDATE machines SET shared=0 WHERE id=?", (m["id"],))
        c.execute("UPDATE units SET shared=0 WHERE machine_id=?", (m["id"],))
c.commit()
print("现在推币机各机码表位:", {
    r["name"]: r["n"] for r in c.execute("""
        SELECT m.name, COUNT(u.id) n FROM machines m
        JOIN units u ON u.machine_id=m.id AND u.active=1
        WHERE m.shop_id=? AND u.kind='pusher' GROUP BY m.id""", (sid,))})
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
