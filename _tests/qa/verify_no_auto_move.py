# -*- coding: utf-8 -*-
"""验证：取数（/api/fetch）前后，机台归属（unit_id / console_no）一个字节都不变。"""
import base64
import hashlib
import hmac
import json
import time

import paramiko
import requests

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
BASE = "https://mancado.cn/cwsj/meter-stg"
CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))
DAY = "2026-11-25"

SNAP_PY = '''
import sqlite3, json, sys
db = sqlite3.connect("/opt/meter-stg/data/meter.db")
db.row_factory = sqlite3.Row
rows = [dict(r) for r in db.execute("SELECT comm_id, unit_id, console_no FROM comms ORDER BY comm_id")]
print(json.dumps(rows))
'''


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint():
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": "HQ01", "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


def snap():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/_snap.py", "w") as f:
        f.write(SNAP_PY)
    sftp.close()
    _i, o, e = c.exec_command("python3 /tmp/_snap.py", timeout=60)
    out = (o.read() + e.read()).decode("utf-8", "replace").strip()
    c.close()
    return json.loads(out)


H = {"Authorization": "Bearer " + mint()}
b = requests.get(BASE + "/api/bootstrap", headers=H, timeout=30).json()
shop = next(s for s in b["shops"] if "鄂州" in s["name"])
print("测试门店:", shop["name"], "| 取数日:", DAY)

before = snap()
print("取数前 comms 条数:", len(before))

r = requests.post(BASE + "/api/fetch", headers=H,
                  json={"shop_id": shop["id"], "day": DAY}, timeout=180)
print("取数返回:", r.status_code, json.dumps(r.json(), ensure_ascii=False)[:200])

after = snap()
print("取数后 comms 条数:", len(after))

diff = [x for x, y in zip(before, after) if x != y]
print("归属变化的卡头数:", len(diff))
for d in diff[:5]:
    print("  变了:", d)
print("结论:", "✅ 归属没被取数改动" if not diff else "❌ 仍在自动改归属")
