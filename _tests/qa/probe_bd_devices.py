# -*- coding: utf-8 -*-
"""摸清宝点「设备清单」接口能提供什么：条数、commIds 顺序是不是 P 位、启用状态。

只读，不写库。
"""
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "app"))
os.environ["METER_QUIET"] = "1"

import server as S  # noqa: E402

KW = sys.argv[1] if len(sys.argv) > 1 else "龙湖"
DAY = sys.argv[2] if len(sys.argv) > 2 else "2026-11-25"

bd = S.baodian()
shop = next((s for s in bd.shops() if KW in (s.get("shopName") or "")), None)
print("门店:", shop["shopName"], shop["id"])

# 1) 设备清单（全量机台档案）
devs = S.bd_device_list(shop["id"])
print("\n设备清单：%d 台（其中停用 %d）" % (len(devs), sum(1 for d in devs if not d["enabled"])))
multi = [d for d in devs if len(d["comms"]) > 1]
print("多卡头机台：%d 台；空卡头被跳过的不算" % len(multi))
for d in multi[:6]:
    print("   %-16s comms=%s" % (d["name"], d["comms"]))

# 2) 当天上币报表（只含有流水的机台）
up = bd.fetch_up(shop, DAY)
print("\n上币报表(当天)：%d 个卡头 / %d 台机" % (
    len(up), len({u.get("deviceName") for u in up})))

# 3) 近 7 天下币报表里的 commId→P位
pos = {}
for i in range(1, 8):
    d = (S.date.today() - S.timedelta(days=i)).isoformat()
    try:
        rows = bd.fetch_down(shop, d)
    except Exception as e:
        print("  下币 %s 失败 %s" % (d, str(e)[:60]))
        continue
    for r in rows:
        cid = str(r.get("commId") or "")
        cn = (r.get("consoleNo") or "").strip()
        if cid and cn:
            pos.setdefault(cid, cn)
print("近 7 天拿到 P 位的卡头：%d 个" % len(pos))

# 4) commIds 的顺序 == P1..Pn 吗？
print("\ncommIds 顺序 vs P 位：")
same, diff, unknown = 0, [], 0
for d in devs:
    ps = [pos.get(c) for c in d["comms"]]
    if not all(ps):
        unknown += 1
        continue
    seq = ["P%d" % (i + 1) for i in range(len(ps))]
    if ps == seq:
        same += 1
    else:
        diff.append((d["name"], d["comms"], ps))
print("   顺序一致 %d 台 | 不一致 %d 台 | 有卡头没 P 位 %d 台" % (same, len(diff), unknown))
for x in diff[:8]:
    print("   不一致:", x)

# 5) 与本地库比：清单里有、平台没有的机台
print("\n设备清单样例（前 8 台）：")
for d in devs[:8]:
    print("   ", d["name"], d["kind"], d["comms"], "enabled=%s" % d["enabled"])
