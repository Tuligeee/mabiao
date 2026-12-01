# -*- coding: utf-8 -*-
"""用和浏览器完全一样的请求，再看两家店的 groupName。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys, json
sys.path.insert(0, "/opt/meter")
import jingjian as J

for shop_no, label in (("23738", "浏阳天虹"), ("23549", "苏州大悦城")):
    base = "http://%s.jjtx.jingjianx.vip" % shop_no
    tok = J.login_shop(shop_no, "", base)
    j = J._request(base, "GET",
                   "/device/manager/machine/getmachines?page=1&limit=20", None, tok)
    data = (j.get("data") or {})
    if isinstance(data, dict):
        data = data.get("listData") or data.get("records") or []
    print("== %s 第 1 页 %d 台" % (label, len(data)))
    for m in data[:6]:
        print("   %-22s groupName=%-16s bdszh=%s" % (
            m.get("machineName"), (m.get("groupName") or "(空)"), m.get("bdszhMachineName")))
'''
_i, o, e = c.exec_command("cd /opt/meter && python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=240)
print((o.read() + e.read()).decode("utf-8", "replace")[:2000])
c.close()
