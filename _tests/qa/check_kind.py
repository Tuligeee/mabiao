# -*- coding: utf-8 -*-
"""改名不能把弹珠机改成推币机：两个入口都要保住 kind。"""
import os
import sqlite3
import sys

import requests

B = "http://127.0.0.1:8912"
H = {"Authorization": "Bearer hq"}
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inst2", "data", "meter.db")
FAIL = []


def check(name, cond, extra=""):
    print(("  PASS " if cond else "  FAIL ") + name + (("  <- %s" % (extra,)) if extra and not cond else ""))
    if not cond:
        FAIL.append(name)


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def main():
    c = db()
    sid = c.execute("SELECT id FROM shops WHERE code='ST10'").fetchone()["id"]
    # 单码表位弹珠机
    u1 = c.execute("SELECT * FROM units WHERE shop_id=? AND kind='pachinko' "
                   "AND machine_id IS NOT NULL ORDER BY id LIMIT 1", (sid,)).fetchone()
    comm = [r["comm_id"] for r in c.execute("SELECT comm_id FROM comms WHERE unit_id=?",
                                            (u1["id"],))]
    c.close()

    print("\n[一] unit/save 改弹珠机名字")
    r = requests.post(B + "/api/manage/unit/save", headers=H,
                      json={"shop_id": sid, "id": u1["id"], "name": "塔兰-改名",
                            "comms": ",".join(comm), "shared": False}, timeout=60)
    print("  接口:", r.status_code, r.text[:120])
    c = db()
    kind = c.execute("SELECT kind FROM units WHERE id=?", (u1["id"],)).fetchone()["kind"]
    mkind = c.execute("SELECT kind FROM machines WHERE id=?",
                      (u1["machine_id"],)).fetchone()["kind"]
    c.close()
    check("unit/save 后码表位还是弹珠机", kind == "pachinko", kind)
    check("unit/save 后机台还是弹珠机", mkind == "pachinko", mkind)

    # 多码表位弹珠机（塔兰 16 台是各自一台，这里找一台机的 2+ 位）
    print("\n[二] machine/save 改多码表位弹珠机名字")
    c = db()
    row = c.execute("""SELECT machine_id, COUNT(*) n FROM units WHERE shop_id=? AND kind='pachinko'
                       AND machine_id IS NOT NULL GROUP BY machine_id ORDER BY n DESC LIMIT 1""",
                    (sid,)).fetchone()
    mid = row["machine_id"]
    units = list(c.execute("SELECT id FROM units WHERE machine_id=?", (mid,)))
    comms = [r["comm_id"] for u in units for r in
             c.execute("SELECT comm_id FROM comms WHERE unit_id=?", (u["id"],))]
    mname = c.execute("SELECT name FROM machines WHERE id=?", (mid,)).fetchone()["name"]
    c.close()
    print("  目标机台:", mname, "码表位", len(units))
    r = requests.post(B + "/api/manage/machine/save", headers=H,
                      json={"shop_id": sid, "ids": [u["id"] for u in units],
                            "name": "塔兰-改名2", "comms": ",".join(comms)}, timeout=60)
    print("  接口:", r.status_code, r.text[:120])
    c = db()
    mkind = c.execute("SELECT kind FROM machines WHERE id=?", (mid,)).fetchone()["kind"]
    uk = {r["kind"] for r in c.execute("SELECT kind FROM units WHERE machine_id=?", (mid,))}
    n = c.execute("SELECT COUNT(*) n FROM units WHERE machine_id=?", (mid,)).fetchone()["n"]
    c.close()
    check("machine/save 后机台还是弹珠机", mkind == "pachinko", mkind)
    check("machine/save 后码表位还是弹珠机", uk == {"pachinko"}, uk)
    check("码表位数量不变", n == len(units), (len(units), n))

    print("\n通过 %d / %d" % (5 - len(FAIL), 5))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
