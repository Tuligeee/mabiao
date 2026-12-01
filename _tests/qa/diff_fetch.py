# -*- coding: utf-8 -*-
"""逐次 diff：一次 /api/fetch 之后，哪些单元变空壳、哪个卡头搬了家。"""
import os
import sqlite3
import sys

import requests

INST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inst2")
DB = os.path.join(INST, "data", "meter.db")
BASE = "http://127.0.0.1:8912"
H = {"Authorization": "Bearer hq"}


def snap(shop_id):
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    units = {r["id"]: dict(r) for r in c.execute(
        "SELECT id, name, machine_id, pos, active FROM units WHERE shop_id=?", (shop_id,))}
    comm = {r["comm_id"]: r["unit_id"] for r in c.execute(
        "SELECT m.comm_id, m.unit_id FROM comms m JOIN units u ON u.id=m.unit_id "
        "WHERE u.shop_id=?", (shop_id,))}
    c.close()
    return units, comm


def main():
    code = sys.argv[1] if len(sys.argv) > 1 else "ST10"
    day = sys.argv[2] if len(sys.argv) > 2 else "2026-11-26"
    shops = requests.get(BASE + "/api/bootstrap", headers=H, timeout=60).json()["shops"]
    sid = [s["id"] for s in shops if s["code"] == code][0]
    u0, c0 = snap(sid)
    for k in range(3):
        r = requests.post(BASE + "/api/fetch", headers=H,
                          json={"shop_id": sid, "day": day}, timeout=180)
        u1, c1 = snap(sid)
        new_units = [(i, u["name"]) for i, u in u1.items() if i not in u0]
        gone = [(i, u["name"]) for i, u in u0.items() if i not in u1]
        moved = [(cid, u0.get(c0.get(cid), {}).get("name"), u1.get(c1.get(cid), {}).get("name"))
                 for cid in c1 if c1.get(cid) != c0.get(cid)]
        emptied = [u["name"] for i, u in u1.items()
                   if i in u0 and c0.get("x") is None
                   and not any(v == i for v in c1.values())
                   and any(v == i for v in c0.values())]
        print("\n第%d次 fetch: %s" % (k + 1, r.status_code))
        print("  新增单元 %d: %s" % (len(new_units), new_units[:6]))
        print("  被删单元 %d: %s" % (len(gone), gone[:6]))
        print("  卡头搬家 %d: %s" % (len(moved), moved[:8]))
        print("  变空壳的单元 %d: %s" % (len(emptied), emptied[:8]))
        u0, c0 = u1, c1


if __name__ == "__main__":
    main()
