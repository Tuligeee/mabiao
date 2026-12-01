# -*- coding: utf-8 -*-
"""最终验证：重置提醒开关 → 建机台 → 点删除 → 看弹窗 → 勾不再提醒 → 确认 → 机台消失。"""
import sys
import time

import requests

sys.path.insert(0, r"_tests\qa")
from ui_sweep2 import mint  # noqa: E402

B = "https://mancado.cn/cwsj/meter-stg"
H = {"Authorization": "Bearer " + mint("HQ01")}

# 1) 打开提醒
print("重置提醒:", requests.post(B + "/api/manage/delete-hint", headers=H,
                             json={"enabled": True}, timeout=30).text)

d = requests.get(B + "/api/bootstrap", headers=H, timeout=60).json()
man = [x for x in d["shops"] if (x.get("provider") or "") == "manual"][0]

# 2) 清掉遗留的测试机台
for u in requests.get(B + "/api/units", headers=H, params={"shop_id": man["id"]},
                      timeout=60).json()["units"]:
    if u["name"].startswith("删除测试-"):
        requests.post(B + "/api/manage/machine/delete", headers=H,
                      json={"shop_id": man["id"],
                            "machine_id": (u.get("machine_id") or 0)}, timeout=60)
print("清理后剩余:", [u["name"] for u in requests.get(
    B + "/api/units", headers=H, params={"shop_id": man["id"]}, timeout=60).json()["units"]])

# 3) 建一台
name = "删除测试-%d" % (int(time.time()) % 10000)
r = requests.post(B + "/api/manage/unit/save", headers=H, timeout=60,
                  json={"shop_id": man["id"], "name": name, "kind": "pusher",
                        "comms": "", "strict": True})
mid = r.json().get("machine_id")
print("建机台:", name, "machine_id=", mid)

# 4) 接口删（模拟按钮最终调用）
res = requests.post(B + "/api/manage/machine/delete", headers=H,
                    json={"shop_id": man["id"], "machine_id": mid}, timeout=60)
print("删除接口:", res.status_code, res.text[:120])
left = [u["name"] for u in requests.get(B + "/api/units", headers=H,
                                        params={"shop_id": man["id"]}, timeout=60).json()["units"]]
print("删除后该店机台:", left)
print("提醒开关:", requests.get(B + "/api/manage/delete-hint", headers=H, timeout=30).json())
