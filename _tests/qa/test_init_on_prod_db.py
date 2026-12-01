# -*- coding: utf-8 -*-
"""拿正式库的副本 + 当前代码跑 init_db，看能不能起来（只在本机副本上跑）。"""
import io
import json
import os
import shutil
import sqlite3
import sys
import traceback

import paramiko

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
CFG = r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json"
OUT = os.path.join(HERE, "inst3")

os.makedirs(os.path.join(OUT, "data"), exist_ok=True)
for f in ("server.py", "machine_type_map.json"):
    shutil.copy2(os.path.join(REPO, "app", f), os.path.join(OUT, f))

cfg = json.load(io.open(CFG, encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)
sftp = c.open_sftp()
sftp.get("/opt/meter/data/meter.db", os.path.join(OUT, "data", "meter.db"))
sftp.close()
c.close()

db = os.path.join(OUT, "data", "meter.db")
c0 = sqlite3.connect(db)
cols = [r[1] for r in c0.execute("PRAGMA table_info(units)")]
print("正式库副本：units", c0.execute("select count(*) from units").fetchone()[0],
      "| machine_id:", "machine_id" in cols,
      "| machines 表:", bool(c0.execute(
          "select 1 from sqlite_master where type='table' and name='machines'").fetchone()))
c0.close()

sys.path.insert(0, OUT)
os.environ["METER_QUIET"] = "1"
import server as S  # noqa: E402

S.DB = db
try:
    S.init_db()
    print("结果：init_db 通过")
    c1 = sqlite3.connect(db)
    print("  migrate 后 machine_id:",
          "machine_id" in [r[1] for r in c1.execute("PRAGMA table_info(units)")],
          "| machines:", c1.execute("select count(*) from machines").fetchone()[0])
    c1.close()
except Exception as e:
    print("结果：init_db **失败** ->", type(e).__name__, e)
    traceback.print_exc()
