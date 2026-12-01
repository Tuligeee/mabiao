# -*- coding: utf-8 -*-
"""查鄂州 26 号：读数存了没、卡头数据有没有、照片几条。"""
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
def one(q, *a):
    return c.execute(q, a).fetchone()[0]
print("门店:", sid)
print("码表位:", one("SELECT COUNT(*) FROM units WHERE shop_id=? AND active=1", sid))
print("读数(26号):", one("SELECT COUNT(*) FROM readings WHERE shop_id=? AND day='2026-11-26'", sid))
for r in c.execute("SELECT unit_id,in_r,out_r,updated_at FROM readings WHERE shop_id=? AND day='2026-11-26' LIMIT 5", (sid,)):
    print("   ", dict(r))
print("照片(26号):", one("SELECT COUNT(*) FROM photos WHERE shop_id=? AND day='2026-11-26'", sid))
print("卡头日报(26号):", one("SELECT COUNT(*) FROM card_daily WHERE shop_id=? AND day='2026-11-26'", sid))
print("卡头日报有数的天:", [r[0] for r in c.execute("SELECT DISTINCT day FROM card_daily WHERE shop_id=? ORDER BY day", (sid,))])
print("机台日报:", one("SELECT COUNT(*) FROM machine_daily WHERE shop_id=? AND day='2026-11-26'", sid))
print("最近 audit:", [dict(r) for r in c.execute("SELECT ts,field FROM audit WHERE shop_id=? ORDER BY ts DESC LIMIT 4", (sid,))])
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
