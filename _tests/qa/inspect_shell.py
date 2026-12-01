# -*- coding: utf-8 -*-
"""看清现有壳：手机 tab、applyRole、首页 kind 列表。"""
import io
import re

h = io.open("app/index.html", encoding="utf-8").read()
c = io.open("app/app.css", encoding="utf-8").read()
s = io.open("app/app.js", encoding="utf-8").read()

print("index.html 含 tabbar:", "tabbar" in h, "| 含 tab:", h.count("tab"))
for m in re.finditer(r'class="([^"]*)"', h):
    v = m.group(1)
    if "tab" in v.lower():
        print("  markup:", v)
print()
print("app.css tab 选择器:")
for m in re.finditer(r"\.([a-z][\w-]*tab[\w-]*)", c):
    pass
print(sorted(set(re.findall(r"\.([a-z][\w-]*tab[\w-]*)", c))))
print()
i = s.find("function applyRole")
print("applyRole:", re.sub(r"\s+", " ", s[i:i + 1100]))
print()
i2 = s.find("function loadHome")
print("loadHome:", re.sub(r"\s+", " ", s[i2:i2 + 900]))
