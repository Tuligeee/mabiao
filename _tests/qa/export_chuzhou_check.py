# -*- coding: utf-8 -*-
"""只读导清单：滁州 动力火车 每个卡头的位子 / 两天读数 / 是否要搬。"""
import json
import os

import paramiko
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))
SID = "437258ee-0380-4917-8761-aad379361ec7"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                   "滁州-动力火车-位子核对清单-20261201.xlsx")

PY = '''
import sqlite3, json
db = sqlite3.connect("/opt/meter/data/meter.db")
db.row_factory = sqlite3.Row
def q(sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]

units = q("SELECT id, name, pos, machine_id FROM units WHERE shop_id=? AND name LIKE '%动力火车%' ORDER BY machine_id, pos", (SID,))
uids = [u["id"] for u in units]
ph = ",".join("?"*len(uids))
comms = q("SELECT comm_id, unit_id, console_no, updated_at FROM comms WHERE unit_id IN (%s)" % ph, uids)
owner = q("SELECT comm_id, unit_id, from_day, to_day FROM comm_owner WHERE comm_id IN (SELECT comm_id FROM comms WHERE unit_id IN (%s))" % ph, uids)
readings = q("SELECT unit_id, day, in_r, out_r FROM readings WHERE shop_id=? AND day IN ('2026-11-29','2026-11-30') AND unit_id IN (%s)" % ph, [SID] + uids)
photos = q("SELECT unit_id, day, count(*) n FROM photos WHERE day='2026-11-29' AND unit_id IN (%s) GROUP BY unit_id" % ph, uids)
print(json.dumps({"units": units, "comms": comms, "owner": owner, "readings": readings, "photos": photos}, ensure_ascii=False))
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_pe.py", "w") as f:
    f.write(PY.replace("SID", repr(SID)))
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_pe.py", timeout=120)
data = json.loads((o.read() + e.read()).decode("utf-8", "replace").strip())
c.close()

units = {u["id"]: u for u in data["units"]}
now = {r["comm_id"]: r["unit_id"] for r in data["comms"]}
comm_at = {r["unit_id"]: r["comm_id"] for r in data["comms"]}
rd = {(r["unit_id"], r["day"]): r for r in data["readings"]}
ph = {r["unit_id"]: r["n"] for r in data["photos"]}


def owner_on(comm, day):
    for r in data["owner"]:
        if r["comm_id"] == comm and r["from_day"] <= day and (not r["to_day"] or day < r["to_day"]):
            return r["unit_id"]
    return None


wb = Workbook()
ws = wb.active
ws.title = "对实物用"
head = ["机台", "位子（设置页）", "卡头/通讯ID", "11-29 时它在哪一位",
        "29 号入", "29 号出", "30 号入", "30 号出", "30-29 差", "要搬吗", "29 号照片"]
ws.append(head)

rows = []
for u in sorted(data["units"], key=lambda x: (x["machine_id"], x["pos"] or 0)):
    uid = u["id"]
    comm = comm_at.get(uid, "")
    slot29 = units.get(owner_on(comm, "2026-11-29") or 0, {}).get("name", "—") if comm else "—"
    r29 = rd.get((uid, "2026-11-29")) or {}
    r30 = rd.get((uid, "2026-11-30")) or {}
    a = r29.get("in_r")
    b = r30.get("in_r")
    diff = (b - a) if (a is not None and b is not None) else None
    need = "要搬" if slot29 not in ("—", u["name"]) else ""
    rows.append([u["name"], u["name"], comm, slot29, a, r29.get("out_r"), b, r30.get("out_r"), diff, need, ph.get(uid, 0)])

for r in rows:
    ws.append(r)

hdr_fill = PatternFill("solid", fgColor="F0F1F3")
for cell in ws[1]:
    cell.font = Font(bold=True)
    cell.fill = hdr_fill
    cell.alignment = Alignment(horizontal="center")
for row in ws.iter_rows(min_row=2):
    for cell in row:
        cell.alignment = Alignment(horizontal="center")
    if row[9].value == "要搬":
        for cell in row:
            cell.fill = PatternFill("solid", fgColor="FFF7E8")

widths = [16, 18, 14, 22, 12, 12, 12, 12, 12, 10, 10]
for i, w in enumerate(widths, 1):
    ws.column_dimensions[get_column_letter(i)].width = w
ws.freeze_panes = "A2"

# 第二页：搬动计划（如果决定搬，会改成这样）
ws2 = wb.create_sheet("搬动计划")
ws2.append(["日期", "卡头", "从哪一位", "搬到哪一位", "搬的入", "搬的出", "备注"])
for r in data["readings"]:
    if r["day"] != "2026-11-29":
        continue
    uid = r["unit_id"]
    comm = comm_at.get(uid)
    if not comm:
        continue
    target = now.get(comm)
    if target == uid:
        continue
    ws2.append(["2026-11-29", comm, units[uid]["name"], units.get(target, {}).get("name", "?"),
                r["in_r"], r["out_r"], "读数与照片一起走"])
for cell in ws2[1]:
    cell.font = Font(bold=True)
    cell.fill = hdr_fill
for i, w in enumerate([14, 14, 18, 18, 12, 12, 20], 1):
    ws2.column_dimensions[get_column_letter(i)].width = w

wb.save(OUT)
print("已导出:", os.path.abspath(OUT))
print("行数:", len(rows), "| 要搬:", sum(1 for r in rows if r[9] == "要搬"))
