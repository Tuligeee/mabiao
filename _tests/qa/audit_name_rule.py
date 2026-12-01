# -*- coding: utf-8 -*-
"""如果宝点改成“按名字判机型”，各组合会有多少台（用于评估影响）。"""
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
cnt = collections.Counter()
examples = {}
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
                nm = (x.get("deviceName") or "").strip()
                t = S._bd_team(x.get("projectTeamName"))
                has_bz = "弹珠机" in nm
                has_tb = "推币机" in nm
                by_team = t in S.BD_PACHINKO_TEAMS or t in S.BD_PUSHER_TEAMS
                if has_bz and not by_team:
                    k = "名字有弹珠机·子类型未收"
                elif has_tb and not by_team:
                    k = "名字有推币机·子类型未收"
                elif (has_bz or has_tb) and by_team:
                    k = "名字有·子类型已收"
                elif not (has_bz or has_tb) and by_team:
                    k = "名字没有·子类型已收"
                else:
                    k = "都没有"
                cnt[k] += 1
                examples.setdefault(k, []).append("%s/%s(%s)" % (sh["name"][:8], nm, t))
            page += 1
            if page >= int(j.get("totalPage") or 1) or not rows:
                break
    except Exception:
        pass

for k, n in cnt.most_common():
    print("%-22s %4d 台" % (k, n))
    if k.startswith("名字"):
        for e in examples[k][:6]:
            print("      ", e)
'''
_i, o, e = c.exec_command("cd /opt/meter && python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=600)
print((o.read() + e.read()).decode("utf-8", "replace")[:2500])
c.close()
