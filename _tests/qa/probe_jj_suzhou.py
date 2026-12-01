# -*- coding: utf-8 -*-
"""看苏州大悦城鲸舰机台的 kindName / groupName 到底长什么样。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys, collections
sys.path.insert(0, "/opt/meter-stg")
import jingjian as J, backend_sync as B
d = {"jj_shop_id": "23549", "jj_base": "http://23549.jjtx.jingjianx.vip"}
base = d["jj_base"]
tok = J.token(base, "23549", "")
ms = []
page = 1
while True:
    j = J._request(base, "GET", "/device/manager/machine/getmachines?page=%d&limit=100" % page, None, tok)
    data = j.get("data") or []
    ms += data
    if len(data) < 100 or page >= 50:
        break
    page += 1
print("机台", len(ms))
cnt = collections.Counter(((m.get("kindName") or ""), (m.get("groupName") or "")) for m in ms)
for (k, g), n in cnt.most_common(12):
    print("  %3d  kind=%-8s group=%s" % (n, k or "(空)", g or "(空)"))
'''
_i, o, e = c.exec_command("cd /opt/meter-stg && python3 - <<'EOF'\n%s\nEOF" % script, timeout=180)
print((o.read() + e.read()).decode("utf-8", "replace")[:2500])
c.close()
