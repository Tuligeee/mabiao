# -*- coding: utf-8 -*-
"""stg：先确认宝点登录 + 同步门店（UI 里没这个按钮，走接口）。"""
import sys

import requests

sys.path.insert(0, r"_tests\qa")
from ui_sweep2 import mint  # noqa: E402

B = "https://mancado.cn/cwsj/meter-stg"
H = {"Authorization": "Bearer " + mint("HQ01")}

r = requests.get(B + "/api/bd/status", headers=H, timeout=60)
print("宝点状态:", r.status_code, r.text[:200])

r = requests.post(B + "/api/setup/shops", headers=H, json={}, timeout=180)
print("同步门店:", r.status_code, r.text[:200])

d = requests.get(B + "/api/bootstrap", headers=H, timeout=60).json()
print("门店数:", len(d.get("shops") or []))
for s in (d.get("shops") or [])[:25]:
    print("   ", s.get("code"), s.get("name"), "units=", s.get("units"))
