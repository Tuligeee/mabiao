# -*- coding: utf-8 -*-
"""查：stg 上的代码有没有 provider 分流 + 这两家店的 provider 值。"""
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


print("== 代码里有没有分流:", run("grep -c 'backend_sync.preview_rows' /opt/meter-stg/server.py"))
print("== 服务重启时间:", run("systemctl show meter-stg -p ActiveEnterTimestamp --value"))
print("== 门店 provider:")
print(run("""python3 - <<'EOF'
import sqlite3
c=sqlite3.connect('/opt/meter-stg/data/meter.db'); c.row_factory=sqlite3.Row
for r in c.execute("SELECT name, provider, jj_shop_id, jj_base FROM shops WHERE provider IS NOT NULL AND provider<>'baodian'"):
    print("  %-28s %-8s %s %s" % (r["name"], r["provider"], r["jj_shop_id"], r["jj_base"]))
EOF"""))
c.close()
