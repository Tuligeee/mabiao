# -*- coding: utf-8 -*-
"""看 bd-refresh 定时任务做了什么、最近结果，以及正式进程现在能不能直接调宝点。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)


def run(cmd, t=120):
    _i, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace").strip()


print("== 定时器定义")
print(run("systemctl cat bd-refresh.timer 2>/dev/null"))
print("\n== 服务定义")
print(run("systemctl cat bd-refresh.service 2>/dev/null"))
print("\n== 最近一次运行")
print(run("systemctl status bd-refresh.service --no-pager 2>&1 | tail -12"))
print("\n== 日志")
print(run("journalctl -u bd-refresh -n 12 --no-pager 2>&1 | tail -12"))
print("\n== 现在直接用账号登录宝点（验证是否自动）")
print(run("""cd /opt/meter && python3 - <<'EOF'
import baodian_login as L
print("凭据文件:", L.CRED_FILE)
try:
    s = L.login()
    print("登录成功，返回类型:", type(s).__name__)
    for k in ("token", "userId", "customerId"):
        if isinstance(s, dict) and s.get(k):
            print("  %s = %s..." % (k, str(s[k])[:24]))
except Exception as e:
    print("登录失败:", type(e).__name__, str(e)[:200])
EOF"""))
c.close()
