# -*- coding: utf-8 -*-
"""打印 /meter/ 这一段完整配置，看口令在哪。"""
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


print(run("sed -n '285,345p' /etc/nginx/sites-available/default"))
print("\n== 有没有 auth 相关（全文）：")
print(run("grep -n 'auth\\|token\\|gate\\|口令' /etc/nginx/sites-available/default | head -20"))
c.close()
