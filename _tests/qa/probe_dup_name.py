# -*- coding: utf-8 -*-
"""实验：同一家店用同样的机台名新增两次，后端会怎样。"""
import os
import sys
import traceback
import uuid

sys.path.insert(0, r"app")
os.environ["METER_QUIET"] = "1"
import server as S  # noqa: E402

S.init_db()
sid = str(uuid.uuid4())
name = "手工测试-" + sid[:6]
with S.conn() as c:
    c.execute("INSERT INTO shops(id,name,provider,created_at) VALUES(?,?,?,?)",
              (sid, name, "manual", S.now()))


def dump(tag):
    with S.conn() as c:
        ms = [dict(r) for r in c.execute(
            "SELECT id,name,kind,shared,active FROM machines WHERE shop_id=?", (sid,))]
        us = [dict(r) for r in c.execute(
            "SELECT id,name,pos,active,machine_id FROM units WHERE shop_id=?", (sid,))]
    print("  [%s] 机台 %d 台: %s" % (tag, len(ms), [(m["name"], m["id"]) for m in ms]))
    print("       码表位 %d 个: %s" % (len(us), [(u["name"], u["pos"], u["id"]) for u in us]))
    return ms, us


try:
    print("== 第一次：同名「凤凰城」，无卡头")
    r1 = S.save_unit({"shop_id": sid, "name": "凤凰城", "kind": "pusher", "comms": ""})
    print("  返回:", r1)
    dump("第一次")

    print("== 第二次：还是「凤凰城」，无卡头")
    r2 = S.save_unit({"shop_id": sid, "name": "凤凰城", "kind": "pusher", "comms": ""})
    print("  返回:", r2)
    dump("第二次")

    print("== 第三次：还是「凤凰城」，带一个卡头 123456")
    r3 = S.save_unit({"shop_id": sid, "name": "凤凰城", "kind": "pusher", "comms": "123456"})
    print("  返回:", r3)
    dump("第三次")

    print("== 第四次：同名但类型改成弹珠机")
    try:
        r4 = S.save_unit({"shop_id": sid, "name": "凤凰城", "kind": "pachinko", "comms": ""})
        print("  返回:", r4)
    except Exception as e:
        print("  报错:", type(e).__name__, e)
    dump("第四次")
except Exception:
    traceback.print_exc()
finally:
    with S.conn() as c:
        c.execute("DELETE FROM comms WHERE unit_id IN (SELECT id FROM units WHERE shop_id=?)", (sid,))
        c.execute("DELETE FROM units WHERE shop_id=?", (sid,))
        c.execute("DELETE FROM machines WHERE shop_id=?", (sid,))
        c.execute("DELETE FROM shops WHERE id=?", (sid,))
