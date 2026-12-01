# -*- coding: utf-8 -*-
"""改名验证：设置页改名不能变成两台机（本机 8912 实例，stg 库副本）。"""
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


def layout(code, mname):
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    sid = c.execute("SELECT id FROM shops WHERE code=?", (code,)).fetchone()["id"]
    m = c.execute("SELECT * FROM machines WHERE shop_id=? AND name=?", (sid, mname)).fetchone()
    if not m:
        c.close()
        return None
    out = {"machine": m["name"], "shared": m["shared"], "units": []}
    for u in c.execute("SELECT id,name,pos,active,code FROM units WHERE machine_id=? ORDER BY pos,id",
                       (m["id"],)):
        cs = [(r["comm_id"], r["console_no"]) for r in
              c.execute("SELECT comm_id,console_no FROM comms WHERE unit_id=?", (u["id"],))]
        out["units"].append({"id": u["id"], "name": u["name"], "pos": u["pos"],
                             "active": u["active"], "code": u["code"], "comms": cs})
    out["machines"] = c.execute("SELECT COUNT(*) n FROM machines WHERE shop_id=?", (sid,)).fetchone()["n"]
    out["units_total"] = c.execute("SELECT COUNT(*) n FROM units WHERE shop_id=?", (sid,)).fetchone()["n"]
    c.close()
    return out


def save_unit(code, uid, name, comms, shared=True, kind="pusher"):
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    sid = c.execute("SELECT id FROM shops WHERE code=?", (code,)).fetchone()["id"]
    c.close()
    r = requests.post(B + "/api/manage/unit/save", headers=H,
                      json={"shop_id": sid, "id": uid, "name": name,
                            "comms": ",".join(comms), "shared": shared, "kind": kind},
                      timeout=60)
    return r.status_code, r.text[:200]


def main():
    # ① 一机四表（可乐风暴）：改名后仍是 4 个码表位
    before = layout("ST10", "可乐风暴")
    print("\n[一] 可乐风暴 改名前后（4 块独立码表）")
    print("  改前:", [(u["name"], u["pos"], u["comms"]) for u in before["units"]])
    st, txt = save_unit("ST10", before["units"][0]["id"], "可乐风暴-改名",
                        [c[0] for u in before["units"] for c in u["comms"]])
    print("  接口:", st, txt)
    after = layout("ST10", "可乐风暴-改名")
    print("  改后:", [(u["name"], u["pos"], u["comms"]) for u in after["units"]] if after else None)
    check("改名后机台还在（不新建第二台）", after is not None and after["machines"] == before["machines"],
          after and after["machines"])
    check("码表位数量不变（4 块）", after and len(after["units"]) == 4, after and len(after["units"]))
    check("每个码表位仍挂自己的卡头", after and sorted(len(u["comms"]) for u in after["units"]) == [1, 1, 1, 1],
          after and [len(u["comms"]) for u in after["units"]])
    check("P 位没乱（1..4）", after and sorted(u["pos"] for u in after["units"]) == [1, 2, 3, 4],
          after and [u["pos"] for u in after["units"]])
    check("编号（二维码）不变", after and [u["code"] for u in sorted(after["units"], key=lambda x: x["id"])]
          == [u["code"] for u in sorted(before["units"], key=lambda x: x["id"])])
    check("单元总数不变", after["units_total"] == before["units_total"],
          (before["units_total"], after["units_total"]))

    # ② 共用一块表（凤凰城）：改名后仍是 1 个码表位装 4 个卡头
    before = layout("ST10", "凤凰城")
    print("\n[二] 凤凰城 改名前后（4 个卡头共用 1 块表）")
    print("  改前:", [(u["name"], u["pos"], len(u["comms"])) for u in before["units"]])
    st, txt = save_unit("ST10", before["units"][0]["id"], "凤凰城-改名",
                        [c[0] for u in before["units"] for c in u["comms"]])
    print("  接口:", st, txt)
    after = layout("ST10", "凤凰城-改名")
    print("  改后:", [(u["name"], u["pos"], len(u["comms"])) for u in after["units"]] if after else None)
    check("共用码表改名后仍是 1 块表", after and len(after["units"]) == 1, after and len(after["units"]))
    check("4 个卡头都还在", after and len(after["units"][0]["comms"]) == 4,
          after and after["units"][0]["comms"])

    # ③ 改名后再取数一次：不回到旧名字、不多出机台
    import requests as rq
    m0 = after["machines"]
    t0 = after["units_total"]
    print("\n[三] 再跑一次全店 fetch，确认没被同步改回去")
    bs = requests.get(B + "/api/bootstrap", headers=H, timeout=60).json()
    sid = [s["id"] for s in bs["shops"] if s["code"] == "ST10"][0]
    rq.post(B + "/api/fetch", headers=H, json={"shop_id": sid, "day": "2026-11-26"}, timeout=180)
    after2 = layout("ST10", "凤凰城-改名")
    check("取数后名字没被改回去", after2 is not None, after2)
    check("取数后机台数不变", after2 and after2["machines"] == m0, after2 and after2["machines"])

    # ④ 设置页对「多码表位机台」走的是 machine/save（g.units.length>1），也要能改名
    before = layout("ST10", "碧海传说")
    print("\n[四] 碧海传说（4 块表）走 /api/manage/machine/save 改名")
    print("  改前:", [(u["name"], u["pos"], u["comms"]) for u in before["units"]])
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    sid = c.execute("SELECT id FROM shops WHERE code='ST10'").fetchone()["id"]
    c.close()
    r = requests.post(B + "/api/manage/machine/save", headers=H,
                      json={"shop_id": sid, "ids": [u["id"] for u in before["units"]],
                            "name": "碧海传说-改名",
                            "comms": ",".join(x[0] for u in before["units"] for x in u["comms"]),
                            "shared": True, "kind": "pusher"}, timeout=60)
    print("  接口:", r.status_code, r.text[:160])
    after = layout("ST10", "碧海传说-改名")
    print("  改后:", [(u["name"], u["pos"], u["comms"]) for u in after["units"]] if after else None)
    check("machine/save 改名不新建机台", after is not None and after["machines"] == before["machines"],
          after and after["machines"])
    check("machine/save 改名码表位数量不变", after and len(after["units"]) == 4,
          after and len(after["units"]))
    check("machine/save 改名 P 位 1..4", after and sorted(u["pos"] for u in after["units"]) == [1, 2, 3, 4],
          after and [u["pos"] for u in after["units"]])
    check("machine/save 改名编号不变",
          after and [u["code"] for u in sorted(after["units"], key=lambda x: x["id"])]
          == [u["code"] for u in sorted(before["units"], key=lambda x: x["id"])])
    print("\n通过 %d / %d" % (16 - len(FAIL), 16))
    if FAIL:
        print("失败:", FAIL)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())



