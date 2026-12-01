# -*- coding: utf-8 -*-
"""看盛泽店的同步情况：门店配置、机台数，以及后台能拉到多少台。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)


def run(cmd, t=180):
    _i, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace").strip()


print("== 库里盛泽相关的店")
print(run("""python3 - <<'EOF'
import sqlite3
for label, db in (("正式","/opt/meter/data/meter.db"), ("测试","/opt/meter-stg/data/meter.db")):
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    print("--", label)
    for r in c.execute("SELECT id,name,COALESCE(provider,'baodian') p,group_name FROM shops WHERE name LIKE '%盛泽%' OR name LIKE '%苏州%'"):
        n_m = c.execute("SELECT COUNT(*) FROM machines WHERE shop_id=?", (r["id"],)).fetchone()[0]
        n_u = c.execute("SELECT COUNT(*) FROM units WHERE shop_id=? AND active=1", (r["id"],)).fetchone()[0]
        print("   %-24s %-8s 分组=%-8s 机台=%d 码表位=%d" % (r["name"], r["p"], r["group_name"] or "-", n_m, n_u))
EOF"""))
print("\n== 正式：盛泽店后台能拉到多少台（只预览不写库）")
print(run("""cd /opt/meter && python3 - <<'EOF'
import server as S
c = S.conn()
row = c.execute("SELECT id,name FROM shops WHERE name LIKE '%盛泽%'").fetchone()
if not row:
    print("库里没有盛泽店"); raise SystemExit
print("门店:", row["name"], row["id"])
try:
    devs = S.bd_device_list(row["id"])
    print("后台机台:", len(devs), "台")
    for d in devs[:6]:
        print("   ", d["name"], d["kind"], d["comms"])
except Exception as e:
    print("拉取失败:", type(e).__name__, str(e)[:200])
EOF"""))
c.close()
