# -*- coding: utf-8 -*-
"""本地连不上 github，走服务器中转：clone taste-skill 并把文件拉回本地。"""
import base64
import io
import json
import os

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)


def run(cmd, t=120):
    _i, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace")


print("1) 服务器上 clone …")
print(run("rm -rf /tmp/taste-skill && git clone --depth 1 "
          "https://github.com/Leonxlnx/taste-skill.git /tmp/taste-skill 2>&1 | tail -3")[:400])

print("2) 目录结构：")
print(run("find /tmp/taste-skill -maxdepth 2 -type f -not -path '*/.git/*' | head -30"))

print("3) 打包回传 …")
b64 = run("cd /tmp && tar czf - taste-skill --exclude=.git | base64 -w0")
if len(b64) < 200:
    print("回传失败，长度", len(b64))
else:
    out = r"C:\Users\Tuilge\.agents\skills\_taste-skill.tgz"
    io.open(out, "wb").write(base64.b64decode(b64))
    print("已保存", out, os.path.getsize(out), "字节")
c.close()
