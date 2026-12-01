# -*- coding: utf-8 -*-
"""把世软店归到「纯玩世界」分组（两个环境都改）。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sqlite3
for label, db in (("正式", "/opt/meter/data/meter.db"), ("测试", "/opt/meter-stg/data/meter.db")):
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    n = 0
    for r in c.execute("SELECT id,name,group_name,provider FROM shops"):
        if "南昌大悦城" in (r["name"] or "") or (r["provider"] or "") == "shiruan":
            if (r["group_name"] or "") != "纯玩世界":
                c.execute("UPDATE shops SET group_name=? WHERE id=?", ("纯玩世界", r["id"]))
                n += 1
                print("%s 改分组: %s  %r -> 纯玩世界" % (label, r["name"], r["group_name"]))
    c.commit()
    print("== %s 改了 %d 家；现在分组：" % (label, n))
    for r in c.execute("SELECT COALESCE(NULLIF(group_name,''),'(未分组)') g, COUNT(*) n "
                       "FROM shops GROUP BY g ORDER BY g"):
        print("   %-12s %d" % (r[0], r[1]))
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
