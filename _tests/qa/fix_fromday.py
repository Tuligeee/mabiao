# -*- coding: utf-8 -*-
"""把已有机台的 from_day 回填成很早的日期，让「昨天」的核对页能看到它们。"""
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
n = c.execute("UPDATE units SET from_day='2020-01-01' WHERE from_day > '2026-11-01'").rowcount
c.commit()
print("回填码表位:", n)
print("鄂州 11-26 可见的码表位:", c.execute("""
  SELECT COUNT(*) FROM units u JOIN shops s ON s.id=u.shop_id
  WHERE s.name LIKE '%鄂州%' AND u.active=1
    AND (u.from_day IS NULL OR u.from_day<='2026-11-26')
    AND (u.to_day IS NULL OR u.to_day>'2026-11-26')""").fetchone()[0])
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=90)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
