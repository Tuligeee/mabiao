# -*- coding: utf-8 -*-
"""鲸舰两家店：机种名/分组/宝点机型/名字 四者组合分布。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import sys, collections
sys.path.insert(0, "/opt/meter")
import jingjian as J

for shop_no, shop_name in (("23549", "苏州大悦城"), ("23738", "浏阳天虹")):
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
        print("==", shop_name, "失败:", type(e).__name__, str(e)[:90])
        continue
    print("== %s 共 %d 台" % (shop_name, len(ms)))
    cnt = collections.Counter()
    for m in ms:
        nm = (m.get("machineName") or "")
        cnt[((m.get("kindName") or "-"), (m.get("groupName") or "-") or "(空)",
             (m.get("bdszhMachineName") or "-"),
             "名字含弹珠" if "弹珠" in nm else ("名字含推币" if "推币" in nm else "其他"))] += 1
    for (k, g, b, tag), n in cnt.most_common(10):
        print("   %3d台 机种=%-5s 分组=%-12s 宝点机型=%-8s %s" % (n, k, g, b, tag))
'''
_i, o, e = c.exec_command("cd /opt/meter && python3 - <<'PYEOF'\n%s\nPYEOF" % script, timeout=300)
print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
c.close()
