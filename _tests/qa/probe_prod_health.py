# -*- coding: utf-8 -*-
"""正式环境体检：服务状态 + 最近日志 + 本机接口。"""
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


print("== systemd")
print(run("systemctl is-active meter meter-stg; systemctl show meter -p NRestarts --value"))
print("\n== 最近日志")
print(run("journalctl -u meter -n 25 --no-pager | tail -25"))
print("\n== 本机接口")
print(run("curl -s -o /dev/null -w 'health %{http_code}\\n' http://127.0.0.1:8899/api/health"))
print(run("curl -s http://127.0.0.1:8899/api/health | head -c 200"))
c.close()
