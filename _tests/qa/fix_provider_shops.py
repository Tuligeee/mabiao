# -*- coding: utf-8 -*-
"""1) 补回世软店（正式缺）2) 修浏阳天虹的 jj_base 3) 测创建机台"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sqlite3, uuid, time

SHIRUAN = ("纯玩世界欢乐中心(南昌大悦城店)", "shiruan", "0696873")
for label, db in (("正式", "/opt/meter/data/meter.db"), ("测试", "/opt/meter-stg/data/meter.db")):
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    print("== %s" % label)
    # 1) 世软店缺了就补
    row = c.execute("SELECT id FROM shops WHERE name=?", (SHIRUAN[0],)).fetchone()
    if row:
        c.execute("UPDATE shops SET provider=?, jj_shop_id=? WHERE id=?",
                  (SHIRUAN[1], SHIRUAN[2], row["id"]))
        print("   世软店已存在，确认配置:", row["id"])
    else:
        sid = str(uuid.uuid4())
        cols = [r[1] for r in c.execute("PRAGMA table_info(shops)")]
        vals = {k: None for k in cols}
        vals.update({"id": sid, "name": SHIRUAN[0], "provider": SHIRUAN[1],
                     "jj_shop_id": SHIRUAN[2], "created_at": time.strftime("%Y-%m-%d %H:%M:%S")})
        c.execute("INSERT INTO shops(%s) VALUES(%s)" % (",".join(cols), ",".join("?" * len(cols))),
                  [vals[k] for k in cols])
        print("   补回世软店:", SHIRUAN[0], sid)
    # 2) 浏阳天虹的取数域名修成它自己的门店号
    r2 = c.execute("SELECT id, jj_shop_id, jj_base FROM shops WHERE name LIKE '%浏阳天虹%' AND COALESCE(provider,'')='jingjian'").fetchone()
    if r2:
        fix = "http://%s.jjtx.jingjianx.vip" % r2["jj_shop_id"]
        if (r2["jj_base"] or "") != fix:
            c.execute("UPDATE shops SET jj_base=? WHERE id=?", (fix, r2["id"]))
            print("   修 jj_base:", r2["jj_base"], "->", fix)
    c.commit()
    for r in c.execute("SELECT name,provider,jj_shop_id,jj_base FROM shops WHERE COALESCE(provider,'baodian')<>'baodian' ORDER BY name"):
        print("   %-30s %-8s %-8s %s" % (r[0], r[1], r[2] or "", r[3] or ""))
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
