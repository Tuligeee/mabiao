# -*- coding: utf-8 -*-
"""宝点设备档案里到底有没有 P 位？把原始字段全打出来。"""
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "app"))
os.environ["METER_QUIET"] = "1"
import server as S  # noqa: E402

bd = S.baodian()
shop = next(s for s in bd.shops() if "龙湖" in (s.get("shopName") or ""))
j = bd.post("/terminals/terminal/getlist",
            {"page": 0, "limit": 300, "filters": [], "sort": "desc",
             "sortField": "deviceOrderBy"}, S.shop_of(S.shop_row(
                 next(r["id"] for r in S.shops() if r["name"] == shop["shopName"]))))
rows = j.get("listData") or []
print("设备条数:", len(rows), "totalPage:", j.get("totalPage"))
r = rows[0]
print("\n第一条全部字段：")
for k, v in r.items():
    print("   %-22s %s" % (k, str(v)[:90]))
# 找多卡头的
for r in rows:
    if str(r.get("commIds") or "").count(",") >= 3:
        print("\n多卡头样例（%s）:" % r.get("deviceName"))
        print("   commIds =", r.get("commIds"))
        for k, v in r.items():
            if "comm" in k.lower() or "console" in k.lower() or "pos" in k.lower() or "p" == k.lower():
                print("   %-22s %s" % (k, str(v)[:200]))
        break
