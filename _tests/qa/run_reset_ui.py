# -*- coding: utf-8 -*-
"""本机 UI 验收用的实例：临时库 + 假登录（真代码，服务 app/ 下的前端）。

起在 8912，只服务本机；配合 _tests/qa/e2e_reset_reason.py 用。
"""
import os
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

APP = str(Path(__file__).resolve().parent.parent.parent / "app")
sys.path.insert(0, APP)

os.environ["METER_HOST"] = "127.0.0.1"
os.environ["PORT"] = "8912"
os.environ["METER_QUIET"] = "1"
os.environ["PYTHONUNBUFFERED"] = "1"

import server  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent / "_tmp" / "qa"
ROOT.mkdir(parents=True, exist_ok=True)
server.DB = ROOT / ("reset_ui_%s.db" % uuid.uuid4().hex[:8])

SHOP = "qa-reset-ui"
DAY = (date.today() - timedelta(days=1)).isoformat()
YDAY = (date.today() - timedelta(days=2)).isoformat()
D2 = (date.today() - timedelta(days=3)).isoformat()
COMM = "9912" + uuid.uuid4().hex[:6]


def seed():
    server.init_db()
    with server.conn() as c:
        c.execute("INSERT OR REPLACE INTO shops(id,name,provider,created_at,units_checked,"
                  "units_confirmed,group_name,code) VALUES(?,?,?,?,?,?,?,?)",
                  (SHOP, "QA归零验收店", "baodian", server.now(), "1", "2026-11-01 10:00:00",
                   "QA", "QA-R"))
        cur = c.execute("INSERT INTO units(shop_id,name,team,shared,active,kind) "
                        "VALUES(?,?,?,0,1,?)", (SHOP, "测试推币机", "推币机", "pusher"))
        uid = cur.lastrowid
        c.execute("INSERT INTO comms(comm_id,unit_id,console_no,updated_at) VALUES(?,?,?,?)",
                  (COMM, uid, "P1", server.now()))
        c.execute("INSERT INTO comm_owner(comm_id,unit_id,shop_id,from_day,to_day) "
                  "VALUES(?,?,?,?,NULL)", (COMM, uid, SHOP, "2020-01-01"))
        for d, i, o in ((D2, 9000, 8000), (YDAY, 10000, 9000), (DAY, 200, 100)):
            c.execute("INSERT INTO readings(shop_id,unit_id,day,in_r,out_r,updated_at) "
                      "VALUES(?,?,?,?,?,?)", (SHOP, uid, d, i, o, server.now()))
        c.execute("INSERT INTO card_daily(shop_id,day,comm_id,up_native,up_give,up_a,up_b,"
                  "down_qty,fetched_at) VALUES(?,?,?,?,?,0,0,?,?)",
                  (SHOP, DAY, COMM, 500, 0, 0, server.now()))
        c.execute("INSERT INTO card_fetch(shop_id,day,ok,rows,fetched_at) VALUES(?,?,1,1,?)",
                  (SHOP, DAY, server.now()))
    return uid


UID = seed()

# 本机不连任务平台、不连宝点
server.cwsj_me = lambda tok: {"id": "dev-hq", "name": "测试总部", "type": "hq"}


def _no_bd():
    raise RuntimeError("本机验收不连宝点")


server.baodian = _no_bd

if __name__ == "__main__":
    print("DB:", server.DB, flush=True)
    print("SHOP:", SHOP, "DAY:", DAY, "UID:", UID, flush=True)
    server.main()
