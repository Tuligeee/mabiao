# -*- coding: utf-8 -*-
"""正式 + 测试：清掉所有机台/码表位/卡头/读数/照片，门店保留（含世软/鲸舰配置）。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sqlite3, shutil, time, os

def counts(c):
    out = {}
    for t in ("shops", "machines", "units", "comms", "readings", "photos",
              "comm_owner", "card_daily", "machine_daily", "audit"):
        try:
            out[t] = c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        except Exception:
            out[t] = "-"
    return out

for label, base in (("正式", "/opt/meter"), ("测试", "/opt/meter-stg")):
    db = os.path.join(base, "data", "meter.db")
    if not os.path.exists(db):
        print(label, "没有库，跳过")
        continue
    ts = time.strftime("%Y%m%d-%H%M%S")
    bak = db + ".bak-clear-" + ts
    shutil.copy2(db, bak)
    c = sqlite3.connect(db)
    print("== %s (%s)" % (label, db))
    print("   备份:", bak)
    print("   清空前:", counts(c))
    c.execute("PRAGMA foreign_keys=OFF")
    for t in ("readings", "photos", "comm_owner", "comms", "units", "machines",
              "card_daily", "machine_daily", "recon_notes", "audit", "unit_resets"):
        try:
            c.execute("DELETE FROM %s" % t)
        except Exception as e:
            print("   跳过", t, e)
    c.commit()
    c.execute("VACUUM")
    c.close()
    c2 = sqlite3.connect(db)
    print("   清空后:", counts(c2))
    c2.close()

    # 照片文件也清掉（只清 photos 目录下的日期子目录）
    ph = os.path.join(base, "data", "photos")
    if os.path.isdir(ph):
        n = 0
        for d in os.listdir(ph):
            p = os.path.join(ph, d)
            if os.path.isdir(p):
                n += len(os.listdir(p))
                shutil.rmtree(p, ignore_errors=True)
        print("   删除照片文件:", n)
'''
_i, o, e = c.exec_command(
    "systemctl stop meter; systemctl stop meter-stg; python3 - <<'EOF'\n%s\nEOF\n"
    "systemctl start meter; systemctl start meter-stg; sleep 3; "
    "echo meter=$(systemctl is-active meter) stg=$(systemctl is-active meter-stg)" % script,
    timeout=300)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
