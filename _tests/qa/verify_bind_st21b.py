# -*- coding: utf-8 -*-
"""用 ST21 身份验证绑定 + 看 ST20/ST21 的任务平台记录。"""
import base64
import hashlib
import hmac
import io
import json
import time

import paramiko
import requests

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid, kind="store"):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": kind, "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


for env, base in (("正式", "https://mancado.cn/cwsj/meter"),
                  ("测试", "https://mancado.cn/cwsj/meter-stg")):
    r = requests.get(base + "/api/me", headers={"Authorization": "Bearer " + mint("ST21")},
                     timeout=30)
    try:
        j = r.json()
        print("%s ST21 -> type=%s name=%s bound=%s shop=%s"
              % (env, j.get("type"), j.get("name"), j.get("bound"),
                 (j.get("shop") or {}).get("name")))
    except Exception:
        print(env, "ST21", r.status_code, r.text[:120])

# 任务平台里的 ST20 / ST21
cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)
script = r'''
import sqlite3, json
c = sqlite3.connect('/opt/cwsj/data/cwsj.db'); c.row_factory = sqlite3.Row
for r in c.execute("SELECT id,name,city,payload_json FROM stores WHERE id IN ('ST20','ST21')"):
    p = json.loads(r["payload_json"] or "{}")
    print(r["id"], r["name"], "|", r["city"], "| brand=", p.get("brand"))
'''
_i, o, e = c.exec_command("python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=60)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
