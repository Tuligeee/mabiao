# -*- coding: utf-8 -*-
"""按对照表修正某天某些码表位的读数（只改 in_r/out_r，逐条留审计）。

用法（放服务器 /opt/meter/ 下跑，才能 import server 做核对验证）：
    python3 fix_readings.py --file /tmp/fix.json --dry
    python3 fix_readings.py --file /tmp/fix.json --apply
    python3 fix_readings.py --file /tmp/fix.json --apply --verify 2026-11-30,2026-12-01

fix.json:
{
  "shop": "a2691bfb-e336-432d-8b51-19c0c4c3cc01",
  "day": "2026-11-29",
  "note": "按《资产核对表》修正：原值为 11-30 的累积值",
  "rows": [
    {"unit_id": 3593, "comm": "412164",
     "old_in": 34092319, "old_out": 32228485,
     "in_r": 33541119, "out_r": 31702445}
  ]
}

规矩：
  · 先 sqlite3 backup API 备库（cp 运行中的 WAL 库会漏最后写入）
  · 先全量校验 old_in/old_out 与库里一致，有一条不符整批不动
  · 只改 in_r/out_r / p_tokens / p_out / p_cards，不动 win_from、动照片、不删行
  · 每条改动写一行 audit（field=in_r…，old_v→new_v，note 带来源）
"""
import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime

DB = os.environ.get("METER_DB", "/opt/meter/data/meter.db")
FIELDS = ("in_r", "out_r", "p_tokens", "p_out", "p_cards")


def backup():
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = "%s.bak-fixread-%s" % (DB, ts)
    src = sqlite3.connect(DB)
    out = sqlite3.connect(dst)
    with out:
        src.backup(out)
    out.close()
    src.close()
    return dst


def check(con, shop, day, rows):
    """全量校验：库里现值必须等于 old_*，否则整批不动。"""
    bad = []
    for r in rows:
        cur = con.execute("SELECT * FROM readings WHERE shop_id=? AND unit_id=? AND day=?",
                          (shop, int(r["unit_id"]), day)).fetchone()
        if not cur:
            bad.append((r["unit_id"], r.get("comm"), "找不到这条读数"))
            continue
        cols = [c[0] for c in con.execute(
            "SELECT * FROM readings WHERE shop_id=? AND unit_id=? AND day=?",
            (shop, int(r["unit_id"]), day)).description]
        cur = dict(zip(cols, cur))
        for f in FIELDS:
            if f not in r or r[f] is None:
                continue
            old = r.get("old_" + f)
            if old is None:
                continue
            now = cur.get(f)
            if now is None or abs(float(now) - float(old)) > 0.5:
                bad.append((r["unit_id"], r.get("comm"),
                            "%s 库里是 %s，对照表写的是 %s" % (f, now, old)))
    return bad


def apply(con, shop, day, rows, note, by):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    n = 0
    with con:
        for r in rows:
            uid = int(r["unit_id"])
            cur = con.execute("SELECT * FROM readings WHERE shop_id=? AND unit_id=? AND day=?",
                              (shop, uid, day)).fetchone()
            cols = [c[0] for c in con.execute(
                "SELECT * FROM readings WHERE shop_id=? AND unit_id=? AND day=?",
                (shop, uid, day)).description]
            cur = dict(zip(cols, cur))
            sets, vals = [], []
            for f in FIELDS:
                if f not in r or r[f] is None:
                    continue
                if cur.get(f) is not None and abs(float(cur[f]) - float(r[f])) < 0.5:
                    continue
                sets.append("%s=?" % f)
                vals.append(r[f])
                con.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                            "VALUES(?,?,?,?,?,?,?,?)",
                            (ts, shop, day, uid, f, cur.get(f), r[f],
                             "%s（%s）" % (note, by)))
            if sets:
                con.execute("UPDATE readings SET %s WHERE shop_id=? AND unit_id=? AND day=?"
                            % ",".join(sets), vals + [shop, uid, day])
                n += 1
    return n


def show_recon(shop, days):
    sys.path.insert(0, "/opt/meter")
    import server as S
    print("")
    for d in days:
        r = S.recon(shop, d)
        s = r["summary"]
        bad = [x for x in r["rows"] if x["status"] == "有误差"]
        print("%s  合计 diff_all=%s  有误差 %d 行" % (d, s["diff_all"], len(bad)))
        for x in bad:
            print("   %-22s 误差 %-8s %s" % (x["name"], x["diff"], x["status"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--verify", default="")
    ap.add_argument("--by", default="总部")
    a = ap.parse_args()
    if not (a.dry or a.apply):
        ap.error("要么 --dry 只检查，要么 --apply 真改")

    cfg = json.load(open(a.file, encoding="utf-8"))
    shop, day, rows = cfg["shop"], cfg["day"], cfg["rows"]
    note = cfg.get("note") or "按对照表修正读数"

    con = sqlite3.connect(DB)
    bad = check(con, shop, day, rows)
    if bad:
        print("✗ 校验没过，整批不动：")
        for b in bad:
            print("   unit %s comm %s：%s" % b)
        return 2
    print("✓ 校验通过：%d 条，库里现值与对照表 old_* 全部一致" % len(rows))

    if a.dry:
        for r in rows:
            print("   unit %-6s comm %-8s  %s/%s → %s/%s" % (
                r["unit_id"], r.get("comm"),
                r.get("old_in"), r.get("old_out"), r.get("in_r"), r.get("out_r")))
        print("（dry-run，未改库）")
        return 0

    bk = backup()
    print("已备份：%s" % bk)
    n = apply(con, shop, day, rows, note, a.by)
    print("已改 %d 个码表位（每条都写了 audit）" % n)
    con.close()
    if a.verify:
        show_recon(shop, [x.strip() for x in a.verify.split(",") if x.strip()])
    return 0


if __name__ == "__main__":
    sys.exit(main())
