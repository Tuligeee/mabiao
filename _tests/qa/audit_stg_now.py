# -*- coding: utf-8 -*-
"""数据体检：直接查 stg 库副本，列出现在还存在的问题（只读）。"""
import collections
import os
import sqlite3

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inst", "data", "meter.db")
c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
q = lambda sql, *a: [dict(r) for r in c.execute(sql, a)]
one = lambda sql, *a: c.execute(sql, a).fetchone()[0]

print("== 总览")
print("  门店 %s | 机台 %s | 码表位 %s（在用 %s）| 卡头 %s | 读数 %s | 照片 %s | 归属历史 %s"
      % (one("SELECT COUNT(*) FROM shops"), one("SELECT COUNT(*) FROM machines"),
         one("SELECT COUNT(*) FROM units"), one("SELECT COUNT(*) FROM units WHERE active=1"),
         one("SELECT COUNT(*) FROM comms"), one("SELECT COUNT(*) FROM readings"),
         one("SELECT COUNT(*) FROM photos"), one("SELECT COUNT(*) FROM comm_owner")))

print("\n== 1) 空壳码表位（在用、没卡头、没读数）")
rows = q("""SELECT s.code, s.name, u.id, u.name AS uname, u.pos
            FROM units u JOIN shops s ON s.id=u.shop_id
            WHERE u.active=1
              AND NOT EXISTS(SELECT 1 FROM comms m WHERE m.unit_id=u.id)
              AND NOT EXISTS(SELECT 1 FROM readings r WHERE r.unit_id=u.id)""")
cnt = collections.Counter(r["code"] for r in rows)
print("   共 %d 个，涉及 %d 家店：%s" % (len(rows), len(cnt), dict(cnt)))
for r in rows[:6]:
    print("     ", r["code"], r["uname"], "pos=%s" % r["pos"])

print("\n== 2) 同一台机里 P 位重复")
rows = q("""SELECT s.code, m.name AS mname, u.pos, COUNT(*) n
            FROM units u JOIN machines m ON m.id=u.machine_id JOIN shops s ON s.id=u.shop_id
            WHERE u.active=1 AND u.pos IS NOT NULL
            GROUP BY u.machine_id, u.pos HAVING n>1""")
print("   %d 组：%s" % (len(rows), [(r["code"], r["mname"], r["pos"], r["n"]) for r in rows[:6]]))

print("\n== 3) 一个卡头挂在多个码表位上 / 归属历史重叠")
rows = q("""SELECT comm_id, COUNT(*) n FROM comms GROUP BY comm_id HAVING n>1""")
print("   卡头重复挂载:", len(rows), [r["comm_id"] for r in rows[:6]])
rows = q("""SELECT comm_id, COUNT(*) n FROM comm_owner
            WHERE to_day IS NULL GROUP BY comm_id HAVING n>1""")
print("   同卡头多条未结束归属:", len(rows), [r["comm_id"] for r in rows[:6]])

print("\n== 4) 码表位名字和机台名对不上（应该是 机台名 / 机台名 Pn）")
rows = q("""SELECT s.code, m.name AS mname, u.name AS uname, u.pos
            FROM units u JOIN machines m ON m.id=u.machine_id JOIN shops s ON s.id=u.shop_id
            WHERE u.active=1
              AND u.name NOT IN (m.name, m.name || ' P' || COALESCE(u.pos,1))""")
print("   %d 个：%s" % (len(rows), [(r["code"], r["uname"]) for r in rows[:8]]))

print("\n== 5) 机台没有码表位 / 码表位没挂机台")
print("   机台没码表位:", one("""SELECT COUNT(*) FROM machines m
        WHERE NOT EXISTS(SELECT 1 FROM units u WHERE u.machine_id=m.id AND u.active=1)"""))
print("   在用码表位没挂机台:", one("SELECT COUNT(*) FROM units WHERE active=1 AND machine_id IS NULL"))

print("\n== 6) 读数挂在已停用/已删除的码表位上")
print("   挂在停用位上的读数:", one("""SELECT COUNT(*) FROM readings r JOIN units u ON u.id=r.unit_id
        WHERE u.active=0"""))
print("   孤儿读数:", one("""SELECT COUNT(*) FROM readings r
        WHERE NOT EXISTS(SELECT 1 FROM units u WHERE u.id=r.unit_id)"""))

print("\n== 7) 门店参数（珠值/卡值/一币几珠）配了几家")
rows = q("SELECT code, name, bead_value, card_value, beads_per_coin FROM shops ORDER BY code")
miss = [r["code"] for r in rows if not r["bead_value"] or not r["card_value"]]
print("   共 %d 家，没配珠值/卡值 %d 家：%s" % (len(rows), len(miss), miss))

print("\n== 8) 弹珠机品牌/玩法（三列是否会有值）")
rows = q("""SELECT s.code, COUNT(*) n FROM units u JOIN shops s ON s.id=u.shop_id
            WHERE u.active=1 AND u.kind='pachinko' AND (u.brand IS NULL OR u.brand='')
            GROUP BY s.code""")
print("   没标品牌的弹珠机码表位：", dict((r["code"], r["n"]) for r in rows))
