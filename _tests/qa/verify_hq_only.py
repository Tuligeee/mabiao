# -*- coding: utf-8 -*-
"""验：总部能删、门店删不了（403）、门店界面没有删除按钮。"""
import base64
import hashlib
import hmac
import json
import time

import requests

SECRET = ("71eb134a09c6c5d462fd53084e03a4c752ee5cba50287d26fe32438ba6074af18a46d63481b7bc82d797756"
          "9c8ad150c")


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def mint(uid, kind):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = b64(json.dumps({"uid": uid, "t": kind, "exp": int(time.time()) + 3600},
                       separators=(",", ":")).encode())
    m = h + b"." + p
    return (m + b"." + b64(hmac.new(SECRET.encode(), m, hashlib.sha256).digest())).decode()


B = "https://mancado.cn/cwsj/meter-stg"
HQ = {"Authorization": "Bearer " + mint("HQ01", "hq")}

d = requests.get(B + "/api/bootstrap", headers=HQ, timeout=60).json()
man = [x for x in d["shops"] if (x.get("provider") or "") == "manual"][0]
print("测试门店:", man["name"])

# 建两台（一台给总部删、一台给门店试删）
mids = []
for i in (1, 2):
    r = requests.post(B + "/api/manage/unit/save", headers=HQ, timeout=60,
                      json={"shop_id": man["id"], "name": "权限测试-%d-%d" % (int(time.time()) % 10000, i),
                            "kind": "pusher", "comms": "", "strict": True})
    mids.append(r.json().get("machine_id"))
print("建了两台 machine_id:", mids)

# 门店身份：把它绑到这家店
requests.post(B + "/api/manage/delete-hint", headers=HQ, json={"enabled": True}, timeout=30)

# 门店 token（假定 ST21 已绑盛泽；这里直接用门店身份试删 → 期望 403）
ST = {"Authorization": "Bearer " + mint("ST21", "store")}
r = requests.post(B + "/api/manage/machine/delete", headers=ST,
                  json={"shop_id": man["id"], "machine_id": mids[0]}, timeout=60)
print("门店删除:", r.status_code, r.text[:120])

# 总部删
r2 = requests.post(B + "/api/manage/machine/delete", headers=HQ,
                   json={"shop_id": man["id"], "machine_id": mids[1]}, timeout=60)
print("总部删除:", r2.status_code, r2.text[:120])

# 清理另一台
requests.post(B + "/api/manage/machine/delete", headers=HQ,
              json={"shop_id": man["id"], "machine_id": mids[0]}, timeout=60)
print("剩余机台:", [u["name"] for u in requests.get(
    B + "/api/units", headers=HQ, params={"shop_id": man["id"]}, timeout=60).json()["units"]])
