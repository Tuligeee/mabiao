# -*- coding: utf-8 -*-
"""读资产核对表：sheet、表头、公式、样例值。"""
import os
import re

from openpyxl import load_workbook

P = r"C:\Users\Tuilge\Desktop\资产核对表-鄂州店.xlsx"
wb_f = load_workbook(P, data_only=False)
wb_v = load_workbook(P, data_only=True)
print("文件:", os.path.basename(P), "%.0f KB" % (os.path.getsize(P) / 1024))
print("工作表:", wb_f.sheetnames)

for ws in wb_f.worksheets:
    print("\n==== %s  尺寸 %s" % (ws.title, ws.dimensions))
    formulas = []
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                formulas.append((c.coordinate, c.value))
    print("  公式单元格 %d 个" % len(formulas))
    for coord, f in formulas[:14]:
        v = wb_v[ws.title][coord].value
        print("   %-6s %-58s -> %s" % (coord, f[:58], v))
    # 表头：前 8 行里中文最多的那行
    head = None
    for r in range(1, 9):
        vals = [ws.cell(r, c).value for c in range(1, min(ws.max_column, 20) + 1)]
        txt = [str(v) for v in vals if isinstance(v, str) and v.strip()]
        if txt and (head is None or len(txt) > len(head[1])):
            head = (r, txt, vals)
    if head:
        print("  表头(第 %d 行): %s" % (head[0], [str(x) for x in head[2] if x is not None][:16]))
    # 前几行数据
    start = (head[0] + 1) if head else 2
    for r in range(start, min(start + 3, ws.max_row + 1)):
        vals = [wb_v[ws.title].cell(r, c).value for c in range(1, min(ws.max_column, 16) + 1)]
        if any(v is not None for v in vals):
            print("  行%-4d %s" % (r, vals))
