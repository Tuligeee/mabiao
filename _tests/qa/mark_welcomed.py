# -*- coding: utf-8 -*-
"""把鄂州店的「已确认机台」标记先打上，方便演示同步流程（弹窗不挡路）。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)
script = r'''
import sqlite3, datetime
c=sqlite3.connect('/opt/meter-stg/data/meter.db')
row=c.execute("SELECT id,name,units_confirmed FROM shops WHERE name LIKE '%鄂州%'").fetchone()
print("before:", row)
c.execute("UPDATE shops SET units_confirmed=? WHERE id=?", (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), row[0]))
c.commit()
print("after:", c.execute("SELECT id,name,units_confirmed FROM shops WHERE id=?", (row[0],)).fetchone())
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=60)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
