# -*- coding: utf-8 -*-
"""假的 cwsj（任务平台）账号中心，只给本机压测用。

token 规则：
    hq                 -> 总部账号
    store:<门店名>      -> 该门店的店长
    store:<门店名>:unbound -> 没绑门店的店长（测「未绑定」分支）
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SHOPS = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8788


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _j(self, code, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = {}
        if n:
            try:
                body = json.loads(self.rfile.read(n).decode())
            except Exception:
                body = {}
        if self.path.startswith("/api/login"):
            if (body.get("pwd") or "") == "bad":
                return self._j(401, {"error": "密码不对"})
            acc = body.get("account") or "hq"
            tok = "hq" if acc in ("hq", "HQ01", "17326228101") else "store:%s" % acc
            return self._j(200, {"token": tok})
        self._j(404, {"error": "nope"})

    def do_GET(self):
        auth = self.headers.get("Authorization") or ""
        tok = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not tok:
            return self._j(401, {"error": "缺少 token"})
        if tok == "hq":
            return self._j(200, {"me": {"id": "HQ01", "name": "总部测试", "type": "hq"}})
        if tok.startswith("store:"):
            parts = tok.split(":")
            import base64
            try:
                name = base64.urlsafe_b64decode(parts[1] + "===").decode("utf-8")
            except Exception:
                name = parts[1]
            unbound = len(parts) > 2 and parts[2] == "unbound"
            return self._j(200, {"me": {"id": "ST-" + name, "name": name,
                                        "brand": SHOPS.get(name) or name,
                                        "type": "store",
                                        "shop": None if unbound else "x"}})
        if tok.startswith("staff:"):
            # 人员账号（2026-12-14 起的真实形态）：staff:<人名>:<档位>:<门店名>
            # 门店名为空 = 总部身份；人名和门店名都用 base64 编码，避免中文冒号问题
            import base64
            parts = tok.split(":")

            def dec(s):
                try:
                    return base64.urlsafe_b64decode(s + "===").decode("utf-8")
                except Exception:
                    return s
            person = dec(parts[1]) if len(parts) > 1 else "测试员工"
            tier = dec(parts[2]) if len(parts) > 2 and parts[2] else "总部"
            store = dec(parts[3]) if len(parts) > 3 and parts[3] else ""
            in_hq = not store
            me = {
                "id": ("HQ-" + person) if in_hq else ("ST-" + store),
                "personId": "P-" + person, "name": person, "type": "staff",
                "tier": tier, "role": tier,
                "storeId": "HQ" if in_hq else store,
                "storeName": "总部" if in_hq else store,
                "isStore": (not in_hq) and tier in ("店长", "管理组", "技术"),
                "isMgmt": tier == "管理组", "isStaffRole": tier == "店员",
                "isHq": in_hq,
            }
            return self._j(200, {"me": me})
        return self._j(401, {"error": "登录已过期"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("stub cwsj on", PORT, "shops", len(SHOPS), flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
