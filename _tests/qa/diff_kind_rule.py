# -*- coding: utf-8 -*-
"""新旧判型对比：每店多收/少收多少台（只算不写库）。"""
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
import backend_sync as B

def old_baodian(team, name):
    if team in S.BD_PACHINKO_TEAMS:
        return "pachinko"
    if team in S.BD_PUSHER_TEAMS:
        return "pusher"
    return None

c = S.conn()
print("== 宝点门店（新规则 vs 旧规则）")
for sh in [dict(r) for r in c.execute(
        "SELECT id,name FROM shops WHERE COALESCE(provider,'baodian')='baodian'")]:
    try:
        shop = S.shop_of(S.shop_row(sh["id"]))
        bd = S.baodian(sh["id"])
        add = []
        o_cnt = n_cnt = 0
        page = 0
        while True:
            j = bd.post("/terminals/terminal/getlist",
                        {"page": page, "limit": 300, "filters": [], "sort": "desc",
                         "sortField": "deviceOrderBy"}, shop)
            rows = j.get("listData") or []
            for x in rows:
                name = (x.get("deviceName") or "").strip()
                team = S._bd_team(x.get("projectTeamName"))
                o = old_baodian(team, name)
                n = "pachinko" if (team in S.BD_PACHINKO_TEAMS or "弹珠机" in name) else (
                    "pusher" if team in S.BD_PUSHER_TEAMS else None)
                if o: o_cnt += 1
                if n: n_cnt += 1
                if n and not o:
                    add.append("%s(%s)" % (name, team))
            page += 1
            if page >= int(j.get("totalPage") or 1) or not rows:
                break
        if add:
            print("  %-22s 旧 %2d → 新 %2d  +%d" % (sh["name"], o_cnt, n_cnt, len(add)))
            for a in add[:6]:
                print("        +", a)
            if len(add) > 6:
                print("        …共 %d 台" % len(add))
    except Exception as e:
        print("  跳过", sh["name"], type(e).__name__, str(e)[:50])

print("\n== 鲸舰门店")
for sh in [dict(r) for r in c.execute(
        "SELECT id,name,jj_shop_id FROM shops WHERE COALESCE(provider,'')='jingjian'")]:
    try:
        ms = B.jingjian_machines(sh)
        import collections
        print("  %-22s 共 %d 台 %s" % (sh["name"], len(ms),
                                       dict(collections.Counter(m["kind"] for m in ms))))
        for m in ms[:5]:
            print("        ", m["name"], m["kind"])
    except Exception as e:
        print("  失败", sh["name"], type(e).__name__, str(e)[:80])
'''
_i, o, e = c.exec_command("python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=600)
print((o.read() + e.read()).decode("utf-8", "replace")[:4000])
c.close()
