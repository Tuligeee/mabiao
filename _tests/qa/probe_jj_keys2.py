# -*- coding: utf-8 -*-
"""打印鲸舰机台记录的全部字段，找分组/机型真正的字段名。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys
sys.path.insert(0, "/opt/meter-stg")
import jingjian as J
base = "http://23549.jjtx.jingjianx.vip"
tok = J.token(base, "23549", "")
j = J._request(base, "GET", "/device/manager/machine/getmachines?page=1&limit=3", None, tok)
data = j.get("data") or []
print("条数", len(data))
if data:
    m = data[0]
    for k, v in m.items():
        print("  %-22s %s" % (k, str(v)[:60]))
'''
_i, o, e = c.exec_command("cd /opt/meter-stg && python3 - <<'EOF'\n%s\nEOF" % script, timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace")[:2500])
c.close()
