# -*- coding: utf-8 -*-
"""把 stg 的库和代码拉到本机做一份隔离实例（不动线上）。"""
import io
import json
import os
import shutil

import paramiko

CFG = r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json"
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(os.path.dirname(HERE)), "app")   # 仓库 app/
INST = os.path.join(HERE, "inst")

os.makedirs(os.path.join(INST, "data"), exist_ok=True)
for f in ("server.py", "index.html", "app.js", "app.css", "ui.js", "theme.css",
          "tokens.css", "jingjian.py", "shiruan.py", "baodian_login.py",
          "machine_type_map.json"):
    shutil.copy2(os.path.join(SRC, f), os.path.join(INST, f))
shutil.copytree(os.path.join(SRC, "vendor"), os.path.join(INST, "vendor"), dirs_exist_ok=True)

cfg = json.load(io.open(CFG, encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)
sftp = c.open_sftp()
sftp.get("/opt/meter-stg/data/meter.db", os.path.join(INST, "data", "meter.db"))
print("db size", os.path.getsize(os.path.join(INST, "data", "meter.db")))
print("stg db row counts:")
for t in ("shops", "units", "comms", "readings", "card_daily", "machine_daily",
          "photos", "audit", "comm_owner"):
    _i, o, _e = c.exec_command("python3 -c \"import sqlite3;c=sqlite3.connect('/opt/meter-stg/data/meter.db');"
                               "print(c.execute('select count(*) from %s').fetchone()[0])\"" % t)
    print("  %-14s %s" % (t, (o.read() + _e.read()).decode().strip()))
sftp.close()
c.close()
print("ok ->", INST)
