# -*- coding: utf-8 -*-
"""看清 L 列的误差规则、I/J 是当日还是累计、以及共用码表怎么填。"""
import io

from openpyxl import load_workbook

P = r"C:\Users\Tuilge\Desktop\资产核对表-鄂州店.xlsx"
wf = load_workbook(P, data_only=False)
wv = load_workbook(P, data_only=True)
ws, wsv = wf["推币机收币误差表"], wv["推币机收币误差表"]

out = []
out.append("L2 完整公式：\n" + str(ws["L2"].value))
out.append("\nI2/J2 公式：%r / %r" % (ws["I2"].value, ws["J2"].value))
out.append("F2/G2 公式：%r / %r" % (ws["F2"].value, ws["G2"].value))
hdr = [wsv.cell(1, c).value for c in range(1, 16)]
out.append("\n表头: " + str(hdr))
for r in range(2, 8):
    vals = [wsv.cell(r, c).value for c in range(1, 16)]
    out.append("行%-3d %s" % (r, [str(v) if v is not None else "" for v in vals]))

# 合并/共用码表怎么表现：找 码表总入币 只在某一行有值的机台
out.append("\n=== 码表总入币(D列) 为空但同机台其它行有值的样例")
import collections
seen = collections.defaultdict(list)
for r in range(2, min(ws.max_row, 400)):
    name = wsv.cell(r, 2).value
    if not name:
        continue
    seen[name].append((r, wsv.cell(r, 4).value, wsv.cell(r, 6).value, wsv.cell(r, 7).value))
for name, rows in list(seen.items())[:3]:
    out.append("%s: %s" % (name, rows[:5]))

io.open(r"_tests\qa\xlsx_diff.txt", "w", encoding="utf-8").write("\n".join(out))
print("\n".join(out)[:4000])
