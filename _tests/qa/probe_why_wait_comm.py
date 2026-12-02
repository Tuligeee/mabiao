# -*- coding: utf-8 -*-
"""只读：看看「已填 · 等卡头」的店，卡头数据到底缺在哪。"""
import base64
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
for name in ("夹机同学-武汉新荣天街店", "纯玩世界鄂州吾悦店"):
    shop = [s for s in b["shops"] if s["name"] == name][0]
    for kind in ("pusher", "pachinko"):
        r = requests.get(B + "/api/recon", headers=H,
                         params={"shop_id": shop["id"], "day": "2026-11-30", "kind": kind},
                         timeout=120).json()
        s = r.get("summary") or {}
        if not s.get("total"):
            continue
        rows = r.get("rows") or []
        with_meter = [x for x in rows if x.get("meter") is not None or x.get("in_r") is not None]
        with_up = [x for x in rows if x.get("up") is not None]
        print("%s | %s | 共 %s 台，有读数 %s 台，有卡头上币 %s 台"
              % (name, kind, s.get("total"), len(with_meter), len(with_up)))
        for x in with_meter[:3]:
            print("   例: %s | 读数 in_r=%s out_r=%s | 上币 up=%s | 下分 down=%s | 状态=%s"
                  % (x.get("name"), x.get("in_r"), x.get("out_r"), x.get("up"),
                     x.get("down"), x.get("status")))
