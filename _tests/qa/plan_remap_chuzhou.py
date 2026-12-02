# -*- coding: utf-8 -*-
"""只读试算：把滁州 动力火车 的读数按「设置页当前归属」重排，输出计划（不写库）。"""
import json

import paramiko

CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))
SID = "437258ee-0380-4917-8761-aad379361ec7"

PY = '''
import sqlite3, json
db = sqlite3.connect("/opt/meter/data/meter.db")
db.row_factory = sqlite3.Row
def q(sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]

units = {u["id"]: u["name"] for u in q(
    "SELECT id, name FROM units WHERE shop_id=? AND name LIKE '%动力火车%'", (SID,))}
now_unit = {r["comm_id"]: r["unit_id"] for r in q(
    "SELECT comm_id, unit_id FROM comms WHERE unit_id IN (%s)" % ",".join("?"*len(units)),
    tuple(units.keys()))}

def owner_on(comm, day):
    for r in q("SELECT unit_id, from_day, to_day FROM comm_owner WHERE comm_id=? ORDER BY from_day", (comm,)):
        if r["from_day"] <= day and (not r["to_day"] or day < r["to_day"]):
            return r["unit_id"]
    return None

plan = []
for day in ("2026-11-29", "2026-11-30"):
    rows = q("SELECT unit_id, in_r, out_r FROM readings WHERE shop_id=? AND day=? AND unit_id IN (%s)"
             % ",".join("?"*len(units)), (SID, day, *units.keys()))
    for r in rows:
        slot = r["unit_id"]
        # 这一天这个位子上是谁
        comm = None
        for cid in now_unit:
            if owner_on(cid, day) == slot:
                comm = cid
                break
        target = now_unit.get(comm) if comm else None
        if not comm:
            continue
        plan.append({
            "day": day,
            "slot_from": units.get(slot), "from_id": slot,
            "comm": comm,
            "slot_to": units.get(target), "to_id": target,
            "in_r": r["in_r"], "out_r": r["out_r"],
            "moves": target != slot,
        })
print(json.dumps({"plan": plan, "now_unit": now_unit}, ensure_ascii=False, indent=1))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_pc.py", "w") as f:
    f.write(PY.replace("SID", repr(SID)))
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_pc.py", timeout=120)
data = json.loads((o.read() + e.read()).decode("utf-8", "replace").strip())
c.close()

for day in ("2026-11-29", "2026-11-30"):
    print("=== ", day)
    rows = [p for p in data["plan"] if p["day"] == day]
    moves = [p for p in rows if p["moves"]]
    for p in sorted(rows, key=lambda x: x["from_id"]):
        flag = "→ %s" % p["slot_to"] if p["moves"] else "（不动）"
        print("  %-14s %-10s 读数 %8s / %8s  %s"
              % (p["slot_from"], p["comm"], p["in_r"], p["out_r"], flag))
    print("  要搬的:", len(moves), "/", len(rows))
