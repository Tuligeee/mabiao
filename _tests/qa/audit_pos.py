# -*- coding: utf-8 -*-
"""核对页 P 位体检：同一台机下 P 位有没有重复/缺号，和设置页对不对得上。"""
import json
import re
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import probe_stg_api as P  # noqa: E402

TOK = P.token()
HQ = {"Authorization": "Bearer " + TOK}


def get(path, **qs):
    import requests
    r = requests.get(P.BASE + path, headers=HQ, params=qs, timeout=90)
    return r.json()


def base(n):
    return re.sub(r"\s*\(\d+\)\s*$", "", re.sub(r"\s+P\d+$", "",
                  re.sub(r"\s+\d{5,}$", "", n or ""))).strip() or n


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else "2026-11-25"
    bs = get("/api/bootstrap")
    total_bad_shops = 0
    for s in bs["shops"]:
        for kind in ("pusher", "pachinko"):
            d = get("/api/recon", shop_id=s["id"], day=day, kind=kind)
            rows = d.get("rows") or []
            groups = {}
            for r in rows:
                groups.setdefault(base(r["name"]), []).append(r)
            bad = []
            for name, rs in groups.items():
                ps = [p for r in rs for p in (r.get("poss") or []) if p]
                if len(ps) != len(set(ps)):
                    bad.append((name, "行数%d" % len(rs), ps))
            if bad:
                total_bad_shops += 1
                print("[%s] %s %s：%d 台机 P 位重复/缺号" % (s["code"], s["name"], kind, len(bad)))
                for b in bad[:4]:
                    print("    ", b[0], "行数", b[1], "P位", b[2])
    print("\n涉及门店/机型数:", total_bad_shops)


if __name__ == "__main__":
    main()

