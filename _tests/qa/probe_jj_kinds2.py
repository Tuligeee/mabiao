# -*- coding: utf-8 -*-
"""服务器上拉两家鲸舰店的分类值（带 chain_id），确认过滤规则。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys, json, sqlite3, collections
sys.path.insert(0, "/opt/meter-stg")
import jingjian
db = sqlite3.connect("/opt/meter-stg/data/meter.db")
db.row_factory = sqlite3.Row
for r in db.execute("SELECT code, name, jj_shop_id, jj_chain_id FROM shops WHERE provider='jingjian'"):
    print("门店", r["code"], r["name"], "jj_shop_id=", r["jj_shop_id"], "chain=", r["jj_chain_id"])
    try:
        tok = jingjian.token(jingjian.DEFAULT_BASE, str(r["jj_shop_id"]), (r["jj_chain_id"] or ""))
    except Exception as e:
        print("   登录失败:", str(e)[:120]); continue
    out, page = [], 1
    while True:
        j = jingjian._request(jingjian.DEFAULT_BASE, "GET",
                              "/device/manager/machine/getmachines?page=%d&limit=100" % page, None, tok)
        d = j.get("data") or []
        out += d
        if len(d) < 100: break
        page += 1
    print("   机台", len(out))
    print("   kindName:", dict(collections.Counter((m.get("kindName") or "(空)") for m in out)))
    print("   groupName:", dict(collections.Counter((m.get("groupName") or "(空)") for m in out)))
'''
_i, o, e = c.exec_command("cd /opt/meter-stg && /usr/bin/python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=240)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
