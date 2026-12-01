# -*- coding: utf-8 -*-
"""找任务平台里苏州/盛泽的门店记录，拿到用于绑定的 key。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)


def run(cmd, t=90):
    _i, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace").strip()


print("== 任务平台的库")
print(run("ls -l /opt/cwsj/data/*.db /opt/cwsj/*.db 2>/dev/null | head"))
print("\n== 门店表")
print(run("""python3 - <<'EOF'
import sqlite3, glob
for db in glob.glob('/opt/cwsj/data/*.db') + glob.glob('/opt/cwsj/*.db'):
    try:
        c = sqlite3.connect(db); c.row_factory = sqlite3.Row
        tabs = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        if not any('shop' in t.lower() or 'store' in t.lower() for t in tabs):
            continue
        print("库:", db, "表:", [t for t in tabs if 'shop' in t.lower() or 'store' in t.lower()])
        for t in tabs:
            if 'shop' in t.lower() or 'store' in t.lower():
                cols = [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)]
                print("  %s 字段: %s" % (t, cols))
                for r in c.execute("SELECT * FROM %s LIMIT 3" % t):
                    print("    ", {k: str(r[k])[:22] for k in r.keys()[:8]})
    except Exception as e:
        print(db, "读失败", e)
EOF"""))
c.close()
