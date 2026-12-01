# -*- coding: utf-8 -*-
"""看鲸舰 /device/manager/machinegroup/getall 的 27 个分组，以及机台能不能按分组对上。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys, json, collections
sys.path.insert(0, "/opt/meter")
import jingjian as J

for shop_no, label in (("23549", "苏州大悦城"), ("23738", "浏阳天虹")):
    base = "http://%s.jjtx.jingjianx.vip" % shop_no
    tok = J.login_shop(shop_no, "", base)
    gs = J._request(base, "GET", "/device/manager/machinegroup/getall", None, tok).get("data") or []
    print("== %s 分组 %d 个" % (label, len(gs)))
    for g in gs[:12]:
        print("   ", {k: g.get(k) for k in list(g)[:5]})

    # 机台里 groupId / groupName 的分布
    ms, page = [], 1
    while True:
        j = J._request(base, "GET",
                       "/device/manager/machine/getmachines?page=%d&limit=100" % page, None, tok)
        d = j.get("data") or []
        ms += d
        if len(d) < 100 or page >= 50:
            break
        page += 1
    cnt = collections.Counter((m.get("groupName") or "(空)", m.get("groupId") or "(无)") for m in ms)
    print("   机台 %d 台，分组分布：" % len(ms))
    for (gname, gid), n in cnt.most_common(8):
        print("      %-22s %-38s %d 台" % (gname, gid, n))
'''
_i, o, e = c.exec_command("cd /opt/meter && python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=240)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
