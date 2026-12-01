# -*- coding: utf-8 -*-
"""把 HAR 里被排除的机台名和分类列出来，给用户确认。"""
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "app"))
import backend_sync as B  # noqa: E402

h = json.load(open(r"C:\Users\Tuilge\Desktop\23738.jjtx.jingjianx.vip机台P位.har", encoding="utf-8"))
machines = []
for e in h["log"]["entries"]:
    u = e["request"]["url"]
    if "/machine/getmachines" in u:
        machines += (json.loads((e["response"].get("content") or {}).get("text") or "{}").get("data") or [])

seen, kept, dropped = set(), [], []
for m in machines:
    nm = (m.get("machineName") or "").strip()
    if nm in seen:
        continue
    seen.add(nm)
    k = B.jj_kind_of(nm, m.get("kindName") or "", m.get("groupName") or "")
    row = (nm, m.get("kindName") or "", m.get("groupName") or "")
    (kept if k else dropped).append(row)

print("保留 %d 台：" % len(kept))
for r in kept:
    print("   %-18s %-8s %s" % r)
print("\n排除 %d 台：" % len(dropped))
for r in dropped:
    print("   %-18s %-8s %s" % r)
