# -*- coding: utf-8 -*-
"""只清一家店（鄂州）的机台/码表/卡头/读数，门店本身保留。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sqlite3, datetime
c = sqlite3.connect('/opt/meter-stg/data/meter.db')
c.row_factory = sqlite3.Row
sid = c.execute("SELECT id,name FROM shops WHERE name LIKE '%鄂州%'").fetchone()
print("目标店:", dict(sid))
sid = sid["id"]
def cnt():
    out = {}
    for t, col in (("units","shop_id"),("comms","unit_id"),("readings","shop_id"),
                   ("photos","shop_id"),("comm_owner","shop_id"),
                   ("card_daily","shop_id"),("machine_daily","shop_id"),
                   ("recon_notes","shop_id"),("audit","shop_id"),("machines","shop_id")):
        try:
            if t == "comms":
                n = c.execute("SELECT COUNT(*) FROM comms WHERE unit_id IN "
                              "(SELECT id FROM units WHERE shop_id=?)", (sid,)).fetchone()[0]
            else:
                n = c.execute("SELECT COUNT(*) FROM %s WHERE %s=?" % (t, col), (sid,)).fetchone()[0]
            out[t] = n
        except Exception as e:
            out[t] = "skip"
    return out
print("清空前:", cnt())
c.execute("PRAGMA foreign_keys=OFF")
c.execute("DELETE FROM readings WHERE shop_id=?", (sid,))
c.execute("DELETE FROM photos WHERE shop_id=?", (sid,))
c.execute("DELETE FROM comm_owner WHERE shop_id=?", (sid,))
c.execute("DELETE FROM comms WHERE unit_id IN (SELECT id FROM units WHERE shop_id=?)", (sid,))
c.execute("DELETE FROM units WHERE shop_id=?", (sid,))
c.execute("DELETE FROM machines WHERE shop_id=?", (sid,))
c.execute("DELETE FROM card_daily WHERE shop_id=?", (sid,))
c.execute("DELETE FROM machine_daily WHERE shop_id=?", (sid,))
c.execute("DELETE FROM recon_notes WHERE shop_id=?", (sid,))
c.execute("DELETE FROM audit WHERE shop_id=?", (sid,))
c.execute("UPDATE shops SET units_confirmed=NULL WHERE id=?", (sid,))
c.commit()
print("清空后:", cnt())
print("剩下门店数:", c.execute("SELECT COUNT(*) FROM shops").fetchone()[0])
print("全库码表位:", c.execute("SELECT COUNT(*) FROM units").fetchone()[0])
'''
_i, o, e = c.exec_command("systemctl stop meter-stg; python3 - <<'EOF'\n%s\nEOF\n"
                          "systemctl start meter-stg; sleep 2; systemctl is-active meter-stg" % script,
                          timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
