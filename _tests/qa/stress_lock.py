# -*- coding: utf-8 -*-
"""复现 database is locked：有人占着写锁 3 秒，同时店长提交读数。

修前：请求立即 500 database is locked
修后：请求排队等锁，几秒内全部 200
"""
import os
import sqlite3
import sys
import threading
import time

import requests

BASE = os.environ.get("STRESS_BASE") or "http://127.0.0.1:8911"
DB = os.environ.get("HOLD_DB") or r"_tests\qa\inst2\data\meter.db"
H = {"Authorization": "Bearer hq"}

bs = requests.get(BASE + "/api/bootstrap", headers=H, timeout=60).json()
shop = max(bs["shops"], key=lambda s: s.get("units") or 0)
sid = shop["id"]
rows = requests.get(BASE + "/api/entry", headers=H,
                    params={"shop_id": sid, "day": "2026-11-26", "kind": "pusher"},
                    timeout=60).json()["rows"]
u = rows[0]["unit_id"]

out = []


def holder(secs=3.0):
    c = sqlite3.connect(DB, timeout=30)
    c.execute("BEGIN IMMEDIATE")
    c.execute("UPDATE units SET sort=sort WHERE id=?", (u,))
    time.sleep(secs)
    c.commit()
    c.close()


def submitter(i):
    t0 = time.time()
    try:
        r = requests.post(BASE + "/api/entry", headers=H, timeout=60,
                          json={"shop_id": sid, "day": "2026-11-26",
                                "items": [{"unit_id": u, "in_r": 7000 + i, "out_r": 6000 + i}]})
        out.append((r.status_code, round(time.time() - t0, 1), (r.text or "")[:60]))
    except Exception as e:                       # noqa: BLE001
        out.append(("exc", round(time.time() - t0, 1), str(e)[:60]))


print("库:", DB, "| 接口:", BASE)
th = threading.Thread(target=holder)
th.start()
time.sleep(0.4)
ts = [threading.Thread(target=submitter, args=(i,)) for i in range(5)]
for t in ts:
    t.start()
for t in ts:
    t.join()
th.join()
print("提交结果（状态, 秒, 报错）：")
for x in out:
    print("   ", x)
bad = sum(1 for x in out if x[0] != 200)
print("失败:", bad)
sys.exit(0 if bad == 0 else 1)
