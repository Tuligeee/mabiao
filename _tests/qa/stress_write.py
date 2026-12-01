# -*- coding: utf-8 -*-
"""并发写压力：多线程同时提交读数 / 改机台 / 取数，统计 500 与 database is locked。"""
import collections
import sys
import threading
import time

import requests

import os
BASE = os.environ.get("STRESS_BASE") or "http://127.0.0.1:8911"
H = {"Authorization": "Bearer hq"}

bs = requests.get(BASE + "/api/bootstrap", headers=H, timeout=60).json()
shop = [s for s in bs["shops"] if s.get("units") or True][0]
sid = shop["id"]
rows = requests.get(BASE + "/api/entry", headers=H,
                    params={"shop_id": sid, "day": "2026-11-26", "kind": "pusher"},
                    timeout=60).json()["rows"]
units = [r["unit_id"] for r in rows][:12]
print("门店:", shop["name"], "机台位:", len(units))

STAT = collections.Counter()
ERR = []
lock = threading.Lock()


def one(i: int):
    u = units[i % len(units)]
    bodies = [
        ("/api/entry", {"shop_id": sid, "day": "2026-11-26",
                        "items": [{"unit_id": u, "in_r": 1000 + i, "out_r": 900 + i}]}),
        ("/api/units", {"shop_id": sid, "unit_id": u, "hide": False}),
        ("/api/units", {"shop_id": sid, "unit_id": u, "shared": i % 2 == 0}),
    ]
    for path, body in bodies:
        try:
            r = requests.post(BASE + path, headers=H, json=body, timeout=60)
            with lock:
                STAT["%s %s" % (path, r.status_code)] += 1
                if r.status_code >= 500:
                    ERR.append((path, r.status_code, r.text[:120]))
        except Exception as e:                     # noqa: BLE001
            with lock:
                STAT["exception"] += 1
                ERR.append((path, "exc", str(e)[:120]))


def main(n_threads=8, rounds=12):
    t0 = time.time()
    ths = [threading.Thread(target=lambda k=k: [one(k * rounds + j) for j in range(rounds)])
           for k in range(n_threads)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    dt = time.time() - t0
    total = sum(v for k, v in STAT.items() if k.startswith("/"))
    bad = sum(v for k, v in STAT.items() if k.endswith("500") or k == "exception")
    print("共 %d 次写，用时 %.1fs，%.1f 次/秒" % (total, dt, total / max(dt, .01)))
    for k in sorted(STAT):
        print("   ", k, STAT[k])
    print("失败:", bad)
    for e in ERR[:6]:
        print("   ", e)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
