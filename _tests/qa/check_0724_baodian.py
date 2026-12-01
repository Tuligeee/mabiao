# -*- coding: utf-8 -*-
"""核 2026-07-24 凤凰城的宝点原始下币数据，看 62219 是分还是币。"""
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
sys.path.insert(0, "/opt/meter-stg")
import server as S

sid = [r["id"] for r in S.conn().execute("SELECT id FROM shops WHERE name LIKE '%鄂州%'")][0]
shop = S.shop_of(S.shop_row(sid))
bd = S.baodian(sid)
day = "2026-07-24"
down = bd.fetch_down(shop, day)
print("那天获分记录条数:", len(down))
want = {"758516", "733720", "733895", "759109"}
for r in down:
    if str(r.get("commId")) in want:
        print(json.dumps(r, ensure_ascii=False)[:400])
up = bd.fetch_up(shop, day)
print("那天上币记录条数:", len(up))
for r in up[:3]:
    print("UP:", json.dumps(r, ensure_ascii=False)[:300])
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=180)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
