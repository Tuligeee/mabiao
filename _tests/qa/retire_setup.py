import json, os, shutil, stat, paramiko
from pathlib import Path

ROOT = Path(r"C:\Users\Tuilge\Desktop\码表线上化")
APP = ROOT / "app"
DST = ROOT / "_tests" / "qa" / "retire"
(DST / "data").mkdir(parents=True, exist_ok=True)

files = ["server.py", "backend_sync.py", "shiruan.py", "jingjian.py", "baodian_login.py",
         "machine_type_map.json", "app.js", "app.css", "theme.css", "tokens.css",
         "ui.js", "index.html"]
for f in files:
    shutil.copy2(APP / f, DST / f)
if (DST / "vendor").exists():
    shutil.rmtree(DST / "vendor")
shutil.copytree(APP / "vendor", DST / "vendor")

cfg = json.load(open(r"C:\Users\Tuilge\Desktop\自动化合集\日报自动化\.server_ssh.json", encoding="utf-8"))
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(cfg["host"], username="root", password=cfg["password"], timeout=25)
sftp = c.open_sftp()
tmp = "/tmp/meter-prod-copy.db"
i, o, e = c.exec_command("python3 -c \"import sqlite3;src=sqlite3.connect('/opt/meter/data/meter.db');dst=sqlite3.connect('%s');src.backup(dst);dst.close();src.close()\"" % tmp)
print(o.read().decode(), e.read().decode())
sftp.get(tmp, str(DST / "data" / "meter.db"))
sftp.close()
c.exec_command("rm -f " + tmp)
c.close()
print("copied", (DST / "data" / "meter.db").stat().st_size)
