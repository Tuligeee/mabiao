# -*- coding: utf-8 -*-
"""如果改成“分组含「珠」就收”，会多收哪些子类型、多少台。"""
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
teams = collections.Counter()
per_shop = collections.defaultdict(collections.Counter)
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
                t = S._bd_team(x.get("projectTeamName"))
                teams[t] += 1
                per_shop[sh["name"]][t] += 1
            page += 1
            if page >= int(j.get("totalPage") or 1) or not rows:
                break
    except Exception:
        pass

print("== 所有含「珠」的子类型")
tot = 0
for t, n in teams.most_common():
    if "珠" in t:
        inwhite = (t in S.BD_PACHINKO_TEAMS) or (t in S.BD_PUSHER_TEAMS)
        print("   %-24s %4d 台  %s" % (t, n, "已收" if inwhite else "★会新增"))
        tot += n
print("   合计（含珠）:", tot, "台")

print("\n== 其中会新增的，按门店")
for sname, cnt in per_shop.items():
    add = {t: n for t, n in cnt.items()
           if "珠" in t and t not in S.BD_PACHINKO_TEAMS and t not in S.BD_PUSHER_TEAMS}
    if add:
        print("   %-24s %s" % (sname, add))
'''
_i, o, e = c.exec_command("cd /opt/meter && python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=600)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
