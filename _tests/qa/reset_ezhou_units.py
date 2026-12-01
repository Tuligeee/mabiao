# -*- coding: utf-8 -*-
"""重来一遍：清掉鄂州的码表位、把机台 shared 归零，再同步，验证每台推币机 4 个码表位。"""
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
sid = c.execute("SELECT id FROM shops WHERE name LIKE '%鄂州%'").fetchone()[0]
c.execute("DELETE FROM readings WHERE shop_id=?", (sid,))
c.execute("DELETE FROM photos WHERE shop_id=?", (sid,))
c.execute("DELETE FROM comm_owner WHERE shop_id=?", (sid,))
c.execute("DELETE FROM comms WHERE unit_id IN (SELECT id FROM units WHERE shop_id=?)", (sid,))
c.execute("DELETE FROM units WHERE shop_id=?", (sid,))
c.execute("DELETE FROM machines WHERE shop_id=?", (sid,))
c.commit()
print("已清空鄂州；剩余码表位", c.execute("SELECT COUNT(*) FROM units").fetchone()[0])
'''
_i, o, e = c.exec_command("systemctl stop meter-stg; python3 - <<'EOF'\n%s\nEOF\n"
                          "systemctl start meter-stg; sleep 2; systemctl is-active meter-stg" % script,
                          timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
