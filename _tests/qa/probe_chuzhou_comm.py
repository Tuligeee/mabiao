# -*- coding: utf-8 -*-
"""只读排查：滁州店 11-30 为什么没有卡头收币。"""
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
SHOP_NAME = "慢车道-滁州金鹏玖玖店"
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
b = requests.get(B + "/api/bootstrap", headers=H, timeout=30).json()
shop = next((s for s in b["shops"] if s["name"] == SHOP_NAME), None)
print("门店:", shop["name"], shop["id"], "| 取数:", shop.get("provider"), "| 机台:", shop.get("units"))
b2 = requests.get(B + "/api/manage/shops", headers=H, timeout=30).json()
row = next((x for x in b2["rows"] if x["id"] == shop["id"]), {})
print("manage/shops 行:", {k: row.get(k) for k in ("name", "units", "provider")})

r = requests.get(B + "/api/recon", headers=H,
                 params={"shop_id": shop["id"], "day": DAY, "kind": "pusher"}, timeout=120).json()
s = r.get("summary") or {}
print("汇总:", json.dumps(s, ensure_ascii=False))
comm_ids = []
for x in (r.get("rows") or [])[:6]:
    print("  例:", x.get("name"), "| comms:", x.get("comms"),
          "| up:", x.get("up"), "| down:", x.get("down"),
          "| head:", x.get("head"), "| status:", x.get("status"))
    comm_ids += [str(c) for c in (x.get("comms") or [])]

# 只读 SQL
cfg = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                     encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)
sql = ("sqlite3 /opt/meter/data/meter.db \""
       "SELECT '--card_daily--';"
       "SELECT day, count(*), count(DISTINCT comm_id) FROM card_daily WHERE shop_id='%s' AND day>='2026-11-25' GROUP BY day;"
       "SELECT '--comms--';"
       "SELECT comm_id, console_no, unit_id FROM comms WHERE shop_id='%s' LIMIT 8;"
       "SELECT '--comm_own--';"
       "SELECT comm_id, unit_id, from_day, to_day FROM comm_own WHERE shop_id='%s' LIMIT 8;"
       "\"" % (shop["id"], shop["id"], shop["id"]))
_i, o, e = c.exec_command(sql, timeout=60)
print((o.read() + e.read()).decode("utf-8", "replace")[:1600])
c.close()
