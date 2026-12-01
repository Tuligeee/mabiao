# -*- coding: utf-8 -*-
"""把码表核对库清回初始状态（只删业务数据，不动表结构）。

用法（服务器上）：
    python3 deploy/reset_data.py --db /opt/meter-stg/data/meter.db --yes
会先在同目录生成 meter.db.bak-<时间戳>，再清空。
"""
import argparse
import os
import shutil
import sqlite3
import time

# 清空顺序：先明细后主表
TABLES = [
    "readings", "photos", "photo", "comm_owner", "comms", "units", "machines",
    "card_daily", "machine_daily", "recon_notes", "audit", "frozen",
    "unit_resets", "shop_map", "shops",
]
KEEP_META = ("schema_version",)      # 其余 meta 一起清


def counts(c):
    out = {}
    for t in TABLES:
        try:
            out[t] = c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        except sqlite3.Error:
            continue
    try:
        out["meta"] = c.execute("SELECT COUNT(*) FROM meta").fetchone()[0]
    except sqlite3.Error:
        pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    if not a.yes:
        raise SystemExit("要真清空请加 --yes")

    bak = "%s.bak-%s" % (a.db, time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(a.db, bak)
    print("备份:", bak, os.path.getsize(bak), "字节")

    c = sqlite3.connect(a.db)
    before = counts(c)
    print("清空前:", before)
    c.execute("PRAGMA foreign_keys=OFF")
    for t in TABLES:
        try:
            c.execute("DELETE FROM %s" % t)
        except sqlite3.Error as e:
            print("  跳过 %s：%s" % (t, e))
    try:
        marks = ",".join("?" * len(KEEP_META))
        c.execute("DELETE FROM meta WHERE k NOT IN (%s)" % marks, KEEP_META)
    except sqlite3.Error:
        pass
    c.commit()
    try:
        c.execute("VACUUM")
    except sqlite3.Error:
        pass
    after = counts(c)
    print("清空后:", after)
    print("库大小:", os.path.getsize(a.db), "字节")
    c.close()


if __name__ == "__main__":
    main()
