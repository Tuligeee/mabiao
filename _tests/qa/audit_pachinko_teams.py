# -*- coding: utf-8 -*-
"""统计：宝点各店的 projectTeamName 里，含“弹珠”的有哪些、是否在白名单内。"""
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
allteams = collections.Counter()
inside = collections.Counter()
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
                allteams[t] += 1
                if t in S.BD_PACHINKO_TEAMS:
                    inside[t] += 1
            page += 1
            if page >= int(j.get("totalPage") or 1) or not rows:
                break
    except Exception as e:
        print("跳过", sh["name"], type(e).__name__, str(e)[:60])

print("== 含“弹珠”的子类型（全部门店合计）")
for t, n in allteams.most_common():
    if "弹珠" in t:
        mark = "✅ 已收" if t in S.BD_PACHINKO_TEAMS else "❌ 未收"
        print("   %-24s %4d 台  %s" % (t, n, mark))
print("\n== 白名单内实际收到")
for t, n in inside.most_common():
    print("   %-24s %4d 台" % (t, n))
'''
_i, o, e = c.exec_command("cd /opt/meter && python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=600)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
