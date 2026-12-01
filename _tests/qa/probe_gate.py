# -*- coding: utf-8 -*-
"""查正式站前面的「访问口令」是怎么挂上去的。"""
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


print("== nginx 站点配置里提到 meter 的：")
print(run("grep -rln 'meter' /etc/nginx/ 2>/dev/null | head -10"))
print("\n== 相关片段：")
print(run("grep -rn -A6 -B2 'location .*meter' /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null | head -60"))
print("\n== auth 相关：")
print(run("grep -rn 'auth_basic\\|auth_request\\|access_token\\|口令' /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null | head -20"))
c.close()
