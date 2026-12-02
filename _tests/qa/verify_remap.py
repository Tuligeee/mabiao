# -*- coding: utf-8 -*-
"""改完复查：滁州 29/30 与余干 29 的核对结果。"""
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

CHECKS = [("慢车道-滁州金鹏玖玖店", "2026-11-29", "pusher"),
          ("慢车道-滁州金鹏玖玖店", "2026-11-30", "pusher"),
          ("慢车道-余干天虹店", "2026-11-29", "pusher")]

for name, day, kind in CHECKS:
    shop = next((s for s in b["shops"] if s["name"] == name), None)
    if not shop:
        print("没有这家店:", name)
        continue
    r = requests.get(B + "/api/recon", headers=H,
                     params={"shop_id": shop["id"], "day": day, "kind": kind}, timeout=120).json()
    s = r.get("summary") or {}
    print("\n== %s %s · %s" % (name, day, kind))
    print("   合计: ok=%s diff_ok=%s warn=%s unfilled=%s big=%s"
          % (s.get("ok"), s.get("diff_ok"), s.get("warn"), s.get("unfilled"), s.get("big")))
    bad = [x for x in (r.get("rows") or []) if (x.get("status") or "") == "码表比昨天小"]
    print("   码表比昨天小:", len(bad), "台")
    for x in (r.get("rows") or [])[:4]:
        print("   %-18s %-8s 卡头=%-8s 码表=%-8s 误差=%-8s 状态=%s"
              % (str(x.get("name"))[:18], ",".join(map(str, x.get("comms") or []))[:8],
                 x.get("head"), x.get("meter"), x.get("diff"), x.get("status")))
