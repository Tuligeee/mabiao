# -*- coding: utf-8 -*-
"""把凤凰城 / 法老也疯狂 各自 4 个码表位合并回「一块表」（它们本来就是共用的）。"""
import sys

import requests

sys.path.insert(0, r"_tests\qa")
from ui_sweep2 import mint  # noqa: E402

B = "https://mancado.cn/cwsj/meter-stg"
H = {"Authorization": "Bearer " + mint("HQ01")}

d = requests.get(B + "/api/bootstrap", headers=H, timeout=60).json()
sid = [s["id"] for s in d["shops"] if "鄂州" in s["name"]][0]
units = requests.get(B + "/api/units", headers=H, params={"shop_id": sid}, timeout=60).json()["units"]

for name in ("凤凰城", "法老也疯狂"):
    ids = [u["id"] for u in units
           if u["name"] == name or u["name"].startswith(name + " P")]
    print("%s 合并 %d 个码表位: %s" % (name, len(ids), ids))
    r = requests.post(B + "/api/manage/unit/merge", headers=H,
                      json={"shop_id": sid, "ids": ids, "name": name}, timeout=120)
    print("   ->", r.status_code, r.text[:160])

u2 = requests.get(B + "/api/units", headers=H, params={"shop_id": sid}, timeout=60).json()["units"]
for x in u2:
    if x["name"] in ("凤凰城", "法老也疯狂", "可乐风暴", "碧海传说"):
        print("  %-8s shared=%s comms=%s" % (x["name"], x.get("shared"),
                                             [c["comm_id"] for c in (x.get("comms") or [])]))

rec = requests.get(B + "/api/recon", headers=H,
                   params={"shop_id": sid, "day": "2026-11-26", "kind": "pusher"}, timeout=120).json()
print("\n核对页 %d 行" % len(rec.get("rows") or []))
for x in (rec.get("rows") or [])[:6]:
    print("  ", {k: x.get(k) for k in ("name", "comms", "poss", "card_in", "unit_in", "diff")})
