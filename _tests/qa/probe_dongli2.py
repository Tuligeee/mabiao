# -*- coding: utf-8 -*-
"""只读：把所有含「动力火车」的店都查一遍，看哪家 11-30 有数据、卡头缺在哪。"""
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
CFG = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))

PY = '''
import sqlite3, json
db = sqlite3.connect("/opt/meter/data/meter.db")
db.row_factory = sqlite3.Row
rows = [dict(r) for r in db.execute(
    "SELECT DISTINCT s.id shop_id, s.name shop FROM units u JOIN shops s ON s.id=u.shop_id "
    "WHERE u.name LIKE '%动力火车%'")]
print(json.dumps(rows, ensure_ascii=False))
'''


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint():
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": "HQ01", "t": "hq", "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(CFG["host"], username="root", password=CFG["password"], timeout=25)
sftp = c.open_sftp()
with sftp.file("/tmp/_p6.py", "w") as f:
    f.write(PY)
sftp.close()
_i, o, e = c.exec_command("python3 /tmp/_p6.py", timeout=90)
shops = json.loads((o.read() + e.read()).decode("utf-8", "replace").strip())
c.close()
print("含动力火车的店:", [s["shop"] for s in shops])

H = {"Authorization": "Bearer " + mint()}
for s in shops:
    for kind in ("pusher", "pachinko"):
        r = requests.get(B + "/api/recon", headers=H,
                         params={"shop_id": s["shop_id"], "day": DAY, "kind": kind},
                         timeout=120).json()
        rows = [x for x in (r.get("rows") or []) if "动力火车" in (x.get("name") or "")]
        if not rows:
            continue
        print("\n== %s / %s" % (s["shop"], kind))
        for x in rows:
            if x.get("in_r") is None and x.get("head") is None:
                continue
            print("  %-14s comm=%-8s 卡头收币=%-8s 上币=%-8s 下分=%-7s 码表=%-8s 读数=%-10s 上次=%-10s 状态=%s"
                  % (x.get("name").replace("动力火车", "火"), ",".join(map(str, x.get("comms") or [])),
                     x.get("head"), x.get("up"), x.get("down"), x.get("meter"),
                     x.get("in_r"), x.get("prev_in"), x.get("status")))
