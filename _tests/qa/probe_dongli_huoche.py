# -*- coding: utf-8 -*-
"""只读：找「动力火车」是哪家店，把它那几个卡头的卡头/码表数据摊开。"""
import base64
import hashlib
import hmac
import json
import time

import paramiko
import requests

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
B = "https://mancado.cn/cwsj/meter"
DAY = "2026-11-30"


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint():
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": "HQ01", "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


H = {"Authorization": "Bearer " + mint()}

CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))
PY = '''
import sqlite3, json
db = sqlite3.connect("/opt/meter/data/meter.db")
db.row_factory = sqlite3.Row
rows = [dict(r) for r in db.execute(
    "SELECT u.id, u.name, s.id shop_id, s.name shop FROM units u JOIN shops s ON s.id=u.shop_id "
    "WHERE u.name LIKE '%动力火车%' LIMIT 12")]
print(json.dumps(rows, ensure_ascii=False))
'''
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_p5.py", "w") as f:
    f.write(PY)
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_p5.py", timeout=90)
raw = (o.read() + e.read()).decode("utf-8", "replace").strip()
c.close()
print("动力火车机台:", raw[:600])
try:
    units = json.loads(raw)
except Exception:
    raise SystemExit(0)
if not units:
    raise SystemExit(0)
SHOPS = sorted({(u["shop_id"], u["shop"]) for u in units})
shop_id, shop_name = SHOPS[0]

print("门店:", shop_name, shop_id)

for kind in ("pusher", "pachinko"):
    r = requests.get(B + "/api/recon", headers=H,
                     params={"shop_id": shop_id, "day": DAY, "kind": kind}, timeout=120).json()
    rows = [x for x in (r.get("rows") or []) if "动力火车" in (x.get("name") or "")]
    if not rows:
        continue
    print("---- kind:", kind, "共", len(rows), "行")
    for x in rows:
        print("  %-16s comms=%-16s 卡头收币=%-9s 上币=%-8s 下分=%-7s 码表=%-8s 读数=%-10s 上次=%-10s 状态=%s"
              % (x.get("name"), ",".join(x.get("comms") or []), x.get("head"), x.get("up"),
                 x.get("down"), x.get("meter"), x.get("in_r"), x.get("prev_in"), x.get("status")))
