# -*- coding: utf-8 -*-
"""只读：正式库里哪家店哪天真的有已填读数（用来说明概览修好后的样子）。"""
import base64
import datetime
import hashlib
import hmac
import json
import time

import requests

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
B = "https://mancado.cn/cwsj/meter"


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
today = b.get("today") or "2026-12-01"
print("今天:", today, "| 可填:", b.get("edit_day"))

base = datetime.date.fromisoformat(today)
found = 0
for shop in b["shops"]:
    for i in range(0, 3):
        d = (base - datetime.timedelta(days=i)).isoformat()
        tot = unf = 0
        for kind in ("pusher", "pachinko"):
            r = requests.get(B + "/api/recon", headers=H,
                             params={"shop_id": shop["id"], "day": d, "kind": kind},
                             timeout=60).json()
            s = r.get("summary") or {}
            tot += s.get("total", 0)
            unf += s.get("unfilled", 0)
        if tot and unf < tot:
            print("  %s %s: 共 %d 台，未填 %d 台 → 已填 %d 台"
                  % (shop["name"], d, tot, unf, tot - unf))
            found += 1
            if found >= 8:
                break
    if found >= 8:
        break
if not found:
    print("  近三天没有已填读数的店（大家都在等填）")
