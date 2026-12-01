# -*- coding: utf-8 -*-
"""本地复现（不依赖宝点登录）：直接插一家手工店，再建无卡头机台。"""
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
print("店:", name, sid)

try:
    r = S.save_unit({"shop_id": sid, "name": "测试机台-无卡头", "kind": "pusher", "comms": ""})
    print("成功:", r)
    with S.conn() as c:
        for u in c.execute("SELECT id,name,pos FROM units WHERE shop_id=?", (sid,)):
            print("  码表位:", dict(u))
except Exception:
    traceback.print_exc()
finally:
    with S.conn() as c:
        c.execute("DELETE FROM comms WHERE unit_id IN (SELECT id FROM units WHERE shop_id=?)", (sid,))
        c.execute("DELETE FROM units WHERE shop_id=?", (sid,))
        c.execute("DELETE FROM machines WHERE shop_id=?", (sid,))
        c.execute("DELETE FROM shops WHERE id=?", (sid,))
