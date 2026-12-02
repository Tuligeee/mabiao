# -*- coding: utf-8 -*-
"""按设置页修正归属：把被自动挪过位的卡头，其历史读数/照片搬回当前位子。

步骤（服务器上一次事务）：
  0. 备份 meter.db
  1. 找出 comm_owner 里挪过位的卡头（滁州 22 + 余干 1）
  2. 对每个有读数的日子：按当天归属 + 当前归属算出院落置换，同时搬 readings 与 photos
  3. comm_owner 收敛成一条（从最早那天起就归当前位）
  4. 打印前后对照，失败则整体回滚
"""
import json
import sys

import paramiko

CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))

REMOTE = "/opt/meter/data/meter.db"
BACKUP = "/opt/meter/data/meter-backup-remap.db"

PY = r'''
import sqlite3, json, shutil, datetime, sys

DB = "/opt/meter/data/meter.db"
shutil.copy2(DB, "/opt/meter/data/meter-backup-remap.db")

db = sqlite3.connect(DB)
db.row_factory = sqlite3.Row
cur = db.cursor()

def q(sql, args=()):
    return [dict(r) for r in cur.execute(sql, args)]

# 1) 挪过位的卡头
hist = q("""
  SELECT o.comm_id,
         count(*) n,
         (SELECT unit_id FROM comm_owner x WHERE x.comm_id=o.comm_id ORDER BY from_day DESC LIMIT 1) cur_unit,
         (SELECT unit_id FROM comm_owner y WHERE y.comm_id=o.comm_id ORDER BY from_day ASC  LIMIT 1) old_unit,
         min(o.from_day) first_day
  FROM comm_owner o GROUP BY o.comm_id
""")
moved = [h for h in hist if h["n"] > 1 and h["cur_unit"] != h["old_unit"]]
comms = [h["comm_id"] for h in moved]
report = {"moved_comms": len(comms), "days": {}, "owners_collapsed": 0}
if not comms:
    print(json.dumps({"ok": True, "note": "没有需要修正的卡头", **report}, ensure_ascii=False))
    sys.exit(0)

unit_shop = {}
for c in comms:
    row = cur.execute("SELECT u.shop_id, u.name FROM comms m JOIN units u ON u.id=m.unit_id WHERE m.comm_id=?", (c,)).fetchone()
    unit_shop[c] = (row["shop_id"], row["name"])

shops = sorted({v[0] for v in unit_shop.values()})

def owner_on(comm, day):
    r = cur.execute("SELECT unit_id FROM comm_owner WHERE comm_id=? AND from_day<=? "
                    "AND (to_day IS NULL OR ? < to_day) ORDER BY from_day DESC LIMIT 1",
                    (comm, day, day)).fetchone()
    return r["unit_id"] if r else None

now_unit = {r["comm_id"]: r["unit_id"] for r in
            q("SELECT comm_id, unit_id FROM comms WHERE comm_id IN (%s)" % ",".join("?"*len(comms)), comms)}

# 2) 逐日搬
try:
    cur.execute("BEGIN")
    for sid in shops:
        days = [r["day"] for r in q("SELECT DISTINCT day FROM readings WHERE shop_id=? ORDER BY day", (sid,))]
        for day in days:
            # 该店所有位子
            slots = {r["id"]: r["name"] for r in q("SELECT id, name FROM units WHERE shop_id=?", (sid,))}
            # 当天每位子上是谁
            comm_at = {}
            for c, (csid, _n) in unit_shop.items():
                if csid != sid:
                    continue
                u = owner_on(c, day)
                if u in slots:
                    comm_at[u] = c
            mapping = {u: now_unit[c] for u, c in comm_at.items() if now_unit.get(c) and now_unit[c] != u}
            if not mapping:
                continue
            rds = q("SELECT * FROM readings WHERE shop_id=? AND day=? AND unit_id IN (%s)"
                    % ",".join("?"*len(mapping)), [sid, day] + list(mapping.keys()))
            if not rds:
                continue
            targets = [mapping.get(r["unit_id"], r["unit_id"]) for r in rds]
            if len(set(targets)) != len(targets):
                raise RuntimeError("置换冲突：%s %s 有两条落到同一位子" % (sid, day))
            # 删旧的，插新的
            cur.execute("DELETE FROM readings WHERE shop_id=? AND day=? AND unit_id IN (%s)"
                        % ",".join("?"*len(mapping)), [sid, day] + list(mapping.keys()))
            for r, tgt in zip(rds, targets):
                r = dict(r)
                r["unit_id"] = tgt
                cols = ",".join(r.keys())
                ph = ",".join("?" * len(r))
                cur.execute("INSERT INTO readings(%s) VALUES(%s)" % (cols, ph), list(r.values()))
            # 照片同样搬（同一天）
            phs = q("SELECT * FROM photos WHERE shop_id=? AND day=? AND unit_id IN (%s)"
                    % ",".join("?"*len(mapping)), [sid, day] + list(mapping.keys()))
            for p in phs:
                cur.execute("UPDATE photos SET unit_id=? WHERE id=?", (mapping.get(p["unit_id"], p["unit_id"]), p["id"]))
            report["days"]["%s %s" % (sid[:8], day)] = {
                "moved_readings": len(rds), "moved_photos": len(phs),
                "mapping": {slots.get(k, str(k)): slots.get(v, str(v)) for k, v in mapping.items()},
            }
    # 3) 收敛归属历史
    for c in comms:
        first = next(h["first_day"] for h in moved if h["comm_id"] == c)
        cur.execute("DELETE FROM comm_owner WHERE comm_id=?", (c,))
        cur.execute("INSERT INTO comm_owner(comm_id, unit_id, shop_id, from_day, to_day) VALUES(?,?,?,?,NULL)",
                    (c, now_unit[c], unit_shop[c][0], first))
        report["owners_collapsed"] += 1
    db.commit()
    report["ok"] = True
except Exception as e:
    db.rollback()
    report["ok"] = False
    report["error"] = str(e)
print(json.dumps(report, ensure_ascii=False))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_remap.py", "w") as f:
    f.write(PY)
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_remap.py", timeout=300)
out = (o.read() + e.read()).decode("utf-8", "replace").strip()
c.close()
print(out[:3000])
