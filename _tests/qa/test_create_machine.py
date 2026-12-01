# -*- coding: utf-8 -*-
"""测建机台：手工店无卡头、宝点店有卡头、同名拒绝、后台同步预览。都在 stg 上做。"""
import sys
import time

import requests

sys.path.insert(0, r"_tests\qa")
from ui_sweep2 import mint  # noqa: E402

B = "https://mancado.cn/cwsj/meter-stg"
H = {"Authorization": "Bearer " + mint("HQ01")}

d = requests.get(B + "/api/bootstrap", headers=H, timeout=60).json()
shops = {s["name"]: s for s in d["shops"]}
man = next(s for s in d["shops"] if (s.get("provider") or "") == "manual")
print("手工店:", man["name"])

name = "测试机台-%d" % int(time.time() % 10000)
r = requests.post(B + "/api/manage/unit/save", headers=H, timeout=60, json={
    "shop_id": man["id"], "name": name, "kind": "pusher", "comms": "", "strict": True})
print("1) 无卡头新建:", r.status_code, r.text[:100])
uid = (r.json() or {}).get("id")

r2 = requests.post(B + "/api/manage/unit/save", headers=H, timeout=60, json={
    "shop_id": man["id"], "name": name, "kind": "pusher", "comms": "", "strict": True})
print("2) 同名再建:", r2.status_code, r2.text[:100])

r3 = requests.post(B + "/api/manage/unit/save", headers=H, timeout=60, json={
    "shop_id": man["id"], "name": name + "-b", "kind": "pusher", "comms": "999888", "strict": True})
print("3) 带卡头新建:", r3.status_code, r3.text[:100])

# 宝点店：预览能不能拉到机台（不写库）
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
            print("4) 宝点店(%s)同步预览: state=%s 机台=%s" % (bd["name"], p["state"], len(p.get("rows") or [])))
            break

# 清掉测试机台
for u in requests.get(B + "/api/units", headers=H, params={"shop_id": man["id"]}, timeout=60).json()["units"]:
    if u["name"].startswith("测试机台-"):
        requests.post(B + "/api/manage/unit/retire", headers=H, json={"id": u["id"]}, timeout=60)
        print("   已删测试机台:", u["name"])
print("手工店剩余码表位:", [u["name"] for u in
                     requests.get(B + "/api/units", headers=H, params={"shop_id": man["id"]},
                                  timeout=60).json()["units"]])
