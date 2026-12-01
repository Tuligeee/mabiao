# -*- coding: utf-8 -*-
"""去掉正式站 /meter/ 的访问口令门（只改这一段，别动其它站的口令门）。"""
import io
import json

import paramiko

cfg = json.load(io.open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json",
                        encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)

script = r'''
import io, time, shutil, re
P = "/etc/nginx/sites-available/default"
s = io.open(P, encoding="utf-8").read()
bak = P + ".bak-nogate-" + time.strftime("%Y%m%d-%H%M%S")
shutil.copy2(P, bak)
print("备份:", bak)

i = s.find("location /meter/ {")
assert i > 0, "找不到 location /meter/ {"
j = s.find("proxy_pass", i)
block = s[i:j]
new_block = block.replace("    auth_request         /_cwsj_gate;\n",
                          "    # 口令门已按需去掉（2026-11-27）\n")
new_block = re.sub(r"[ \t]*error_page\s+401\s*=\s*@cwsj_login;\n", "", new_block)
assert new_block != block, "这段里没有口令门的两行"
s = s[:i] + new_block + s[j:]
io.open(P, "w", encoding="utf-8").write(s)
print("已注释掉 /meter/ 的口令门")
print("---- 改后这一段 ----")
print(s[i:s.find("proxy_pass", i)][:400])
'''
_i, o, e = c.exec_command("python3 - <<'EOF'\n%s\nEOF" % script, timeout=120)
print((o.read() + e.read()).decode("utf-8", "replace"))
c.close()
