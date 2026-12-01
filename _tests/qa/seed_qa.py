# -*- coding: utf-8 -*-
"""给本机实例的库副本种一家「验收店」，把核对页/录入页会出现的每种状态都摆出来。

只写 _tmp/qa/inst/data/meter.db（stg 库的副本），不碰线上。
"""
import os
import sqlite3
import sys
import uuid
from datetime import date, timedelta

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inst", "data", "meter.db")
SHOP = "qa-shop-1"
TODAY = date.today().isoformat()
YDAY = (date.today() - timedelta(days=1)).isoformat()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def c():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def unit(conn, name, kind, brand=None, team=None, shared=0, active=1,
         from_day="2026-01-01", to_day=None, comms=(), console=None):
    cur = conn.execute(
        "INSERT INTO units(shop_id,name,team,shared,active,locked,kind,brand,from_day,to_day,code,pos)"
        " VALUES(?,?,?,?,?,1,?,?,?,?,?,?)",
        (SHOP, name, team, shared, active, kind, brand, from_day, to_day,
         "QA01-%03d" % (conn.execute("SELECT COUNT(*) FROM units WHERE shop_id=?",
                                     (SHOP,)).fetchone()[0] + 1),
         None))
    uid = cur.lastrowid
    for i, cid in enumerate(comms):
        p = console[i] if console and i < len(console) else None
        conn.execute("INSERT INTO comms(comm_id,unit_id,console_no,team,device,updated_at)"
                     " VALUES(?,?,?,?,?,datetime('now','localtime'))", (cid, uid, p, team, None))
        conn.execute("INSERT OR REPLACE INTO comm_owner(comm_id,unit_id,shop_id,from_day,to_day)"
                     " VALUES(?,?,?,?,NULL)", (cid, uid, SHOP, "2020-01-01"))
    return uid


def reading(conn, uid, day, **kw):
    cols = ["in_r", "out_r", "p_tokens", "p_out", "p_cards", "note"]
    vals = [kw.get(k) for k in cols]
    conn.execute(
        "INSERT OR REPLACE INTO readings(shop_id,unit_id,day,in_r,out_r,p_tokens,p_out,p_cards,"
        "note,updated_at,unit_snap,per_coin_snap,out_incl_snap) VALUES(?,?,?,?,?,?,?,?,?,"
        "datetime('now','localtime'),?,?,?)",
        (SHOP, uid, day, *vals, kw.get("unit"), kw.get("per_coin"), kw.get("out_incl")))


def card(conn, day, cid, up=0, give=0, down=0):
    conn.execute("INSERT OR REPLACE INTO card_daily(shop_id,day,comm_id,up_native,up_give,"
                 "up_a,up_b,down_qty,fetched_at) VALUES(?,?,?,?,?,0,0,?,datetime('now'))",
                 (SHOP, day, cid, up, give, down))


def main():
    conn = c()
    # 清掉上次种的
    ids = [r["id"] for r in conn.execute("SELECT id FROM units WHERE shop_id=?", (SHOP,))]
    for uid in ids:
        conn.execute("DELETE FROM readings WHERE unit_id=?", (uid,))
        conn.execute("DELETE FROM comms WHERE unit_id=?", (uid,))
        conn.execute("DELETE FROM comm_owner WHERE unit_id=?", (uid,))
        conn.execute("DELETE FROM recon_notes WHERE unit_id=?", (uid,))
    conn.execute("DELETE FROM units WHERE shop_id=?", (SHOP,))
    conn.execute("DELETE FROM shops WHERE id=?", (SHOP,))
    conn.execute("DELETE FROM card_daily WHERE shop_id=?", (SHOP,))
    conn.execute("DELETE FROM machine_daily WHERE shop_id=?", (SHOP,))
    conn.execute("DELETE FROM photos WHERE shop_id=?", (SHOP,))
    conn.execute("DELETE FROM audit WHERE shop_id=?", (SHOP,))
    conn.execute("INSERT INTO shops(id,name,customer_id,shop_id,created_at,units_checked,"
                 "units_confirmed,group_name,provider,code,bead_value,card_value,beads_per_coin)"
                 " VALUES(?,?,?,?,datetime('now','localtime'),?,?,?,?,?,?,?,?)",
                 (SHOP, "QA显示验收店", None, None, "1", "2026-11-01 10:00:00", "QA",
                  "manual", "QA01", 0.022, 0.01785, 5))

    # ---------------- 推币机 ----------------
    a = unit(conn, "凤凰城", "pusher", team="屏幕机", shared=1,
             comms=["911001", "911002", "911003", "911004"],
             console=["P1", "P2", "P3", "P4"])
    b = unit(conn, "可乐风暴", "pusher", team="推币机",
             comms=["911005", "911006"], console=["P1", None])      # 一个没标 P 位
    cc = unit(conn, "法老也疯狂", "pusher", team="推币机", comms=["911007"], console=["P1"])
    d = unit(conn, "碧海传说", "pusher", team="中岛推币类", comms=["911008"], console=["P1"])
    unit(conn, "空壳机台（没卡头没读数）", "pusher", team="推币机")
    unit(conn, "刚上机（明天才生效）", "pusher", team="推币机",
         comms=["911009"], console=["P1"], from_day=TOMORROW)
    unit(conn, "已停用机台", "pusher", team="推币机", active=0, to_day=YDAY,
         comms=["911010"], console=["P1"])

    for cid in ("911001", "911002", "911003", "911004"):
        card(conn, YDAY, cid, up=12000, give=300, down=4500)
        card(conn, TODAY, cid, up=13000, give=350, down=4900)
    card(conn, YDAY, "911005", up=8000)
    card(conn, TODAY, "911005", up=8600)
    card(conn, YDAY, "911006", up=2000)
    card(conn, TODAY, "911006", up=2100)
    card(conn, YDAY, "911007", up=5000)
    card(conn, TODAY, "911007", up=5200)

    reading(conn, a, YDAY, in_r=2000000, out_r=1900000)
    reading(conn, a, TODAY, in_r=2010000, out_r=1910000)
    reading(conn, b, YDAY, in_r=500000, out_r=480000)
    reading(conn, b, TODAY, in_r=505000, out_r=485000)
    reading(conn, cc, YDAY, in_r=300000, out_r=290000)      # 今天没填
    reading(conn, d, YDAY, in_r=100000, out_r=90000)        # 今天填了但没有卡头流水
    reading(conn, d, TODAY, in_r=101000, out_r=91000)

    # ---------------- 弹珠机 ----------------
    # 甲：4 个数 + 含首出珠 + 一币几珠 5
    p1 = unit(conn, "甲弹珠机-001", "pachinko", brand="甲", team="出珠弹珠机",
              comms=["922001"], console=["P1"])
    p2 = unit(conn, "甲弹珠机-002", "pachinko", brand="甲", team="出珠弹珠机",
              comms=["922002"], console=["P1"])
    # 乙：只抄珠/卡（2 个数）
    p3 = unit(conn, "乙双胞胎弹珠机-001", "pachinko", brand="乙", team="蓝票弹珠机",
              comms=["922003"], console=["P1"])
    # 丙：3 个数（没有出卡列）
    p4 = unit(conn, "丙弹珠机-001", "pachinko", brand="丙", team="出珠弹珠机",
              comms=["922004"], console=["P1"])
    # 丁：手工店，没有卡头（只抄表）
    p5 = unit(conn, "丁萌力双胞胎弹珠机-001", "pachinko", brand="丁", team="出珠弹珠机")

    conn.execute("DELETE FROM brand_flags WHERE brand IN ('甲','乙','丙','丁')")
    conn.execute("INSERT INTO brand_flags(brand,flags) VALUES(?,?)",
                 ("甲", '{"mode":"swipe_bead_card","out_incl":true,"fields":'
                        '["in_r","p_tokens","p_out","p_cards"]}'))
    conn.execute("INSERT INTO brand_flags(brand,flags) VALUES(?,?)",
                 ("乙", '{"mode":"bead_out_card","out_incl":false,"fields":'
                        '["p_tokens","p_cards"]}'))
    conn.execute("INSERT INTO brand_flags(brand,flags) VALUES(?,?)",
                 ("丙", '{"mode":"swipe_card","out_incl":true,"fields":'
                        '["in_r","p_cards"]}'))
    conn.execute("INSERT INTO brand_flags(brand,flags) VALUES(?,?)",
                 ("丁", '{"mode":"bead_out_card","out_incl":false,"fields":'
                        '["p_tokens","p_cards"]}'))

    reading(conn, p1, YDAY, in_r=1000, p_tokens=5000, p_out=4800, p_cards=300, per_coin=5, out_incl=1)
    reading(conn, p1, TODAY, in_r=1300, p_tokens=6500, p_out=6100, p_cards=420, per_coin=5, out_incl=1)
    reading(conn, p2, YDAY, in_r=800, p_tokens=4000, p_out=3800, p_cards=200, per_coin=5, out_incl=1)
    reading(conn, p2, TODAY, in_r=700, p_tokens=3600, p_out=3400, p_cards=180, per_coin=5,
            out_incl=1)                                       # 读数倒退 + 状态「读数比昨天小」
    reading(conn, p3, YDAY, p_tokens=2000, p_out=1600, p_cards=100)
    reading(conn, p3, TODAY, p_tokens=2600, p_out=2100, p_cards=150)
    reading(conn, p4, YDAY, in_r=500, p_cards=40)
    reading(conn, p4, TODAY, in_r=900, p_cards=70)
    reading(conn, p5, TODAY, p_tokens=1000, p_cards=50)             # 第一次填（昨天没有）

    for cid in ("922001", "922002", "922003", "922004"):
        card(conn, YDAY, cid, up=3000)
        card(conn, TODAY, cid, up=3300)

    # 一条核对原因
    conn.execute("INSERT OR REPLACE INTO recon_notes(shop_id,day,unit_id,reason,note,"
                 "updated_at,updated_by) VALUES(?,?,?,?,?,datetime('now'),?)",
                 (SHOP, TODAY, cc, "机器故障没走系统", "当天修过投币器", "QA"))
    # 一条审计
    conn.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                 "VALUES(datetime('now','localtime'),?,?,?,?,?,?,?)",
                 (SHOP, TODAY, a, "in_r", 1999999, 2010000, "店长改过一次"))
    conn.commit()
    print("ok shop", SHOP, "units",
          conn.execute("SELECT COUNT(*) FROM units WHERE shop_id=?", (SHOP,)).fetchone()[0])
    for r in conn.execute("SELECT name,kind,active,to_day FROM units WHERE shop_id=? ORDER BY kind,name",
                          (SHOP,)):
        print("  ", tuple(r))
    conn.close()


if __name__ == "__main__":
    main()

