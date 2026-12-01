# -*- coding: utf-8 -*-
"""本机实例的公共工具：token 生成、请求封装。"""
import base64

import requests

BASE = "http://127.0.0.1:8911"


def tok_store(name, unbound=False):
    b = base64.urlsafe_b64encode(name.encode()).decode().rstrip("=")
    return "store:" + b + (":unbound" if unbound else "")


HQ = "hq"


def get(path, tok=HQ, **qs):
    r = requests.get(BASE + path, headers={"Authorization": "Bearer " + tok},
                     params=qs, timeout=120)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text[:200]


def post(path, body, tok=HQ):
    r = requests.post(BASE + path, headers={"Authorization": "Bearer " + tok},
                      json=body, timeout=180)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text[:200]
