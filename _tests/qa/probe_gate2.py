# -*- coding: utf-8 -*-
"""看当前生效的 nginx 配置里 meter 那几段。"""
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


print(run("grep -n 'meter' /etc/nginx/sites-available/default"))
print("\n--- 上下文 ---")
print(run("sed -n '1,40p' /etc/nginx/sites-available/default"))
c.close()
