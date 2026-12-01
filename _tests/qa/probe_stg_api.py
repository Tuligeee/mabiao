# -*- coding: utf-8 -*-
"""对 stg 线上环境做接口探针：造 cwsj token → 打码表接口。"""
import base64
import hashlib
import hmac
import json
import sys
import time
import urllib.parse

import requests

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")
BASE = "https://mancado.cn/cwsj/meter-stg"


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def token(uid="HQ01", t="hq", exp_h=2):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": t, "exp": int(time.time()) + exp_h * 3600},
                       separators=(",", ":")).encode())
    msg = h + b"." + p
    return (msg + b"." + b64(hmac.new(SECRET.encode(), msg, hashlib.sha256).digest())).decode()


def get(path, tok, **qs):
    url = BASE + path
    if qs:
        url += "?" + urllib.parse.urlencode(qs)
    r = requests.get(url, headers={"Authorization": "Bearer " + tok}, timeout=60)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text[:300]


if __name__ == "__main__":
    tok = token()
    print("token len", len(tok))
    code, me = get("/api/me", tok)
    print("me", code, json.dumps(me, ensure_ascii=False)[:600])
    code, bs = get("/api/bootstrap", tok)
    print("bootstrap", code, list(bs)[:10] if isinstance(bs, dict) else str(bs)[:200])
    if isinstance(bs, dict):
        shops = bs.get("shops") or []
        print("shops", len(shops))
        for s in shops[:5]:
            print("  ", json.dumps(s, ensure_ascii=False)[:200])
        print("me in bootstrap", json.dumps(bs.get("me"), ensure_ascii=False)[:300])
        if shops:
            sid = shops[0].get("id")
            for p in ("/api/entry", "/api/recon", "/api/overview"):
                qs = {"shop_id": sid} if p != "/api/overview" else {}
                c2, d2 = get(p, tok, **qs)
                n = len(d2.get("rows") or []) if isinstance(d2, dict) else "-"
                print(p, c2, "rows=", n, "keys=", list(d2)[:12] if isinstance(d2, dict) else str(d2)[:120])
