# -*- coding: utf-8 -*-
"""从 HAR 里找出「带机台分组」的那个请求：URL、请求体、返回样例。"""
import io
import json
import re

P = r"C:\Users\Tuilge\Desktop\23738.jjtx.jingjianx.vip机台.har"
h = json.load(io.open(P, encoding="utf-8"))
entries = h["log"]["entries"]
print("请求数:", len(entries))

hits = []
for e in entries:
    url = e["request"]["url"]
    txt = (e["response"].get("content") or {}).get("text") or ""
    if not txt:
        continue
    if '"groupName"' in txt and not re.search(r'"groupName"\s*:\s*""', txt):
        hits.append(e)

print("返回里含非空 groupName 的请求:", len(hits))
for e in hits[:5]:
    req = e["request"]
    print("\n---", req["method"], req["url"][:140])
    body = (req.get("postData") or {}).get("text") or ""
    print("   请求体:", body[:300])
    txt = e["response"]["content"]["text"]
    try:
        j = json.loads(txt)
        data = j.get("data")
        if isinstance(data, dict):
            data = data.get("listData") or data.get("records") or data
        if isinstance(data, list) and data:
            print("   返回条数:", len(data))
            print("   首条:", json.dumps(data[0], ensure_ascii=False)[:260])
    except Exception:
        print("   返回片段:", txt[:200])

print("\n== 所有 machine 相关请求")
for e in entries:
    u = e["request"]["url"]
    if "/machine" in u or "group" in u.lower():
        print("   %-6s %s  状态%s" % (e["request"]["method"], u[:120],
                                      e["response"].get("status")))
