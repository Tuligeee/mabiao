# -*- coding: utf-8 -*-
"""看 statusTag 与状态单元格、数值单元格的写法，为「缺数」状态做准备。"""
import io
import re

s = io.open("app/app.js", encoding="utf-8").read()

i = s.find("function statusTag(")
print("── statusTag")
print(s[i:i + 560])

j = s.find("c.key === 'status'")
print("\n── status 单元格")
print(s[j:j + 700])

k = s.find("c.key === 'diff'")
print("\n── diff 单元格上下文")
print(s[max(0, k - 700):k + 500])
