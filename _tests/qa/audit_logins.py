# -*- coding: utf-8 -*-
"""盘点服务器上所有系统的登录态：谁在自动续、谁是死 cookie。"""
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


print("== 定时器（systemd）")
print(run("systemctl list-timers --all --no-pager | head -12"))
print("\n== cron")
print(run("crontab -l 2>/dev/null | grep -v '^#' | head -12; ls /etc/cron.d 2>/dev/null"))
print("\n== 各系统凭据缓存")
print(run("ls -l /opt/*/.cache/ 2>/dev/null | head -40"))
print("\n== 会话有效期")
print(run("""python3 - <<'EOF'
import json, os, time
for p in ("/opt/taocan/.cache/session.json", "/opt/taocan/.cache/jingjian.json",
          "/opt/taocan/.cache/baodian_account.json"):
    if not os.path.exists(p):
        continue
    try:
        d = json.load(open(p))
    except Exception as e:
        print(p, "读不了", e); continue
    keys = list(d.keys())[:8]
    info = ""
    for k in ("exp", "saved_at", "exp_text"):
        if k in d:
            v = d[k]
            if k == "saved_at":
                v = time.strftime("%Y-%m-%d %H:%M", time.localtime(v))
            elif k == "exp" and isinstance(v, (int, float)) and v:
                v = time.strftime("%Y-%m-%d %H:%M", time.localtime(v / 1000 if v > 1e11 else v))
            info += " %s=%s" % (k, v)
    print("%-46s keys=%s%s" % (p, keys, info))
    if "tokens" in d:
        for shop, t in list(d["tokens"].items())[:6]:
            sa = t.get("saved_at") or 0
            print("    门店 %-8s token@%s base=%s" % (shop, time.strftime("%m-%d %H:%M", time.localtime(sa)), t.get("base")))
EOF"""))
c.close()
