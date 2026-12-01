# -*- coding: utf-8 -*-
"""鲸舰：哪些机台其实是推币机，但当前判定收不到（分组空、名字不含“推币”）。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys
sys.path.insert(0, "/opt/meter")
import jingjian as J

for shop_no, label in (("23549", "苏州大悦城"), ("23738", "浏阳天虹")):
    base = "http://%s.jjtx.jingjianx.vip" % shop_no
    try:
        tok = J.login_shop(shop_no, "", base)
        ms, page = [], 1
        while True:
            j = J._request(base, "GET",
                           "/device/manager/machine/getmachines?page=%d&limit=100" % page,
                           None, tok)
            data = j.get("data") or []
            ms += data
            if len(data) < 100 or page >= 50:
                break
            page += 1
    except Exception as e:
        print(label, "失败", type(e).__name__, str(e)[:80]); continue

    print("== %s（%d 台）当前判定结果" % (label, len(ms)))
    got_pusher = []
    miss_like = []
    for m in ms:
        nm = (m.get("machineName") or "")
        g = (m.get("groupName") or "")
        b = (m.get("bdszhMachineName") or "")
        k = (m.get("kindName") or "")
        first = g or ("%s %s" % (nm, b)) or k
        if "推球" in g or "推球" in k:
            kind = "skip(推球)"
        elif "弹珠" in first or "出珠" in first:
            kind = "pachinko"
        elif "推币" in first:
            kind = "pusher"
        elif "弹珠" in k:
            kind = "pachinko"
        elif "推币" in k:
            kind = "pusher"
        else:
            kind = "skip"
        if kind == "pusher":
            got_pusher.append((nm, g, b, k))
        elif b and ("双挑三国" in b or "推币" in b or "推珠" in b):
            miss_like.append((nm, g, b, k, kind))

    print("   收到推币机: %d 台" % len(got_pusher))
    for x in got_pusher[:8]:
        print("      ", x)
    print("   疑似推币机但没收: %d 台" % len(miss_like))
    for x in miss_like[:12]:
        print("      ", x)
'''
_i, o, e = c.exec_command("cd /opt/meter && python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=300)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
