# -*- coding: utf-8 -*-
"""用【当前工作区代码】+ stg 库副本，验证「每次提交多造机台」这个 P0 是否已修。

步骤：拉一份全新 stg 库副本 → 起实例 → 对同一家店连打 N 次 /api/fetch → 每次数单元/卡头/空壳。
"""
import io
import json
import os
import shutil
import sqlite3
import sys
import time

import paramiko
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
APP = os.path.join(REPO, "app")
INST = os.path.join(HERE, "inst2")
CFG = r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json"
BASE = "http://127.0.0.1:8912"
H = {"Authorization": "Bearer hq"}


def pull():
    os.makedirs(os.path.join(INST, "data"), exist_ok=True)
    for f in ("server.py", "index.html", "app.js", "app.css", "ui.js", "theme.css",
              "tokens.css", "jingjian.py", "shiruan.py", "baodian_login.py",
              "machine_type_map.json"):
        shutil.copy2(os.path.join(APP, f), os.path.join(INST, f))
    shutil.copytree(os.path.join(APP, "vendor"), os.path.join(INST, "vendor"),
                    dirs_exist_ok=True)
    cfg = json.load(io.open(CFG, encoding="utf-8"))
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)
    sftp = c.open_sftp()
    sftp.get("/opt/meter-stg/data/meter.db", os.path.join(INST, "data", "meter.db"))
    sftp.close()
    c.close()
    print("拉好库:", os.path.getsize(os.path.join(INST, "data", "meter.db")))


def counts(shop_id):
    c = sqlite3.connect(os.path.join(INST, "data", "meter.db"))
    c.row_factory = sqlite3.Row
    q = lambda s, *a: c.execute(s, a).fetchone()[0]
    n_units = q("SELECT COUNT(*) FROM units WHERE shop_id=?", shop_id)
    n_comm = q("SELECT COUNT(*) FROM comms WHERE unit_id IN "
               "(SELECT id FROM units WHERE shop_id=?)", shop_id)
    n_shell = q("""SELECT COUNT(*) FROM units u WHERE u.shop_id=? AND NOT EXISTS
        (SELECT 1 FROM comms m WHERE m.unit_id=u.id) AND NOT EXISTS
        (SELECT 1 FROM readings r WHERE r.unit_id=u.id)""", shop_id)
    n_mach = q("SELECT COUNT(*) FROM machines WHERE shop_id=?", shop_id)
    c.close()
    return dict(units=n_units, comms=n_comm, shells=n_shell, machines=n_mach)


def fetch(shop_id, day):
    t0 = time.time()
    r = requests.post(BASE + "/api/fetch", headers=H, json={"shop_id": shop_id, "day": day},
                      timeout=180)
    return r.status_code, r.text[:120], round(time.time() - t0, 1)


def main():
    if "--no-pull" not in sys.argv:
        pull()
    shops = requests.get(BASE + "/api/bootstrap", headers=H, timeout=60).json()["shops"]
    for code in ("ST10", "ST07"):
        sid = [s["id"] for s in shops if s["code"] == code][0]
        print("\n=== %s %s ===" % (code, [s["name"] for s in shops if s["code"] == code][0]))
        print("  起始:", counts(sid))
        for i in range(3):
            st, txt, sec = fetch(sid, "2026-11-26")
            print("  第%d次 fetch: %s %s %ss → %s" % (i + 1, st, txt, sec, counts(sid)))
        # 页面侧再看一次：同一天核对页有多少行、P 位是否还重复
        for kind in ("pusher", "pachinko"):
            d = requests.get(BASE + "/api/recon", headers=H,
                             params={"shop_id": sid, "day": "2026-11-26", "kind": kind},
                             timeout=90).json()
            rows = d.get("rows") or []
            import collections
            dup = [k for k, v in collections.Counter(
                c for r in rows for c in (r.get("comms") or [])).items() if v > 1]
            ps = collections.Counter(p for r in rows for p in (r.get("poss") or []) if p)
            print("  核对页 %s: %d 行，重复卡头 %s，P位分布 %s"
                  % (kind, len(rows), dup[:5], dict(ps)))


if __name__ == "__main__":
    main()
