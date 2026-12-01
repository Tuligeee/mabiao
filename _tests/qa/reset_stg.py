# -*- coding: utf-8 -*-
"""在 stg 上清空业务数据（先备份），并核对清空前后的条数。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)


def run(cmd, t=300):
    _i, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace").strip()


sftp = c.open_sftp()
sftp.put(r"deploy\reset_data.py", "/opt/meter-stg/reset_data.py")
sftp.close()

print("== 停服务（避免清空时有人写入）")
print(run("systemctl stop meter-stg; systemctl is-active meter-stg || true"))
print("\n== 清空前")
print(run("python3 /opt/meter-stg/reset_data.py --db /opt/meter-stg/data/meter.db 2>&1 | head -3"))
print("\n== 执行清空")
print(run("python3 /opt/meter-stg/reset_data.py --db /opt/meter-stg/data/meter.db --yes"))
print("\n== 起服务")
print(run("systemctl start meter-stg; sleep 2; systemctl is-active meter-stg"))
print(run("curl -s -o /dev/null -w 'health %{http_code}\\n' http://127.0.0.1:8900/api/health"))
print("\n== 清空后库统计")
print(run("""python3 - <<'EOF'
import sqlite3
c=sqlite3.connect('/opt/meter-stg/data/meter.db')
for t in ('shops','machines','units','comms','readings','photos','card_daily','machine_daily','comm_owner','audit','recon_notes'):
    try: print('  %-14s %s' % (t, c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0]))
    except Exception as e: print('  ', t, e)
EOF"""))
print("\n== 备份文件")
print(run("ls -lh /opt/meter-stg/data/meter.db.bak-* | tail -3"))
c.close()
