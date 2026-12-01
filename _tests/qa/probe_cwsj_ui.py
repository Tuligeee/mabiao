# -*- coding: utf-8 -*-
"""看任务平台（cwsj）前端在哪、有哪些页面。"""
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


print("根目录:")
print(run("ls /opt/cwsj | head -20"))
print("\nhtml 文件:")
print(run("find /opt/cwsj -maxdepth 3 -name '*.html' -not -path '*/node_modules/*' | head -15"))
print("\npublic 目录:")
print(run("ls /opt/cwsj/public 2>/dev/null | head -20"))
c.close()
