# -*- coding: utf-8 -*-
"""在【正式】上测建机台：手工店无卡头、同名拒绝、带卡头；宝点店只跑预览（不写库）。"""
import sys
import time

import requests

sys.path.insert(0, r"_tests\qa")
from ui_sweep2 import mint  # noqa: E402

B = "https://mancado.cn/cwsj/meter"
H = {"Authorization": "Bearer " + mint("HQ01")}

d = requests.get(B + "/api/bootstrap", headers=H, timeout=60).json()
man = next((s for s in d["shops"] if (s.get("provider") or "") == "manual"), None)
print("门店数:", len(d["shops"]), "| 手工店:", man["name"] if man else "无")
print("当前码表位:", len(d["units"]))
if not man:
    raise SystemExit("正式没有手工店")

name = "部署自检-%d" % int(time.time() % 10000)
r1 = requests.post(B + "/api/manage/unit/save", headers=H, timeout=60, json={
    "shop_id": man["id"], "name": name, "kind": "pusher", "comms": "", "strict": True})
print("1) 无卡头新建:", r1.status_code, r1.text[:110])

r2 = requests.post(B + "/api/manage/unit/save", headers=H, timeout=60, json={
    "shop_id": man["id"], "name": name, "kind": "pusher", "comms": "", "strict": True})
print("2) 同名再建:", r2.status_code, r2.text[:110])

r3 = requests.post(B + "/api/manage/unit/save", headers=H, timeout=60, json={
    "shop_id": man["id"], "name": name + "-b", "kind": "pusher", "comms": "777666", "strict": True})
print("3) 带卡头新建:", r3.status_code, r3.text[:110])

bd = next((s for s in d["shops"] if (s.get("provider") or "baodian") == "baodian"
           and "鄂州" in s["name"]), None)
if bd:
    job = requests.post(B + "/api/manage/bd-sync/start", headers=H, timeout=60,
                        json={"shop_id": bd["id"], "days": 7}).json()["job_id"]
    for _ in range(60):
        time.sleep(1)
        p = requests.get(B + "/api/manage/bd-sync/progress", headers=H,
                         params={"job_id": job}, timeout=60).json()
        if p["state"] != "running":
            print("4) 宝点店(%s)同步预览: state=%s 机台=%s 错误=%s"
                  % (bd["name"], p["state"], len(p.get("rows") or []), (p.get("error") or "-")[:60]))
            break

# 清掉刚建的测试机台（正式库不留脏数据）
for u in requests.get(B + "/api/units", headers=H, params={"shop_id": man["id"]}, timeout=60).json()["units"]:
    if u["name"].startswith("部署自检-"):
        print("   清理:", u["name"])
        requests.post(B + "/api/manage/unit/retire", headers=H, json={"id": u["id"]}, timeout=60)
left = [u["name"] for u in requests.get(B + "/api/units", headers=H,
                                        params={"shop_id": man["id"]}, timeout=60).json()["units"]]
print("手工店剩余:", left)
