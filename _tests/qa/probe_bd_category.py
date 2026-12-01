# -*- coding: utf-8 -*-
"""看凤凰城/可乐风暴/法老也疯狂/碧海传说 在宝点档案里的分类字段到底长什么样。"""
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
import server as S
sid = [r["id"] for r in S.conn().execute("SELECT id FROM shops WHERE name LIKE '%鄂州%'")][0]
shop = S.shop_of(S.shop_row(sid))
bd = S.baodian(sid)
rows, page = [], 0
while True:
    j = bd.post("/terminals/terminal/getlist",
                {"page": page, "limit": 300, "filters": [], "sort": "desc",
                 "sortField": "deviceOrderBy"}, shop)
    d = j.get("listData") or []
    rows += d
    page += 1
    if page >= int(j.get("totalPage") or 1) or not d:
        break
want = ("凤凰城", "可乐风暴", "法老也疯狂", "碧海传说", "潮弹社弹珠机-001", "塔兰弹珠机-001")
for r in rows:
    if r.get("deviceName") in want:
        print(r.get("deviceName"), "| typeName=", r.get("typeName"),
              "| projectName=", r.get("projectName"),
              "| projectTeamName=", r.get("projectTeamName"),
              "| parent=", r.get("parentClassificationName"),
              "| sub=", r.get("subClassificationName"))
print("--- typeName 分布")
import collections
print(dict(collections.Counter((r.get("typeName") or "(空)") for r in rows)))
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=180)
print((o.read() + e.read()).decode("utf-8", "replace")[:2500])
c.close()
