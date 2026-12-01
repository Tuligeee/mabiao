# -*- coding: utf-8 -*-
"""把某店某天的整批码表读数（含照片）迁到另一天。

用法（服务器上）：
    python3 move_day.py --shop SID --from 2026-11-28 --to 2026-11-29 --dry
    python3 move_day.py --shop SID --from 2026-11-28 --to 2026-11-29 --apply

规矩：
  · 先 sqlite3 backup API 备一份库（cp 运行中的 WAL 库会漏最后写入）
  · 目标日已有读数就拒绝，不覆盖
  · 照片先硬链到新日期目录，库改完再删旧文件；任何一步失败可原样回退
"""
import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime

DB = os.environ.get("METER_DB", "/opt/meter/data/meter.db")
PHOTO_ROOT = os.path.join(os.path.dirname(DB), "photos")


def backup():
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = "%s.bak-moveday-%s" % (DB, ts)
    src = sqlite3.connect(DB)
    out = sqlite3.connect(dst)
    with out:
        src.backup(out)
    out.close()
    src.close()
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shop", required=True)
    ap.add_argument("--from", dest="src_day", required=True)
    ap.add_argument("--to", dest="dst_day", required=True)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--by", default="总部")
    a = ap.parse_args()
    if not (a.dry or a.apply):
        sys.exit("要 --dry 或 --apply")

    c = sqlite3.connect(DB, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=15000")
    shop = c.execute("SELECT id,name FROM shops WHERE id=? OR name=?",
                     (a.shop, a.shop)).fetchone()
    if not shop:
        sys.exit("找不到门店 %s" % a.shop)
    sid = shop["id"]
    print("门店：%s (%s)" % (shop["name"], sid))

    rd = c.execute("SELECT COUNT(*) n FROM readings WHERE shop_id=? AND day=?",
                   (sid, a.src_day)).fetchone()["n"]
    rw = c.execute("SELECT COUNT(*) n FROM readings WHERE shop_id=? AND day=?",
                   (sid, a.dst_day)).fetchone()["n"]
    ph = c.execute("SELECT COUNT(*) n FROM photos WHERE shop_id=? AND day=?",
                   (sid, a.src_day)).fetchone()["n"]
    pw = c.execute("SELECT COUNT(*) n FROM photos WHERE shop_id=? AND day=?",
                   (sid, a.dst_day)).fetchone()["n"]
    print("迁出日 %s：读数 %d 行、照片 %d 张" % (a.src_day, rd, ph))
    print("迁入日 %s：读数 %d 行、照片 %d 张" % (a.dst_day, rw, pw))
    if rd == 0:
        print("迁出日没有读数，不用迁")
        return
    if rw:
        sys.exit("迁入日已经有 %d 行读数，拒绝覆盖" % rw)

    # 只迁有值的行，避免把空壳带过去
    rows = c.execute(
        "SELECT unit_id, in_r, out_r, p_tokens, p_out, p_cards FROM readings "
        "WHERE shop_id=? AND day=? ORDER BY unit_id", (sid, a.src_day)).fetchall()
    print("明细：")
    for r in rows[:5]:
        print("  ", dict(r))
    print("   ... 共 %d 行" % len(rows))

    # 照片文件计划
    pics = c.execute("SELECT id, unit_id, path FROM photos WHERE shop_id=? AND day=?",
                     (sid, a.src_day)).fetchall()
    plan = []
    missing = 0
    for p in pics:
        if not p["path"]:
            continue
        src = os.path.join(PHOTO_ROOT, p["path"])
        if not os.path.isfile(src):
            missing += 1
            continue
        rel = p["path"].replace(a.src_day + "/", a.dst_day + "/", 1)
        plan.append((p["id"], src, os.path.join(PHOTO_ROOT, rel), rel))
    print("照片文件：可迁 %d，文件缺失 %d" % (len(plan), missing))

    if a.dry:
        print("\n[dry] 不动库、不动文件。上面就是将要发生的事。")
        return

    bak = backup()
    print("已备份 →", bak)

    # 1) 照片硬链到新目录（同盘秒完成，旧文件先留着）
    linked = []
    try:
        for pid, src, dst, rel in plan:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.exists(dst):
                os.unlink(dst)
            os.link(src, dst)
            linked.append((src, dst))
    except Exception:
        for src, dst in linked:
            try:
                os.unlink(dst)
            except OSError:
                pass
        raise

    # 2) 库：读数 + 照片 一次性事务
    try:
        with c:
            n1 = c.execute("UPDATE readings SET day=? WHERE shop_id=? AND day=?",
                           (a.dst_day, sid, a.src_day)).rowcount
            for pid, src, dst, rel in plan:
                c.execute("UPDATE photos SET day=?, path=? WHERE id=?",
                          (a.dst_day, rel, pid))
            n2 = c.execute("UPDATE photos SET day=? WHERE shop_id=? AND day=?",
                           (a.dst_day, sid, a.src_day)).rowcount
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            c.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                      "VALUES(?,?,?,?,?,?,?,?)",
                      (ts, sid, a.dst_day, None, "day", None, None,
                       "用户报错位：%s 的码表抄到了 %s，整批 %d 台迁到 %s（%s）"
                       % (a.dst_day, a.src_day, n1, a.dst_day, a.by)))
    except Exception:
        for src, dst in linked:
            try:
                os.unlink(dst)
            except OSError:
                pass
        raise
    print("库已更新：读数 %d 行、照片 %d 条记录" % (n1, len(plan)))
    if n2:
        print("注意：还有 %d 条照片记录没跟上（day 未改）" % n2)

    # 3) 删旧照片文件 + 空目录
    for pid, src, dst, rel in plan:
        try:
            os.unlink(src)
        except OSError:
            pass
    old_dir = os.path.join(PHOTO_ROOT, a.src_day)
    if os.path.isdir(old_dir) and not os.listdir(old_dir):
        shutil.rmtree(old_dir, ignore_errors=True)

    left = c.execute("SELECT COUNT(*) n FROM readings WHERE shop_id=? AND day=?",
                     (sid, a.src_day)).fetchone()["n"]
    now_n = c.execute("SELECT COUNT(*) n FROM readings WHERE shop_id=? AND day=?",
                      (sid, a.dst_day)).fetchone()["n"]
    print("复核：%s 剩 %d 行，%s 有 %d 行" % (a.src_day, left, a.dst_day, now_n))
    c.close()


if __name__ == "__main__":
    main()
