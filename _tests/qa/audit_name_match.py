# -*- coding: utf-8 -*-
"""如果再加一条「机台名含弹珠机」，会多收哪些机台、会不会误收礼品机。"""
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
sys.path.insert(0, "/opt/meter")
import server as S

c = S.conn()
shops = [dict(r) for r in c.execute(
    "SELECT id,name FROM shops WHERE COALESCE(provider,'baodian')='baodian'")]
hits = []          # 名字含弹珠、但子类型不收
team_pool = collections.Counter()
for sh in shops:
    try:
        shop = S.shop_of(S.shop_row(sh["id"]))
        bd = S.baodian(sh["id"])
        page = 0
        while True:
            j = bd.post("/terminals/terminal/getlist",
                        {"page": page, "limit": 300, "filters": [], "sort": "desc",
                         "sortField": "deviceOrderBy"}, shop)
            rows = j.get("listData") or []
            for x in rows:
                name = (x.get("deviceName") or "").strip()
                t = S._bd_team(x.get("projectTeamName"))
                byTeam = ("弹珠" in t) or ("出珠" in t)
                byName = "弹珠" in name
                if byName and not byTeam:
                    hits.append((sh["name"], name, t))
                    team_pool[t] += 1
            page += 1
            if page >= int(j.get("totalPage") or 1) or not rows:
                break
    except Exception:
        pass

print("名字含“弹珠”但子类型不是弹珠机的机台：%d 台" % len(hits))
for h in hits[:20]:
    print("   %-22s %-22s 子类型=%s" % h)
print("\n它们落在哪些子类型：", dict(team_pool))
'''
_i, o, e = c.exec_command("cd /opt/meter && python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=600)
print((o.read() + e.read()).decode("utf-8", "replace")[:2500])
c.close()
