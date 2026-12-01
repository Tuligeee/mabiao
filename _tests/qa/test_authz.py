# -*- coding: utf-8 -*-
"""权限矩阵：店长令牌不能读/写别家店的数据（2026-11-27 修 P0 越权后重写断言）。

期望口径（改完之后的契约）：
  · 店长带别家 shop_id 调任何接口 → 403「只能操作自己门店的数据」
  · 总部专用接口 → 403「只有总部能操作」
  · 写别家读数时，别家的数据一个字都不能变
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
from cli import HQ, get, post, tok_store  # noqa: E402

DATE = "2026-11-26"
STORE = "鄂州店"
DENY = "只能操作自己门店的数据"
HQONLY = "只有总部能操作"


def shop_by_kw(kw):
    _c, d = get("/api/bootstrap")
    for s in d["shops"]:
        if kw in s["name"]:
            return s
    raise SystemExit("找不到门店 " + kw)


def line(name, got, expect):
    ok = "OK  " if got == expect else "**NG**"
    print("%s %-44s 期望=%s 实际=%s" % (ok, name, expect, got))
    return got == expect


def main():
    bad = 0
    own = shop_by_kw("鄂州")
    oth = shop_by_kw("威海")
    me = get("/api/me", tok_store(STORE))[1]
    print("店长身份:", json.dumps(me, ensure_ascii=False))
    print("自己店:", own["name"], "| 别家店:", oth["name"])

    _c, other_entry = get("/api/entry", HQ, shop_id=oth["id"], day=DATE, kind="pusher")
    row = other_entry["rows"][0]
    print("用别家一台:", row["name"], row["unit_id"])

    tok = tok_store(STORE)

    print("\n--- 读 ---")
    for path, kw in (("/api/entry", {"day": DATE, "kind": "pusher"}),
                     ("/api/recon", {"day": DATE, "kind": "pusher"}),
                     ("/api/audit", {})):
        c, d = get(path, tok, shop_id=oth["id"], **kw)
        leak = bool(d.get("rows")) if isinstance(d, dict) else False
        bad += not line("GET %s 别家店" % path, (c, "泄漏=%s" % leak), (403, "泄漏=False"))

    c, d = get("/api/overview", tok)
    bad += not line("GET /api/overview（总部接口）", (c, d.get("error")), (403, HQONLY))

    c, d = get("/api/manage/machines", tok, shop_id=oth["id"])
    bad += not line("GET /api/manage/machines 别家店", (c, len(d.get("rows") or [])), (403, 0))

    print("\n--- 写 ---")
    c, d = post("/api/entry", {"shop_id": oth["id"], "day": DATE,
                               "items": [{"unit_id": row["unit_id"], "in_r": 999999,
                                          "out_r": 888888}]}, tok)
    bad += not line("POST /api/entry 写别家读数", (c, d.get("error")), (403, DENY))

    _c, after = get("/api/entry", HQ, shop_id=oth["id"], day=DATE, kind="pusher")
    hit = next((r for r in after["rows"] if r["unit_id"] == row["unit_id"]), None)
    bad += not line("  别家读数是否被改", None if not hit else (hit["in_r"], hit["out_r"]),
                    (None, None))

    for path, body in (("/api/fetch", {"shop_id": oth["id"], "day": DATE}),
                       ("/api/units", {"shop_id": oth["id"], "unit_id": row["unit_id"]}),
                       ("/api/shop/welcome", {"shop_id": oth["id"], "day": DATE}),
                       ("/api/manage/unit/save", {"shop_id": oth["id"], "id": row["unit_id"],
                                                  "name": "改名"}),
                       ("/api/manage/shop/values", {"shop_id": oth["id"], "bead_value": 9.9}),
                       ("/api/recon/note", {"shop_id": oth["id"], "day": DATE,
                                            "unit_id": row["unit_id"], "reason": "测试"})):
        c, d = post(path, body, tok)
        bad += not line("POST %s 别家店" % path, (c, d.get("error")), (403, DENY))

    c, d = post("/api/recon/freeze", {"shop_id": oth["id"], "day": DATE}, tok)
    bad += not line("POST /api/recon/freeze", (c, d.get("error")), (403, HQONLY))

    c, d = post("/api/setup/shops", {}, tok)
    bad += not line("POST /api/setup/shops（同步门店）", (c, d.get("error")), (403, HQONLY))

    print("\n失败 %d 条" % bad)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
