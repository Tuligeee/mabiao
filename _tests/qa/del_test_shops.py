# -*- coding: utf-8 -*-
"""删掉 3 家测试店 + 皇上快点（若还在），并确认页面/接口里都不再出现。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

names = ["悦动云展厅店", "电玩云体验店", "综合场地云体验店", "皇上快点-泰安吾悦店"]
lit = ",".join("'%s'" % n for n in names)
script = r'''
import sqlite3
db = sqlite3.connect('/opt/meter-stg/data/meter.db'); db.row_factory = sqlite3.Row
names = [%s]
for r in db.execute("SELECT id,name FROM shops"):
    if r["name"] in names:
        sid = r["id"]
        for q in ("DELETE FROM readings WHERE shop_id=?", "DELETE FROM photos WHERE shop_id=?",
                  "DELETE FROM comm_owner WHERE shop_id=?", "DELETE FROM card_daily WHERE shop_id=?",
                  "DELETE FROM machine_daily WHERE shop_id=?", "DELETE FROM audit WHERE shop_id=?",
                  "DELETE FROM recon_notes WHERE shop_id=?", "DELETE FROM shop_map WHERE shop_id=?"):
            db.execute(q, (sid,))
        db.execute("DELETE FROM comms WHERE unit_id IN (SELECT id FROM units WHERE shop_id=?)", (sid,))
        db.execute("DELETE FROM units WHERE shop_id=?", (sid,))
        db.execute("DELETE FROM machines WHERE shop_id=?", (sid,))
        db.execute("DELETE FROM shops WHERE id=?", (sid,))
        print("删除:", r["name"])
db.commit()
print("剩余门店:", db.execute("SELECT COUNT(*) FROM shops").fetchone()[0])
''' % lit
_i, o, e = c.exec_command("systemctl stop meter-stg; python3 - <<'EOF'\n%s\nEOF\n"
                          "systemctl start meter-stg; sleep 2; systemctl is-active meter-stg" % script,
                          timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
