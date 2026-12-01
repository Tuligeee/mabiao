# -*- coding: utf-8 -*-
"""看两套环境的库结构/代码版本/服务状态（只读）。"""
import io
import json

import paramiko

CFG = r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json"

PY = r'''
import sqlite3
for tag, p in (("prod", "/opt/meter/data/meter.db"), ("stg", "/opt/meter-stg/data/meter.db")):
    try:
        c = sqlite3.connect(p)
        cols = [r[1] for r in c.execute("PRAGMA table_info(units)")]
        tabs = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
        n = c.execute("select count(*) from units").fetchone()[0]
        nm = c.execute("select count(*) from machines").fetchone()[0] if "machines" in tabs else "-"
        print(tag, "units", n, "machine_id:", "machine_id" in cols, "machines:", nm)
    except Exception as e:
        print(tag, "ERR", e)
'''

if __name__ == "__main__":
    cfg = json.load(io.open(CFG, encoding="utf-8"))
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

    def run(cmd, t=90):
        _i, o, e = c.exec_command(cmd, timeout=t)
        return (o.read() + e.read()).decode("utf-8", "replace").strip()

    sftp = c.open_sftp()
    with sftp.open("/tmp/_chk_schema.py", "w") as f:
        f.write(PY)
    sftp.close()
    print("== 库结构 ==")
    print(run("python3 /tmp/_chk_schema.py"))
    print("\n== 代码 ==")
    print(run("md5sum /opt/meter/server.py /opt/meter-stg/server.py; "
              "ls -l --time-style=+%F_%T /opt/meter/server.py /opt/meter-stg/server.py"))
    print("\n== 服务 ==")
    print(run("systemctl is-active meter meter-stg; "
              "systemctl show meter -p ActiveEnterTimestamp --value; "
              "curl -s -o /dev/null -w 'prod=%{http_code} ' http://127.0.0.1:8899/; "
              "curl -s -o /dev/null -w 'stg=%{http_code}\\n' http://127.0.0.1:8900/"))
    print("\n== 最近日志（prod） ==")
    print(run("journalctl -u meter -n 12 --no-pager | tail -12"))
    c.close()
