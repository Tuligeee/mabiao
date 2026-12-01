# -*- coding: utf-8 -*-
"""只补一个文件到正式环境（不改库、不重启）：backend_sync.py。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)
sftp = c.open_sftp()
sftp.put(r"app\backend_sync.py", "/opt/meter/backend_sync.py")
sftp.close()
_i, o, e = c.exec_command("ls -l --time-style=+%F_%T /opt/meter/backend_sync.py && "
                          "cd /opt/meter && /usr/bin/python3 -c \"import backend_sync; print('import ok')\"")
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
