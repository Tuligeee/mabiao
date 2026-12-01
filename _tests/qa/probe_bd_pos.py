# -*- coding: utf-8 -*-
"""摸清宝点「机台获分记录」里 通讯ID ↔ P位 的来源字段。

不写库、不落盘，只调宝点接口看返回字段。
"""
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.join(REPO, "app")
sys.path.insert(0, APP)
os.environ["METER_QUIET"] = "1"

import server as S  # noqa: E402

DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-11-25"
SHOP_KW = sys.argv[2] if len(sys.argv) > 2 else "龙湖"

bd = S.baodian()
shops = bd.shops()
target = next((s for s in shops if SHOP_KW in (s.get("shopName") or "")), None)
print("宝点集团:", len(shops), "家 | 目标:", target and target.get("shopName"), target and target.get("id"))
assert target, "没找到门店"


def keys_of(rows):
    return list(rows[0].keys()) if rows else []


print("\n=== 上币：coinoutplay/list ===")
up = bd.fetch_up(target, DAY)
print("rows", len(up), "| keys", keys_of(up))
for r in up[:2]:
    print("  ", json.dumps({k: r.get(k) for k in ("deviceName", "commId", "consoleNo", "projectTeamName",
                                                  "actualNativeCoinNum", "actualGiveCoinNum")},
                           ensure_ascii=False))

print("\n=== 下币/获分汇总：sport_integral_summary/list ===")
down = bd.fetch_down(target, DAY)
print("rows", len(down), "| keys", keys_of(down))
for r in down[:3]:
    print("  ", json.dumps(r, ensure_ascii=False)[:400])

print("\n=== 试候选的「机台积分明细」接口 ===")
CAND = [
    "/terminals/backend/sport/get/sport_integral/list",
    "/terminals/backend/sport/get/sport_integral_detail/list",
    "/terminals/backend/sport/get/sport_integral_record/list",
    "/terminals/backend/sport/get/sport_integral_log/list",
    "/terminals/backend/sport/get/sport_list",
    "/terminals/backend/sport/list",
    "/terminals/backend/sport/get/sport_record/list",
    "/terminals/backend/sport/get/integral_detail/list",
    "/terminals/backend/sport/get/sport_integral_details",
    "/terminals/backend/sport/get/sport_integral_summary/detail",
]
body = {"page": 0, "limit": 5, "sortField": "CreateTime", "sort": "desc",
        "filters": [{"field": "CreateTime", "value": f"{DAY} ~ {DAY}",
                     "operator": 0, "relation": 0, "fieldType": 1}]}
for p in CAND:
    try:
        r = bd.post(p, body, target)
        rows = r.get("listData") or []
        ok = r.get("success", r.get("ok"))
        print("%-58s success=%s rows=%s keys=%s" % (p, ok, len(rows), keys_of(rows)))
        if rows:
            print("      ", json.dumps(rows[0], ensure_ascii=False)[:400])
    except Exception as e:
        print("%-58s ERR %s" % (p, str(e)[:120]))
