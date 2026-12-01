# -*- coding: utf-8 -*-
"""看 baodian_login 的接口 + 正式会话文件的有效期 + 实际能不能取数。"""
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


print("== baodian_login 对外函数")
print(run("grep -n '^def \\|^class ' /opt/meter/baodian_login.py | head -20"))
print("\n== 会话文件")
print(run("ls -l /opt/taocan/.cache/session.json 2>/dev/null; "
          "python3 -c \"import json,time;d=json.load(open('/opt/taocan/.cache/session.json'));"
          "exp=d.get('exp') or 0;print('exp:',time.strftime('%Y-%m-%d %H:%M',time.localtime(exp/1000 if exp>1e11 else exp)) if exp else '无')\" 2>&1"))
print("\n== 刷新日志尾部")
print(run("tail -6 /opt/meter/logs/bd_refresh.log 2>/dev/null; tail -4 /opt/meter/logs/bd_refresh.err.log 2>/dev/null"))
print("\n== 实测：正式进程能不能取到某家店的宝点数据")
print(run("""cd /opt/meter && python3 - <<'EOF'
import server as S
c = S.conn()
row = c.execute("SELECT id,name FROM shops WHERE COALESCE(provider,'baodian')='baodian' LIMIT 1").fetchone()
print("测试门店:", row["name"])
try:
    bd = S.baodian(row["id"])
    devs = S.bd_device_list(row["id"])
    print("取数成功：机台", len(devs), "台")
except Exception as e:
    print("取数失败:", type(e).__name__, str(e)[:200])
EOF"""))
c.close()
