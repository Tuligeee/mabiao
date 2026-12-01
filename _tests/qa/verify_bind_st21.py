# -*- coding: utf-8 -*-
"""确认 ST20/ST21 是什么店，并用 ST21 的身份调 /api/me 验证绑定。"""
import base64
import hashlib
import hmac
import json
import time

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
    for uid in ("ST21",):
        r = requests.get(base + "/api/me", headers={"Authorization": "Bearer " + mint(uid)},
                         timeout=30)
        try:
            j = r.json()
        except Exception:
            print(env, uid, r.status_code, r.text[:120])
            continue
        print("%s %s -> type=%s name=%s bound=%s shop=%s"
              % (env, uid, j.get("type"), j.get("name"), j.get("bound"),
                 (j.get("shop") or {}).get("name")))
