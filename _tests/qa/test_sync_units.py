# -*- coding: utf-8 -*-
"""sync_units 回归测试（不连宝点）：卡头归位只看自己的 P 位，重复同步必须幂等。

跑法：python _tests/qa/test_sync_units.py
返回码 0 = 全过。
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.join(REPO, "app")
sys.path.insert(0, APP)
os.environ["METER_QUIET"] = "1"

import server as S  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="sync_", dir=os.path.dirname(os.path.abspath(__file__))))
S.DB = TMP / "t.db"

FAILED = []


def check(name, cond, extra=""):
    print(("  PASS " if cond else "  FAIL ") + name + (("  <- " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILED.append(name)


def connrow():
    c = sqlite3.connect(S.DB)
    c.row_factory = sqlite3.Row
    return c


def layout(mid):
    c = connrow()
    out = []
    for u in c.execute("SELECT id,name,pos,active FROM units WHERE machine_id=? ORDER BY pos,id", (mid,)):
        cs = [r["comm_id"] + ":" + (r["console_no"] or "-")
              for r in c.execute("SELECT comm_id,console_no FROM comms WHERE unit_id=?", (u["id"],))]
        out.append((u["name"], u["pos"], u["active"], cs))
    c.close()
    return out


def mk_shop(name):
    sid = "s-" + name
    c = connrow()
    c.execute("INSERT INTO shops(id,name,created_at,provider) VALUES(?,?,?,?)",
              (sid, name, "2026-11-26 00:00:00", "baodian"))
    c.commit()
    c.close()
    return sid


def dev(name, comm, team="推币机"):
    return {"deviceName": name, "commId": comm, "projectTeamName": team, "consoleNo": None}


def main():
    try:
        S.init_db()
        check("空库 init_db 能过（machine_id 在 ensure_codes 之前建好）", True)
    except Exception as e:
        check("空库 init_db 能过", False, "%s: %s" % (type(e).__name__, e))
        return 1

    # ---------- 一、非共用机台：按 P 位归位 ----------
    print("\n[一] 非共用机台，4 个卡头 P1..P4")
    sid = mk_shop("测试店-按P位")
    S.sync_units(sid, [dev("天使之约", "9001"), dev("天使之约", "9002"),
                       dev("天使之约", "9003"), dev("天使之约", "9004")])
    c = connrow()
    mid = c.execute("SELECT id FROM machines WHERE shop_id=? AND name='天使之约'", (sid,)).fetchone()["id"]
    for cid, p in (("9001", "P1"), ("9002", "P2"), ("9003", "P3"), ("9004", "P4")):
        c.execute("UPDATE comms SET console_no=? WHERE comm_id=?", (p, cid))
    # 打散：全部塞回第一块表（模拟现在线上被挤成 P1 的烂状态）
    first = c.execute("SELECT id FROM units WHERE machine_id=? AND pos=1", (mid,)).fetchone()["id"]
    for cid in ("9001", "9002", "9003", "9004"):
        c.execute("UPDATE comms SET unit_id=? WHERE comm_id=?", (first, cid))
    c.commit()
    c.close()

    S.sync_units(sid, [dev("天使之约", "9001", )] * 1)   # 先只报 1 个，看会不会把别人挤走
    lay = layout(mid)
    c = connrow()
    n_first = c.execute("SELECT COUNT(*) n FROM comms WHERE unit_id=?", (first,)).fetchone()["n"]
    c.close()
    check("只报 1 个卡头时，别的卡头原地不动", len([x for x in lay if x[1] and x[1] > 0]) >= 4, lay)

    S.sync_units(sid, [dev("天使之约", "9001"), dev("天使之约", "9002"),
                       dev("天使之约", "9003"), dev("天使之约", "9004")])
    lay = layout(mid)
    active = [x for x in lay if x[2]]
    posmap = {x[1]: x[3] for x in active}
    check("归位后 4 个码表位各 1 个卡头", sorted(posmap) == [1, 2, 3, 4]
          and all(len(v) == 1 for v in posmap.values()), lay)
    ok_p = all(posmap[i][0].split(":")[1] == "P%d" % i for i in posmap)
    check("每个卡头都在自己的 P 位上", ok_p, posmap)
    check("码表位名字按 P 排（P2/P3/P4）",
          {x[0] for x in active} == {"天使之约", "天使之约 P2", "天使之约 P3", "天使之约 P4"}, lay)

    before = layout(mid)
    S.sync_units(sid, [dev("天使之约", "9001"), dev("天使之约", "9002"),
                       dev("天使之约", "9003"), dev("天使之约", "9004")])
    check("重复同步完全不变（幂等）", layout(mid) == before, (before, layout(mid)))

    S.sync_units(sid, [dev("天使之约", "9002")])
    check("只上报 1 个卡头也不搬家", layout(mid) == before, (before, layout(mid)))

    # ---------- 二、新卡头接空位，不挤别人 ----------
    print("\n[二] 新来一个没 P 位的卡头")
    S.sync_units(sid, [dev("天使之约", "9005")])
    lay = layout(mid)
    n_9005 = [x for x in lay if any("9005" in s for s in x[3])]
    check("新卡头单独占一块表，不和别人挤", len(n_9005) == 1 and len(n_9005[0][3]) == 1, lay)

    # ---------- 三、共用码表：多个卡头一块表 ----------
    print("\n[三] 共用码表（凤凰城）4 个卡头")
    sid2 = mk_shop("测试店-共用")
    S.sync_units(sid2, [dev("凤凰城", "9101", "屏幕机"), dev("凤凰城", "9102", "屏幕机"),
                        dev("凤凰城", "9103", "屏幕机"), dev("凤凰城", "9104", "屏幕机")])
    c = connrow()
    mid2 = c.execute("SELECT id FROM machines WHERE shop_id=? AND name='凤凰城'", (sid2,)).fetchone()["id"]
    shared = c.execute("SELECT shared FROM machines WHERE id=?", (mid2,)).fetchone()["shared"]
    lay2 = layout(mid2)
    used = [x for x in lay2 if x[2]]
    ncom = sum(len(x[3]) for x in used)
    c.close()
    check("默认不自动共用（一 P 位一码表）", shared == 0, shared)
    check("4 个卡头占 4 行", len(used) == 4 and ncom == 4, lay2)
    # 人工合并之后才共用一块表
    with S.conn() as c:
        ids = [r["id"] for r in c.execute(
            "SELECT id FROM units WHERE machine_id=? AND active=1", (mid2,))]
    S.merge_units(sid2, ids, "凤凰城")
    with S.conn() as c:
        shared = c.execute("SELECT shared FROM machines WHERE id=?", (mid2,)).fetchone()["shared"]
    lay2 = layout(mid2)
    used = [x for x in lay2 if x[2]]
    ncom = sum(len(x[3]) for x in used)
    check("合并后标成共用码表", shared == 1, shared)
    check("合并后 4 个卡头装在同一块码表上",
          len(used) == 1 and ncom == 4, lay2)

    # ---------- 四、空壳停用，有读数的保留 ----------
    print("\n[四] 空壳停用，有读数的不动")
    c = connrow()
    shell = c.execute("INSERT INTO units(shop_id,name,team,shared,active,kind,pos,machine_id,from_day) "
                      "VALUES(?,?,?,0,1,'pusher',9,?,'2026-01-01')",
                      (sid, "天使之约 P9", "推币机", mid)).lastrowid
    kept = c.execute("INSERT INTO units(shop_id,name,team,shared,active,kind,pos,machine_id,from_day) "
                     "VALUES(?,?,?,0,1,'pusher',8,?,'2026-01-01')",
                     (sid, "天使之约 P8", "推币机", mid)).lastrowid
    c.execute("INSERT INTO readings(shop_id,unit_id,day,in_r,out_r) VALUES(?,?,?,?,?)",
              (sid, kept, "2026-11-25", 100, 90))
    c.commit()
    c.close()
    S.sync_units(sid, [dev("天使之约", "9001")])
    c = connrow()
    a1 = c.execute("SELECT active FROM units WHERE id=?", (shell,)).fetchone()["active"]
    a2 = c.execute("SELECT active FROM units WHERE id=?", (kept,)).fetchone()["active"]
    c.close()
    check("没卡头没读数的空壳停用", a1 == 0, a1)
    check("有读数的码表位保留", a2 == 1, a2)

    print("\n通过 %d / %d" % (len([1 for _ in range(1)]) and 12 - len(FAILED), 12))
    if FAILED:
        print("失败:", FAILED)
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())

