# -*- coding: utf-8 -*-
"""从公网看正式站是否还要口令。"""
import requests

B = "https://mancado.cn/cwsj/meter"
for path in ("/", "/index.html", "/api/health"):
    r = requests.get(B + path, timeout=30, allow_redirects=True)
    body = r.text[:160].replace("\n", " ")
    print("%-12s %s -> %s | %s" % (path, r.status_code, r.url, body))
