# -*- coding: utf-8 -*-
"""查正式环境宝点登录是怎么保持的：定时刷新任务？账号？会话有效期？"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)


def run(cmd, t=60):
    _i, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace").strip()


print("== 定时器")
print(run("systemctl list-timers --all | grep -i 'meter\\|bd' | head -10"))
print("\n== bd_refresh 服务单元")
print(run("systemctl cat meter-bd-refresh.timer 2>/dev/null | head -20"))
print(run("systemctl cat meter-bd-refresh.service 2>/dev/null | head -20"))
print("\n== 最近一次刷新日志")
print(run("journalctl -u meter-bd-refresh -n 8 --no-pager 2>/dev/null | tail -8"))
print("\n== 宝点账号/会话")
print(run("ls -l /opt/taocan/.cache/baodian_account.json 2>/dev/null"))
print(run("""python3 - <<'EOF'
import json, time
try:
    d = json.load(open('/opt/taocan/.cache/baodian_account.json'))
    keys = [k for k in d.keys()]
    print("字段:", keys[:12])
    for k in ("userName", "username", "phone", "mobile", "exp", "token"):
        if k in d:
            v = str(d[k])
            print("  %-10s %s" % (k, v[:40] + ("..." if len(v) > 40 else "")))
    if "exp" in d:
        exp = d["exp"]
        if isinstance(exp, (int, float)):
            print("  过期时间:", time.strftime("%Y-%m-%d %H:%M", time.localtime(exp / 1000 if exp > 1e11 else exp)))
except Exception as e:
    print("读不到:", e)
EOF"""))
print("\n== 进程里的宝点账号来源")
print(run("grep -rn '17326228101\\|baodian_account' /opt/meter/*.py /opt/meter/bin/*.py 2>/dev/null | head -8"))
c.close()
