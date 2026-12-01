# -*- coding: utf-8 -*-
"""混合压力：一边连续提交读数，一边连续拉核对页（旧代码最容易在这里报 locked）。"""
import collections
import os
import sys
import threading
import time

import requests

BASE = os.environ.get("STRESS_BASE") or "http://127.0.0.1:8911"
H = {"Authorization": "Bearer hq"}
bs = requests.get(BASE + "/api/bootstrap", headers=H, timeout=60).json()
shop = max(bs["shops"], key=lambda s: s.get("units") or 0)
sid = shop["id"]
rows = requests.get(BASE + "/api/entry", headers=H,
                    params={"shop_id": sid, "day": "2026-11-26", "kind": "pusher"},
                    timeout=60).json()["rows"]
units = [r["unit_id"] for r in rows]
print("门店:", shop["name"], "码表位:", len(units))

STAT = collections.Counter()
ERR = []
lk = threading.Lock()
STOP = time.time() + float(os.environ.get("STRESS_SECS") or 12)


def writer(k):
    i = 0
    while time.time() < STOP:
        u = units[(k * 7 + i) % len(units)]
        try:
            r = requests.post(BASE + "/api/entry", headers=H, timeout=60,
                              json={"shop_id": sid, "day": "2026-11-26",
                                    "items": [{"unit_id": u, "in_r": 5000 + i,
                                               "out_r": 4000 + i}]})
            key = "write %d" % r.status_code
            if r.status_code >= 500:
                ERR.append(("entry", r.text[:80]))
        except Exception as e:                    # noqa: BLE001
            key = "write exc"
            ERR.append(("entry", str(e)[:80]))
        with lk:
            STAT[key] += 1
        i += 1


def reader():
    while time.time() < STOP:
        try:
            r = requests.get(BASE + "/api/recon", headers=H, timeout=60,
                             params={"shop_id": sid, "day": "2026-11-26", "kind": "pusher"})
            key = "read %d" % r.status_code
            if r.status_code >= 500:
                ERR.append(("recon", r.text[:80]))
        except Exception as e:                    # noqa: BLE001
            key = "read exc"
            ERR.append(("recon", str(e)[:80]))
        with lk:
            STAT[key] += 1


def main(nw=6, nr=6):
    ths = [threading.Thread(target=writer, args=(k,)) for k in range(nw)]
    ths += [threading.Thread(target=reader) for _ in range(nr)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    for k in sorted(STAT):
        print("   ", k, STAT[k])
    bad = sum(v for k, v in STAT.items() if k.endswith("500") or k.endswith("exc"))
    print("失败:", bad)
    for e in ERR[:5]:
        print("   ", e)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
