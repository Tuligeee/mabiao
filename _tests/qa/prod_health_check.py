# -*- coding: utf-8 -*-
"""正式环境体检（走服务器本机 8899，绕过前面的访问口令）。"""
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


print("服务:", run("systemctl is-active meter"))
print("health:", run("curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8899/api/health"))
print("代码版本:", run("md5sum /opt/meter/server.py /opt/meter/app.js /opt/meter/backend_sync.py | cut -c1-8"))
print("本机版本:", "（下面对比）")
print(run("""python3 - <<'EOF'
import sqlite3
c=sqlite3.connect('/opt/meter/data/meter.db')
for t in ('shops','machines','units','comms','readings','photos'):
    print("  %-9s %s" % (t, c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]))
EOF"""))
print("最近备份:", run("ls -t /opt/meter/data/meter.db.bak-* 2>/dev/null | head -2"))
c.close()
