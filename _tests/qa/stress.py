# -*- coding: utf-8 -*-
"""并发 / 压力测试：对本机跑的 stg 同一份代码打接口。

只打本机 8911（库是 stg 的副本，随便写）。分四组：
  A 读压测      —— /api/entry + /api/recon（最大门店）
  B 写压测      —— 同一天整张表保存
  C 读写混合
  D 并发正确性  —— 同一台机并发写，看有没有丢更新 / 脏 audit / database is locked
  E 照片并发上传
"""
import concurrent.futures as cf
import io
import json
import statistics
import sys
import threading
import time
from collections import Counter

import requests

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import cli  # noqa: E402

BASE = cli.BASE
HEADERS = {"Authorization": "Bearer hq"}
S = requests.Session()
S.headers.update(HEADERS)

LOCK_ERRS = Counter()
TAG = threading.local()


def one(method, path, **kw):
    """带计时的单次请求；把服务端 5xx / 连接错误都收集起来。"""
    t0 = time.perf_counter()
    try:
        if method == "get":
            r = requests.get(BASE + path, headers=HEADERS, timeout=120, **kw)
        else:
            r = requests.post(BASE + path, headers=HEADERS, timeout=180, **kw)
        dt = time.perf_counter() - t0
        body = None
        try:
            body = r.json()
        except Exception:
            body = {}
        if r.status_code >= 400:
            LOCK_ERRS["HTTP %s %s" % (r.status_code, str(body.get("error"))[:40])] += 1
        return dt, r.status_code, body
    except Exception as e:
        dt = time.perf_counter() - t0
        LOCK_ERRS[type(e).__name__ + ":" + str(e)[:40]] += 1
        return dt, 0, {}


def pct(xs, p):
    if not xs:
        return 0
    xs = sorted(xs)
    i = min(len(xs) - 1, int(len(xs) * p))
    return xs[i]


def report(name, lat, dur, extra=""):
    n = len(lat)
    ok = n - sum(LOCK_ERRS.values())
    print("\n### %s" % name)
    print("  请求 %d 条 / %.1fs → %.1f req/s" % (n, dur, n / dur if dur else 0))
    print("  延迟 ms: p50=%.0f p90=%.0f p95=%.0f p99=%.0f max=%.0f"
          % (pct(lat, .5) * 1000, pct(lat, .9) * 1000, pct(lat, .95) * 1000,
             pct(lat, .99) * 1000, max(lat) * 1000))
    print("  错误 %d：%s" % (sum(LOCK_ERRS.values()), dict(LOCK_ERRS) or "无"))
    if extra:
        print("  " + extra)


def shop_ids():
    _c, bs = cli.get("/api/bootstrap")
    out = {s["code"]: s["id"] for s in bs["shops"]}
    return out


def run_pool(fn, n_threads, seconds=None, count=None):
    lat = []
    lock = threading.Lock()

    def worker(i):
        local = []
        if count is not None:
            for k in range(count):
                local.append(fn(i, k))
        else:
            end = time.time() + seconds
            while time.time() < end:
                local.append(fn(i, None))
        with lock:
            lat.extend(local)

    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=n_threads) as ex:
        list(ex.map(worker, range(n_threads)))
    return lat, time.time() - t0


def main():
    shops = shop_ids()
    # 找机台最多的店做读压测
    _c, bs = cli.get("/api/bootstrap")
    big = max(bs["shops"], key=lambda s: len(s.get("units") or []) if isinstance(s.get("units"), list) else 0)
    sid = shops["ST10"]
    day = bs["today"]
    for s in bs["shops"]:
        if s["code"] == "ST10":
            sid = s["id"]
    print("读压测门店:", [s["name"] for s in bs["shops"] if s["id"] == sid][0], sid)
    _c, e = cli.get("/api/entry", cli.HQ, shop_id=sid, day=day, kind="pusher")
    print("该店推币机台数:", len(e["rows"]))

    # ---------- A 读 ----------
    def rd(i, k):
        if i % 2:
            return one("get", "/api/recon", params={"shop_id": sid, "day": day, "kind": "pusher"})[0]
        return one("get", "/api/entry", params={"shop_id": sid, "day": day, "kind": "pusher"})[0]

    lat, dur = run_pool(rd, 20, seconds=12)
    report("A 读压测 20 并发（/api/entry + /api/recon）", lat, dur)

    lat, dur = run_pool(rd, 60, seconds=8)
    report("A2 读压测 60 并发", lat, dur)

    # ---------- B 写 ----------
    items = [{"unit_id": r["unit_id"], "in_r": 1000 + int(time.time()) % 997, "out_r": 900}
             for r in e["rows"]]

    def wr(i, k):
        body = {"shop_id": sid, "day": day, "items": items}
        return one("post", "/api/entry", json=body)[0]

    lat, dur = run_pool(wr, 12, seconds=12)
    report("B 写压测 12 并发 × %d 行/次" % len(items), lat, dur)

    # ---------- C 混合 ----------
    LOCK_ERRS.clear()
    mix_lat = []

    def mix(i, k):
        if i % 3 == 0:
            d, _c, _b = one("post", "/api/entry", json={"shop_id": sid, "day": day, "items": items})
            return d
        return one("get", "/api/recon", params={"shop_id": sid, "day": day, "kind": "pusher"})[0]

    lat, dur = run_pool(mix, 24, seconds=12)
    report("C 读写混合 24 并发（1/3 写）", lat, dur)

    # ---------- D 并发正确性 ----------
    LOCK_ERRS.clear()
    _c, ent = cli.get("/api/entry", cli.HQ, shop_id=sid, day=day, kind="pusher")
    unit = ent["rows"][0]
    uid = unit["unit_id"]
    mid = "2026-11-20"

    def same(i, k):
        return one("post", "/api/entry", json={
            "shop_id": sid, "day": mid,
            "items": [{"unit_id": uid, "in_r": 5000 + i, "out_r": 4000 + i}]})[0]

    lat, dur = run_pool(same, 16, count=3)
    _c, ent2 = cli.get("/api/entry", cli.HQ, shop_id=sid, day=mid, kind="pusher")
    final = next(r for r in ent2["rows"] if r["unit_id"] == uid)
    _c, au = cli.get("/api/audit", cli.HQ, shop_id=sid)
    n_audit = sum(1 for r in au["rows"] if r.get("day") == mid and r.get("unit_id") == uid)
    print("\n### D 同一台机 16 并发 ×3 次写（unit=%s）" % uid)
    print("  最终值 in_r=%s out_r=%s（应等于某一次写入，5000+i / 4000+i）"
          % (final["in_r"], final["out_r"]))
    print("  合法值集合: %s" % ([5000 + i for i in range(16)]))
    print("  audit 行数（该机该日）:", n_audit, "（16 次写覆盖同一台，理论应记下每一次变更）")
    print("  错误:", dict(LOCK_ERRS) or "无")
    # 有没有出现同一台机多行读数
    print("  读数行是否唯一:", "唯一" if isinstance(final["in_r"], (int, float)) else "异常")

    # ---------- E 照片并发 ----------
    LOCK_ERRS.clear()
    jpg = open("_tmp/sample.jpg", "rb").read()
    import base64
    b64 = base64.b64encode(jpg).decode()

    def ph(i, k):
        return one("post", "/api/photo", json={"shop_id": sid, "unit_id": uid, "day": day,
                                               "data": b64, "w": 800, "h": 600})[0]

    lat, dur = run_pool(ph, 10, count=2)
    _c, pics = cli.get("/api/photos", cli.HQ, shop_id=sid, day=day, unit_id=uid)
    print("\n### E 照片并发 10×2 张")
    print("  延迟 ms: p50=%.0f p95=%.0f max=%.0f" % (pct(lat, .5) * 1000, pct(lat, .95) * 1000,
                                                 max(lat) * 1000))
    print("  落库照片数:", len(pics.get("photos") or []), "（期望 20）")
    print("  错误:", dict(LOCK_ERRS) or "无")

    # ---------- F 提交（/api/fetch）并发 ----------
    LOCK_ERRS.clear()

    def ft(i, k):
        return one("post", "/api/fetch", json={"shop_id": sid, "day": day})[0]

    lat, dur = run_pool(ft, 6, count=1)
    print("\n### F /api/fetch 6 并发（宝点取数）")
    print("  延迟 ms:", ["%.0f" % (x * 1000) for x in lat])
    print("  错误:", dict(LOCK_ERRS) or "无")


if __name__ == "__main__":
    main()

