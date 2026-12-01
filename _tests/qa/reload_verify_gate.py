# -*- coding: utf-8 -*-
"""reload nginx 并验证正式站不再要口令。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)


def run(cmd, t=90):
    _i, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace").strip()


print("nginx -t:", run("nginx -t 2>&1 | tail -2"))
print("reload:", run("systemctl reload nginx && echo reloaded"))
print("本机 /meter/ 状态:", run("curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1/meter/"))
print("标题:", run("curl -s http://127.0.0.1/meter/ | grep -o '<title>[^<]*</title>' | head -1"))
print("健康检查:", run("curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8899/api/health"))
c.close()
