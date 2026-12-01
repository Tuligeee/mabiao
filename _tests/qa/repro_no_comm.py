# -*- coding: utf-8 -*-
"""本地复现：手工店建一台没有卡头的机台，抓真实堆栈。"""
import os
import sys
import traceback

sys.path.insert(0, r"app")
os.environ["METER_QUIET"] = "1"
import server as S  # noqa: E402

with S.conn() as c:
    row = c.execute("SELECT * FROM shops WHERE COALESCE(provider,'')='manual' LIMIT 1").fetchone()
if not row:
    sid = S.ensure_shop("本地手工测试店")
    with S.conn() as c:
        c.execute("UPDATE shops SET provider='manual' WHERE id=?", (sid,))
    row = S.shop_row(sid)
sid = row["id"]
print("店:", row["name"], sid)
try:
    r = S.save_unit({"shop_id": sid, "name": "测试机台-无卡头", "kind": "pusher", "comms": ""})
    print("成功:", r)
except Exception:
    traceback.print_exc()
