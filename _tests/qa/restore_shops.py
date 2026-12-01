# -*- coding: utf-8 -*-
"""把清空前存在的门店按备份原样补回（含世软/鲸舰配置），并删掉已关店的「皇上快点」。"""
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
DB = '/opt/meter-stg/data/meter.db'
BAK = DB + '.bak-20261127-004804'
cur = sqlite3.connect(DB); cur.row_factory = sqlite3.Row
bak = sqlite3.connect(BAK); bak.row_factory = sqlite3.Row

now = {r["name"] for r in cur.execute("SELECT name FROM shops")}
cols = [r[1] for r in bak.execute("PRAGMA table_info(shops)")]
added = []
for r in bak.execute("SELECT * FROM shops"):
    d = dict(r)
    if d["name"] in now:
        continue
    q = "INSERT OR IGNORE INTO shops(%s) VALUES(%s)" % (
        ",".join(cols), ",".join("?" * len(cols)))
    cur.execute(q, [d[k] for k in cols])
    added.append("%s（%s）" % (d["name"], d.get("provider")))
cur.commit()
print("补回 %d 家:" % len(added))
for a in added:
    print("   ", a)

# 皇上快点已关店，从码表系统里删掉
row = cur.execute("SELECT id,name FROM shops WHERE name LIKE '%皇上快点%'").fetchone()
if row:
    sid = row["id"]
    cur.execute("DELETE FROM readings WHERE shop_id=?", (sid,))
    cur.execute("DELETE FROM photos WHERE shop_id=?", (sid,))
    cur.execute("DELETE FROM comm_owner WHERE shop_id=?", (sid,))
    cur.execute("DELETE FROM comms WHERE unit_id IN (SELECT id FROM units WHERE shop_id=?)", (sid,))
    cur.execute("DELETE FROM units WHERE shop_id=?", (sid,))
    cur.execute("DELETE FROM machines WHERE shop_id=?", (sid,))
    cur.execute("DELETE FROM card_daily WHERE shop_id=?", (sid,))
    cur.execute("DELETE FROM machine_daily WHERE shop_id=?", (sid,))
    cur.execute("DELETE FROM audit WHERE shop_id=?", (sid,))
    cur.execute("DELETE FROM shops WHERE id=?", (sid,))
    cur.commit()
    print("已删除:", row["name"])

print("\n现在门店 %d 家：" % cur.execute("SELECT COUNT(*) FROM shops").fetchone()[0])
for r in cur.execute("SELECT name, COALESCE(provider,'baodian'), jj_shop_id FROM shops ORDER BY name"):
    print("   %-30s %-8s %s" % (r[0], r[1], r[2] or ""))
'''
_i, o, e = c.exec_command("systemctl stop meter-stg; python3 - <<'EOF'\n%s\nEOF\n"
                          "systemctl start meter-stg; sleep 2; systemctl is-active meter-stg" % script,
                          timeout=180)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
