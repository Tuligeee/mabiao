# -*- coding: utf-8 -*-
"""用 HAR 里鲸舰的真实回包，验证「机台表 + 卡头表」能不能拼出机台信息（不联网）。"""
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "app"))
os.environ["METER_QUIET"] = "1"

import backend_sync as B  # noqa: E402
import jingjian  # noqa: E402

HAR = r"C:\Users\Tuilge\Desktop\23738.jjtx.jingjianx.vip机台P位.har"
h = json.load(open(HAR, encoding="utf-8"))

machines, terms = [], []
for e in h["log"]["entries"]:
    u = e["request"]["url"]
    body = json.loads((e["response"].get("content") or {}).get("text") or "{}")
    if "/machine/getmachines" in u and "groupId" not in u:
        machines = body.get("data") or []
    elif "/machine/getmachines" in u:
        machines += body.get("data") or []
    elif "/terminal/getall" in u:
        terms = body.get("data") or []

print("HAR 里：机台 %d 台，卡头 %d 个" % (len(machines), len(terms)))


def fake_request(base, method, path_qs, body=None, token=""):
    if "getmachines" in path_qs:
        return {"data": machines, "totals": len(machines)}
    if "getall" in path_qs:
        return {"data": terms, "totals": len(terms)}
    return {"data": []}


jingjian._request = fake_request
jingjian.token = lambda *a, **k: "fake"

out = B.jingjian_machines({"jj_shop_id": "23738", "jj_base": "http://x"}, 7)
print("\n拼出来 %d 台有机台名+卡头的：" % len(out))
for m in out[:10]:
    print("   %-16s %-8s %s" % (m["name"], m["kind"],
                                ", ".join("%s(%s)" % (c["comm"], c["pos"]) for c in m["comms"])))
    if len(out) > 10:
        pass
print("\n机型分布:", {k: sum(1 for m in out if m["kind"] == k) for k in ("pusher", "pachinko")})
missing = [c["comm"] for m in out for c in m["comms"] if not c["pos"]]
print("没拿到 P 位的卡头:", len(missing), missing[:6])
