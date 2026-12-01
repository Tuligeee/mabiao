# -*- coding: utf-8 -*-
"""看鄂州现在的推币机结构 + 读数 + 26 号卡头数据对不对得上。"""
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
c = sqlite3.connect('/opt/meter-stg/data/meter.db')
c.row_factory = sqlite3.Row
sid = c.execute("SELECT id FROM shops WHERE name LIKE '%鄂州%'").fetchone()[0]
print("== 推币机码表位")
for u in c.execute("""SELECT u.id,u.name,u.pos,u.shared,m.shared AS mshared,m.name AS mname
                      FROM units u JOIN machines m ON m.id=u.machine_id
                      WHERE u.shop_id=? AND u.active=1 AND u.kind='pusher' ORDER BY m.name,u.pos""",
                   (sid,)):
    comms = [r[0] for r in c.execute("SELECT comm_id FROM comms WHERE unit_id=?", (u["id"],))]
    rd = c.execute("SELECT in_r,out_r FROM readings WHERE unit_id=? AND day='2026-11-26'",
                   (u["id"],)).fetchone()
    print("  %-14s pos=%s shared=%s/%s comms=%s reading=%s" % (
        u["name"], u["pos"], u["shared"], u["mshared"], comms, dict(rd) if rd else None))
print("== 26 号卡头日报里这 16 个卡头有没有")
comms = [r[0] for r in c.execute("""SELECT comm_id FROM comms WHERE unit_id IN
        (SELECT id FROM units WHERE shop_id=? AND kind='pusher')""", (sid,))]
for cid in comms:
    n = c.execute("SELECT COUNT(*) FROM card_daily WHERE shop_id=? AND day='2026-11-26' AND comm_id=?",
                  (sid, cid)).fetchone()[0]
    if not n:
        print("   缺卡头数据:", cid)
print("   （没列出来的就是有数据）")
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
