# -*- coding: utf-8 -*-
"""看两套环境现在的文件版本（部署后核对用）。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)


def run(cmd, t=60):
    _i, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace").strip()


print("== prod")
print(run("md5sum /opt/meter/server.py /opt/meter/app.js /opt/meter/index.html"))
print(run("ls -l --time-style=+%F_%T /opt/meter/server.py /opt/meter/backend_sync.py 2>&1 | tail -3"))
print(run("grep -c \"btnBdSync').hidden = \\['manual'\\]\" /opt/meter/app.js || true"))
print("== stg")
print(run("md5sum /opt/meter-stg/server.py /opt/meter-stg/app.js /opt/meter-stg/index.html"))
print(run("ls -l --time-style=+%F_%T /opt/meter-stg/backend_sync.py 2>&1 | tail -2"))
print("== prod 库")
print(run("python3 - <<'EOF'\nimport sqlite3\nc=sqlite3.connect('/opt/meter/data/meter.db')\n"
          "for q in ('SELECT COUNT(*) FROM units','SELECT COUNT(*) FROM machines',"
          "'SELECT COUNT(*) FROM readings','SELECT COUNT(*) FROM shops'):\n"
          "  print(q, c.execute(q).fetchone()[0])\n"
          "import sys\n"
          "print('machine_id in units:', 'machine_id' in [r[1] for r in "
          "c.execute('PRAGMA table_info(units)')])\nEOF"))
c.close()
