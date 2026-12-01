# -*- coding: utf-8 -*-
"""在服务器上拉鲸舰机台分类，看娃娃机/推币机/弹珠机各叫什么。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys, json, collections
sys.path.insert(0, "/opt/meter-stg")
import jingjian
base = jingjian.DEFAULT_BASE
for shop_no in ("23738", "23549"):
    tok = jingjian.token(base, shop_no, "")
    out, page = [], 1
    while True:
        j = jingjian._request(base, "GET", "/device/manager/machine/getmachines?page=%d&limit=100" % page, None, tok)
        d = j.get("data") or []
        out += d
        if len(d) < 100:
            break
        page += 1
    print("门店", shop_no, "机台", len(out))
    print("  kindName:", dict(collections.Counter((m.get("kindName") or "") for m in out)))
    print("  groupName:", dict(collections.Counter((m.get("groupName") or "") for m in out)))
    for m in out:
        if "娃娃" in (m.get("kindName") or "") + (m.get("groupName") or "") or "推币" in (m.get("kindName") or ""):
            print("   样例:", m.get("machineName"), "|", m.get("kindName"), "|", m.get("groupName"), "|", m.get("machineCategory"))
            break
'''
_i, o, e = c.exec_command("cd /opt/meter-stg && /usr/bin/python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=180)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
