# -*- coding: utf-8 -*-
"""看这份 HAR 里 getmachines 的返回：分组字段到底有没有值。"""
import io
import json

P = r"C:\Users\Tuilge\Desktop\23738.jjtx.jingjianx.vip机台.har"
h = json.load(io.open(P, encoding="utf-8"))
e = h["log"]["entries"][0]
txt = e["response"]["content"]["text"]
j = json.loads(txt)
data = j.get("data")
if isinstance(data, dict):
    print("data 字段:", list(data.keys())[:8])
    data = data.get("listData") or data.get("records") or data.get("list") or []
print("条数:", len(data) if isinstance(data, list) else "?")
if isinstance(data, list) and data:
    m = data[0]
    keys = [k for k in m.keys()]
    print("字段数:", len(keys))
    for k in keys:
        if "group" in k.lower() or "分组" in k or "kind" in k.lower() or "bdszh" in k.lower():
            print("   %-20s %s" % (k, str(m.get(k))[:60]))
    print("\n前 3 台的 名称/分组：")
    for m in data[:3]:
        print("   ", m.get("machineName"), "| groupName=", m.get("groupName"),
              "| groupId=", str(m.get("groupId"))[:12], "| bdszh=", m.get("bdszhMachineName"))
