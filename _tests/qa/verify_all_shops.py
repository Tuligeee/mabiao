# -*- coding: utf-8 -*-
"""全店验收：每家店 fetch 两次，然后查「空壳 / 重复卡头 / P 位空缺」。

只打本机 8912（stg 库副本）。
"""
import collections
import os
import sqlite3
import sys

import requests

B = "http://127.0.0.1:8912"
H = {"Authorization": "Bearer hq"}
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inst2", "data", "meter.db")
DAY = "2026-11-26"


def counts(sid):
    c = sqlite3.connect(DB)
    q = lambda s, *a: c.execute(s, a).fetchone()[0]
    out = dict(
        units=q("SELECT COUNT(*) FROM units WHERE shop_id=?", sid),
        comms=q("SELECT COUNT(*) FROM comms WHERE unit_id IN (SELECT id FROM units WHERE shop_id=?)", sid),
        shells=q("""SELECT COUNT(*) FROM units u WHERE u.shop_id=? AND u.active=1
                     AND NOT EXISTS(SELECT 1 FROM comms m WHERE m.unit_id=u.id)
                     AND NOT EXISTS(SELECT 1 FROM readings r WHERE r.unit_id=u.id)""", sid),
        machines=q("SELECT COUNT(*) FROM machines WHERE shop_id=?", sid),
        junk=q("SELECT COUNT(*) FROM units WHERE shop_id=? AND name LIKE '~%'", sid),
    )
    c.close()
    return out


def main():
    shops = requests.get(B + "/api/bootstrap", headers=H, timeout=60).json()["shops"]
    bad = []
    for s in shops:
        if (s.get("provider") or "") == "manual":
            continue
        sid = s["id"]
        first = None
        for i in range(2):
            r = requests.post(B + "/api/fetch", headers=H,
                              json={"shop_id": sid, "day": DAY}, timeout=180)
            cn = counts(sid)
            if i == 0:
                first = cn
            elif cn != first:
                bad.append((s["code"], "两次 fetch 数量不一致", first, cn))
        # 核对页：重复卡头 / P 位空缺
        dup_all, blank = [], 0
        for kind in ("pusher", "pachinko"):
            d = requests.get(B + "/api/recon", headers=H,
                             params={"shop_id": sid, "day": DAY, "kind": kind}, timeout=120).json()
            rows = d.get("rows") or []
            cnt = collections.Counter(c for r in rows for c in (r.get("comms") or []))
            dup_all += [(kind, k) for k, v in cnt.items() if v > 1]
            blank += sum(1 for r in rows for p in (r.get("poss") or []) if not p)
        print("%-4s %-22s %s 重复卡头=%s P位空缺=%d"
              % (s["code"], s["name"][:22], first, dup_all or "无", blank))
        if dup_all or blank or first["shells"] or first["junk"]:
            bad.append((s["code"], first, dup_all[:4], blank))
    print("\n有问题的店:", len(bad))
    for b in bad:
        print("  ", b)


if __name__ == "__main__":
    main()
