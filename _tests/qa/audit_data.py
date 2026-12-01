# -*- coding: utf-8 -*-
"""数据侧体检：把 20 家店的录入/核对结果拉下来，找「页面会长成 '-'/空/异常」的地方。

只看，不写。跑在 stg 上。
"""
import json
import sys
from collections import Counter

import requests

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import probe_stg_api as P  # noqa: E402

TOK = P.token()
HQ = {"Authorization": "Bearer " + TOK}


def get(path, **qs):
    r = requests.get(P.BASE + path, headers=HQ, params=qs, timeout=90)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text[:200]


def main():
    _c, bs = get("/api/bootstrap")
    shops = bs["shops"]
    today = sys.argv[1] if len(sys.argv) > 1 else bs["today"]
    print("today =", today, "| 门店", len(shops))
    grand = Counter()
    detail = []
    for s in shops:
        row = {"shop": s["name"], "code": s.get("code"), "provider": s.get("provider")}
        for kind in ("pusher", "pachinko"):
            c1, e = get("/api/entry", shop_id=s["id"], day=today, kind=kind)
            c2, r = get("/api/recon", shop_id=s["id"], day=today, kind=kind)
            if c1 != 200 or c2 != 200:
                row[kind] = {"entry_code": c1, "recon_code": c2}
                continue
            erows, rrows = e["rows"], r["rows"]
            st = Counter(x["status"] for x in rrows)
            row[kind] = {
                "entry": len(erows), "recon": len(rrows),
                "status": dict(st),
                "no_brand": sum(1 for x in erows if x["kind"] == "pachinko" and not x.get("brand")),
                "no_fields": sum(1 for x in erows if x["kind"] == "pachinko" and not x.get("fields")),
                "no_pos": sum(1 for x in erows
                              for pc in (x.get("pcomms") or []) if not pc.get("p")),
                "no_comm": sum(1 for x in erows if not (x.get("comms") or [])),
                "fields_sets": {"+".join(k): v for k, v in
                                Counter(tuple(x.get("fields") or []) for x in erows).items()},
                "p_no_win": sum(1 for x in rrows if x["kind"] == "pachinko"
                                and x.get("p") and x["p"].get("win") is None),
                "p_no_cost": sum(1 for x in rrows if x["kind"] == "pachinko"
                                 and x.get("p") and x["p"].get("cost_rate") is None),
                "p_has_cards": sum(1 for x in rrows if x["kind"] == "pachinko"
                                   and x.get("p") and x["p"].get("cards")),
                "no_diff": sum(1 for x in rrows if x.get("diff") is None),
                "no_up": sum(1 for x in rrows if x.get("up") is None),
                "neg": sum(1 for x in rrows if (x.get("meter_in") or 0) < 0),
            }
            if kind == "pachinko":
                for x in rrows:
                    if x.get("p") and x["p"].get("win") is None and x["p"].get("tokens") is not None:
                        detail.append({"shop": s["name"], "unit": x["name"],
                                       "tokens": x["p"].get("tokens"),
                                       "out_incl": x["p"].get("out_incl"),
                                       "per_coin": x["p"].get("per_coin")})
        print(json.dumps(row, ensure_ascii=False))
    print("\n弹珠机「有投珠但中奖出珠为空」的行数:", len(detail))
    for d in detail[:15]:
        print("  ", json.dumps(d, ensure_ascii=False))


if __name__ == "__main__":
    main()
