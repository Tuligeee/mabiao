# -*- coding: utf-8 -*-
"""查鲸舰 401：登录链、token 缓存、门店 token 分别什么状态。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys, json, traceback
sys.path.insert(0, "/opt/meter-stg")
import jingjian as J

print("== 缓存文件")
try:
    d = J._load()
    for k, v in (d or {}).items():
        s = str(v)
        print("   %-28s %s" % (k, (s[:60] + "...") if len(s) > 60 else s))
except Exception as e:
    print("   读取失败:", e)

base = "http://23738.jjtx.jingjianx.vip"
print("\n== 直接取 token（浏阳天虹 23738）")
try:
    t = J.token(base, "23738", "")
    print("   token:", (t[:40] + "...") if t else t)
except Exception as e:
    print("   失败:", type(e).__name__, e)

print("\n== 拿 machines")
try:
    r = J._request(base, "GET", "/device/manager/machine/getmachines?page=0&limit=5", None, J.token(base, "23738", ""))
    print("   ok, keys:", list(r)[:6] if isinstance(r, dict) else type(r))
except Exception as e:
    print("   失败:", type(e).__name__, e)
'''
_i, o, e = c.exec_command("cd /opt/meter-stg && python3 - <<'EOF'\n%s\nEOF" % script, timeout=180)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
