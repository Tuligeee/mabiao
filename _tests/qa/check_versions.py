# -*- coding: utf-8 -*-
"""看两套环境现在的代码版本（是否有 ensure_codes 的机器归组）。"""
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


print(run("md5sum /opt/meter-stg/server.py /opt/meter/server.py"))
print(run("ls -l --time-style=+%F_%T /opt/meter-stg/server.py /opt/meter/server.py"))
print("stg 里 u.machine_id 出现次数:")
print(run("grep -c 'u.machine_id' /opt/meter-stg/server.py; true"))
print("prod:")
print(run("grep -c 'u.machine_id' /opt/meter/server.py; true"))
c.close()
