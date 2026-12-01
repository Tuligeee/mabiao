# -*- coding: utf-8 -*-
"""试鲸舰有哪些“机台分组”相关接口，能不能拿到分组清单和分组下的机台。"""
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
sys.path.insert(0, "/opt/meter")
import jingjian as J

base = "http://23549.jjtx.jingjianx.vip"
tok = J.login_shop("23549", "", base)

cands = [
    "/device/manager/machine/group/getlist?page=1&limit=100",
    "/device/manager/machinegroup/getall",
    "/device/manager/machine/group/getall",
    "/device/manager/machinegroups",
    "/device/manager/machine/type/getlist",
    "/device/manager/machine/kind/getall",
]
for p in cands:
    try:
        j = J._request(base, "GET", p, None, tok)
        data = j.get("data")
        n = len(data) if isinstance(data, list) else (len(data.get("listData") or []) if isinstance(data, dict) else "?")
        print("OK  %-52s success=%s 条数=%s" % (p, j.get("success"), n))
        if isinstance(data, list) and data:
            print("     首条:", json.dumps(data[0], ensure_ascii=False)[:200])
    except Exception as e:
        print("ERR %-52s %s" % (p, str(e)[:60]))
'''
_i, o, e = c.exec_command("cd /opt/meter && python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=240)
print((o.read() + e.read()).decode("utf-8", "replace")[:2500])
c.close()
