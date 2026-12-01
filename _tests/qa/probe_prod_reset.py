# -*- coding: utf-8 -*-
"""只读查正式库：B 方案（推倒重建）会不会丢东西。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)


def sql(q):
    cmd = ("python3 - <<'EOF'\nimport sqlite3\nc=sqlite3.connect('/opt/meter/data/meter.db')\n"
           "for r in c.execute(%r): print(' | '.join(str(x) for x in r))\nEOF" % q)
    _i, o, e = c.exec_command(cmd, timeout=60)
    out = (o.read() + e.read()).decode("utf-8", "replace").strip()
    return out


print("== 各表条数")
for t in ("shops", "units", "comms", "readings", "photos", "card_daily", "machine_daily",
          "recon_notes", "audit", "comm_owner", "photo? ", "unit_resets", "frozen"):
    t = t.strip().rstrip("?")
    try:
        print("  %-14s %s" % (t, sql("SELECT COUNT(*) FROM %s" % t)))
    except Exception:
        pass
print("\n== 有二维码编号的码表位 / 有读数的 / 有照片的")
print(sql("SELECT COUNT(*), SUM(code IS NOT NULL AND code<>'') FROM units"))
print(sql("SELECT COUNT(DISTINCT unit_id), COUNT(*) FROM readings"))
print(sql("SELECT COUNT(DISTINCT unit_id), COUNT(*) FROM photos"))
print("\n== 最近写入时间（看有没有真在用）")
print(sql("SELECT MAX(updated_at) FROM readings"))
print(sql("SELECT MAX(day) FROM card_daily"))
print(sql("SELECT MAX(at) FROM photos"))
c.close()
