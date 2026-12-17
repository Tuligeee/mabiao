# -*- coding: utf-8 -*-
"""码表核对 · 本地服务

只做三件事：
  1. 收码表读数（人工填）
  2. 从宝点拉上币/下币（两个接口）
  3. 按机器算收币误差

依赖：Python 标准库 + requests（宝点签名用 hashlib，不需要额外包）
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
DATA.mkdir(exist_ok=True)
DB = DATA / "meter.db"

# 宝点会话模块：本机和服务器各一份，按存在性选
_SHARED_CANDIDATES = [
    os.environ.get("BD_SHARED") or "",
    r"C:\Users\Tuilge\Desktop\自动化合集\_shared",
    "/opt/日报自动化_服务器部署包/_shared",
]
SHARED = next((x for x in _SHARED_CANDIDATES if x and os.path.isdir(x)), _SHARED_CANDIDATES[1])

# 机台类型映射：优先用同目录那份，部署时一起上传
TYPE_MAP = str(BASE / "machine_type_map.json")
if not os.path.exists(TYPE_MAP):
    TYPE_MAP = r"C:\Users\Tuilge\WorkBuddy\2026-11-09-09-07-51\machine_type_map.json"

EXCEL = r"C:\Users\Tuilge\Desktop\资产核对表-鄂州店.xlsx"

API = "https://api.degrade.xhyun.vip"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

DEFAULT_SHOP = "纯玩世界鄂州吾悦店"
AUTOSEED = (os.environ.get("METER_AUTOSEED") or "").strip() in ("1", "true", "yes")
HIDDEN_GROUPS = {"宝点集团"}      # 内部测试店，不进界面

# 不在码表里出现的门店：测试店、已关店
HIDDEN_SHOPS = ("\u60a6\u52a8\u4e91\u5c55\u5385\u5e97", "\u7535\u73a9\u4e91\u4f53\u9a8c\u5e97", "\u7efc\u5408\u573a\u5730\u4e91\u4f53\u9a8c\u5e97", "\u7687\u4e0a\u5feb\u70b9-\u6cf0\u5b89\u543e\u60a6\u5e97")

# 任务管理平台（cwsj）：账号体系共用它的，不另建一套
CWSJ_BASE = os.environ.get("CWSJ_BASE", "http://47.114.33.192/cwsj")
# 单点登录：开了以后码表不再出自己的登录页，没登录就跳任务平台登录页再回来
# 路径是同源相对路径（域名 /cwsj/meter-stg/ -> ../cwsj-stg/，IP /meter-stg/ -> /cwsj-stg/）
SSO = (os.environ.get("METER_SSO") or "").strip() in ("1", "true", "yes")
LOGIN_PATH = (os.environ.get("METER_LOGIN_PATH") or "").strip()
ACTOR = threading.local()          # 当前请求的身份
_ME_CACHE: dict[str, tuple] = {}   # token -> (expire_ts, me)


class AuthError(Exception):
    pass


class NotFound(Exception):
    """要操作的东西不存在了（机台被删、归属悬空）：回 404 给前端提示，别当 500。"""


def cwsj_login(account: str, pwd: str) -> dict:
    """用任务平台的账号登录，换回它的 JWT。"""
    import requests as _rq
    try:
        r = _rq.post(CWSJ_BASE + "/api/login",
                     json={"account": account, "pwd": pwd}, timeout=20)
    except Exception as e:
        raise AuthError("连不上任务平台：%s" % e)
    if r.status_code != 200:
        raise AuthError("账号或密码不对")
    data = r.json() or {}
    tok = data.get("token")
    if not tok:
        raise AuthError("任务平台没返回 token")
    return {"token": tok}


def cwsj_me(token: str, store: str = "") -> dict:
    """拿 token 去任务平台换身份，60 秒缓存。"""
    import requests as _rq
    now_ts = time.time()
    _ck = token + "|" + store
    hit = _ME_CACHE.get(_ck)
    if hit and hit[0] > now_ts:
        return hit[1]
    try:
        _h = {"Authorization": "Bearer " + token}
        if store:
            _h["X-CWSJ-Store"] = store
        r = _rq.get(CWSJ_BASE + "/api/bootstrap", headers=_h, timeout=20)
    except Exception as e:
        raise AuthError("连不上任务平台：%s" % e)
    if r.status_code != 200:
        raise AuthError("登录已过期，请重新登录")
    me = (r.json() or {}).get("me") or {}
    if not me:
        raise AuthError("任务平台没返回身份")
    _ME_CACHE[_ck] = (now_ts + 60, me)
    note_visit(me, token)
    return me


def ensure_codes():
    """给门店和每块码表补稳定编号（活码用），并补位置号 P1..Pn。"""
    with conn() as c:
        scols = [r["name"] for r in c.execute("PRAGMA table_info(shops)")]
        if "provider" not in scols:
            c.execute("ALTER TABLE shops ADD COLUMN provider TEXT DEFAULT 'baodian'")
        if "jj_base" not in scols:
            c.execute("ALTER TABLE shops ADD COLUMN jj_base TEXT")
        if "jj_shop_id" not in scols:
            c.execute("ALTER TABLE shops ADD COLUMN jj_shop_id TEXT")
        if "jj_chain_id" not in scols:
            c.execute("ALTER TABLE shops ADD COLUMN jj_chain_id TEXT")
        if "code" not in scols:
            c.execute("ALTER TABLE shops ADD COLUMN code TEXT")
        ucols = [r["name"] for r in c.execute("PRAGMA table_info(units)")]
        if "from_day" not in ucols:
            c.execute("ALTER TABLE units ADD COLUMN from_day TEXT")
        if "to_day" not in ucols:
            c.execute("ALTER TABLE units ADD COLUMN to_day TEXT")
        if "code" not in ucols:
            c.execute("ALTER TABLE units ADD COLUMN code TEXT")
        if "pos" not in ucols:
            c.execute("ALTER TABLE units ADD COLUMN pos INTEGER")
        if "beads_per_coin" not in scols:
            c.execute("ALTER TABLE shops ADD COLUMN beads_per_coin REAL")
        if "brand" not in ucols:
            c.execute("ALTER TABLE units ADD COLUMN brand TEXT")

        # 门店编号：和任务平台对齐，直接用它的门店 ID（ST01..）；没对齐的才临时编 S01..
        todo = [dict(r) for r in c.execute(
            "SELECT id FROM shops WHERE code IS NULL OR code='' ORDER BY name")]
        used = {r["code"] for r in c.execute("SELECT code FROM shops WHERE code<>''") if r["code"]}
        k = 1
        for r in todo:
            while ("S%02d" % k) in used:
                k += 1
            c.execute("UPDATE shops SET code=? WHERE id=?", ("S%02d" % k, r["id"]))
            used.add("S%02d" % k)

        # 码表编号 {门店编号}-{序号}：从这家店已有的最大序号往后接，
        # 否则新增/拆分出来的机台会拿到已经被占用的编号（曾撞过一次）
        shops = {r["id"]: r["code"] for r in c.execute("SELECT id, code FROM shops")}
        seq = {}
        for r in c.execute("SELECT shop_id, code FROM units WHERE code IS NOT NULL AND code<>''"):
            m = re.match(r".*-(\d+)$", r["code"] or "")
            if m:
                seq[r["shop_id"]] = max(seq.get(r["shop_id"], 0), int(m.group(1)))
        rows = [dict(r) for r in c.execute(
            "SELECT id, shop_id FROM units WHERE code IS NULL OR code='' ORDER BY shop_id, id")]
        for r in rows:
            k2 = seq.get(r["shop_id"], 0) + 1
            seq[r["shop_id"]] = k2
            c.execute("UPDATE units SET code=? WHERE id=?",
                      ("%s-%03d" % (shops.get(r["shop_id"]) or "X", k2), r["id"]))

        # 机台品牌：没填过的按机台名自动补一次，之后以库里存的为准。
        # 拆出来的「机台名 P2」以前会把「P」带进品牌（弹弹乐3人位001 P），这里一并改回来；
        # 只动结尾是「 P」的假品牌，人工设过的不碰。
        for r in c.execute("SELECT id, name, brand FROM units WHERE kind='pachinko' "
                           "AND (brand IS NULL OR brand='' OR brand LIKE '% P')"):
            b = unit_brand(r["name"])
            if b and b != (r["brand"] or ""):
                c.execute("UPDATE units SET brand=? WHERE id=?", (b, r["id"]))

        # 位置号：同一台机下按通讯ID顺序重排 P1..Pn。
        # 每次都全量重算 —— 只补 NULL 的话，删掉重建的机台会停在 P1（可乐风暴撞过一次）。
        rows = [dict(r) for r in c.execute(
            "SELECT u.id, u.shop_id, u.name, u.machine_id, u.pos, "
            "  (SELECT MIN(comm_id) FROM comms WHERE unit_id=u.id) AS first_comm "
            "FROM units u ORDER BY u.shop_id, u.name, u.id")]
        groups = {}
        for r in rows:
            # 有机器就按机器归组；没有才退回按名字
            if r.get("machine_id"):
                key = (r["shop_id"], "m%d" % r["machine_id"])
            else:
                base = re.sub(r"[\s\-_]+\d+$", "", r["name"]).strip() or r["name"]
                key = (r["shop_id"], base)
            groups.setdefault(key, []).append(r)
        for _key, items in groups.items():
            used = {it["pos"] for it in items if it.get("pos")}
            nxt = 1
            # 已分配过的 P 位不再重排：贴纸印了 P1..Pn，换卡头不该让它变
            for it in sorted(items, key=lambda x: (x["first_comm"] or "999999", x["id"])):
                if it.get("pos"):
                    continue
                while nxt in used:
                    nxt += 1
                c.execute("UPDATE units SET pos=? WHERE id=?", (nxt, it["id"]))
                used.add(nxt)

        # 启用中的码表位不该还留着停用日：停用那天记下的 to_day 会在后来编辑机台
        # 重新启用时没被清掉，填写页按 active 显示、核对页按 to_day 过滤，两边就分叉了。
        c.execute("UPDATE units SET to_day=NULL WHERE active=1 AND to_day IS NOT NULL")


def machine_of(uid: int) -> str:
    """码表 → 它所属机台的基础名"""
    with conn() as c:
        r = c.execute("SELECT name FROM units WHERE id=?", (uid,)).fetchone()
    if not r:
        return ""
    return re.sub(r"\s+\d{5,}$", "", r["name"]).strip() or r["name"]


def norm_store(s: str) -> str:
    """门店名归一化：去集团前缀、空格、连字符、店字尾。"""
    t = str(s or "").strip()
    for pre in ("乐掌门", "慢车道", "纯玩世界", "夹机同学", "宝点集团"):
        t = t.replace(pre, "")
    t = re.sub(r"[\s\-—·()（）]", "", t)
    if t.endswith("店") and len(t) > 2:
        t = t[:-1]
    return t


def resolve_shop(me: dict) -> str | None:
    """把任务平台的门店身份映射到我们的 shops 行。

    先查手工绑定，再按名字精确匹配，最后按包含匹配（唯一才算）。
    """
    key = str(me.get("id") or me.get("name") or "")
    with conn() as c:
        row = c.execute("SELECT shop_id FROM shop_map WHERE cwsj_key=?", (key,)).fetchone()
        if row:
            return row["shop_id"]

        marks = ",".join("?" * len(HIDDEN_GROUPS))
        shops = [dict(r) for r in c.execute(
            "SELECT id,name FROM shops WHERE COALESCE(group_name,'') NOT IN (%s)" % marks,
            tuple(HIDDEN_GROUPS))]
        # 任务平台的 name 是「杭州店」这种简称，brand 才是和码表一致的全名，
        # 所以先拿 brand 匹配，再退回 name（2026-11-26 修：ST16 杭州店绑不上）
        tries = [x for x in ((me.get("brand") or "").strip(), (me.get("name") or "").strip()) if x]
        name = tries[-1] if tries else ""
        cands = []
        for cand_name in tries:
            n = norm_store(cand_name)
            if not n:
                continue
            cands = [s for s in shops if norm_store(s["name"]) == n]
            if not cands:
                # 包含匹配：「鄂州」↔「鄂州吾悦」
                cands = [s for s in shops
                         if n in norm_store(s["name"]) or norm_store(s["name"]) in n]
            if len(cands) == 1:
                name = cand_name
                break

        if len(cands) == 1:
            c.execute("INSERT OR REPLACE INTO shop_map(cwsj_key,shop_id) VALUES(?,?)",
                      (key, cands[0]["id"]))
            if not os.environ.get("METER_QUIET"):
                print("[bind] %r -> %s" % (name, cands[0]["name"]), flush=True)
            return cands[0]["id"]
        if not os.environ.get("METER_QUIET"):
            print("[bind] 未匹配 cwsj=%r key=%r 候选=%s | 本地门店=%s"
                  % (name, key, [x["name"] for x in cands] or "无",
                     " / ".join(s["name"] for s in shops)), flush=True)
    return None


def actor() -> dict | None:
    return getattr(ACTOR, "me", None)


def is_store_actor(a=None) -> bool:
    """门店身份：老门店账号 type=store；新「一人一账号」看档位（店长/管理组/技术）。
    2026-12-11：人员账号的 tier 决定能不能按门店身份进码表。"""
    a = a if a is not None else actor()
    if not a:
        return False
    if a.get("type") == "store" or a.get("isStore"):
        return True
    if a.get("type") == "staff" and not a.get("isHq"):
        return a.get("tier") in ("店长", "管理组", "技术")
    return False


def shop_identity(a):
    """人员账号的 id/name 是人，要换成 storeId/storeName 才能对上码表的店。"""
    a = a or {}
    if a.get("type") == "store" or not (a.get("isStore") or a.get("storeId")):
        return a
    b = dict(a)
    b["id"] = a.get("storeId") or a.get("id")
    b["name"] = a.get("storeName") or a.get("name")
    return b


def is_store() -> bool:
    a = actor()
    return is_store_actor(a)


def one(v) -> str:
    """参数取值：可能是字符串，也可能是列表（query 是列表，JSON body 是字符串）。

    以前统一写 `(x or [""])[0]`，遇到字符串就只取第一个字符 ——
    鄂州店扫码后存成了 `meter-3.json` 而不是 `meter-3be437fd-….json`，
    于是「扫完还是宝点登录」（2026-11-26 踩过）。
    """
    if isinstance(v, (list, tuple)):
        return str(v[0]) if v else ""
    return str(v or "")


def guard_shop(shop_id: str) -> str:
    """门店身份只能碰自己的店；总部放行。"""
    a = actor()
    if not is_store_actor(a):
        return shop_id
    own = resolve_shop(shop_identity(a))
    if not own:
        raise AuthError("门店未绑定：任务平台里是「%s」" % (a.get("name") or "?") + "，请联系总部")
    if shop_id and str(shop_id) != str(own):
        raise AuthError("只能操作自己门店的数据")
    return own


def require_hq():
    a = actor()
    if is_store_actor(a):
        raise AuthError("只有总部能操作")
SCOPE_CLASS = "推币机"          # 参与码表核对的机台大类
# 对外地址：二维码要编这个，而不是反代回源时的 IP
PUBLIC_BASE = (os.environ.get("METER_PUBLIC_BASE") or "").rstrip("/")

SHARED_TEAM = "屏幕机"          # 该子类型是四联机共用一个码表
# 三种下分资产折成「币」的除数：蓝票 10 张 = 1 币，红票 50 张 = 1 币，币 1:1。
# 2026-11-30 起按机台实际下分的资产取数（原：一律按 10 折算）。
RATE_BLUE = 10.0                # 蓝彩票 → 币
RATE_RED = 50.0                 # 红彩票 → 币
RATE_COIN = 1.0                 # 币 → 币
RATE = RATE_BLUE                # 兼容旧代码/测试里的单口径引用
# 误差容忍线：|卡头收币 − 码表收币| < 100 视为正常，≥100 才报「有误差」（2026-12-09 用户口径）
DIFF_TOL = 100.0
# 返奖率（推币机）= 100% − 下票折币÷上币（负数是出奖超过投币）；
# 出 4%~40% 区间时这台机状态写「返奖率异常」（2026-12-09 用户口径）
PAYOUT_LO = 0.04
PAYOUT_HI = 0.40


# ---------------------------------------------------------------- 类型映射
def load_type_map() -> dict:
    try:
        with open(TYPE_MAP, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"map": {}, "class_order": []}


TYPES = load_type_map()


KINDS = [("pusher", "推币机"), ("pachinko", "弹珠机")]


def kind_of(team_name: str) -> str | None:
    """码表机台分两类：名字带「弹珠」的算弹珠机，其余推币机大类算推币机。"""
    t = team_name or ""
    if "弹珠" in t:
        return "pachinko"
    if classify(t) == SCOPE_CLASS:
        return "pusher"
    return None


def kind_name(k: str) -> str:
    return dict(KINDS).get(k, k)


def classify(team_name: str) -> str:
    mp = TYPES.get("map") or {}
    if team_name in mp:
        return mp[team_name]
    for k, v in mp.items():
        if k and k in (team_name or ""):
            return v
    return "未分类"


# ---------------------------------------------------------------- 宝点扫码登录
BD_LOGIN_BASE = (os.environ.get("BD_LOGIN_BASE") or "http://127.0.0.1:8770").rstrip("/")
BD_KEY_FILE = os.environ.get("BD_LINK_KEY_FILE") or "/opt/bd-login/link_key.txt"
# bd-login 按 key 另存的那份，和日报/套餐共用的 session.json 分开
METER_BD_DIR = os.environ.get("METER_BD_DIR") or "/opt/taocan/.cache/sessions"
# 全局那份（总部扫的），所有店兜底用
SHARED_BD_FILE = os.environ.get("BD_SESSION_FILE") or "/opt/taocan/.cache/session.json"


def meter_bd_file(shop_id: str = "") -> str:
    """每家店自己那份登录态；没给门店就是旧的单份。"""
    if not shop_id:
        return os.path.join(METER_BD_DIR, "meter.json")
    return os.path.join(METER_BD_DIR, "meter-%s.json" % shop_id)


def bd_link_key() -> str:
    try:
        with open(BD_KEY_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _bd_read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def bd_alive(shop_id: str = "") -> dict:
    """这家店的宝点登录态行不行；本店那份优先，没有再退回总部那份。"""
    for src, path in (("shop", meter_bd_file(shop_id)),
                      ("shared", SHARED_BD_FILE)):
        if src == "shop" and not shop_id:
            path = os.path.join(METER_BD_DIR, "meter.json")
        d = _bd_read(path)
        exp = float(d.get("exp") or 0) or 0
        if not exp:
            continue
        left = (exp - time.time()) / 3600
        if left > 0:
            return {"alive": True, "source": src,
                    "exp_text": time.strftime("%Y-%m-%d %H:%M", time.localtime(exp)),
                    "left_hours": round(left, 2),
                    "account": ((d.get("ctx") or {}).get("user") or {}).get("name") or ""}
    return {"alive": False, "source": "", "exp_text": "", "left_hours": -1, "account": ""}


BD_AUTO_LOGIN = os.environ.get("METER_BD_AUTO", "1") == "1"
BD_VENV_PY = os.environ.get("METER_BD_VENV_PY") or "/opt/日报自动化_服务器部署包/.venv/bin/python"
BD_LOGIN_PY = os.path.join(str(BASE), "baodian_login.py")
# 统一入口：定时器用的同一个脚本（同一套阈值 + 同一把锁），没有就退回老的 --ensure
BD_REFRESH_PY = os.environ.get("METER_BD_REFRESH_PY") or os.path.join(str(BASE), "bin", "bd_refresh.py")
_BD_AUTO_TS = [0.0]


def bd_auto_login(force: bool = False) -> dict:
    """登录态过期就用账密自动重登（走日报 venv 的 python，那边有 ddddocr）。

    成功会重写 /opt/taocan/.cache/session.json，所有工具一起受益。
    有 bin/bd_refresh.py 就走它——跟 30 分钟一次的定时器同一套阈值和同一把锁，
    避免两边同时过验证码。
    """
    if not BD_AUTO_LOGIN:
        return {"ok": False, "skipped": "自动登录已关闭"}
    if not (os.path.exists(BD_VENV_PY) and os.path.exists(BD_LOGIN_PY)):
        return {"ok": False, "skipped": "本机没有登录脚本/依赖环境（只在服务器上生效）"}
    now = time.time()
    if not force and now - _BD_AUTO_TS[0] < 300:      # 五分钟内只试一次，别把账号打到风控
        return {"ok": False, "skipped": "刚试过，等一会儿"}
    _BD_AUTO_TS[0] = now
    import subprocess
    cmd = ([BD_VENV_PY, BD_REFRESH_PY, "--if-needed"]
           if os.path.exists(BD_REFRESH_PY) else [BD_VENV_PY, BD_LOGIN_PY, "--ensure"])
    try:
        pr = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, timeout=300)
        out = pr.stdout.decode("utf-8", "replace").strip().splitlines()
        data = {}
        for line in reversed(out):
            line = line.strip()
            if line.startswith("{"):
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                break
        if pr.returncode != 0:
            return {"ok": False, "error": (data.get("error") or "登录失败")[:200]}
        return data or {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:200]}


def bd_call(path: str, body: dict, timeout=90) -> dict:
    import requests
    k = bd_link_key()
    url = BD_LOGIN_BASE + path + (("?k=" + k) if k else "")
    r = requests.post(url, json=body, timeout=timeout, proxies={"http": None, "https": None})
    return r.json()


# ---------------------------------------------------------------- 宝点
BD_ERR_LOG = str(BASE / "logs" / "bd_err.log")


def _bd_log(rec: dict) -> None:
    """宝点取数失败留一行，出问题能一眼看出是谁的错。

    只记状态码、耗时、字节数和返回体开头；**不记令牌/签名/流水明细**。
    """
    try:
        p = BD_ERR_LOG
        d = os.path.dirname(p)
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        if os.path.exists(p) and os.path.getsize(p) > 2 * 1024 * 1024:
            try:
                os.replace(p, p + ".1")
            except OSError:
                pass
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass          # 日志写不进去也不能影响取数


class Baodian:
    def __init__(self, shop_id: str = ""):
        if SHARED not in sys.path:
            sys.path.insert(0, SHARED)
        import baodian_session as S            # noqa: E402
        self.S = S
        # 本店扫码登录那份优先；没有/过期再退回总部那份
        old_file = getattr(S, "SESSION_FILE", None)
        try:
            own = meter_bd_file(shop_id)
            if shop_id and os.path.exists(own):
                d = _bd_read(own)
                exp = float(d.get("exp") or 0) or 0
                if exp > time.time():
                    S.SESSION_FILE = own
            self.d = S.as_login_dict()
        finally:
            if old_file is not None:
                S.SESSION_FILE = old_file

    @property
    def token(self) -> str:
        return self.d["token"]

    def shops(self) -> list:
        return self.d.get("shops") or []

    def _headers(self, parts: list) -> dict:
        ts = str(int(time.time() * 1000))
        nc = str(uuid.uuid4())
        sign = hashlib.md5("&".join(sorted(parts) + [nc, ts, self.token]).encode()).hexdigest()
        return {
            "Authorization": "Bearer " + self.token,
            "Content-Type": "application/json;charset=UTF-8",
            "XH-NONCE": nc, "XH-TIMESTAMP": ts, "XH-SIGN": sign,
            "XH-TERMINAL": "backend",
            "Origin": "https://md.xhyun.vip", "Referer": "https://md.xhyun.vip/",
            "User-Agent": UA,
        }

    # 宝点偶尔回空体或网关错误页（2026-12-05 22:51~23:28 连挂 5 家店，报
    # 「Expecting value: line 1 column 1 (char 0)」）。一次抖动不该让一整天取不到数：
    # 空体/非 JSON/5xx 重试两次，还不行就抛人话，别把 Python 异常甩给店长。
    RETRY_WAIT = (0.6, 1.8)

    def post(self, path: str, body: dict, shop: dict) -> dict:
        import requests
        bs = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        name = "/".join(path.strip("/").split("/")[-2:])   # coinoutplay/list 这种好认的
        s = requests.Session()
        s.trust_env = False
        last = "没有响应"

        def miss(attempt, status, ms, content, ctype, err=""):
            """记一行 + 更新 last：失败三次的现场要能看出来是谁的错。"""
            raw = content or b""
            head = raw[:200].decode("utf-8", "replace").replace("\r", " ").replace("\n", " ")
            _bd_log({"ts": now(), "shop": shop.get("shopName") or shop.get("name") or "",
                     "ep": name, "try": attempt + 1, "status": status, "ms": ms,
                     "bytes": len(raw), "ctype": (ctype or "")[:40], "head": head, "err": err})
            return ("HTTP %s，%d 字节%s" % (status, len(raw), "，" + err if err else "")
                    if status else "%s: %s" % (err, head[:60]))

        for attempt in range(3):
            if attempt:
                time.sleep(self.RETRY_WAIT[attempt - 1])
            h = self._headers(["jsonbody=" + bs])
            h["XH-CUSTOMERID"] = shop["customerId"]
            h["XH-SHOPID"] = shop["id"]
            h["XH-TYPE"] = "11"
            t0 = time.time()
            try:
                r = s.post(API + path, data=bs.encode(), headers=h,
                           timeout=(8, 90), proxies={"http": None, "https": None})
            except Exception as e:                 # 连不上/超时：同一套重试
                last = miss(attempt, 0, int((time.time() - t0) * 1000), b"", "",
                            type(e).__name__)
                continue
            ms = int((time.time() - t0) * 1000)
            ctype = r.headers.get("Content-Type")
            if r.status_code in (401, 403):
                miss(attempt, r.status_code, ms, r.content, ctype, "登录态失效")
                raise RuntimeError(
                    "宝点登录态失效（HTTP %d）：过一会儿再点一次「提交」即可；"
                    "一直不行就联系总部重新登录宝点" % r.status_code)
            if r.status_code != 200:
                last = miss(attempt, r.status_code, ms, r.content, ctype)
                continue
            if not (r.content or b"").strip():
                last = miss(attempt, 200, ms, r.content, ctype, "空响应")
                continue
            try:
                return r.json()
            except ValueError:
                last = miss(attempt, 200, ms, r.content, ctype, "不是 JSON")
        raise RuntimeError("宝点接口 %s 暂时不可用：%s（已重试 3 次）" % (name, last))

    # --- 两个口径 ---
    def fetch_up(self, shop: dict, day: str, day_to: str = "") -> list:
        """机台消费币汇总 → 上币（按区间取时是区间合计，一机一行）"""
        end = day_to or day
        b = self.post("/reports/report/shop/coinoutplay/list", {
            "paging": {"page": 0, "limit": 1000, "sort": "asc", "sortField": "CreateTime",
                       "filters": [{"field": "CreateTime", "value": f"{day} ~ {end}",
                                    "operator": 0, "relation": 0, "fieldType": 1}]},
            "memberLevelIds": []}, shop)
        return b.get("listData") or []

    def fetch_up_events(self, shop: dict, day: str, day_to: str = "") -> list:
        """上分逐笔（机台消费明细，带会员/时间）：只用来判串卡。

        coinoutplay 是「一机一行」的汇总，没有会员和时间；这个接口是逐笔的，
        字段有 createTime / commId / consoleNo / memberPhone / memberCardCode /
        actualNativeCoinNum / actualGiveCoinNum（2026-12-09 抓包确认）。
        """
        end = day_to or day
        return _bd_page(self, shop, "/datahandlers/backstage/machine/consumption/details",
                        {"filters": [{"field": "CreateTime", "fieldType": 1, "operator": 0,
                                      "relation": 0, "value": f"{day} ~ {end}"}],
                         "sort": "asc", "sortField": "CreateTime"})

    def fetch_down(self, shop: dict, day: str, day_to: str = "") -> list:
        """机台获分明细 → 下币（逐笔）。

        不用「获分汇总」：它只有整天准，任何非整天窗口（06 点切、按小时）都会
        串数——潍坊 12-02 00~05:59 汇总给 25.31 万，明细只有 5 万（2026-12-02 实测）。
        """
        end = day_to or day
        out, page = [], 0
        while page < 20:
            b = self.post("/terminals/backend/sport/get/sport_integral_log/list", {
                "page": page, "limit": 20000, "sortField": "CreateTime", "sort": "asc",
                "filters": [{"field": "CreateTime", "value": f"{day} ~ {end}",
                             "operator": 0, "relation": 0, "fieldType": 1}]}, shop)
            rows = b.get("listData") or []
            out += rows
            if len(rows) < 20000:
                break
            page += 1
        return out

    def fetch_tickets(self, shop: dict, day: str, day_to: str = "") -> list:
        """机台获票记录-按设备汇总 → 红彩票（valueType 2 实物 / 5 电子）"""
        b = self.post("/terminals/machinereport/payout/tickets/summary", {
            "page": 0, "limit": 1000, "sortField": "amount", "sort": "desc",
            "filters": [{"field": "CreateTime", "fieldType": 1, "operator": 0,
                         "relation": 0, "value": f"{day} ~ {day_to or day}"}]}, shop)
        return b.get("listData") or []

    def fetch_coins(self, shop: dict, day: str, day_to: str = "") -> list:
        """机台获币记录-按设备汇总 → 电子币/实物币"""
        b = self.post("/terminals/machinereport/payout/coins/summary", {
            "page": 0, "limit": 1000, "sortField": "amount", "sort": "desc",
            "filters": [{"field": "CreateTime", "fieldType": 1, "operator": 0,
                         "relation": 0, "value": f"{day} ~ {day_to or day}"}]}, shop)
        return b.get("listData") or []


_BD = None
_BD_ERR = None


_BD_BY_SHOP: dict = {}
# 每个缓存实例是照着哪份登录态建的：定时续期换了令牌就要重建，否则一直 401
_BD_STAMP: dict = {}


def _bd_sess_file(shop_id: str = "") -> str:
    """这个店实际会用哪份登录态：本店那份没过期就用它，否则用 baodian_session 解析出的那份。

    ⚠️ 不能想当然用 SHARED_BD_FILE：baodian_session 按候选顺序取第一个存在的文件，
    服务器上可能命中 /opt/日报自动化_服务器部署包/.cache/session.json（2026-12-07 踩过，
    盯错文件 → 扫码后仍以为没换）。这里直接问那个模块，和 Baodian 读的是同一份。
    """
    own = meter_bd_file(shop_id)
    if shop_id and os.path.exists(own):
        d = _bd_read(own)
        if float(d.get("exp") or 0) > time.time():
            return own
    try:
        if SHARED not in sys.path:
            sys.path.insert(0, SHARED)
        import baodian_session as BS
        return BS.SESSION_FILE or SHARED_BD_FILE
    except Exception:
        return SHARED_BD_FILE


def _bd_sess_stamp(path: str):
    """登录态文件的指纹（改了文件就是新令牌）。"""
    try:
        st = os.stat(path)
        return [int(st.st_mtime_ns), st.st_size]
    except OSError:
        return None


def baodian(shop_id: str = "") -> Baodian:
    global _BD, _BD_ERR
    key = shop_id or ""
    cached = _BD_BY_SHOP.get(key) if key else _BD
    stamp = _bd_sess_stamp(_bd_sess_file(key))
    if cached is not None:
        if not stamp or _BD_STAMP.get(key) == stamp:
            return cached
        # 盘上的登录态被定时续期换掉了：缓存里那个令牌已经被宝点作废，重建
        if key:
            _BD_BY_SHOP.pop(key, None)
        else:
            _BD = None
    try:
        bd = Baodian(key)
    except Exception as e:                      # 登录态失效
        _BD_ERR = str(e)[:300]
        raise RuntimeError(_BD_ERR)
    _BD_ERR = None
    if key:
        _BD_BY_SHOP[key] = bd
    else:
        _BD = bd
    _BD_STAMP[key] = stamp
    return bd


def reset_baodian():
    global _BD
    _BD = None
    _BD_BY_SHOP.clear()


# ---------------------------------------------------------------- 数据库
class _Conn:
    """`with conn() as c` 的连接包装：退出时提交（出错回滚）**并关闭**。

    原来 conn() 直接返回 sqlite3.Connection，`with` 只提交、从不关闭；
    WAL 下每个连接占 2~3 个 fd，跑一阵就把 1024 的 ulimit 用光
    （2026-12-09 stg 报 Errno 24 Too many open files，1023 个 fd 全是 meter.db）。
    """

    def __init__(self):
        # 并发写：多线程同时提交时不要立刻抛 database is locked，
        # 先等锁（busy_timeout），WAL 让读写不互相挡（2026-11-27 修 P0 稳定）
        c = sqlite3.connect(DB, timeout=20.0)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA busy_timeout=15000")
        c.execute("PRAGMA foreign_keys=ON")
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.Error:
            pass
        self.c = c

    def __enter__(self) -> sqlite3.Connection:
        return self.c

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            if exc_type is None:
                self.c.commit()
            else:
                self.c.rollback()
        except sqlite3.Error:
            pass
        finally:
            try:
                self.c.close()
            except sqlite3.Error:
                pass
        return False


def conn() -> _Conn:
    return _Conn()


def retry_locked(fn, tries: int = 6, base: float = 0.05):
    """撞到 database is locked 就退避重试；其它异常直接抛。"""
    last = None
    for i in range(max(1, tries)):
        try:
            return fn()
        except sqlite3.OperationalError as e:
            if "locked" not in str(e).lower() and "busy" not in str(e).lower():
                raise
            last = e
            time.sleep(base * (2 ** i))
    raise last


SCHEMA = """
CREATE TABLE IF NOT EXISTS shops(
  id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE,
  customer_id TEXT, shop_id TEXT, created_at TEXT,
  units_checked TEXT, units_confirmed TEXT, group_name TEXT);
CREATE TABLE IF NOT EXISTS units(
  id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id TEXT NOT NULL, name TEXT NOT NULL,
  team TEXT, shared INTEGER DEFAULT 0, active INTEGER DEFAULT 1, sort INTEGER DEFAULT 0,
  locked INTEGER DEFAULT 0, kind TEXT DEFAULT 'pusher', UNIQUE(shop_id, name));
CREATE TABLE IF NOT EXISTS comms(
  comm_id TEXT PRIMARY KEY, unit_id INTEGER NOT NULL, console_no TEXT, team TEXT,
  device TEXT, updated_at TEXT);
-- 鲸舰机台日汇总：机器维度，没有卡头
CREATE TABLE IF NOT EXISTS machine_daily(
  shop_id TEXT, day TEXT, machine_name TEXT,
  coins REAL, play_count REAL, raw TEXT, fetched_at TEXT,
  PRIMARY KEY(shop_id, day, machine_name));
-- 卡头最后一次上分：谁、什么时候（判异常币按 P 位/卡头判；不存全量流水）
CREATE TABLE IF NOT EXISTS card_last_up(
  shop_id TEXT, comm_id TEXT, member TEXT, ts TEXT,
  PRIMARY KEY(shop_id, comm_id));
-- 谁在哪个卡头上过分（首次时间）：异常币分层要用（本卡头投过 / 只在别处投过 / 没投过）
CREATE TABLE IF NOT EXISTS card_member(
  shop_id TEXT, comm_id TEXT, member TEXT, first_ts TEXT,
  PRIMARY KEY(shop_id, comm_id, member));
-- 异常币名单：一笔出票拆多行合成一段；unit_id 用来按机台合并（4 个 P 位加一起）
CREATE TABLE IF NOT EXISTS abn_seg(
  shop_id TEXT, day TEXT, unit_id TEXT, comm_id TEXT, ts TEXT, ts_to TEXT, member TEXT,
  amount REAL, tier TEXT, n INTEGER,
  PRIMARY KEY(shop_id, day, comm_id, ts, member));
-- 码表归零：这天起读数从 0 算，不再减前一天
CREATE TABLE IF NOT EXISTS unit_resets(
  unit_id INTEGER, day TEXT, by TEXT, at TEXT, PRIMARY KEY(unit_id, day));
-- 卡头归属历史：一个卡头哪天起归哪台机，换机台时旧封口、新行开张
CREATE TABLE IF NOT EXISTS comm_owner(
  comm_id TEXT, unit_id INTEGER, shop_id TEXT,
  from_day TEXT, to_day TEXT, PRIMARY KEY(comm_id, from_day));
CREATE TABLE IF NOT EXISTS readings(
  shop_id TEXT, unit_id INTEGER, day TEXT, in_r REAL, out_r REAL,
  note TEXT, updated_at TEXT, PRIMARY KEY(shop_id, unit_id, day));
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, shop_id TEXT, day TEXT,
  unit_id INTEGER, field TEXT, old_v REAL, new_v REAL, note TEXT);
-- 系统操作日志：谁、在哪家店、什么时候、干了什么（给「日志」页看，一条操作一行）
CREATE TABLE IF NOT EXISTS oplog(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, day TEXT, shop_id TEXT,
  actor TEXT, role TEXT, action TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS oplog_day ON oplog(day);
CREATE INDEX IF NOT EXISTS oplog_actor ON oplog(actor);
CREATE TABLE IF NOT EXISTS card_daily(
  shop_id TEXT, day TEXT, comm_id TEXT, up_native REAL, up_give REAL,
  up_a REAL, up_b REAL, down_qty REAL, fetched_at TEXT,
  down_blue REAL, down_red REAL, down_coin REAL, down_total REAL,
  PRIMARY KEY(shop_id, day, comm_id));
-- 取数覆盖：这天真的拉过数没有（0 行也算「拉过，当天没流水」）
-- 核对时靠它区分「机器没玩」和「这一天没取到」
CREATE TABLE IF NOT EXISTS card_fetch(
  shop_id TEXT, day TEXT, ok INTEGER DEFAULT 1, rows INTEGER DEFAULT 0,
  err TEXT, fetched_at TEXT, PRIMARY KEY(shop_id, day));
-- 码表照片：店长抄表时拍的凭证，只留 45 天
CREATE TABLE IF NOT EXISTS photos(
  id TEXT PRIMARY KEY, shop_id TEXT, unit_id INTEGER, day TEXT,
  path TEXT, bytes INTEGER, w INTEGER, h INTEGER, at TEXT, by TEXT,
  expired INTEGER DEFAULT 0);
-- 世软店里分类挂错、但确实要抄码表的机台：按机台基号单独收（base 如 255290822）
CREATE TABLE IF NOT EXISTS shiruan_extra(shop_id TEXT, base TEXT, PRIMARY KEY(shop_id, base));
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


def init_db():
    # 1) 先建表（executescript 只建缺的表，幂等）
    with conn() as c:
        c.executescript(SCHEMA)
        c.execute("CREATE TABLE IF NOT EXISTS shop_map("
                  "cwsj_key TEXT PRIMARY KEY, shop_id TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS brand_alias("
                  "key TEXT PRIMARY KEY, label TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS brand_flags("
                  "brand TEXT PRIMARY KEY, flags TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS recon_notes("
                  "shop_id TEXT, day TEXT, unit_id INTEGER, reason TEXT, note TEXT, "
                  "updated_at TEXT, updated_by TEXT, PRIMARY KEY(shop_id,day,unit_id))")
        # 取数覆盖：老代码已经取过的天数补登记（0 行的日子不登记，下回取一次确认）
        # 不补的话，升级后第一次提交会把最近 31 天全部重拉一遍
        for tbl in ("card_daily", "machine_daily"):
            c.execute("INSERT OR IGNORE INTO card_fetch(shop_id, day, ok, rows, fetched_at) "
                      "SELECT shop_id, day, 1, COUNT(*), NULL FROM %s GROUP BY shop_id, day" % tbl)
    # 2) 补「机台」这一层：machines 表 + units.machine_id。
    #    必须排在 ensure_codes() 之前——ensure_codes() 要读 machine_id，
    #    顺序反了没迁移过的库（正式库）启动就崩：no such column: u.machine_id（2026-11-26 修）
    migrate_machines()
    # 3) 老库补列 + 编号 / P 位
    with conn() as c:
        # 老库：把当前 comms 归属补成历史（从 EPOCH 起一直归这台机）
        if not c.execute("SELECT 1 FROM comm_owner LIMIT 1").fetchone():
            for r in c.execute("SELECT m.comm_id, m.unit_id, u.shop_id FROM comms m "
                               "JOIN units u ON u.id=m.unit_id"):
                c.execute("INSERT OR IGNORE INTO comm_owner(comm_id,unit_id,shop_id,from_day,to_day) "
                          "VALUES(?,?,?,?,NULL)", (r["comm_id"], r["unit_id"], r["shop_id"], EPOCH_DAY))
            c.commit()          # 先放锁，ensure_codes 会另开连接
        # 老库补列
        cols = [r["name"] for r in c.execute("PRAGMA table_info(shops)")]
        if "units_checked" not in cols:
            c.execute("ALTER TABLE shops ADD COLUMN units_checked TEXT")
        if "units_confirmed" not in cols:
            c.execute("ALTER TABLE shops ADD COLUMN units_confirmed TEXT")
        if "group_name" not in cols:
            c.execute("ALTER TABLE shops ADD COLUMN group_name TEXT")
        ensure_codes()
        # 老机台补登记日（列在 ensure_codes 里才建出来，必须放它后面）
        c.execute("UPDATE units SET from_day = COALESCE((SELECT MIN(r.day) FROM readings r "
                  "WHERE r.unit_id = units.id), ?) WHERE from_day IS NULL", (EPOCH_DAY,))
        ucols = [r["name"] for r in c.execute("PRAGMA table_info(units)")]
        if "locked" not in ucols:
            c.execute("ALTER TABLE units ADD COLUMN locked INTEGER DEFAULT 0")
        if "kind" not in ucols:
            c.execute("ALTER TABLE units ADD COLUMN kind TEXT DEFAULT 'pusher'")
        # 码表倍率：有的机台码表按分计（读数 100 = 1 币），核对时用来折成币
        mcols = [r["name"] for r in c.execute("PRAGMA table_info(machines)")]
        if "meter_factor" not in mcols:
            c.execute("ALTER TABLE machines ADD COLUMN meter_factor REAL DEFAULT 1")
        c.execute("UPDATE units SET kind='pachinko' WHERE team LIKE '%弹珠%' AND "
                  "(kind IS NULL OR kind='pusher')")
        rcols = [r["name"] for r in c.execute("PRAGMA table_info(readings)")]
        if "unit_snap" not in rcols:
            c.execute("ALTER TABLE readings ADD COLUMN unit_snap TEXT")
        if "per_coin_snap" not in rcols:
            c.execute("ALTER TABLE readings ADD COLUMN per_coin_snap REAL")
        # 总出珠计法快照：1=含首出珠，0=只计中奖；改了品牌开关不改写历史
        if "out_incl_snap" not in rcols:
            c.execute("ALTER TABLE readings ADD COLUMN out_incl_snap INTEGER")
        # 这次填报算的是哪一段：上次读数的次日；老数据没有这列 → 仍按单日核
        if "win_from" not in rcols:
            c.execute("ALTER TABLE readings ADD COLUMN win_from TEXT")
        for col in ("p_tokens", "p_out", "p_cards"):
            if col not in rcols:
                c.execute("ALTER TABLE readings ADD COLUMN %s REAL" % col)
        scols = [r["name"] for r in c.execute("PRAGMA table_info(shops)")]
        for col in ("bead_value", "card_value"):
            if col not in scols:
                c.execute("ALTER TABLE shops ADD COLUMN %s REAL" % col)
        pcols = [r["name"] for r in c.execute("PRAGMA table_info(photos)")]
        if "expired" not in pcols:
            c.execute("ALTER TABLE photos ADD COLUMN expired INTEGER DEFAULT 0")
        # 下分三路（蓝票/红票/币）原始值与折币合计：只加列，不动 readings/photos/notes。
        # 老库的历史行这四列为 NULL，核对时按旧的「down_qty/10」解释，历史结果不变。
        dcols = [r["name"] for r in c.execute("PRAGMA table_info(card_daily)")]
        for col in ("down_blue", "down_red", "down_coin", "down_total", "abn"):
            if col not in dcols:
                c.execute("ALTER TABLE card_daily ADD COLUMN %s REAL" % col)
        # 2026-12-09：只留「这个卡头最后一次上分是谁」，判串卡用；老表顺手清掉
        tables = [r["name"] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")]
        # 异常币名单按机台合并（2026-12-10）：老库 abn_seg 缺 unit_id 就补上，并回填
        seg_cols = [r["name"] for r in c.execute("PRAGMA table_info(abn_seg)")]
        if seg_cols and "unit_id" not in seg_cols:
            c.execute("ALTER TABLE abn_seg ADD COLUMN unit_id TEXT")
            c.execute("UPDATE abn_seg SET unit_id = COALESCE(("
                      "SELECT CAST(m.unit_id AS TEXT) FROM comms m "
                      "WHERE m.comm_id = abn_seg.comm_id), '') WHERE unit_id IS NULL")
        for old in ("card_flow",):
            if old in tables:
                c.execute("DROP TABLE %s" % old)


def meta_get(k, default=None):
    with conn() as c:
        r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return r["v"] if r else default


def meta_set(k, v):
    with conn() as c:
        c.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                  (k, str(v)))


# ---------------------------------------------------------------- 门店 / 机台
def shop_row(shop_id: str):
    with conn() as c:
        r = c.execute("SELECT * FROM shops WHERE id=?", (shop_id,)).fetchone()
    return dict(r) if r else None


def shop_row_by_name(name: str):
    with conn() as c:
        r = c.execute("SELECT * FROM shops WHERE name=?", (name,)).fetchone()
    return dict(r) if r else None


def shop_of(d: dict):
    """库里存的门店 → 宝点会话里的门店对象"""
    bd = baodian(d.get("id") or "")
    for s in bd.shops():
        if s["shopName"] == d["name"]:
            return s
    raise RuntimeError(f"宝点账号里找不到门店 {d['name']}")


def ensure_shop(name: str) -> str:
    if (name or "").strip() in HIDDEN_SHOPS:
        raise RuntimeError("这家店在忽略名单里，不建")
    bd = baodian()
    s = next((x for x in bd.shops() if x["shopName"] == name), None)
    if not s:
        raise RuntimeError(f"宝点账号里没有门店 {name}")
    sid = s["id"]
    with conn() as c:
        c.execute("INSERT INTO shops(id,name,customer_id,shop_id,created_at,group_name) "
                  "VALUES(?,?,?,?,?,?) "
                  "ON CONFLICT(id) DO UPDATE SET name=excluded.name, "
                  "customer_id=excluded.customer_id, shop_id=excluded.shop_id, "
                  "group_name=excluded.group_name",
                  (sid, name, s["customerId"], s["id"], now(), s.get("customerName")))
    return sid


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------- 操作日志
# 日志页按这八类分标签；库里只存 code，文案集中在这里改
OP_GROUPS = {
    "login": "登录", "entry": "码表", "recon": "核对", "fetch": "取数",
    "machine": "机台", "shop": "门店", "sync": "同步", "system": "系统",
}


def actor_role(a: dict) -> str:
    """操作人的身份文案：人员账号用档位（店长/管理组/技术/总部），
    老门店账号才写「门店账号」。不再把人员账号笼统写成「门店」。"""
    a = a or {}
    if a.get("tier"):
        return str(a["tier"])
    if a.get("position"):
        return str(a["position"])
    if a.get("type") == "hq" or a.get("isHq"):
        return "总部"
    if a.get("type") == "store":
        return "门店账号"
    if a.get("role"):
        return str(a["role"])
    return "员工" if a.get("type") == "staff" else "系统"


def log_op(action: str, detail: str, shop_id: str = "", day: str = "",
           who: str = "", role: str = "") -> None:
    """记一条系统操作日志。写失败不影响主流程：业务已经落库，不能因为日志回滚。"""
    try:
        a = actor() or {}
        name = (who or a.get("name") or a.get("account") or "").strip() or "系统"
        rl = role or actor_role(a)
        with conn() as c:
            c.execute("INSERT INTO oplog(ts,day,shop_id,actor,role,action,detail) "
                      "VALUES(?,?,?,?,?,?,?)",
                      (now(), day or date.today().isoformat(), shop_id or "",
                       name, rl, action, detail))
    except Exception as e:
        if not os.environ.get("METER_QUIET"):
            print("[oplog] %s" % e, flush=True)


_VISIT_SEEN: dict[str, float] = {}
_VISIT_LOCK = threading.Lock()


def note_visit(me: dict, token: str) -> None:
    """每人每天首次进系统记一条「登录」。

    码表自己不登录（走任务平台单点登录），拿到 token 就说明已经在任务平台登录过，
    所以按 token 首次出现补一条，让日志页能看出今天谁进来了。
    """
    key = (token or "")[-20:]
    name = (me.get("name") or me.get("account") or "").strip()
    if not key or not name:
        return
    t = time.time()
    with _VISIT_LOCK:
        if key in _VISIT_SEEN:
            return
        _VISIT_SEEN[key] = t
        if len(_VISIT_SEEN) > 500:
            for k, ts in list(_VISIT_SEEN.items()):
                if t - ts > 86400:
                    _VISIT_SEEN.pop(k, None)
    day = date.today().isoformat()
    sid = ""
    if is_store_actor(me):
        try:
            sid = resolve_shop(shop_identity(me)) or ""
        except Exception:
            sid = ""
    try:
        with conn() as c:
            if c.execute("SELECT 1 FROM oplog WHERE action='login' AND actor=? AND day=? LIMIT 1",
                         (name, day)).fetchone():
                return
            rl = actor_role(me)
            c.execute("INSERT INTO oplog(ts,day,shop_id,actor,role,action,detail) "
                      "VALUES(?,?,?,?,?,?,?)",
                      (now(), day, sid, name, rl, "login", "进入码表（今日首次）"))
    except Exception:
        pass


def cleanup_oplog(days: int = 365) -> int:
    """操作日志留一年。只删超期行，不动当天的。"""
    cut = (date.today() - timedelta(days=days)).isoformat()
    with conn() as c:
        return c.execute("DELETE FROM oplog WHERE day < ?", (cut,)).rowcount


def unique_unit_name(c, shop_id: str, base: str, skip_id=None) -> str:
    """重名时才加 (2)(3)，绝不往机台名后面拼通讯ID（2026-11-26 要求）。"""
    base = (base or "").strip() or "未命名"
    for i in range(1, 60):
        cand = base if i == 1 else "%s (%d)" % (base, i)
        row = c.execute("SELECT id FROM units WHERE shop_id=? AND name=?",
                        (shop_id, cand)).fetchone()
        if not row or (skip_id is not None and row["id"] == skip_id):
            return cand
    return base

def pos_num(v):
    """'P2' / '2' / 'p2 ' → 2；认不出来 → None。"""
    m = re.match(r"^\s*P?\s*(\d+)\s*$", str(v or ""), re.I)
    return int(m.group(1)) if m else None


def _slot_name(base: str, pos: int) -> str:
    return base if pos == 1 else "%s P%d" % (base, pos)


def _move_day_reading(c, shop_id: str, day: str, old_uid: int, new_uid: int):
    """卡头换到别的码表位时，把那一天已经抄的读数一起挪过去（同一天不能两行）。"""
    if not day or old_uid == new_uid:
        return
    src = c.execute("SELECT * FROM readings WHERE shop_id=? AND unit_id=? AND day=?",
                    (shop_id, old_uid, day)).fetchone()
    if not src:
        return
    if c.execute("SELECT 1 FROM readings WHERE shop_id=? AND unit_id=? AND day=?",
                 (shop_id, new_uid, day)).fetchone():
        return                                   # 目标那天已经有数，别覆盖
    cols = ("in_r", "out_r", "note", "updated_at", "p_tokens", "p_out", "p_cards",
            "unit_snap", "per_coin_snap", "out_incl_snap")
    c.execute("INSERT INTO readings(shop_id,unit_id,day,%s) VALUES(?,?,?,%s)"
              % (",".join(cols), ",".join("?" * len(cols))),
              (shop_id, new_uid, day, *[src[k] for k in cols]))
    c.execute("DELETE FROM readings WHERE shop_id=? AND unit_id=? AND day=?",
              (shop_id, old_uid, day))


def sync_units(shop_id: str, devices: list, posmap: dict | None = None,
               day: str | None = None) -> int:
    """按宝点设备清单给卡头归位。

    卡头在第几个码表位，只看**它自己的 P 位**（宝点「机台获分记录」的 consoleNo /
    库里 comms.console_no），不看「当天清单里排第几」——宝点上币报表只返回当天有流水的
    机台，按清单下标排会让卡头一天换一个位置、把别的码表位挤成空壳（2026-11-26 修）。

    · 有 P 位的卡头进对应码表位；位置已经对上就不动（重复同步幂等）
    · 没 P 位的：已经在某块码表上就原地不动；新卡头才接到第一个空位
    · 共用码表的机台（屏幕机 / 凤凰城这类）多个卡头仍装**一块**码表（一块表一个读数）
    · 同步完把「没卡头没读数」的空壳码表位停用，不再占录入/核对页
    """
    with conn() as c:
        locked = {r["comm_id"] for r in c.execute(
            "SELECT m.comm_id FROM comms m JOIN units u ON u.id = m.unit_id "
            "WHERE u.locked = 1")}
        # 库里已经记下的 P 位；当天接口给的新值优先
        pos_of = {str(r["comm_id"]): r["console_no"] or ""
                  for r in c.execute("SELECT comm_id, console_no FROM comms")}
        cur_unit = {str(r["comm_id"]): r["unit_id"]
                    for r in c.execute("SELECT comm_id, unit_id FROM comms")}
        comm_shop = {str(r["comm_id"]): r["shop_id"] for r in c.execute(
            "SELECT m.comm_id, u.shop_id FROM comms m JOIN units u ON u.id=m.unit_id")}
    for k, v in (posmap or {}).items():
        if v:
            pos_of[str(k)] = v

    scope = [d for d in devices
             if kind_of(d.get("projectTeamName"))
             and str(d.get("commId")) not in locked]
    groups: dict[str, list] = {}
    for d in scope:
        groups.setdefault(d.get("deviceName") or "未命名", []).append(d)

    made = 0
    with conn() as c:
        for name, ds in groups.items():
            team = ds[0].get("projectTeamName")
            kind = kind_of(team) or "pusher"
            mid = ensure_machine(c, shop_id, name, kind)
            base = c.execute("SELECT name FROM machines WHERE id=?", (mid,)).fetchone()["name"]
            shared = 1 if ((c.execute("SELECT shared FROM machines WHERE id=?", (mid,))
                                .fetchone()["shared"] or 0)) else 0
            c.execute("UPDATE machines SET shared=?, active=1 WHERE id=?", (shared, mid))

            slots = [dict(r) for r in c.execute(
                "SELECT id, name, pos FROM units WHERE machine_id=? ORDER BY pos, id", (mid,))]
            by_pos = {}
            for u in slots:
                p = u["pos"] or 0
                if p and p not in by_pos:
                    by_pos[p] = u

            # 这台机的卡头全集：今天上报的 + 已经挂着但今天没上报的（后者不参与归位，只保证不被挤走）
            cids = []
            for d in ds:
                cid = str(d.get("commId") or "").strip()
                if not cid or cid in cids:
                    continue
                if comm_shop.get(cid) not in (None, shop_id):
                    continue                  # 别的店的卡头，宝点旧记录里串号
                cids.append(cid)
            slot_ids = {u["id"] for u in slots}
            for cid, uid_ in cur_unit.items():
                if uid_ in slot_ids and cid not in cids and comm_shop.get(cid) in (None, shop_id):
                    cids.append(cid)

            desired: dict[int, list] = {}          # 码表位号 → [卡头]
            if shared:
                desired[1] = cids                  # 共用码表：几个卡头喂一块表
            else:
                rest = []
                for cid in cids:
                    p = pos_num(pos_of.get(cid))
                    if p and p not in desired:
                        desired[p] = [cid]
                    else:
                        rest.append(cid)
                for cid in rest:                   # 没 P 位 / 撞位的：原地不动，或接第一个空位
                    here = next((u for u in slots if u["id"] == cur_unit.get(cid)), None)
                    p = (here or {}).get("pos") or 0
                    if not p or p in desired:
                        p = 1
                        while p in desired:
                            p += 1
                    desired[p] = [cid]

            # 先挑“落在哪个单元”上，再统一改名（两段改名，避开 UNIQUE(shop_id,name)）
            used, plan = set(), []
            for p in sorted(desired):
                nm = _slot_name(base, p)
                u = by_pos.get(p)
                if shared:
                    # 共用码表：优先留在卡头最多的那块表上，少搬家
                    best = None
                    for cand in slots:
                        n = c.execute("SELECT COUNT(*) n FROM comms WHERE unit_id=?",
                                      (cand["id"],)).fetchone()["n"]
                        if best is None or n > best[1]:
                            best = (cand, n)
                    if best and best[1]:
                        u = best[0]
                if u and u["id"] in used:
                    u = None
                if u is None:
                    for cid in desired[p]:
                        cu = next((x for x in slots if x["id"] == cur_unit.get(cid)), None)
                        if cu and cu["id"] not in used:
                            u = cu
                            break
                if u is None:
                    row = c.execute("SELECT id FROM units WHERE shop_id=? AND name=?",
                                    (shop_id, nm)).fetchone()
                    if row and row["id"] not in used:
                        u = {"id": row["id"], "name": nm, "pos": p}
                if u is None:
                    tmp = "~new-%s-%d" % (now(), p)
                    c.execute("INSERT INTO units(shop_id,name,team,shared,active,kind,pos,"
                              "machine_id,from_day) VALUES(?,?,?,0,1,?,?,?,?)",
                              (shop_id, tmp, team, kind, p, mid, "2020-01-01"))
                    u = {"id": c.execute("SELECT last_insert_rowid()").fetchone()[0],
                         "name": nm, "pos": p}
                used.add(u["id"])
                plan.append((int(u["id"]), nm, p))

            # 不用的旧单元若占着目标名字，先挪开
            names = {nm for _, nm, _ in plan}
            for u in slots:
                if u["id"] not in used and u["name"] in names:
                    c.execute("UPDATE units SET name=? WHERE id=?", ("~old-%d" % u["id"], u["id"]))
            for uid_, _, _ in plan:
                c.execute("UPDATE units SET name=? WHERE id=?", ("~tmp-%d" % uid_, uid_))

            by_cid = {str(d.get("commId") or "").strip(): d for d in ds}
            move_day = day or date.today().isoformat()
            for uid_, nm, p in plan:
                c.execute("UPDATE units SET name=?, pos=?, machine_id=?, "
                          "team=COALESCE(?, team), kind=COALESCE(?, kind) WHERE id=?",
                          (nm, p, mid, team, kind, uid_))
                for cid in desired[p]:
                    old = cur_unit.get(cid)
                    put_comm(c, by_cid.get(cid) or {"commId": cid}, uid_)
                    if old and int(old) != int(uid_):
                        # 换码表位属于配置改动，当天生效：读数跟着走、归属当天就切，
                        # 否则今天核对页会同时出现新旧两行（2026-11-26 修）
                        _move_day_reading(c, shop_id, move_day, int(old), int(uid_))
                        comm_owner_move(c, cid, uid_, shop_id, move_day)
                        made += 1
                    # 没 P 位的用算出来的位子补上，页面才有号可显示
                    c.execute("UPDATE comms SET console_no=? WHERE comm_id=? "
                              "AND (console_no IS NULL OR console_no='')", ("P%d" % p, cid))

        # 收口一：改名时临时挪开的旧单元（~old-*）如果既没卡头也没读数，直接删掉
        for r in [dict(x) for x in c.execute(
                "SELECT id FROM units WHERE shop_id=? AND name LIKE '~%'", (shop_id,))]:
            uid_ = r["id"]
            if c.execute("SELECT 1 FROM comms WHERE unit_id=?", (uid_,)).fetchone():
                continue
            if c.execute("SELECT 1 FROM readings WHERE unit_id=?", (uid_,)).fetchone():
                continue
            c.execute("DELETE FROM units WHERE id=?", (uid_,))

        # 收口一续：共用码表的机台只有「一块表」，多出来的空位（没卡头没读数）删掉
        # 删之前把它们的卡头归属历史搬到留下来的那一格，否则合并前的日子这些卡头没人认领
        for m in [dict(x) for x in c.execute(
                "SELECT id FROM machines WHERE shop_id=? AND shared=1", (shop_id,))]:
            slots = [dict(x) for x in c.execute(
                "SELECT id,pos FROM units WHERE machine_id=? ORDER BY COALESCE(pos,99), id",
                (m["id"],))]
            dead = []
            for r in slots:
                uid_ = r["id"]
                if c.execute("SELECT 1 FROM comms WHERE unit_id=?", (uid_,)).fetchone():
                    continue
                if c.execute("SELECT 1 FROM readings WHERE unit_id=?", (uid_,)).fetchone():
                    continue
                dead.append(uid_)
            home = next((r["id"] for r in slots if r["id"] not in dead), None)
            for uid_ in dead:
                drop_unit(c, uid_, home)

        # 收口二：没卡头也没读数的码表位停用。
        # 只收拾“这台机已经有卡头”的（纯手工店 / 还没接卡头的机台不动，免得把正常机台藏起来）；
        # 全店范围做，今天没上报的机台也一起收，不然它会一直挂在录入页上。
        c.execute("UPDATE units SET active=0 WHERE shop_id=? AND active=1 "
                  "AND id NOT IN (SELECT unit_id FROM comms) "
                  "AND id NOT IN (SELECT unit_id FROM readings) "
                  "AND machine_id IN (SELECT DISTINCT u2.machine_id FROM units u2 "
                  "  JOIN comms m ON m.unit_id=u2.id WHERE u2.machine_id IS NOT NULL)",
                  (shop_id,))
    return made


def sync_units_best(shop_id: str) -> dict:
    """取最近 3 天里「推币机」设备最多的那天来推导机台。

    不用当天：设备当天可能没全上报，会少几台。
    """
    bd = baodian(shop_id)
    shop = shop_of(shop_row(shop_id))
    best, best_n, best_day = None, -1, None
    for i in range(1, 4):
        day = (date.today() - timedelta(days=i)).isoformat()
        try:
            devs = bd.fetch_up(shop, day)
        except Exception:
            continue
        n = len([d for d in devs if kind_of(d.get("projectTeamName"))])
        if n > best_n:
            best, best_n, best_day = devs, n, day
        time.sleep(0.5)
    if best:
        sync_units(shop_id, best)
    with conn() as c:
        c.execute("UPDATE shops SET units_checked=? WHERE id=?", (now(), shop_id))
    return {"devices": best_n, "day": best_day}


EPOCH_DAY = "1970-01-01"


def _tomorrow(day: str | None = None) -> str:
    d = date.fromisoformat(day) if day else date.today()
    return (d + timedelta(days=1)).isoformat()


def comm_owner_set(c, comm_id: str, unit_id: int, shop_id: str, day: str):
    """把卡头归属改到 unit_id。

    新装的卡头从 day 生效；从一个机台挪到另一个机台则从次日生效——
    否则当天同一个卡头的流水会被两台机各算一遍，或者旧机当天那部分直接丢。
    """
    row = c.execute("SELECT unit_id, shop_id, from_day, to_day FROM comm_owner "
                    "WHERE comm_id=? ORDER BY from_day DESC LIMIT 1", (comm_id,)).fetchone()
    if row and row["unit_id"] == unit_id and (row["to_day"] is None or row["to_day"] > day):
        return                                     # 没变，别重复记
    moved = bool(row) and row["unit_id"] != unit_id
    eff = _tomorrow(day) if moved else day
    if row:
        c.execute("UPDATE comm_owner SET to_day=? WHERE comm_id=? AND from_day=? "
                  "AND (to_day IS NULL OR to_day>?)",
                  (eff, comm_id, row["from_day"], eff))
    # 回到原机台：把封口线接上，不新开一行
    back = c.execute("UPDATE comm_owner SET to_day=NULL WHERE comm_id=? AND unit_id=? "
                     "AND to_day=?", (comm_id, unit_id, eff))
    if back.rowcount:
        return
    c.execute("INSERT OR REPLACE INTO comm_owner(comm_id, unit_id, shop_id, from_day, to_day) "
              "VALUES(?,?,?,?,NULL)", (comm_id, unit_id, shop_id, eff))


def comm_owner_move(c, comm_id: str, unit_id: int, shop_id: str, day: str):
    """从 day 起把卡头改归 unit_id：别的机台当天封口，这台机当天开张。

    合并 / 拆分改的是「这块表归哪台机」，属于配置，当天生效；
    物理换机台才走 comm_owner_set 的次日生效，避免一天的数据被两台机各算一次。
    """
    c.execute("UPDATE comm_owner SET to_day=? WHERE comm_id=? AND unit_id<>? "
              "AND (to_day IS NULL OR to_day>?)", (day, comm_id, unit_id, day))
    cur = c.execute("SELECT 1 FROM comm_owner WHERE comm_id=? AND unit_id=? "
                    "AND from_day<=? AND (to_day IS NULL OR to_day>?) LIMIT 1",
                    (comm_id, unit_id, day, day)).fetchone()
    if not cur:
        c.execute("INSERT OR REPLACE INTO comm_owner(comm_id,unit_id,shop_id,from_day,to_day) "
                  "VALUES(?,?,?,?,NULL)", (comm_id, unit_id, shop_id, day))


def drop_unit(c, uid: int, home_uid) -> None:
    """删掉一个码表位之前，先把它的卡头归属历史搬到 home_uid。

    只封口不改 unit 的话，删掉 unit 后合并/整理之前那些天的归属就指向一个
    不存在的 id；核对页对共用码表机台只汇总「现存 unit 的当天归属」，这些
    卡头会被静默漏掉（2026-12-02 潍坊：6 台机台只算到 P1，12-01 多出 2.4 万假误差）。
    """
    if home_uid and int(home_uid) != int(uid):
        c.execute("UPDATE comm_owner SET unit_id=? WHERE unit_id=?",
                  (int(home_uid), int(uid)))
    c.execute("DELETE FROM units WHERE id=?", (int(uid),))


def comms_on(unit_id: int, day: str) -> list:
    """this unit 在 day 这天挂哪些卡头（历史归属口径）。"""
    with conn() as c:
        return [str(r["comm_id"]) for r in c.execute(
            "SELECT DISTINCT comm_id FROM comm_owner WHERE unit_id=? AND from_day<=? "
            "AND (to_day IS NULL OR to_day>?) ORDER BY comm_id", (unit_id, day, day))]


# ---------------------------------------------------------------- 机台（一台机多个 P 位）
SHARED_DEFAULT = {"凤凰城", "法老也疯狂"}   # 4 个卡头共用 1 块码表的机型


def machine_base(name: str) -> str:
    """「可乐风暴 733586」「可乐风暴 P5」→「可乐风暴」"""
    s = re.sub(r"\s+\d{5,}$", "", str(name or ""))
    s = re.sub(r"\s*\(\d+\)\s*$", "", s)
    s = re.sub(r"\s+P\d+$", "", s)
    return s.strip() or str(name or "")


def machine_of(unit_row) -> dict:
    """取这台机所属的机台；没有就返回空。"""
    mid = unit_row["machine_id"] if "machine_id" in unit_row.keys() else None
    if not mid:
        return {}
    with conn() as c:
        r = c.execute("SELECT * FROM machines WHERE id=?", (mid,)).fetchone()
    return dict(r) if r else {}


def machine_units(machine_id: int) -> list:
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM units WHERE machine_id=? ORDER BY pos, id", (machine_id,))]


def machine_comms(machine_id: int, day: str | None = None) -> list:
    """机台下的全部卡头（按 P 位排）；给 day 就是那天归属的。"""
    out, seen = [], set()
    units = machine_units(machine_id)
    with conn() as c:
        for u in units:
            if day:
                cs = comms_on(u["id"], day)
            else:
                cs = [str(r["comm_id"]) for r in c.execute(
                    "SELECT comm_id FROM comms WHERE unit_id=? ORDER BY comm_id", (u["id"],))]
            for cid in cs:
                if cid not in seen:
                    seen.add(cid)
                    out.append(cid)
    return out


def migrate_machines() -> int:
    """老库补「机台」这一层：按名字归组、每台一个 units（P 位），幂等。"""
    made = 0
    with conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS machines("
                  "id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id TEXT NOT NULL, "
                  "name TEXT NOT NULL, kind TEXT DEFAULT 'pusher', shared INTEGER DEFAULT 0, "
                  "active INTEGER DEFAULT 1, code TEXT, sort INTEGER DEFAULT 0, brand TEXT, "
                  "UNIQUE(shop_id, name))")
        # 只做一次性搬迁：已经有机器表就不再动（新机台由 save_unit / sync 自己建）
        if c.execute("SELECT COUNT(*) FROM machines").fetchone()[0]:
            return 0
        ucols = [r["name"] for r in c.execute("PRAGMA table_info(units)")]
        if "machine_id" not in ucols:
            c.execute("ALTER TABLE units ADD COLUMN machine_id INTEGER")
        rows = [dict(r) for r in c.execute("SELECT * FROM units WHERE machine_id IS NULL")]
        groups: dict = {}
        for u in rows:
            groups.setdefault((u["shop_id"], machine_base(u["name"])), []).append(u)
        for (shop_id, base), us in groups.items():
            kind = (us[0].get("kind") or "pusher")
            shared = 1 if base in SHARED_DEFAULT else 0
            c.execute("INSERT OR IGNORE INTO machines(shop_id,name,kind,shared,active,code) "
                      "VALUES(?,?,?,?,1,?)",
                      (shop_id, base, kind, shared, us[0].get("code")))
            m = c.execute("SELECT id FROM machines WHERE shop_id=? AND name=?",
                          (shop_id, base)).fetchone()["id"]
            ids = [u["id"] for u in us]
            keep = us[0]
            keep_id = keep["id"]
            # 先把整组卡头挂到要保留的单元上，再删掉多余单元（comms.unit_id 不能为空）
            qs = ",".join("?" * len(ids))
            c.execute("UPDATE comms SET unit_id=? WHERE unit_id IN (%s)" % qs,
                      [keep_id] + ids)
            for u in us[1:]:
                c.execute("DELETE FROM units WHERE id=?", (u["id"],))
            c.execute("UPDATE units SET machine_id=?, name=?, pos=1 WHERE id=?",
                      (m, base, keep_id))
            comms = [str(r["comm_id"]) for r in c.execute(
                "SELECT comm_id FROM comms WHERE unit_id=? ORDER BY comm_id", (keep_id,))]
            # 一个卡头一个「码表位」；共用码表的机台在核对时再合并
            for i, cid in enumerate(comms[1:], start=1):
                c.execute("INSERT INTO units(shop_id,name,team,shared,active,sort,kind,code,pos,"
                          "machine_id) VALUES(?,?,?,0,1,0,?,NULL,?,?)",
                          (shop_id, "%s P%d" % (base, i + 1), keep.get("team"),
                           keep.get("kind") or "pusher", i + 1, m))
                nid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
                c.execute("UPDATE comms SET unit_id=? WHERE comm_id=?", (nid, cid))
            made += 1
        # 归属历史按新结构重建（读数已清空，不需要保历史）
        if made:
            c.execute("DELETE FROM comm_owner")
            c.execute("INSERT INTO comm_owner(comm_id,unit_id,shop_id,from_day,to_day) "
                      "SELECT m.comm_id, m.unit_id, u.shop_id, '1970-01-01', NULL "
                      "FROM comms m JOIN units u ON u.id = m.unit_id WHERE m.unit_id IS NOT NULL")
    return made


def put_comm(c, d, unit_id):
    cid = str(d.get("commId"))
    u = c.execute("SELECT shop_id FROM units WHERE id=?", (unit_id,)).fetchone()
    own = c.execute("SELECT u.shop_id FROM comms m JOIN units u ON u.id=m.unit_id "
                    "WHERE m.comm_id=?", (cid,)).fetchone()
    if u and own and own["shop_id"] != u["shop_id"]:
        return False                 # 这个卡头已经是别家店的，别抢（宝点旧设备记录会串号）
    # console_no 只在这次真有值时覆盖：上币清单里没有 P 位，别把已经记下的 P 位擦掉
    c.execute("INSERT INTO comms(comm_id,unit_id,console_no,team,device,updated_at) "
              "VALUES(?,?,?,?,?,?) ON CONFLICT(comm_id) DO UPDATE SET "
              "console_no=COALESCE(comms.console_no, excluded.console_no), "
              "team=excluded.team, device=excluded.device, updated_at=excluded.updated_at",
              (cid, unit_id, d.get("consoleNo"),
               d.get("projectTeamName"), d.get("deviceName"), now()))
    u = c.execute("SELECT shop_id FROM units WHERE id=?", (unit_id,)).fetchone()
    if u:
        comm_owner_set(c, cid, unit_id, u["shop_id"], date.today().isoformat())
    return True


def units_of(shop_id: str, active_only: bool = True, kind: str | None = None,
             day: str | None = None) -> list:
    if day:
        # 按「这一天在不在用」取：卖掉的老机台仍能出现在历史那天
        where = ("AND (from_day IS NULL OR from_day<=?) "
                 "AND (to_day IS NULL OR to_day>?)")
    else:
        where = "AND active=1" if active_only else ""
    args = [shop_id] if not day else [shop_id, day, day]
    if kind:
        where += " AND COALESCE(kind,'pusher')=?"
        args.append(kind)
    with conn() as c:
        us = [dict(r) for r in c.execute(
            f"SELECT * FROM units WHERE shop_id=? {where} ORDER BY active DESC, sort, id",
            tuple(args))]
        for u in us:
            u["comms"] = [dict(r) for r in c.execute(
                "SELECT * FROM comms WHERE unit_id=? ORDER BY console_no", (u["id"],))]
    return us


# ---------------------------------------------------------------- 取数
def fetch_jingjian_day(shop_id: str, day: str, day_to: str = "") -> dict:
    """鲸舰店：拉机台投币额，落 machine_daily。

    传 day_to 时按区间取合计（门店一周才填一次），只落 day_to 这一天的行。
    """
    import jingjian
    d = shop_row(shop_id) or {}
    base = d.get("jj_base") or jingjian.DEFAULT_BASE
    # 按 P 位取：一台机多个 P 就是多条，第 2 个起名字带 (2)(3)，和拆开码表的命名一致
    rows = jingjian.day_consoles(base, (d.get("jj_shop_id") or "").strip(), day,
                                 (d.get("jj_chain_id") or "").strip(), day_to)
    dst = day_to or day
    ts = now()
    # 同一个 P 号可能有好几个出币口（鲸舰里 2P 重复出现），所以按顺序编号，别拿 P 号当唯一键
    seq: dict = {}
    for r in sorted(rows, key=lambda x: (x["machine"], x.get("pos") or 1, str(x.get("console_id") or ""))):
        i = seq.get(r["machine"], 0) + 1
        seq[r["machine"]] = i
        r["seq"] = i
    with conn() as c:
        # 按区间取时，窗口里原来的逐日行先清掉，否则合计会算两遍
        if dst != day:
            c.execute("DELETE FROM machine_daily WHERE shop_id=? AND day BETWEEN ? AND ?",
                      (shop_id, day, dst))
        else:
            c.execute("DELETE FROM machine_daily WHERE shop_id=? AND day=?", (shop_id, dst))
        for r in rows:
            if not r["machine"]:
                continue
            name = r["machine"] if r["seq"] <= 1 else "%s P%d" % (r["machine"], r["seq"])
            c.execute("INSERT OR REPLACE INTO machine_daily"
                      "(shop_id,day,machine_name,coins,play_count,raw,fetched_at) "
                      "VALUES(?,?,?,?,?,?,?)",
                      (shop_id, dst, name, r["coins"], r["count"],
                       json.dumps(r, ensure_ascii=False), ts))
    card_fetch_set(shop_id, dst, 1, len(rows))
    ov_cache_clear()
    return {"ok": True, "provider": "jingjian", "machines": len(rows)}


def sync_jingjian_comms(shop_id: str, days: int = 7) -> dict:
    """从鲸舰消费明细里把每台机的卡头补进码表：P位 + 通讯ID。

    鲸舰汇总接口只有机台级金额，明细接口才带 consoleNo / commId。只补卡头，
    不动机台名，也不新增机台（对不上名字的列出来给人看）。
    """
    require_hq()
    shop_id = guard_shop(shop_id)
    d = shop_row(shop_id) or {}
    if (d.get("provider") or "baodian") != "jingjian":
        raise RuntimeError("这家店不是鲸舰取数")
    import jingjian
    base = d.get("jj_base") or jingjian.DEFAULT_BASE
    shop_no = str(d.get("jj_shop_id") or "").strip()
    if not shop_no:
        raise RuntimeError("这家店没配鲸舰门店编号（jj_shop_id）")
    days = max(1, int(days or 7))
    day_to = date.today().isoformat()
    day_from = (date.today() - timedelta(days=days - 1)).isoformat()
    items = jingjian.machine_consoles(base, shop_no, day_from, day_to)
    added = 0
    updated = []
    missed = []
    with conn() as c:
        units = {r["name"]: dict(r) for r in c.execute(
            "SELECT id,name FROM units WHERE shop_id=? AND active=1", (shop_id,))}
        for it in items:
            u = units.get(it["machine"])
            if not u:
                missed.append(it["machine"])
                continue
            for cs in it["consoles"]:
                exists = c.execute("SELECT 1 FROM comms WHERE comm_id=?", (cs["comm"],)).fetchone()
                c.execute("INSERT INTO comms(comm_id,unit_id,console_no,updated_at) VALUES(?,?,?,?) "
                          "ON CONFLICT(comm_id) DO UPDATE SET unit_id=excluded.unit_id, "
                          "console_no=excluded.console_no, updated_at=excluded.updated_at",
                          (cs["comm"], u["id"], cs["p"], now()))
                comm_owner_set(c, cs["comm"], u["id"], shop_id, day_to)
                if not exists:
                    added += 1
            if len(it["consoles"]) > 1:
                c.execute("UPDATE units SET shared=1 WHERE id=?", (u["id"],))
            updated.append({"machine": it["machine"], "consoles": len(it["consoles"])})
    log_op("sync", "从鲸舰同步卡头：补 %d 个、覆盖 %d 台" % (added, len(updated)),
           shop_id=shop_id)
    return {"ok": True, "machines": len(items), "comms_added": added,
            "updated": updated, "missed": missed, "from": day_from, "to": day_to}


def shiruan_extra_bases(shop_id: str) -> set:
    """世软店额外要收的机台基号（分类挂错的，比如海盗船长挂在彩票机）。"""
    with conn() as c:
        return {str(r["base"]) for r in c.execute(
            "SELECT base FROM shiruan_extra WHERE shop_id=?", (shop_id,))}


def fetch_shiruan_day(shop_id: str, day: str) -> dict:
    """世软店：按机位拉投币 + 红票，落 card_daily（机位号就是 commId）。

    世软的机台级下分是红彩票：Tick_Num ÷ 50 = 币（2026-11-30 用户定）。
    """
    import shiruan
    d = shop_row(shop_id) or {}
    store_id = (d.get("jj_shop_id") or "").strip()
    if not store_id:
        raise RuntimeError("这家店没配世软门店编号（jj_shop_id）")
    rows = shiruan.day_summary(day, store_id, extra_bases=shiruan_extra_bases(shop_id))
    ts = now()
    with conn() as c:
        c.execute("DELETE FROM machine_daily WHERE shop_id=? AND day=?", (shop_id, day))
        for r in rows:
            c.execute("INSERT OR REPLACE INTO machine_daily"
                      "(shop_id,day,machine_name,coins,play_count,raw,fetched_at) "
                      "VALUES(?,?,?,?,?,?,?)",
                      (shop_id, day, r["machine"], r["coins"], r["count"],
                       json.dumps(r, ensure_ascii=False), ts))
            cid = str(r.get("machine") or "")
            if not cid:
                continue
            ticks = float(r.get("ticks") or 0)
            total = ticks / RATE_RED
            c.execute("INSERT INTO card_daily(shop_id,day,comm_id,up_native,up_give,up_a,up_b,"
                      "down_qty,down_blue,down_red,down_coin,down_total,fetched_at) "
                      "VALUES(?,?,?,?,0,0,0,0,0,?,0,?,?) "
                      "ON CONFLICT(shop_id,day,comm_id) DO UPDATE SET "
                      "up_native=excluded.up_native, up_give=excluded.up_give, "
                      "down_qty=excluded.down_qty, down_blue=excluded.down_blue, "
                      "down_red=excluded.down_red, down_coin=excluded.down_coin, "
                      "down_total=excluded.down_total, fetched_at=excluded.fetched_at",
                      (shop_id, day, cid, float(r.get("coins") or 0), ticks, total, ts))
            # P 位以设置页为准，取数不覆盖
    card_fetch_set(shop_id, day, 1, len(rows))
    ov_cache_clear()
    return {"ok": True, "provider": "shiruan", "machines": len(rows)}


def fetch_day(shop_id: str, day: str, day_to: str = "") -> dict:
    """拉一天的上币 + 下币，落 card_daily（鲸舰店走机台汇总）。

    门店一周才填一次码表时传 day_to：接口按区间出合计，只落 day_to 那一天，
    核对时窗口里就这一行，合计就是整段的数（2026-12-08）。
    """
    d = shop_row(shop_id) or {}
    prov = d.get("provider") or "baodian"
    dst = day_to or day
    if prov == "jingjian":
        return fetch_jingjian_day(shop_id, day, day_to)
    if prov == "shiruan":
        return fetch_shiruan_day(shop_id, day)
    if prov == "manual":
        return {"ok": True, "provider": "manual", "skipped": "只抄表，没有卡头数据"}
    # 宝点店：登录态过期就先拿账密自动登一次（成功后所有店一起恢复）
    if not bd_alive(shop_id).get("alive"):
        auto = bd_auto_login()
        if not auto.get("ok") and not auto.get("skipped"):
            raise RuntimeError("宝点登录已过期，自动登录也没成功：%s" % auto.get("error"))
    shop = shop_of(d)
    bd = baodian(shop_id)
    up = bd.fetch_up(shop, day, day_to)
    time.sleep(0.4)
    blue = bd.fetch_down(shop, day, day_to)
    time.sleep(0.4)
    red = bd.fetch_tickets(shop, day, day_to)
    time.sleep(0.4)
    coin = bd.fetch_coins(shop, day, day_to)
    # 上分逐笔（带会员/时间）：只用来判串卡，日汇总还是走 coinoutplay，口径不变
    try:
        up_events = bd.fetch_up_events(shop, day, day_to)
    except Exception:
        up_events = []
    ABN = day_abn(shop_id, dst, up_events, blue)

    U = {}
    for r in up:
        cid = str(r.get("commId") or "")
        if not cid:
            continue
        U[cid] = (r.get("actualNativeCoinNum") or 0, r.get("actualGiveCoinNum") or 0,
                  r.get("giveCoinA") or 0, r.get("giveCoinB") or 0)
    B = {}                                  # 蓝票原始值（integralQuantity，1/10 币）
    for r in blue:
        cid = str(r.get("commId") or "")
        if cid:
            B[cid] = B.get(cid, 0) + (r.get("integralQuantity") or 0)
    R = {}                                  # 红票张数
    for r in red:
        cid = str(r.get("commId") or "")
        if cid:
            R[cid] = R.get(cid, 0) + (r.get("amount") or 0)
    C = {}                                  # 币（1:1）
    for r in coin:
        cid = str(r.get("commId") or "")
        if cid:
            C[cid] = C.get(cid, 0) + (r.get("amount") or 0)

    ts = now()
    with conn() as c:
        # 按区间取时，窗口里原来的逐日行（以前取过/修正过）要先清掉，否则合计会算两遍
        if dst != day:
            c.execute("DELETE FROM card_daily WHERE shop_id=? AND day BETWEEN ? AND ?",
                      (shop_id, day, dst))
        for cid in set(U) | set(B) | set(R) | set(C):
            u = U.get(cid, (0, 0, 0, 0))
            bq = B.get(cid, 0.0)
            rq = R.get(cid, 0.0)
            cq = C.get(cid, 0.0)
            total = bq / RATE_BLUE + rq / RATE_RED + cq / RATE_COIN
            c.execute("INSERT INTO card_daily(shop_id,day,comm_id,up_native,up_give,up_a,up_b,"
                      "down_qty,down_blue,down_red,down_coin,down_total,abn,fetched_at) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                      "ON CONFLICT(shop_id,day,comm_id) DO UPDATE SET "
                      "up_native=excluded.up_native, up_give=excluded.up_give, "
                      "up_a=excluded.up_a, up_b=excluded.up_b, "
                      "down_qty=excluded.down_qty, down_blue=excluded.down_blue, "
                      "down_red=excluded.down_red, down_coin=excluded.down_coin, "
                      "down_total=excluded.down_total, abn=excluded.abn, "
                      "fetched_at=excluded.fetched_at",
                      (shop_id, dst, cid, u[0], u[1], u[2], u[3], bq, bq, rq, cq, total,
                       ABN.get(cid), ts))
        # 顺带补 consoleNo / 设备名（三路都有 consoleNo）
        for r in blue + red + coin:
            cid = str(r.get("commId") or "")
            if not cid:
                continue
            row = c.execute("SELECT unit_id FROM comms WHERE comm_id=?", (cid,)).fetchone()
            if row:
                pass  # P 位以设置页为准，取数不覆盖
    card_fetch_set(shop_id, dst, 1, len(set(U) | set(B) | set(R) | set(C)))
    ov_cache_clear()
    return {"up_rows": len(U), "down_rows": len(set(B) | set(R) | set(C)),
            "_up": up, "_down": blue + red + coin}


_CROSSDAY_LOCK = threading.Lock()


def _bd_page(bd, shop: dict, path: str, body: dict, limit: int = 20000) -> list:
    """按页拉完；明细接口一页可能超过 2 万条。"""
    out, page = [], 0
    while page < 40:
        b = dict(body)
        b["page"] = page
        b["limit"] = limit
        rs = bd.post(path, b, shop).get("listData") or []
        out += rs
        if len(rs) < limit:
            break
        page += 1
    return out




def day_abn(shop_id: str, day: str, up_events: list, down_events: list) -> dict:
    """按 P 位（卡头）判异常币，段里带机台号，页面/名单按机台汇总。

    判据（2026-12-09 用户口径，2026-12-10 确认）：一个 P 位同一时间只有一个人玩；
    下分的人必须是「这个卡头最近一次上分」的人。上次上分是别人、这次下分却落到
    你头上，整笔算异常；跨天也算。

    统计口径（2026-12-10 用户口径）：一台机 4 个 P 位，异常币按机台加总，
    所以 abn_seg 除了 comm_id 还存 unit_id；card_daily.abn 仍按卡头记，
    recon 算行时把同一台机的几个卡头加起来就是机台口径。

    分层：
      A 全店都没投过币 —— 最可疑
      B 只在别的机台投过 —— 跨机台出分
      C 本机台此前投过 —— 多是延迟出分，误报为主
    """
    with conn() as c:
        cmap = {str(r["comm_id"]): str(r["unit_id"]) for r in c.execute(
            "SELECT comm_id, unit_id FROM comms")}

    def unit_of(comm: str) -> str:
        return cmap.get(str(comm)) or ""

    ev = {}
    ups = []
    for r in up_events:
        cid = str(r.get("commId") or "")
        ts = str(r.get("createTime") or "")
        q = (r.get("actualNativeCoinNum") or 0) + (r.get("actualGiveCoinNum") or 0)
        mem = str(r.get("memberPhone") or r.get("memberCardCode") or "")
        if cid and ts and q and mem:
            ev.setdefault(cid, []).append((ts, 1, mem, float(q)))
            ups.append((cid, mem, ts))
    for r in down_events:
        cid = str(r.get("commId") or "")
        ts = str(r.get("createTime") or "")
        q = (r.get("integralQuantity") or 0) / RATE_BLUE
        mem = str(r.get("memberPhone") or r.get("memberCode") or "")
        if cid and ts and q:
            ev.setdefault(cid, []).append((ts, 0, mem, float(q)))

    with conn() as c:
        prev = {str(r["comm_id"]): (r["member"], r["ts"]) for r in c.execute(
            "SELECT comm_id, member, ts FROM card_last_up WHERE shop_id=?", (shop_id,))}
        member_comm = {(str(r["comm_id"]), r["member"]): r["first_ts"] for r in c.execute(
            "SELECT comm_id, member, first_ts FROM card_member WHERE shop_id=?", (shop_id,))}
    for cid, mem, ts in ups:                    # 今天上过分的也并进来，分层才判得准
        k = (cid, mem)
        if k not in member_comm or ts < member_comm[k]:
            member_comm[k] = ts
    member_first = {}
    for (_cid, mem), ts in member_comm.items():
        if mem not in member_first or ts < member_first[mem]:
            member_first[mem] = ts

    out, segs, last = {}, [], {}
    for cid, items in ev.items():
        items.sort(key=lambda x: x[0])
        uid = unit_of(cid)
        cur = prev.get(cid)                     # 今天之前这个卡头最后一次上分的人
        seg = None                              # 正在累积的异常段（同卡头同会员、中间没人上分）
        for ts, kind, mem, q in items:
            if kind:
                cur = (mem, ts)
                seg = None
                continue
            if cur and cur[0] == mem:           # 自己上分自己下分（赢了）
                seg = None
                continue
            out[cid] = round(out.get(cid, 0.0) + q, 1)
            if seg and seg["member"] == mem:
                seg["amount"] = round(seg["amount"] + q, 1)
                seg["n"] += 1
                seg["ts_to"] = ts
                continue
            if member_comm.get((cid, mem)):
                tier = "C"                      # 这个卡头投过
            elif member_first.get(mem):
                tier = "B"                      # 只在别的卡头投过
            else:
                tier = "A"                      # 全店都没投过
            seg = {"unit_id": uid, "comm_id": cid, "ts": ts, "ts_to": ts, "member": mem,
                   "amount": round(q, 1), "n": 1, "tier": tier}
            segs.append(seg)
        if cur:
            last[cid] = cur

    with conn() as c:
        c.execute("DELETE FROM abn_seg WHERE shop_id=? AND day=?", (shop_id, day))
        if segs:
            c.executemany(
                "INSERT OR REPLACE INTO abn_seg(shop_id,day,unit_id,comm_id,ts,ts_to,member,"
                "amount,tier,n) VALUES(?,?,?,?,?,?,?,?,?,?)",
                [(shop_id, day, x["unit_id"], x["comm_id"], x["ts"], x["ts_to"], x["member"],
                  x["amount"], x["tier"], x["n"]) for x in segs])
        for cid, mem, ts in ups:
            c.execute(
                "INSERT INTO card_member(shop_id,comm_id,member,first_ts) VALUES(?,?,?,?) "
                "ON CONFLICT(shop_id,comm_id,member) DO UPDATE SET "
                "first_ts=MIN(card_member.first_ts, excluded.first_ts)", (shop_id, cid, mem, ts))
        for cid, (mem, ts) in last.items():
            c.execute(
                "INSERT INTO card_last_up(shop_id,comm_id,member,ts) VALUES(?,?,?,?) "
                "ON CONFLICT(shop_id,comm_id) DO UPDATE SET "
                "member=excluded.member, ts=excluded.ts "
                "WHERE excluded.ts > card_last_up.ts", (shop_id, cid, mem, ts))
    return out


def fetch_crossday_day(shop_id: str, day: str) -> dict:
    """按营业日 06:00~次日05:59:59 重取四路卡头数据，只替换这一天的 card_daily。

    上币=消费明细、蓝票=获分汇总、红票=获票明细、币=获币明细；
    码表读数（readings）完全不动。
    """
    d = shop_row(shop_id) or {}
    if (d.get("provider") or "baodian") != "baodian":
        raise RuntimeError("只有宝点店支持跨天修正")
    shop = shop_of(d)
    bd = baodian(shop_id)
    win = "%s 06:00:00 ~ %s 05:59:59" % (day, shift_day(day, 1))

    def f(v):
        return [{"field": "CreateTime", "fieldType": 1, "operator": 0, "relation": 0, "value": v}]

    up_rows = _bd_page(bd, shop, "/datahandlers/backstage/machine/consumption/details",
                       {"filters": f(win), "sort": "asc", "sortField": "CreateTime"})
    blue_rows = _bd_page(bd, shop, "/terminals/backend/sport/get/sport_integral_log/list",
                         {"filters": f(win), "sort": "asc", "sortField": "CreateTime"})
    red_rows = _bd_page(bd, shop, "/terminals/machinereport/payout/tickets/log",
                        {"filters": f(win), "sort": "desc", "sortField": "CreateTime"})
    coin_rows = _bd_page(bd, shop, "/terminals/machinereport/payout/coins/log",
                         {"filters": f(win), "sort": "desc", "sortField": "CreateTime"})

    U, B, R, C = {}, {}, {}, {}
    for r in up_rows:
        cid = str(r.get("commId") or "")
        if cid:
            n = U.get(cid, (0, 0))
            U[cid] = (n[0] + (r.get("actualNativeCoinNum") or 0),
                      n[1] + (r.get("actualGiveCoinNum") or 0))
    for r in blue_rows:
        cid = str(r.get("commId") or "")
        if cid:
            B[cid] = B.get(cid, 0) + (r.get("integralQuantity") or 0)
    for r in red_rows:
        cid = str(r.get("commId") or "")
        if cid:
            R[cid] = R.get(cid, 0) + (r.get("amount") or 0)
    for r in coin_rows:
        cid = str(r.get("commId") or "")
        if cid:
            C[cid] = C.get(cid, 0) + (r.get("amount") or 0)

    ts = now()
    cids = set(U) | set(B) | set(R) | set(C)
    if not cids:
        raise RuntimeError("这一天没有取到卡头数据，未改动")
    ABN = day_abn(shop_id, day, up_rows, blue_rows)
    with _CROSSDAY_LOCK, conn() as c:
        c.execute("DELETE FROM card_daily WHERE shop_id=? AND day=?", (shop_id, day))
        for cid in cids:
            u = U.get(cid, (0, 0))
            bq, rq, cq = B.get(cid, 0.0), R.get(cid, 0.0), C.get(cid, 0.0)
            total = bq / RATE_BLUE + rq / RATE_RED + cq / RATE_COIN
            c.execute(
                "INSERT INTO card_daily(shop_id,day,comm_id,up_native,up_give,up_a,up_b,"
                "down_qty,down_blue,down_red,down_coin,down_total,abn,fetched_at) "
                "VALUES(?,?,?,?,?,0,0,?,?,?,?,?,?,?)",
                (shop_id, day, cid, u[0], u[1], bq, bq, rq, cq, total,
                 ABN.get(cid), ts))
        c.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                  "VALUES(?,?,?,?,?,?,?,?)",
                  (ts, shop_id, day, None, "crossday", None, None,
                   "跨天修正：%d 个卡头，%s" % (len(cids), win)))
    card_fetch_set(shop_id, day, 1, len(cids))
    # 换掉了这一天的卡头数，核对结果缓存必须一起清，否则页面还是旧的误差
    # （2026-12-13 成都凯德：补回一笔下分后 diff 已归零，页面仍显示 10,586）
    ov_cache_clear()
    return {"ok": True, "day": day, "window": win, "rows": len(cids),
            "up_rows": len(U), "blue_rows": len(B), "red_rows": len(R), "coin_rows": len(C)}


def shift_day(day: str, n: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def eff_win_from(stored, prev_day, day):
    """这一条读数实际从哪天算起。

    存下的 win_from 不能跨过已有的上一条读数：补填中间某天时（萍乡 11-30 是 12-02
    才补的），12-01 存的起点还停在 11-30，照它算会把 11-30 的卡头连算两遍。
    以上一条读数的次日为准，每一天只落在它自己那行里。
    """
    wf = stored or day
    if prev_day and prev_day >= wf:
        wf = shift_day(prev_day, 1)
    return wf if wf <= day else day


def _pick_reading(cands):
    """共用一块码表的几块表里挑真读数：占位的 0 行不当数，都 0 时取最后改的那条。"""
    live = [r for r in cands
            if any((r.get(k) or 0) for k in ("in_r", "out_r", "p_tokens", "p_out", "p_cards"))]
    return max(live or cands,
               key=lambda r: (r.get("updated_at") or "", r.get("day") or ""))


def card_fetch_set(shop_id: str, day: str, ok: bool, rows: int = 0, err: str = ""):
    """记一笔「这天取过没有」。ok=0 的日子下次提交会自动重试。"""
    with conn() as c:
        c.execute("INSERT INTO card_fetch(shop_id,day,ok,rows,err,fetched_at) "
                  "VALUES(?,?,?,?,?,?) ON CONFLICT(shop_id,day) DO UPDATE SET "
                  "ok=excluded.ok, rows=excluded.rows, err=excluded.err, "
                  "fetched_at=excluded.fetched_at",
                  (shop_id, day, 1 if ok else 0, int(rows or 0), (err or "")[:200], now()))


def prev_days(shop_id: str, day: str) -> dict:
    """每块码表在 day 之前最后一次有数的日期。

    取「上一条读数」而不是「昨天」——店长隔一周才填，也得对得上。
    """
    out = {}
    with conn() as c:
        for r in c.execute("SELECT * FROM readings WHERE shop_id=? AND day<? ORDER BY day",
                           (shop_id, day)):
            if (r["in_r"] is None and r["out_r"] is None and r["p_tokens"] is None
                    and r["p_out"] is None and r["p_cards"] is None):
                continue
            out[r["unit_id"]] = r["day"]
    return out


def fetch_window(shop_id: str, day: str, max_days: int = 31) -> dict:
    """把「上次填报的次日 ~ day」之间缺的日子逐天拉齐。

    码表是累计计数器，跨几天就用几天的差值比；宝点只给单日流水，所以必须逐天取。
    已经取过的日子跳过（card_fetch 记着），失败的日子记 ok=0。
    顺带自愈：最近 max_days 内每次填报的窗口，缺哪天补哪天——上次取数失败、
    或者存了数没提交，下次提交时都能补回来。
    """
    d = shop_row(shop_id) or {}
    prov = d.get("provider") or "baodian"
    if prov == "manual":
        return {"ok": True, "provider": "manual", "skipped": "纯手工门店，不用取数"}
    lo = shift_day(day, -max_days)
    with conn() as c:
        reads = [dict(r) for r in c.execute(
            "SELECT * FROM readings WHERE shop_id=? AND day BETWEEN ? AND ? ORDER BY day",
            (shop_id, lo, day))]
        covered = {r["day"] for r in c.execute(
            "SELECT day FROM card_fetch WHERE shop_id=? AND ok=1", (shop_id,))}
    prevs = prev_days(shop_id, day)

    def _rng(a, b):
        out, cur = [], date.fromisoformat(a)
        stop = date.fromisoformat(b)
        while cur <= stop:
            out.append(cur.isoformat())
            cur += timedelta(days=1)
        return out

    # 每块码表这次填报的窗口（存下来的 win_from）；老数据没这列就不参与
    need, starts = set(), {}
    for r in reads:
        wf = r.get("win_from")
        if r["day"] == day and not wf:
            # 直接调接口/老代码存的数：按上次读数补算
            wf = shift_day(prevs[r["unit_id"]], 1) if prevs.get(r["unit_id"]) else day
        if wf and wf <= r["day"]:
            need |= set(_rng(wf, r["day"]))
            if r["day"] == day:
                starts[r["unit_id"]] = wf
    start = min(starts.values()) if starts else day
    days = _rng(start, day)
    if len(days) > max_days:
        raise RuntimeError("这次要补 %d 天（%s ~ %s），超过 %d 天上限；"
                           "更长的区间请总部用「回填」跑" % (len(days), start, day, max_days))
    todo = sorted(x for x in need if x not in covered)

    # 门店一周才填一次（窗口 > 1 天，且这次填的机台都起于同一天）：
    # 宝点/鲸舰的接口都能按区间直接给合计，一次请求落一行，不再逐天写库（2026-12-08）。
    if prov in ("baodian", "jingjian") and len(days) > 1 and len(set(starts.values())) == 1:
        win_todo = [x for x in days if x not in covered]
        if win_todo:
            try:
                fetch_day(shop_id, start, day)
            except Exception as e:
                for x in win_todo:
                    card_fetch_set(shop_id, x, 0, 0, str(e))
                raise RuntimeError("窗口内有 %d 天没取到：%s（%s）"
                                   % (len(win_todo), start, str(e)[:80]))
            # 区间一次取完：窗口里每一天都算取过，核对才不会报「窗口内有 N 天没取到数」
            with conn() as c:
                for x in days:
                    if x == day:
                        continue
                    c.execute("INSERT INTO card_fetch(shop_id,day,ok,rows,err,fetched_at) "
                              "VALUES(?,?,1,0,'',?) ON CONFLICT(shop_id,day) DO UPDATE SET "
                              "ok=1, rows=0, err='', fetched_at=excluded.fetched_at",
                              (shop_id, x, now()))
        return {"ok": True, "provider": prov, "from": start, "to": day, "days": len(days),
                "fetched": len(win_todo), "skipped": len(days) - len(win_todo),
                "repaired": 0, "range": True, "_up": [], "_down": []}

    ups, downs, errs = {}, {}, []
    for x in todo:
        try:
            r = fetch_day(shop_id, x)
            for row in r.get("_up") or []:
                cid = str(row.get("commId") or "")
                if cid:
                    ups[cid] = row
            for row in r.get("_down") or []:
                cid = str(row.get("commId") or "")
                if cid:
                    downs[cid] = row
        except Exception as e:
            errs.append("%s（%s）" % (x, str(e)[:80]))
            card_fetch_set(shop_id, x, 0, 0, str(e))
        time.sleep(0.3)
    if errs:
        raise RuntimeError("窗口内有 %d 天没取到：%s" % (len(errs), "；".join(errs[:5])))
    return {"ok": True, "provider": prov, "from": start, "to": day, "days": len(days),
            "fetched": len(todo), "skipped": len(need) - len(todo),
            "repaired": len([x for x in todo if x not in days]),
            "_up": list(ups.values()), "_down": list(downs.values())}


# 抄表在次日早上做：码表读数是当天日终值，第二天来填。
# 所以门店只能填「昨天」，过了就锁死；总部不限。
EDIT_REASONS = ["码表清零", "换码表", "机器故障没走系统", "未下完分断电",
                "人为抄错已改", "其他"]

# 选了这两个原因，当天码表按「从 0 重新计」算：增量直接取当天读数，不再减上次。
# 老原因「换码表或归零重计」不在此列——那时候读数往往已被人工改成差额，
# 回头再按归零算会二次扣减（2026-12-11）。
RESET_REASONS = ("码表清零", "换码表")


def is_reset_reason(reason: str | None) -> bool:
    return (reason or "").strip() in RESET_REASONS


def edit_day() -> str:
    """门店今天该填的日期。"""
    return (date.today() - timedelta(days=1)).isoformat()


def editable_days() -> tuple:
    """门店能改的日期：今天 + 昨天（有些店晚上 10 点关门当天就填）。"""
    t = date.today()
    return (t.isoformat(), (t - timedelta(days=1)).isoformat())


def can_edit(day: str) -> bool:
    if not is_store():
        return True
    return day in editable_days()


def recon_note(shop_id: str, day: str, unit_id: int, reason: str, note: str) -> dict:
    with conn() as c:
        u = c.execute("SELECT name FROM units WHERE id=?", (unit_id,)).fetchone()
        c.execute("INSERT INTO recon_notes(shop_id,day,unit_id,reason,note,updated_at,updated_by) "
                  "VALUES(?,?,?,?,?,?,?) ON CONFLICT(shop_id,day,unit_id) DO UPDATE SET "
                  "reason=excluded.reason, note=excluded.note, "
                  "updated_at=excluded.updated_at, updated_by=excluded.updated_by",
                  (shop_id, day, unit_id, reason, note, now(),
                   (actor() or {}).get("name") or "?"))
    ov_cache_clear()
    if reason or note:
        log_op("recon", "核对原因 %s「%s」：%s%s" % (
            day, (u["name"] if u else unit_id), reason,
            ("（%s）" % note) if note else ""), shop_id=shop_id)
    return {"ok": True}


def prev_reading(shop_id: str, unit_id: int, day: str):
    with conn() as c:
        r = c.execute("SELECT day,in_r,out_r,p_tokens,p_out,p_cards FROM readings "
                      "WHERE shop_id=? AND unit_id=? AND day<? "
                      "AND (in_r IS NOT NULL OR out_r IS NOT NULL OR p_tokens IS NOT NULL "
                      "     OR p_out IS NOT NULL OR p_cards IS NOT NULL) "
                      "ORDER BY day DESC LIMIT 1",
                      (shop_id, unit_id, day)).fetchone()
    return dict(r) if r else None


def unit_reset_set(unit_id: int, day: str, on: bool = True) -> dict:
    with conn() as c:
        if on:
            c.execute("INSERT OR REPLACE INTO unit_resets(unit_id, day, by, at) VALUES(?,?,?,?)",
                      (unit_id, day, (actor() or {}).get("name") or "?", now()))
        else:
            c.execute("DELETE FROM unit_resets WHERE unit_id=? AND day=?", (unit_id, day))
    # 归零会改当天的算法，缓存必须一起清（以前只在原因保存时清）
    ov_cache_clear()
    return {"ok": True}




def in_multi_window(shop_id: str, day: str) -> bool:
    """这一天有没有被并进「跨几天一起填」的窗口：那天或之后有读数的起点早于这天。

    周填的卡头是整段合计，单独重取某一天会把这天算两遍，所以这天不能点「跨天修正」。
    """
    with conn() as c:
        return c.execute(
            "SELECT 1 FROM readings WHERE shop_id=? AND day>=? AND win_from IS NOT NULL "
            "AND win_from<? LIMIT 1", (shop_id, day, day)).fetchone() is not None


def recon_ctx(shop_id: str) -> dict:
    """一次取全店不随日期变的数据：读数、卡头台账、机台、取数成败。

    区间核对要对几十天各跑一遍 recon，共享这一份才不会一天一次全表扫（2026-12-09）。
    """
    prov = (shop_row(shop_id) or {}).get("provider") or "baodian"
    with conn() as c:
        all_reads = [dict(r) for r in c.execute(
            "SELECT * FROM readings WHERE shop_id=? ORDER BY day", (shop_id,))]
        # 卡头ID 按 P 位排（P1 在前），和墙上/Excel 的顺序对得上
        cno = {r["comm_id"]: (r["console_no"] or "") for r in c.execute(
            "SELECT comm_id, console_no FROM comms")}
        mach = {r["id"]: dict(r) for r in c.execute("SELECT * FROM machines")}
        all_units = [dict(r) for r in c.execute(
            "SELECT id, machine_id FROM units WHERE shop_id=?", (shop_id,))]
        # 哪天真的拉过数（0 行也算拉过），用来区分「机器没玩」和「这天没取到」
        fetch_ok, fetch_bad = {}, set()
        for r in c.execute("SELECT day, ok FROM card_fetch WHERE shop_id=?", (shop_id,)):
            fetch_ok[r["day"]] = bool(r["ok"])
            if not r["ok"]:
                fetch_bad.add(r["day"])
    return {"prov": prov, "reads": all_reads, "cno": cno, "mach": mach,
            "all_units": all_units, "fetch_ok": fetch_ok, "fetch_bad": fetch_bad}


def recon(shop_id: str, day: str, kind: str | None = None,
          ctx: dict | None = None) -> dict:
    ck = (shop_id, day, kind or "")
    with _OV_LOCK:
        hit = _RECON_CACHE.get(ck)
        if hit and time.time() - hit[0] < _RECON_TTL:
            return copy.deepcopy(hit[1])
    out = _recon(shop_id, day, kind, ctx)
    with _OV_LOCK:
        if len(_RECON_CACHE) > 600:
            _RECON_CACHE.clear()
        _RECON_CACHE[ck] = (time.time(), copy.deepcopy(out))
    return out


def _recon(shop_id: str, day: str, kind: str | None = None,
           ctx: dict | None = None) -> dict:
    crossday_ok = not in_multi_window(shop_id, day)
    units = units_of(shop_id, kind=kind, day=day)
    ctx = ctx or recon_ctx(shop_id)
    prov = ctx["prov"]
    all_reads = ctx["reads"]
    cno = ctx["cno"]
    mach = ctx["mach"]
    all_units = ctx["all_units"]
    fetch_ok, fetch_bad = ctx["fetch_ok"], ctx["fetch_bad"]
    with conn() as c:
        notes = {}
        for r in c.execute("SELECT * FROM recon_notes WHERE shop_id=? AND day=?", (shop_id, day)):
            notes[r["unit_id"]] = dict(r)
        resets = {r["unit_id"] for r in c.execute(
            "SELECT unit_id FROM unit_resets WHERE day=?", (day,))}
        # 当天的照片张数（核对页要能点开看）
        ph = {}
        for r in c.execute("SELECT unit_id, COUNT(*) n, MAX(expired) ex FROM photos "
                           "WHERE shop_id=? AND day=? GROUP BY unit_id", (shop_id, day)):
            ph[r["unit_id"]] = {"n": r["n"], "expired": bool(r["ex"])}

    # 每块码表：今天这次填之前最后一条读数（不是「昨天」——隔几天才填也对得上）
    reads, prev_of, read_at, ever = {}, {}, {}, set()
    for r in all_reads:
        if not any(r[k] is not None for k in ("in_r", "out_r", "p_tokens", "p_out", "p_cards")):
            continue
        read_at[(r["unit_id"], r["day"])] = r
        ever.add(r["unit_id"])
        if r["day"] < day:
            prev_of[r["unit_id"]] = r
        elif r["day"] == day:
            reads[r["unit_id"]] = r

    # 这次要算的区间：读数里存了 win_from 就用它（日填=当天，周填=上次次日至今天）；
    # 老数据没这列 → 只算当天，历史结果不变。
    # 补填过中间那天时，起点不能跨过已有的上一条读数（不然那天会被前后两行各算一遍）
    win_of = {}
    for u in units:
        rd0 = reads.get(u["id"])
        pv0 = prev_of.get(u["id"])
        win_of[u["id"]] = eff_win_from(
            rd0.get("win_from") if rd0 else None,
            pv0["day"] if pv0 else None, day)
    min_start = min([win_of[u["id"]] for u in units] or [day])

    with conn() as c:
        cards = {}
        for r in c.execute("SELECT * FROM card_daily WHERE shop_id=? AND day BETWEEN ? AND ?",
                           (shop_id, min_start, day)):
            cards[(r["comm_id"], r["day"])] = dict(r)
        mcards = {}
        for r in c.execute("SELECT * FROM machine_daily WHERE shop_id=? AND day BETWEEN ? AND ?",
                           (shop_id, min_start, day)):
            mcards[(r["machine_name"], r["day"])] = dict(r)
        owners = [dict(r) for r in c.execute(
            "SELECT comm_id, unit_id, from_day, to_day FROM comm_owner "
            "WHERE shop_id=? AND from_day<=? AND (to_day IS NULL OR to_day>?)",
            (shop_id, day, min_start))]

    # 每张卡在某个日子之前累计上过多少币：判断一笔下分之前，这张卡到底有没有上过分
    # （一个 P 位只能一个人玩：没上过分就下分，说明是别人上分、这张卡下分 → 异常币）
    _hist_cache = {}

    def hist_before(before_day):
        if before_day not in _hist_cache:
            box = {}
            with conn() as c:
                for r in c.execute(
                        "SELECT comm_id, "
                        "SUM(COALESCE(up_native,0)+COALESCE(up_give,0)) AS u "
                        "FROM card_daily WHERE shop_id=? AND day < ? GROUP BY comm_id",
                        (shop_id, before_day)):
                    box[r["comm_id"]] = r["u"] or 0.0
            _hist_cache[before_day] = box
        return _hist_cache[before_day]

    # 卡头归属按天摊开：一台机的卡头可能中途被换走，不能拿今天的归属乘天数
    end_next = shift_day(day, 1)
    own_day = {}
    for o in owners:
        fd = max(o["from_day"] or "1970-01-01", min_start)
        td = o["to_day"] or end_next
        if td > end_next:
            td = end_next
        if fd >= td:
            continue
        cur = date.fromisoformat(fd)
        stop = date.fromisoformat(td)
        while cur < stop:
            own_day.setdefault(cur.isoformat(), {}).setdefault(o["unit_id"], set()).add(o["comm_id"])
            cur += timedelta(days=1)

    # 共用一块码表的机台：只留一行，卡头算整台机的（按机台去重，不看 pos）
    seen_shared = set()
    shown = []
    for u in units:
        mu = mach.get(u.get("machine_id")) or {}
        if mu.get("shared"):
            if mu["id"] in seen_shared:
                continue
            seen_shared.add(mu["id"])
            # 共用码表：店长填的是其中一块表，优先拿今天有数的那块，别拿错行
            if u["id"] not in reads:
                alt = next((x for x in units
                            if x.get("machine_id") == mu["id"] and x["id"] in reads), None)
                if alt is not None:
                    u = alt
            u = dict(u)
            u["name"] = mu["name"]
        shown.append(u)
    units = shown
    today = date.today().isoformat()
    rows = []
    seen_shared = set()
    fam_units = {}
    for x in all_units:
        if x.get("machine_id"):
            fam_units.setdefault(x["machine_id"], []).append(x["id"])
    for u in units:
        uid = u["id"]
        mu = mach.get(u.get("machine_id")) or {}
        rd = reads.get(uid)
        pv = prev_of.get(uid)
        fam = fam_units.get(mu["id"]) if mu.get("shared") else None
        if fam:
            # 共用一块码表：当初可能按 4 块表各填过，真读数散在其中一块上。
            # 今天取整台机里那条真读数，上一次也取整台机最近的，别拿占位的 0 当基准。
            same = [reads[x] for x in fam if x in reads]
            if same:
                rd = _pick_reading(same)
            prevs = [prev_of[x] for x in fam if x in prev_of]
            if prevs:
                pv = max(prevs, key=lambda r: (r["day"], r.get("updated_at") or ""))
            win_of[uid] = eff_win_from((rd or {}).get("win_from"),
                                       pv["day"] if pv else None, day)
        # 空行也要知道它上次是哪天填的：混着周期填时，「今天还没填」不等于漏填
        last_fill = pv["day"] if pv else None
        last_days = ((date.fromisoformat(day) - date.fromisoformat(last_fill)).days
                     if last_fill else None)
        # 窗口起点那天有读数就用它当基准：后来在窗口里补填/删数也不会让两边错位
        if rd:
            want = shift_day(win_of[uid], -1)
            if fam:
                cands = [read_at[(x, want)] for x in fam if (x, want) in read_at]
                base = _pick_reading(cands) if cands else None
            else:
                base = read_at.get((uid, want))
            if base is not None:
                pv = base
        # 已停用且从未填过数的老空壳（确认清单时停用、没记 to_day）：任何日期都不再占位；
        # retire_unit 记了停用日的、或停用前填过数的机台，历史那天仍要能查。
        if not u["active"] and not rd and (day >= today or
                                           (not u.get("to_day") and uid not in ever)):
            continue
        # 共用一块码表的机台只出一行
        if mu.get("shared"):
            if mu["id"] in seen_shared:
                continue
            seen_shared.add(mu["id"])

        # 这次算哪些天：新数据按存下的 win_from；老数据 win_from 为空 → 只有当天
        days_all = []
        cur = date.fromisoformat(win_of[uid])
        stop = date.fromisoformat(day)
        while cur <= stop:
            days_all.append(cur.isoformat())
            cur += timedelta(days=1)
        missing = 0
        # 区间内有没有取不全的日子（只对跨天的窗口报；日填跟以前一样）
        if len(days_all) > 1:
            win_days = days_all
            if prov != "manual":
                missing = len([x for x in days_all if not fetch_ok.get(x)])
        else:
            win_days = days_all

        def comms_on_day(ds, u=u, mu=mu, uid=uid):
            """这台机在 ds 那天挂的卡头；共用码表按整台机算。"""
            if mu.get("shared"):
                out = set()
                for x in all_units:
                    if x["machine_id"] == mu["id"]:
                        out |= own_day.get(ds, {}).get(x["id"], set())
                return out or set(machine_comms(mu["id"], ds))
            mine = own_day.get(ds, {}).get(uid)
            if mine is None:
                return {str(x["comm_id"]) for x in u["comms"]}
            return mine

        comms_set = set()
        got = []
        for ds in win_days:
            for cid in comms_on_day(ds):
                cid = str(cid)
                comms_set.add(cid)
                if (cid, ds) in cards:
                    got.append(cards[(cid, ds)])
        comms = sorted(comms_set)
        # 卡头ID 按 P 位排（P1 在前），和墙上/Excel 的顺序对得上
        comms_sorted = sorted(comms, key=lambda x: (cno.get(x, "~"), x))
        up = sum((g["up_native"] or 0) + (g["up_give"] or 0) for g in got) if got else None
        # 下分按资产三路折币：蓝票/10 + 红票/50 + 币/1。
        # 老行只有 down_qty（蓝票原始值）→ 回退按 /10 解释，历史结果不变。
        if got:
            down = 0.0
            d_blue = d_red = d_coin = 0.0
            for g in got:
                if g.get("down_total") is not None:
                    down += g["down_total"] or 0
                else:
                    down += (g.get("down_qty") or 0) / RATE_BLUE
                d_blue += (g.get("down_blue") if g.get("down_blue") is not None
                           else (g.get("down_qty") or 0))
                d_red += g.get("down_red") or 0
                d_coin += g.get("down_coin") or 0
        else:
            down = d_blue = d_red = d_coin = None
        # 机台维度（鲸舰）：按机台名逐天把投币额加起来，这类系统没有下分
        if prov == "jingjian":
            names = {u["name"]}
            if mu.get("name"):
                names.add(mu["name"])
            hits = [mcards[(nm, ds)] for ds in win_days for nm in names if (nm, ds) in mcards]
            if hits:
                up = sum((h["coins"] or 0) for h in hits)
                down = 0.0
                d_blue = d_red = d_coin = 0.0
                got = hits

        # 异常币：取数时按逐笔流水算好存在 card_daily.abn 里（谁上分、谁下分）
        abn = None
        if got:
            vals = [g.get("abn") for g in got if g.get("abn") is not None]
            abn = round(sum(vals), 1) if vals else None

        # 这天码表归零了：增量直接取当天读数。两种来源——
        # 老的总部标记（unit_resets），或核对原因选了「码表清零/换码表」（2026-12-11）。
        # 共用码表的机台整台一起看：原因可能填在另一块占位表上。
        reset_ids = {uid} | set(fam or [])
        reset = (any(x in resets for x in reset_ids)
                 or any(is_reset_reason((notes.get(x) or {}).get("reason"))
                        for x in reset_ids))

        is_p = (u.get("kind") == "pachinko")
        # 码表倍率：按分计的机台（读数 1,101,400 其实只有 11,014 币）在这里折成币，
        # 之后所有 meter_* 都已经是「币」，和卡头同单位。默认 1，不影响别的机台。
        try:
            mscale = float((mu or {}).get("meter_factor") or 1)
        except (TypeError, ValueError):
            mscale = 1.0
        if not mscale or mscale <= 0:
            mscale = 1.0

        def delta(field):
            if not rd:
                return None
            if reset:
                raw = rd[field] or 0
            elif not pv or rd[field] is None or pv[field] is None:
                return None
            else:
                raw = (rd[field] or 0) - (pv[field] or 0)
            return (raw * mscale) if mscale != 1 else raw

        tin = delta("in_r")
        tout = delta("out_r")

        p_metrics = None
        d_tokens = d_out = d_cards = None
        if is_p:
            d_tokens = delta("p_tokens")
            d_out = delta("p_out")
            d_cards = delta("p_cards")
            # 码表投币一律记币（不再有「记珠」）；一币几珠按门店参数，老数据读快照
            row_shop0 = shop_row(shop_id) or {}
            u_brand = brand_of(u)
            per_coin = ((rd["per_coin_snap"] if rd and rd["per_coin_snap"] else None)
                        or row_shop0.get("beads_per_coin") or brand_per_coin(u_brand))
            # 总出珠计法：含首出珠 → 中奖 = 总出珠 − 投币×一币几珠
            #            只计中奖 → 中奖 = 总出珠（不用一币几珠）
            snap_incl = rd["out_incl_snap"] if rd and rd["out_incl_snap"] is not None else None
            out_incl = brand_out_incl(u_brand) if snap_incl is None else bool(snap_incl)
            # 这台机的玩法里有没有「投币」这一项（投珠出珠/投珠出卡玩法、或品牌不显示投币 → 没有）
            # 没有投币就没有首出珠，总出珠本身就是中奖；不能因为算不出一币几珠就整列留空
            has_coin = ("in_r" in MODE_FIELDS[brand_mode(u_brand)] and not brand_hide_in(u_brand))
            per_eff = None
            paid_beads = None
            if out_incl and has_coin:
                # 一币几珠没配时按 1 币 1 珠（塔兰/潮弹社实测首出 ≈ 1:1，2026-11-26）
                per_eff = per_coin or 1.0
                paid_beads = (tin * per_eff) if tin is not None else None
                win = (d_out - paid_beads) if (d_out is not None and paid_beads is not None) else None
            else:
                win = d_out
            keep = (d_tokens - win) if (d_tokens is not None and win is not None) else None
            rate_p = (win / d_tokens) if (win is not None and d_tokens) else None
            row_shop = shop_row(shop_id) or {}
            bead = row_shop.get("bead_value")
            cardv = row_shop.get("card_value")
            profit = None
            if keep is not None and d_cards is not None and bead and cardv:
                profit = keep * bead - d_cards * cardv
            # 出卡率 = 出卡 ÷ 中奖出珠；成本率 = 卡成本 ÷ 珠营收（珠营收 = 实际收珠 × 珠值）
            card_rate = (d_cards / win) if (d_cards is not None and win) else None
            cost_rate = None
            if d_cards is not None and cardv and bead and keep and keep > 0:
                cost_rate = (d_cards * cardv) / (keep * bead)
            p_metrics = {
                "coins": tin, "coins_norm": tin, "unit": DEFAULT_UNIT, "out_incl": out_incl,
                "has_coin": bool(has_coin), "per_coin": per_coin, "per_coin_eff": per_eff,
                "paid": paid_beads,
                "tokens": d_tokens, "out": d_out, "cards": d_cards,
                "win": win, "keep": keep, "rate": rate_p, "profit": profit,
                "card_rate": card_rate, "cost_rate": cost_rate,
            }

        head = None
        if rd and got:
            head = (up or 0) - (0 if is_p else (down or 0))
        if is_p:
            # 机器上就是「总投币数」，直接跟宝点上币比；不折珠
            meter = tin
        else:
            meter = (tin - tout) if (tin is not None and tout is not None) else None

        if missing:
            # 窗口里有日子没拉到：宁可不给数，也不拿半截数跟码表比
            up = down = head = None

        # 读数本身的毛病优先于「有没有卡头数据」：先报第一次填、再报倒退
        neg = any(v is not None and v < 0 for v in (tin, tout, d_tokens, d_out, d_cards))
        if not rd:
            status = "今天还没填"
        elif pv is None and not reset:
            status = "第一次填"
        elif neg and not reset:
            status = "码表比昨天小"
        elif missing:
            status = "窗口内有 %d 天没取到数" % missing
        elif not got and (prov == "manual" or not comms):
            # 没有卡头的机台一律「只抄表」，不看门店取数方式：
            # 一家店里可能既有取数比对的机台、也有纯抄表的（嘻哈卡卡 2026-12-12）
            status = "只抄表（无卡头）"
        elif not got:
            # 取数失败和「机器没玩」要分开：失败过的日子单独报，别让人以为没营业
            status = "卡头取数失败" if day in fetch_bad else "卡头窗口内没有数据"
        else:
            status = "正常"

        diff = (head - meter) if (head is not None and meter is not None) else None
        # 倍率折算会带出浮点尾数（-0.02 显示成 -0）；统一取整到币，零不带负号
        if diff is not None:
            diff = round(diff)
            if diff == 0:
                diff = 0
        # 有误差就不能叫「正常」：超过容忍线才算有差（≤50 不报，2026-12-02）
        if status == "正常" and diff is not None and abs(diff) >= DIFF_TOL:
            status = "有误差"
        rate = (diff / meter) if (diff is not None and meter) else None
        # 返奖率 = 100% − 下票折币÷上币（2026-12-09 用户口径）：
        # 下票按资产折币（蓝票÷10、红票÷50、币÷1），上币取本币+赠币。
        # 出奖超过投币时是负数（如 −15.9% 表示返 115.9%、店里倒贴 15.9%）。
        pay_ratio = (down / up) if (not is_p and up and up > 0
                                    and down is not None) else None
        payout = (1 - pay_ratio) if pay_ratio is not None else None
        # 返奖率出区间也是这台机的问题：状态里说清楚，别一边写「不正常」一边写「正常」
        if status == "正常" and payout is not None and not (PAYOUT_LO <= payout <= PAYOUT_HI):
            status = "返奖率异常"

        rows.append({
            "kind": u.get("kind") or "pusher",
            "brand": u_brand if is_p else None,
            # 核对页的列跟抄表页用同一份字段：勾了「不显示投币数」的品牌，
            # 这里也不能再冒出「码表投币」整列（2026-12-09）
            "fields": brand_flags(u_brand)["fields"] if is_p else None,
            "p": p_metrics,
            "unit_id": u["id"], "name": u["name"], "team": u["team"],
            "shared": bool(u["shared"]), "comm_count": len(comms),
            "comms": comms_sorted,
            "poss": pos_labels(u, comms_sorted),
            "win_from": win_days[0], "win_days": len(win_days), "win_missing": missing,
            "last_fill": last_fill, "last_days": last_days,
            "up": up, "down": down, "head": head, "meter_in": tin, "meter_out": tout,
            "abn": abn,
            "down_blue": d_blue, "down_red": d_red, "down_coin": d_coin,
            "meter": meter, "diff": diff, "rate": rate,
            "payout": payout, "pay_ratio": pay_ratio,
            "status": status,
            "meter_factor": mscale,
            "in_r": rd["in_r"] if rd else None, "out_r": rd["out_r"] if rd else None,
            # 弹珠机的投珠/出珠/出卡也带上：没有投币项的机型（投珠玩法或不显示投币），
            # 前端靠这几项判断「这一天抄没抄」（2026-12-09）
            "p_tokens": rd["p_tokens"] if rd else None,
            "p_out": rd["p_out"] if rd else None,
            "p_cards": rd["p_cards"] if rd else None,
            "prev_in": pv["in_r"] if pv else None, "prev_out": pv["out_r"] if pv else None,
            "prev_tokens": pv["p_tokens"] if pv else None,
            "prev_out_total": pv["p_out"] if pv else None,
            "prev_cards": pv["p_cards"] if pv else None,
            "note": rd["note"] if rd else None,
            "reset": bool(reset),
            "photos": ph.get(u["id"], {}).get("n", 0),
            "photos_expired": bool(ph.get(u["id"], {}).get("expired")),
            "reason": (notes.get(u["id"]) or {}).get("reason"),
            "reason_note": (notes.get(u["id"]) or {}).get("note"),
        })

    ok = [r for r in rows if r["status"] in ("正常", "有误差", "返奖率异常")]
    # 全店返奖率 = Σ(码表下币÷10) ÷ Σ码表上币（跟单行同口径，不按行平均）
    pay_rows = [r for r in rows if r["payout"] is not None]
    pay_in = sum(r["up"] for r in pay_rows)
    pay_out = sum(r["down"] for r in pay_rows)
    return {
        "day": day,
        "rows": rows,
        "tol": DIFF_TOL,
        "pay_lo": PAYOUT_LO,
        "pay_hi": PAYOUT_HI,
        "crossday_ok": crossday_ok,
        "summary": {
            "total": len(rows),
            "ok": len(ok),
            "diff_all": round(sum(r["diff"] for r in rows if r["diff"] is not None), 1),
            "diff_ok": round(sum(r["diff"] for r in ok if r["diff"] is not None), 1),
            "payout": (1 - pay_out / pay_in) if pay_in > 0 else None,
            "payout_in": round(pay_in, 1),
            "payout_out": round(pay_out, 1),
            "payout_bad": len([r for r in pay_rows
                               if r["payout"] < PAYOUT_LO or r["payout"] > PAYOUT_HI]),
            "warn": len([r for r in rows if r["status"] in
                         ("码表比昨天小", "第一次填", "今天还没填", "卡头窗口内没有数据",
                          "卡头取数失败")
                         or r["status"].startswith("窗口内有")]),
            "unfilled": len([r for r in rows if r["status"] == "今天还没填"]),
            "fetch_failed": len([r for r in rows if r["status"] == "卡头取数失败"]),
            "big": len([r for r in rows if r["diff"] is not None and abs(r["diff"]) >= 1000]),
            "abn": round(sum(r["abn"] for r in rows if r["abn"] is not None), 1),
            "abn_n": len([r for r in rows if (r["abn"] or 0) > 0]),
        },
    }


def _span_agg(tpl: dict, parts: list, days: list, photos: int = 0,
              shop: dict | None = None) -> dict:
    """一台机在整段区间上的合计行：parts 是这段时间里每次填报的那一行。"""
    n = len(days)
    row = dict(tpl)
    row["win_from"] = days[0]
    row["win_days"] = n
    row["span_from"] = days[0]
    row["span_to"] = days[-1]
    row["photos"] = photos
    row["photos_expired"] = False
    # 区间行是多次填报相加，不是某一天的「归零后读数」，别把最后一天的归零标带上来
    row["reset"] = False
    # 区间行不是某一天的读数，读数对比/明细走「按天展开」，这里不留单日字段
    row["in_r"] = row["out_r"] = None
    row["p_tokens"] = row["p_out"] = row["p_cards"] = None
    row["prev_in"] = row["prev_out"] = None
    row["prev_tokens"] = row["prev_out_total"] = row["prev_cards"] = None
    if not parts:
        row.update({"up": None, "down": None, "head": None, "meter": None,
                    "meter_in": None, "meter_out": None, "down_blue": None,
                    "down_red": None, "down_coin": None, "diff": None, "rate": None,
                    "payout": None, "pay_ratio": None, "p": None, "win_missing": 0,
                    "days_covered": 0, "abn": None, "status": "区间内还没填"})
        return row

    def acc(key, src=None):
        vals = []
        for p in parts:
            box = p if src is None else (p.get(src) or {})
            vals.append(box.get(key))
        if any(v is None for v in vals):
            return None
        return sum(vals)

    # 卡头：那一天真的取过数、只是机器没玩 → 记 0；没取到 → 整段不给数（跟单日一个规矩）
    def acc_money(key):
        if not any(p.get(key) is not None for p in parts):
            return None
        total = 0.0
        for p in parts:
            v = p.get(key)
            if v is None:
                if not p.get("_zero_ok"):
                    return None
                v = 0.0
            total += v
        return total

    covered = min(n, sum(int(p.get("win_days") or 1) for p in parts))
    missing = sum(int(p.get("win_missing") or 0) for p in parts)
    # 这几天压根没取过数（老数据没登记取数）：和「取到数但没流水」分开说
    no_fetch = min(n, sum(int(p.get("win_days") or 1) for p in parts
                          if not p.get("_zero_ok")))
    up, down = acc_money("up"), acc_money("down")
    meter, meter_in, meter_out = acc("meter"), acc("meter_in"), acc("meter_out")
    is_p = (row.get("kind") or "") == "pachinko"
    head = None
    if up is not None and (down is not None or is_p):
        head = up - (0 if is_p else (down or 0))
    diff = (head - meter) if (head is not None and meter is not None) else None
    if missing:
        # 和单日一个规矩：窗口里有日子没取到数，宁可不给数，也不拿半截数比
        up = down = head = diff = None
    row["up"], row["down"], row["head"] = up, down, head
    row["meter"], row["meter_in"], row["meter_out"] = meter, meter_in, meter_out
    row["down_blue"], row["down_red"], row["down_coin"] = (
        acc("down_blue"), acc("down_red"), acc("down_coin"))
    row["diff"] = None if diff is None else (round(diff) or 0)
    row["win_missing"] = missing
    # 异常币按天累计（某天没卡头数据就当 0，不影响别的天）
    abn_vals = [p.get("abn") for p in parts if p.get("abn") is not None]
    row["abn"] = round(sum(abn_vals), 1) if abn_vals else None
    row["days_covered"] = covered
    row["rate"] = (row["diff"] / meter) if (row["diff"] is not None and meter) else None
    row["pay_ratio"] = (down / up) if (not is_p and up and down is not None
                                       and up > 0) else None
    row["payout"] = (1 - row["pay_ratio"]) if row["pay_ratio"] is not None else None

    p0 = parts[0].get("p")
    if p0:
        pm = dict(p0)
        for k in ("coins", "coins_norm", "tokens", "out", "cards", "win",
                  "keep", "paid", "profit"):
            pm[k] = acc(k, src="p")
        t, w, c = pm.get("tokens"), pm.get("win"), pm.get("cards")
        keep = pm.get("keep")
        # 比率一律用合计重算；平均每天的率会把大日子和小日子算成一样重
        pm["rate"] = (w / t) if (w is not None and t) else None
        pm["card_rate"] = (c / w) if (c is not None and w) else None
        bead = (shop or {}).get("bead_value")
        cardv = (shop or {}).get("card_value")
        pm["cost_rate"] = ((c * cardv) / (keep * bead)
                           if (c is not None and cardv and keep and bead and keep > 0) else None)
        row["p"] = pm
    else:
        row["p"] = None

    st = [p.get("status") or "" for p in parts]
    if "码表比昨天小" in st:
        status = "码表比昨天小"
    elif missing:
        status = "区间内有 %d 天没取到数" % missing
    elif "第一次填" in st and meter is None:
        status = "第一次填"
    elif st and st[0] == "只抄表（无卡头）":
        status = "只抄表（无卡头）"
    elif up is None and no_fetch:
        status = "区间内有 %d 天卡头没取到数" % no_fetch
    elif up is None:
        status = "卡头区间内没有数据"
    elif row["diff"] is not None and abs(row["diff"]) >= DIFF_TOL:
        status = "有误差"
    elif covered < n:
        status = "区间内 %d 天没填" % (n - covered)
    else:
        status = "正常"
    # 返奖率出区间也记成这台机的问题，别跟「正常」并排
    if status == "正常" and row["payout"] is not None \
            and not (PAYOUT_LO <= row["payout"] <= PAYOUT_HI):
        status = "返奖率异常"
    row["status"] = status
    return row


def recon_span(shop_id: str, day_from: str, day_to: str,
               kind: str | None = None) -> dict:
    """区间核对：区间里每次填报整段相加，一台机一行（2026-12-09）。

    口径（页面、导出、总部列表都按这一份）：
      · 码表 = 区间内每次填报的「本次读数 − 上次读数」相加
      · 卡头 = 每次填报窗口里的卡头数相加；窗口跨到区间外时整段计入，
        from/to 标出实际覆盖，别让人以为正好是自然日
      · 比率用合计重算，不平均每天的比率
    单日调用直接走 recon()，保证和核对页单日逐字段一致。
    """
    d0 = date.fromisoformat(day_from)
    d1 = date.fromisoformat(day_to)
    if d1 < d0:
        d0, d1 = d1, d0
    if d0 == d1:
        out = recon(shop_id, d0.isoformat(), kind)
        out["from"] = out["to"] = d0.isoformat()
        out["span"] = False
        return out

    days = []
    cur = d0
    while cur <= d1:
        days.append(cur.isoformat())
        cur += timedelta(days=1)
    ctx = recon_ctx(shop_id)
    with conn() as c:
        fill_days = [r["day"] for r in c.execute(
            "SELECT DISTINCT day FROM readings WHERE shop_id=? AND day BETWEEN ? AND ? "
            "AND (in_r IS NOT NULL OR out_r IS NOT NULL OR p_tokens IS NOT NULL "
            "OR p_out IS NOT NULL OR p_cards IS NOT NULL) ORDER BY day",
            (shop_id, days[0], days[-1]))]
        ph = {r["unit_id"]: r["n"] for r in c.execute(
            "SELECT unit_id, COUNT(*) n FROM photos WHERE shop_id=? AND day BETWEEN ? AND ? "
            "GROUP BY unit_id", (shop_id, days[0], days[-1]))}

    # 按「有读数的那些天」各跑一次 recon，再整段相加：
    # 周填的那一笔只在提交那天有一行，跨到区间外也整段计入（约定好的口径）
    per = {}
    for fd in fill_days:
        for row in recon(shop_id, fd, kind, ctx=ctx)["rows"]:
            if row.get("status") == "今天还没填":
                continue                      # 那天这台没填，不算进这一行
            # 这一笔覆盖的每一天都真的取过数？取过而没流水 = 机器没玩（记 0），没取 = 整段不给数
            wf = row.get("win_from") or fd
            d1_, d2_ = date.fromisoformat(wf), date.fromisoformat(fd)
            row["_zero_ok"] = all(
                ctx["fetch_ok"].get((d1_ + timedelta(days=i)).isoformat())
                for i in range((d2_ - d1_).days + 1))
            per.setdefault(row["unit_id"], []).append(row)

    base = recon(shop_id, days[-1], kind, ctx=ctx)
    shop = shop_row(shop_id) or {}
    order, tpl = [], {}
    for b in base["rows"]:
        order.append(b["unit_id"])
        tpl[b["unit_id"]] = b
    for uid, ps in per.items():
        if uid not in tpl:
            order.append(uid)
            tpl[uid] = ps[-1]

    rows = [_span_agg(tpl[uid], per.get(uid) or [], days,
                      photos=ph.get(uid, 0), shop=shop) for uid in order]
    ok = [r for r in rows if r["status"] in ("正常", "有误差", "返奖率异常")]
    pay_rows = [r for r in rows if r["payout"] is not None]
    pay_in = sum(r["up"] for r in pay_rows)
    pay_out = sum(r["down"] for r in pay_rows)
    return {
        "day": days[-1], "from": days[0], "to": days[-1], "span": True,
        "rows": rows, "tol": DIFF_TOL,
        "pay_lo": PAYOUT_LO, "pay_hi": PAYOUT_HI, "crossday_ok": False,
        "summary": {
            "total": len(rows),
            "ok": len(ok),
            "diff_all": round(sum(r["diff"] for r in rows if r["diff"] is not None), 1),
            "diff_ok": round(sum(r["diff"] for r in ok if r["diff"] is not None), 1),
            "payout": (1 - pay_out / pay_in) if pay_in > 0 else None,
            "payout_in": round(pay_in, 1),
            "payout_out": round(pay_out, 1),
            "payout_bad": len([r for r in pay_rows
                               if r["payout"] < PAYOUT_LO or r["payout"] > PAYOUT_HI]),
            "warn": len([r for r in rows if r["status"] in
                         ("码表比昨天小", "第一次填", "区间内还没填",
                          "卡头区间内没有数据", "卡头取数失败", "区间内没取到数")
                         or r["status"].startswith("区间内")]),
            "unfilled": len([r for r in rows if r["status"] == "区间内还没填"]),
            "fetch_failed": 0,
            "big": len([r for r in rows if r["diff"] is not None and abs(r["diff"]) >= 1000]),
            "abn": round(sum(r["abn"] for r in rows if r.get("abn") is not None), 1),
            "abn_n": len([r for r in rows if (r.get("abn") or 0) > 0]),
        },
    }


def save_readings(shop_id: str, day: str, items: list, mode: str = "save") -> dict:
    """items: [{unit_id, in_r, out_r, note}] → 保存 + 留痕 + 返回读数下降告警"""
    ov_cache_clear()
    if not can_edit(day):
        raise RuntimeError("门店只能填今天和昨天的码表，%s 不能改了" % day)
    warns = []
    ts = now()
    with conn() as c:
        for it in items:
            uid = int(it["unit_id"])
            new_in = it.get("in_r")
            new_out = it.get("out_r")
            old = c.execute("SELECT in_r,out_r FROM readings WHERE shop_id=? AND unit_id=? AND day=?",
                            (shop_id, uid, day)).fetchone()
            if old:
                if old["in_r"] != new_in:
                    c.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                              "VALUES(?,?,?,?,?,?,?,?)",
                              (ts, shop_id, day, uid, "in_r", old["in_r"], new_in,
                               it.get("reason") or "编辑"))
                if old["out_r"] != new_out:
                    c.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                              "VALUES(?,?,?,?,?,?,?,?)",
                              (ts, shop_id, day, uid, "out_r", old["out_r"], new_out,
                               it.get("reason") or "编辑"))
            urow = c.execute("SELECT name, brand, kind FROM units WHERE id=?", (uid,)).fetchone()
            b_key = (urow["brand"] if urow and urow["brand"] else brand_of(dict(urow))) if urow else ""
            is_p = bool(urow and urow["kind"] == "pachinko")
            unit_snap = brand_unit(b_key) if is_p else None
            # 一币几珠现在按门店参数，抄数时连店里的值一起冻结进快照
            shop_v = shop_row(shop_id) or {}
            per_snap = ((shop_v.get("beads_per_coin") or brand_per_coin(b_key)) if is_p else None)
            incl_snap = (1 if brand_out_incl(b_key) else 0) if is_p else None
            # 这次算哪一段：上次读数日的次日。没读过就是当天（第一次填，只算一天）
            prev_row = c.execute(
                "SELECT day FROM readings WHERE shop_id=? AND unit_id=? AND day<? "
                "AND (in_r IS NOT NULL OR out_r IS NOT NULL OR p_tokens IS NOT NULL "
                "     OR p_out IS NOT NULL OR p_cards IS NOT NULL) "
                "ORDER BY day DESC LIMIT 1", (shop_id, uid, day)).fetchone()
            win_from = shift_day(prev_row["day"], 1) if prev_row else day
            c.execute("INSERT INTO readings(shop_id,unit_id,day,in_r,out_r,note,updated_at,"
                      "p_tokens,p_out,p_cards,unit_snap,per_coin_snap,out_incl_snap,win_from) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                      "ON CONFLICT(shop_id,unit_id,day) DO UPDATE SET "
                      "in_r=excluded.in_r, out_r=excluded.out_r, note=excluded.note, "
                      "updated_at=excluded.updated_at, p_tokens=excluded.p_tokens, "
                      "p_out=excluded.p_out, p_cards=excluded.p_cards, "
                      "unit_snap=COALESCE(readings.unit_snap, excluded.unit_snap), "
                      "per_coin_snap=COALESCE(readings.per_coin_snap, excluded.per_coin_snap), "
                      "out_incl_snap=COALESCE(readings.out_incl_snap, excluded.out_incl_snap), "
                      "win_from=COALESCE(readings.win_from, excluded.win_from)",
                      (shop_id, uid, day, new_in, new_out, it.get("note"), ts,
                       it.get("p_tokens"), it.get("p_out"), it.get("p_cards"),
                       unit_snap, per_snap, incl_snap, win_from))

            pv = prev_reading(shop_id, uid, day)
            if pv and new_in is not None and new_in < (pv["in_r"] or 0):
                warns.append({"unit_id": uid, "field": "in_r", "prev": pv["in_r"], "now": new_in})
            if pv and new_out is not None and new_out < (pv["out_r"] or 0):
                warns.append({"unit_id": uid, "field": "out_r", "prev": pv["out_r"], "now": new_out})
    if items:
        log_op("entry", "%s %s 读数 %d 台" % (
            "提交" if mode == "submit" else "保存", day, len(items)),
            shop_id=shop_id)
    return {"saved": len(items), "warns": warns}


def entry_view(shop_id: str, day: str, kind: str | None = None) -> dict:
    shop = shop_row(shop_id) or {}
    units = units_of(shop_id, active_only=False, kind=kind)
    with conn() as c:
        reads = {r["unit_id"]: dict(r) for r in
                 c.execute("SELECT * FROM readings WHERE shop_id=? AND day=?", (shop_id, day))}
        have_card = {r["comm_id"] for r in
                     c.execute("SELECT comm_id FROM card_daily WHERE shop_id=? AND day=?",
                               (shop_id, day))}
        # 鲸舰 / 世软是机台维度：有数的是 machine_daily 里的机台名，不是卡头流水
        have_machine = {r["machine_name"] for r in
                        c.execute("SELECT machine_name FROM machine_daily WHERE shop_id=? AND day=?",
                                  (shop_id, day))}
        pics = {}
        for r in c.execute("SELECT id, unit_id, at, w, h, expired FROM photos "
                           "WHERE shop_id=? AND day=? ORDER BY at", (shop_id, day)):
            pics.setdefault(r["unit_id"], []).append(
                {"id": r["id"], "at": r["at"], "w": r["w"], "h": r["h"],
                 "expired": bool(r["expired"])})
        mach = {r["id"]: dict(r) for r in c.execute("SELECT * FROM machines")}
        cno = {str(r["comm_id"]): (r["console_no"] or "")
               for r in c.execute("SELECT comm_id, console_no FROM comms")}
        # 这天标了码表清零的机台：老的总部标记，或原因里选了「码表清零/换码表」
        resets = {r["unit_id"] for r in c.execute(
            "SELECT unit_id FROM unit_resets WHERE day=?", (day,))}
        reset_reason = {r["unit_id"]: r["reason"] for r in c.execute(
            "SELECT unit_id, reason FROM recon_notes WHERE shop_id=? AND day=?",
            (shop_id, day))}
    rows = []
    seen_shared = set()
    fam_units = {}
    for x in units:
        if x.get("machine_id"):
            fam_units.setdefault(x["machine_id"], []).append(x["id"])
    for u in units:
        m = mach.get(u.get("machine_id")) or {}
        if m.get("shared"):
            if m["id"] in seen_shared:
                continue
            seen_shared.add(m["id"])
            u = dict(u)
            u["name"] = m["name"]
            # 共用码表：几个卡头一块表，P 位照 comms.console_no 给，别再显示成「未标」
            u["comms"] = sorted([{"comm_id": x, "console_no": cno.get(str(x), "")}
                                 for x in machine_comms(m["id"], day)],
                                key=lambda x: (x["console_no"] or "~", x["comm_id"]))
        rd = reads.get(u["id"])
        pv = prev_reading(shop_id, u["id"], day)
        # 这次要填的是哪一段：上次读数的次日 ~ 这天（周填时这里就是 7 天）；
        # 补填过中间那天就缩到自己那天，跟核对页一个口径
        wf = eff_win_from(rd.get("win_from") if rd else None,
                          pv["day"] if pv else None, day)
        comms = [str(x["comm_id"]) for x in u["comms"]]
        # 卡头 P 位一律按槽位顺序（units.pos）；改卡头 ID 时 console_no 会丢，
        # 以前照抄 console_no 就会让这台排在最后、变成 P5/P10（2026-11-30 修）
        if len(u["comms"]) <= 1:
            pcomms = [{"p": "P%d" % (u.get("pos") or 1), "comm": str(x["comm_id"])}
                      for x in u["comms"] if x.get("comm_id")]
        else:
            pcomms = pcomms_of([x["comm_id"] for x in u["comms"] if x.get("comm_id")])
        # 这台机当天算不算归零：共用码表整台一起看（原因可能填在另一块占位表上）
        reset_ids = {u["id"]} | set(fam_units.get(m.get("id")) or [])
        is_reset = (any(x in resets for x in reset_ids)
                    or any(is_reset_reason(reset_reason.get(x)) for x in reset_ids))
        rows.append({
            "unit_id": u["id"], "name": u["name"], "team": u["team"], "shared": bool(u["shared"]),
            "active": bool(u["active"]),
            "reset": is_reset,
            # 手机端卡片上要能改码表倍数：带出机台号和当前倍数
            "machine_id": m.get("id"),
            "meter_factor": float(m.get("meter_factor") or 1),
            "kind": u.get("kind") or "pusher",
            "brand": brand_of(u) if (u.get("kind") == "pachinko") else None,
            "fields": brand_flags(brand_of(u))["fields"] if (u.get("kind") == "pachinko") else None,
            "unit": brand_unit(brand_of(u)) if (u.get("kind") == "pachinko") else None,
            "pos": u.get("pos"), "code": u.get("code"),
            "comms": comms, "pcomms": pcomms,
            "has_card": (any(c in have_card or c in have_machine for c in comms)
                         or (u["name"] or "").strip() in have_machine),
            "prev_in": pv["in_r"] if pv else None,
            "prev_out": pv["out_r"] if pv else None,
            "prev_day": pv["day"] if pv else None,
            "win_from": wf,
            "win_days": ((date.fromisoformat(day) - date.fromisoformat(wf)).days + 1),
            "in_r": rd["in_r"] if rd else None,
            "out_r": rd["out_r"] if rd else None,
            "p_tokens": rd["p_tokens"] if rd else None,
            "p_out": rd["p_out"] if rd else None,
            "p_cards": rd["p_cards"] if rd else None,
            "prev_tokens": pv["p_tokens"] if pv else None,
            "prev_out_total": pv["p_out"] if pv else None,
            "prev_cards": pv["p_cards"] if pv else None,
            "note": rd["note"] if rd else None,
            "photos": pics.get(u["id"]) or [],
        })
    return {"day": day, "rows": rows,
            "confirmed": bool(shop.get("units_confirmed")),
            "confirmed_at": shop.get("units_confirmed")}


# ---------------------------------------------------------------- 码表照片
PHOTO_DIR = DATA / "photos"
THUMB_DIR = DATA / "thumbs" / "240"
PHOTO_KEEP_DAYS = 30          # 按上传时间留 30 天
PHOTO_MAX_BYTES = 3 * 1024 * 1024


def photo_cutoff() -> str:
    return (datetime.now() - timedelta(days=PHOTO_KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S")


def cleanup_photos() -> int:
    """上传满 30 天的照片：删文件、留一行记录，页面显示「照片已过期」。"""
    cut = photo_cutoff()
    n = 0
    with conn() as c:
        old = [dict(r) for r in c.execute(
            "SELECT id, path FROM photos WHERE expired=0 AND at < ?", (cut,))]
        for r in old:
            if r["path"]:
                try:
                    (PHOTO_DIR / r["path"]).unlink()
                except OSError:
                    pass
            c.execute("UPDATE photos SET path='', expired=1 WHERE id=?", (r["id"],))
            n += 1
    # 顺手清掉空目录
    try:
        for d in PHOTO_DIR.iterdir():
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
    except OSError:
        pass
    return n


def photo_gc_loop():
    """每 6 小时扫一次，保证「30 天」不靠有人上传才执行。"""
    while True:
        time.sleep(6 * 3600)
        try:
            cleanup_photos()
        except Exception:
            pass
        try:
            cleanup_oplog()
        except Exception:
            pass


def save_photo(shop_id: str, unit_id: int, day: str, data_b64: str,
               w=None, h=None) -> dict:
    """一块码表一天可以拍多张，逐张追加。"""
    import base64
    sid = guard_shop(shop_id)
    with conn() as c:
        u = c.execute("SELECT id, shop_id, code FROM units WHERE id=?", (unit_id,)).fetchone()
    if not u or u["shop_id"] != sid:
        raise RuntimeError("机台不属于这家门店")
    try:
        raw = base64.b64decode(data_b64 or "", validate=False)
    except Exception:
        raise RuntimeError("照片数据坏了，重拍一张")
    if len(raw) < 1024:
        raise RuntimeError("照片太小，重拍一张")
    if len(raw) > PHOTO_MAX_BYTES:
        raise RuntimeError("照片太大，重拍一张")
    if raw[:2] != b"\xff\xd8":
        raise RuntimeError("只收 JPG")

    pid = uuid.uuid4().hex
    rel = "%s/%s_%s.jpg" % (day, u["code"] or u["id"], pid[:8])
    p = PHOTO_DIR / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw)
    try:
        make_thumb_file(rel)
    except Exception:
        pass

    ts = now()
    with conn() as c:
        c.execute("INSERT INTO photos(id,shop_id,unit_id,day,path,bytes,w,h,at,by,expired) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,0)",
                  (pid, sid, unit_id, day, rel, len(raw), w, h, ts,
                   (actor() or {}).get("name") or "?"))
        c.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                  "VALUES(?,?,?,?,?,?,?,?)",
                  (ts, sid, day, unit_id, "photo", None, len(raw), "上传码表照片"))
    cleanup_photos()
    return {"id": pid, "bytes": len(raw), "at": ts}


def api_photos(q) -> dict:
    """某台机某天的全部照片（核对页点开看大图用）。"""
    sid = guard_shop((q.get("shop_id") or [""])[0])
    day = (q.get("day") or [""])[0]
    try:
        uid = int((q.get("unit_id") or ["0"])[0])
    except ValueError:
        uid = 0
    with conn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT id, at, w, h, expired FROM photos "
            "WHERE shop_id=? AND unit_id=? AND day=? ORDER BY at", (sid, uid, day))]
    return {"photos": [{"id": r["id"], "at": r["at"],
                        "expired": bool(r["expired"])} for r in rows]}


def photo_bytes(photo_id: str) -> bytes:
    with conn() as c:
        r = c.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
    if not r:
        raise RuntimeError("照片不存在")
    guard_shop(r["shop_id"])
    if r["expired"] or not r["path"]:
        raise RuntimeError("照片已过期")
    p = PHOTO_DIR / r["path"]
    if not p.is_file():
        raise RuntimeError("照片已过期")
    return p.read_bytes()


def make_thumb_file(rel: str) -> None:
    """上传后顺手出一张 240px WebP；失败只跳过，不影响这次上传。"""
    from PIL import Image
    src = PHOTO_DIR / rel
    dst = (THUMB_DIR / rel).with_suffix(".webp")
    dst.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(src)
    im.load()
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    w, h = im.size
    s = min(1.0, 240.0 / max(w, h))
    if s < 1.0:
        im = im.resize((max(1, int(round(w * s))), max(1, int(round(h * s)))), Image.LANCZOS)
    im.save(dst, "WEBP", quality=72, method=4)


def photo_thumb(photo_id: str) -> bytes:
    """缩略图（240px WebP）。没有缩略图的旧照片回退原图，不会裂。"""
    with conn() as c:
        r = c.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
    if not r:
        raise RuntimeError("照片不存在")
    guard_shop(r["shop_id"])
    if r["expired"] or not r["path"]:
        raise RuntimeError("照片已过期")
    t = (THUMB_DIR / r["path"]).with_suffix(".webp")
    if t.is_file():
        return t.read_bytes()
    p = PHOTO_DIR / r["path"]
    if not p.is_file():
        raise RuntimeError("照片已过期")
    return p.read_bytes()


def delete_photo(photo_id: str) -> dict:
    """删一张码表照片：门店只能删今天和昨天拍的，总部不限。"""
    with conn() as c:
        r = c.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
    if not r:
        raise RuntimeError("照片不存在")
    guard_shop(r["shop_id"])
    if not can_edit(r["day"]):
        raise AuthError("只能删今天和昨天的照片")
    if r["path"]:
        p = PHOTO_DIR / r["path"]
        try:
            if p.is_file():
                p.unlink()
        except OSError:
            pass
    with conn() as c:
        c.execute("DELETE FROM photos WHERE id=?", (photo_id,))
        c.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                  "VALUES(?,?,?,?,?,?,?,?)",
                  (now(), r["shop_id"], r["day"], r["unit_id"], "photo",
                   r["bytes"], 0, "删除码表照片"))
    return {"ok": True, "id": photo_id}


def dates_with_data(shop_id: str) -> list:
    with conn() as c:
        rs = c.execute("SELECT day, COUNT(*) n FROM readings WHERE shop_id=? GROUP BY day "
                       "ORDER BY day DESC LIMIT 400", (shop_id,)).fetchall()
    return [{"day": r["day"], "n": r["n"]} for r in rs]


# ---------------------------------------------------------------- 后台任务
JOB = {"running": False, "kind": "", "done": 0, "total": 0, "msg": "", "err": "", "log": []}


def run_job(kind: str, items: list, fn, sleep=1.0):
    def _run():
        JOB.update(running=True, kind=kind, done=0, total=len(items), msg="", err="", log=[])
        for i, it in enumerate(items, 1):
            try:
                fn(it)
                JOB["log"].append("%s ok" % it)
            except Exception as e:
                JOB["err"] = "%s: %s" % (it, str(e)[:120])
                JOB["log"].append("%s fail" % it)
            JOB["done"] = i
            JOB["msg"] = str(it)
            time.sleep(sleep)
        JOB["running"] = False
        JOB["msg"] = "结束"
        if kind == "fetch":
            threading.Thread(target=warm_recon, daemon=True).start()
    threading.Thread(target=_run, daemon=True).start()


def warm_recon(days: int = 10):
    """预热：把最近几天各店的核对结果先算一遍放缓存，用户点开列表不用等。"""
    try:
        for i in range(days):
            day = (date.today() - timedelta(days=i)).isoformat()
            for sh in shops_with_units():
                if not sh["units"]:
                    continue
                for kind in (None, "pusher", "pachinko"):
                    try:
                        recon(sh["id"], day, kind)
                    except Exception:
                        pass
    except Exception:
        pass


# ---------------------------------------------------------------- 历史回填
BACKFILL = {"running": False, "done": 0, "total": 0, "msg": "", "err": ""}


def seed_from_excel(shop_id: str) -> dict:
    """把 Excel 的码表读数（D/E）灌进 readings。

    用「卡头数据」里每天的 通讯ID↔P位 做映射：Excel 一行(机台,P位) → 通讯ID → 码表单元。
    """
    from openpyxl import load_workbook
    wb = load_workbook(EXCEL, data_only=True)
    s0, s1 = wb["推币机收币误差表"], wb["卡头数据"]

    def dt(v):
        return v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else None

    # 每天 (机台, P位) -> 通讯ID
    per_day = {}
    for r in range(2, s1.max_row + 1):
        d = dt(s1.cell(row=r, column=1).value)
        cid = s1.cell(row=r, column=9).value
        mach = s1.cell(row=r, column=8).value
        p = s1.cell(row=r, column=10).value
        if not d or not cid or not mach or not p:
            continue
        per_day.setdefault(d, {})[(mach, p)] = str(cid)

    comm2unit = {}
    with conn() as c:
        for r in c.execute("SELECT comm_id, unit_id FROM comms"):
            comm2unit[r["comm_id"]] = r["unit_id"]
        unit_name = {r["id"]: r["name"] for r in c.execute(
            "SELECT id,name FROM units WHERE shop_id=?", (shop_id,))}

    n = 0
    ts = now()
    with conn() as c:
        for r in range(2, s0.max_row + 1):
            day = dt(s0.cell(row=r, column=1).value)
            if not day:
                continue
            machine = s0.cell(row=r, column=2).value
            p = s0.cell(row=r, column=3).value
            din = s0.cell(row=r, column=4).value
            dout = s0.cell(row=r, column=5).value
            if not isinstance(din, (int, float)) and not isinstance(dout, (int, float)):
                continue
            cid = (per_day.get(day) or {}).get((machine, p))
            if not cid:
                continue
            uid = comm2unit.get(cid)
            if uid is None:
                continue
            c.execute("INSERT INTO readings(shop_id,unit_id,day,in_r,out_r,updated_at) "
                      "VALUES(?,?,?,?,?,?) ON CONFLICT(shop_id,unit_id,day) DO UPDATE SET "
                      "in_r=excluded.in_r, out_r=excluded.out_r",
                      (shop_id, uid, day,
                       din if isinstance(din, (int, float)) else None,
                       dout if isinstance(dout, (int, float)) else None, ts))
            n += 1
    return {"readings": n, "units": len(unit_name)}


def backfill_cards(shop_id: str, days: list):
    def run():
        BACKFILL.update(running=True, done=0, total=len(days), msg="", err="")
        for i, day in enumerate(days, 1):
            try:
                fetch_day(shop_id, day)
                BACKFILL["msg"] = f"{day} 完成"
            except Exception as e:
                BACKFILL["err"] = f"{day}: {str(e)[:120]}"
            BACKFILL["done"] = i
            time.sleep(1.2)
        BACKFILL["running"] = False
        BACKFILL["msg"] = "回填结束"
    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "MeterCheck/1.0"

    def log_message(self, fmt, *args):
        pass

    # --- 工具 ---
    def _send_image(self, body, ctype):
        """照片专用：带 ETag + 30 天私有缓存，二次查看走 304，不再整张重下。"""
        import hashlib
        etag = '"%s"' % hashlib.md5(body).hexdigest()
        cache = "private, max-age=2592000"
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        raw = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _actor(self):
        auth = self.headers.get("Authorization") or ""
        tok = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not tok:
            return None
        try:
            return cwsj_me(tok, self.headers.get("X-CWSJ-Store") or "")
        except AuthError:
            return None

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def _static(self, path: str):
        rel = path.lstrip("/") or "index.html"
        f = (BASE / rel).resolve()
        if not str(f).startswith(str(BASE)) or not f.is_file():
            return self._send(404, {"error": "not found"})
        ctype = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "application/javascript; charset=utf-8",
                 ".svg": "image/svg+xml"}.get(f.suffix, "application/octet-stream")
        self._send(200, f.read_bytes(), ctype)

    # --- GET ---
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        p = u.path
        ACTOR.me = self._actor()
        if p.startswith("/api/") and p not in ("/api/login", "/api/public/config") \
                and actor() is None:
            return self._send(401, {"error": "未登录"})
        try:
            if p == "/api/public/config":
                return self._send(200, {"sso": SSO, "login_path": LOGIN_PATH})
            if p == "/api/kinds":
                return self._send(200, api_kinds(q))
            if p == "/api/me":
                return self._send(200, api_me())
            if p == "/api/bootstrap":
                return self._send(200, api_bootstrap())
            if p == "/api/entry":
                return self._send(200, api_entry(q))
            if p == "/api/photo":
                return self._send_image(photo_bytes((q.get("id") or [""])[0]), "image/jpeg")
            if p == "/api/photo/thumb":
                try:
                    return self._send_image(photo_thumb((q.get("id") or [""])[0]), "image/webp")
                except Exception:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            if p == "/api/photos":
                return self._send(200, api_photos(q))
            if p == "/api/bd/status":
                return self._send(200, api_bd_status(q))
            if p == "/api/manage/delete-hint":
                return self._send(200, delete_hint())
            if p == "/api/manage/bd-sync/progress":
                return self._send(200, bd_sync_progress((q.get("job_id") or [""])[0]))
            if p == "/api/manage/bd-sync/preview":
                sid = (q.get("shop_id") or [""])[0] or (resolve_shop(actor()) or "")
                days = int((q.get("days") or ["30"])[0])
                prov = (shop_row(sid) or {}).get("provider") or "baodian"
                if prov in ("jingjian", "shiruan"):
                    # 鲸舰 / 世软：机台从各自后台取（宝点那套只认宝点接口）
                    import backend_sync
                    return self._send(200, backend_sync.preview_rows(sid, min(days, 14)))
                return self._send(200, bd_sync_preview(sid, days))
            if p == "/api/manage/devices":
                return self._send(200, api_manage_devices(q))
            if p == "/api/brand/list":
                return self._send(200, api_brand_list(q))
            if p == "/api/brand/flags":
                return self._send(200, api_brand_flags(q))
            if p == "/api/recon/span":
                return self._send(200, api_recon_span(q))
            if p == "/api/recon/range":
                return self._send(200, api_recon_range(q))
            if p == "/api/recon/abn":
                return self._send(200, api_recon_abn(q))
            if p == "/api/recon":
                return self._send(200, api_recon(q))
            if p == "/api/units":
                us = units_of((q.get("shop_id") or [meta_get("shop_id")])[0],
                              active_only=False)
                with conn() as c:
                    fac = {r["id"]: (r["meter_factor"] or 1)
                           for r in c.execute("SELECT id, meter_factor FROM machines")}
                for u in us:
                    u["meter_factor"] = fac.get(u.get("machine_id"), 1)
                return self._send(200, {"units": us})
            if p == "/api/backfill/status":
                return self._send(200, BACKFILL)
            if p == "/api/manage/shops":
                return self._send(200, {"rows": manage_shops()})
            if p == "/api/manage/machines":
                return self._send(200, {"rows": manage_machines(
                    (q.get("shop_id") or [""])[0])})
            if p == "/api/manage/units":
                return self._send(200, {"rows": manage_units(
                    (q.get("shop_id") or [""])[0])})
            if p == "/api/setup":
                return self._send(200, api_setup())
            if p == "/api/overview":
                return self._send(200, api_overview(
                    (q.get("day") or [date.today().isoformat()])[0],
                    (q.get("from") or [""])[0], (q.get("to") or [""])[0]))
            if p == "/api/job":
                return self._send(200, JOB)
            if p == "/api/audit":
                return self._send(200, api_audit(q))
            if p == "/api/oplog":
                return self._send(200, api_oplog(q))
            if p.startswith("/api/"):
                return self._send(404, {"error": "no such api"})
            return self._static(p)
        except AuthError as e:
            msg = str(e)
            code = 403 if ("只有总部" in msg or "绑定" in msg
                           or "只能操作自己门店" in msg) else 401
            return self._send(code, {"error": msg})
        except NotFound as e:
            return self._send(404, {"error": str(e)})
        except Exception as e:
            return self._send(500, {"error": str(e)[:400]})

    # --- POST ---
    def do_POST(self):
        u = urlparse(self.path)
        p = u.path
        b = self._body()
        ACTOR.me = self._actor()
        if p.startswith("/api/") and p != "/api/login" and actor() is None:
            return self._send(401, {"error": "未登录"})
        try:
            if p == "/api/bd/login/start":
                return self._send(200, api_bd_start(b))
            if p == "/api/bd/login/poll":
                return self._send(200, api_bd_poll(b))
            if p == "/api/manage/brand/flags":
                return self._send(200, save_brand_flags(b))
            if p == "/api/manage/shop/provider":
                return self._send(200, api_shop_provider(b))
            if p == "/api/recon/crossday":
                return self._send(200, api_recon_crossday(b))
            if p == "/api/recon/reset":
                return self._send(200, api_recon_reset(b))
            if p == "/api/recon/note":
                return self._send(200, api_recon_note(b))
            if p == "/api/entry":
                sid = guard_shop(b["shop_id"])
                return self._send(200, retry_locked(
                    lambda: save_readings(sid, b["day"], b.get("items") or [],
                                          b.get("mode") or "save")))
            if p == "/api/photo":
                sid = guard_shop(b["shop_id"])
                return self._send(200, save_photo(sid, int(b["unit_id"]), b["day"],
                                                  b.get("data") or "", b.get("w"), b.get("h")))
            if p == "/api/photo/delete":
                return self._send(200, delete_photo((b.get("id") or "").strip()))
            if p == "/api/fetch":
                sid, day = guard_shop(b["shop_id"]), b["day"]
                prov = (shop_row(sid) or {}).get("provider") or "baodian"
                if prov == "manual":
                    # 纯手工店没有卡头，不需要跟任何系统取数
                    return self._send(200, {"ok": True, "provider": "manual",
                                            "skipped": "纯手工门店，不用取数"})
                r = retry_locked(lambda: fetch_window(sid, day))
                # 取数只落「上币/下分」，不动机台归属：
                # 机台在哪一档（P 位）由设置页同步 + 人工维护决定，取一次不能变一次。
                r.pop("_up", None)
                r.pop("_down", None)
                log_op("fetch", "取数 %s（%s）" % (
                    day, {"baodian": "宝点", "jingjian": "鲸舰", "shiruan": "世软"}
                    .get(prov, prov)), shop_id=sid)
                return self._send(200, {"ok": True, **r})
            if p == "/api/backfill":
                sid = b["shop_id"]
                days = b.get("days") or []
                seed = seed_from_excel(sid)
                if days:
                    backfill_cards(sid, days)
                return self._send(200, {"ok": True, "seed": seed, "total": len(days)})
            if p == "/api/shops":
                name = b.get("name")
                sid = ensure_shop(name)
                return self._send(200, {"ok": True, "shop_id": sid})
            if p == "/api/units":
                sid = guard_shop(b["shop_id"])
                uid = int(b["unit_id"])
                note_op = ""
                with conn() as c:
                    un = c.execute("SELECT name FROM units WHERE id=?", (uid,)).fetchone()
                    uname = un["name"] if un else uid
                    c.execute("UPDATE units SET active=? WHERE id=?",
                              (0 if b.get("hide") else 1, uid))
                    if "shared" in b:
                        # 合并/拆分 = 改机台的码表数，不动卡头、不动机台
                        u = c.execute("SELECT machine_id FROM units WHERE id=?", (uid,)).fetchone()
                        if u and u["machine_id"]:
                            c.execute("UPDATE machines SET shared=? WHERE id=?",
                                      (1 if b.get("shared") else 0, u["machine_id"]))
                        note_op = "%s共用码表「%s」" % (
                            "合并成" if b.get("shared") else "拆开", uname)
                    if "meter_scale" in b:
                        # 码表倍率：1 = 按币计；100 = 码表按分计（读数 /100 才是币）
                        ms = float(b.get("meter_scale") or 1)
                        if ms <= 0:
                            raise RuntimeError("码表倍率要大于 0")
                        c.execute("UPDATE units SET meter_scale=? WHERE id=?", (ms, uid))
                        c.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                                  "VALUES(?,?,?,?,?,?,?,?)",
                                  (now(), b["shop_id"], date.today().isoformat(), uid,
                                   "meter_scale", None, ms, "总部设置码表倍率"))
                        note_op = "码表倍率「%s」→ %g" % (uname, ms)
                if note_op:
                    log_op("machine", note_op, shop_id=sid)
                return self._send(200, {"ok": True})
            if p == "/api/machine/factor":
                return self._send(200, api_machine_factor(b))
            if p == "/api/shop/welcome":
                guard_shop(b["shop_id"])
                return self._send(200, api_welcome_done(b))
            if p == "/api/login":
                r = cwsj_login((b.get("account") or "").strip(), b.get("pwd") or "")
                return self._send(200, r)
            if p == "/api/manage/shop/values":
                return self._send(200, save_shop_values(b))
            if p == "/api/manage/shop/save":
                return self._send(200, save_shop(b))
            if p == "/api/manage/shop/remove":
                return self._send(200, remove_shop(b["id"]))
            if p == "/api/manage/bd-sync/start":
                return self._send(200, bd_sync_start(
                    (b.get("shop_id") or "").strip()
                    or (resolve_shop(actor()) or ""), int(b.get("days") or 14)))
            if p == "/api/manage/bd-sync/apply":
                sid = (b.get("shop_id") or "").strip() or (resolve_shop(actor()) or "")
                return self._send(200, bd_sync_apply(sid, b.get("items") or []))
            if p == "/api/manage/jj-comms/sync":
                sid = (b.get("shop_id") or "").strip() or (resolve_shop(actor()) or "")
                return self._send(200, sync_jingjian_comms(sid, int(b.get("days") or 7)))
            if p == "/api/manage/unit/save":
                r = save_unit(b)
                ensure_codes()
                return self._send(200, r)
            if p == "/api/manage/unit/split":
                r = split_unit(int(b["id"]))
                ensure_codes()
                return self._send(200, r)
            if p == "/api/manage/machine/save":
                return self._send(200, save_machine(b))
            if p == "/api/manage/unit/merge":
                r = merge_units(b["shop_id"], b.get("ids") or [], b.get("name") or "")
                ensure_codes()
                return self._send(200, r)
            if p == "/api/manage/machine/delete":
                return self._send(200, delete_machine(b["shop_id"], int(b["machine_id"])))
            if p == "/api/manage/machine/retire":
                # retire=1 停用 / 0 启用；老前端只发 on（on=1 也是停用），留着兼容
                flag = b.get("retire")
                if flag is None:
                    flag = b.get("on", 1)
                return self._send(200, retire_machine(
                    b["shop_id"], int(b["machine_id"]), bool(int(flag))))
            if p == "/api/manage/delete-hint":
                return self._send(200, delete_hint(b.get("enabled")))
            if p == "/api/manage/unit/retire":
                return self._send(200, retire_unit(int(b["id"]), b.get("day")))
            if p == "/api/manage/unit/remove":
                r = remove_unit(int(b["id"]))
                ensure_codes()
                return self._send(200, r)
            if p == "/api/setup/shops":
                require_hq()
                r = sync_all_shops()
                return self._send(200, {"ok": True, **r})
            if p == "/api/setup/units":
                with conn() as _c:
                    todo = [r["name"] for r in _c.execute(
                        "SELECT name FROM shops WHERE units_checked IS NULL ORDER BY name")]
                run_job("units", todo,
                        lambda name: sync_units_best(shop_row_by_name(name)["id"]), sleep=0.8)
                return self._send(200, {"ok": True, "task": len(todo)})
            if p == "/api/units/confirm":
                return self._send(200, confirm_units(b["shop_id"], b.get("unit_ids") or []))
            if p == "/api/shops/sync":
                r = sync_all_shops()
                todo = [x for x in shops_with_units()]
                run_job("units", [x["name"] for x in todo],
                        lambda name: sync_units_best(shop_row_by_name(name)["id"]), sleep=0.8)
                return self._send(200, {"ok": True, **r, "task": len(todo)})
            if p == "/api/fetch-all":
                day = b["day"]
                names = [x["name"] for x in shops_with_units() if x["units"]]
                run_job("fetch", names,
                        lambda name: fetch_window(shop_row_by_name(name)["id"], day), sleep=1.2)
                return self._send(200, {"ok": True, "task": len(names), "day": day})
            if p == "/api/baodian/reset":
                reset_baodian()
                return self._send(200, {"ok": True})
            if p.startswith("/api/"):
                return self._send(404, {"error": "no such api"})
            return self._send(404, {"error": "not found"})
        except AuthError as e:
            msg = str(e)
            code = 403 if ("只有总部" in msg or "绑定" in msg
                           or "只能操作自己门店" in msg) else 401
            return self._send(code, {"error": msg})
        except NotFound as e:
            return self._send(404, {"error": str(e)})
        except Exception as e:
            return self._send(500, {"error": str(e)[:400]})


# ---------------------------------------------------------------- API 实现
def sync_all_shops() -> dict:
    """把宝点账号里所有门店建进库（不拉机台，机台由任务逐个拉）"""
    bd = baodian()
    n = 0
    for s in bd.shops():
        try:
            ensure_shop(s["shopName"])
            n += 1
        except Exception:
            pass
    return {"shops": n}


def shops_with_units() -> list:
    with conn() as c:
        rs = [dict(r) for r in c.execute(
            "SELECT s.id, s.name, COALESCE(s.provider,'baodian') AS provider, "
            "s.jj_base, s.jj_shop_id, COUNT(u.id) AS units FROM shops s "
            "LEFT JOIN units u ON u.shop_id = s.id AND u.active = 1 "
            "WHERE COALESCE(s.group_name,'') NOT IN (%s) OR u.id IS NOT NULL "
            "GROUP BY s.id ORDER BY s.name" % ",".join("?" * len(HIDDEN_GROUPS)),
            tuple(HIDDEN_GROUPS))]
    rs = [x for x in rs if (x.get("name") or "") not in HIDDEN_SHOPS]
    return rs


def api_setup() -> dict:
    """三步准备：门店 → 推币机 → 可以填"""
    with conn() as c:
        n_shops = c.execute("SELECT COUNT(*) n FROM shops").fetchone()["n"]
        n_units = c.execute("SELECT COUNT(*) n FROM units WHERE active=1").fetchone()["n"]
        n_ready = c.execute(
            "SELECT COUNT(DISTINCT shop_id) n FROM units WHERE active=1").fetchone()["n"]
        n_no_unit = c.execute(
            "SELECT COUNT(*) n FROM shops WHERE units_checked IS NULL").fetchone()["n"]
    return {
        "shops": n_shops,
        "shops_with_units": n_ready,
        "shops_without_units": n_no_unit,
        "units": n_units,
        "step1_done": n_shops > 0,
        "step2_done": n_units > 0,
    }


def api_overview(day: str, day_from: str = "", day_to: str = "") -> dict:
    require_hq()
    span = bool(day_from and day_to and day_from != day_to)
    if span:
        day = day_to
    ck = (day, day_from, day_to)
    with _OV_LOCK:
        hit = _OV_CACHE.get(ck)
        if hit and time.time() - hit[0] < _OV_TTL:
            return hit[1]
    shops = [sh for sh in shops_with_units() if sh["units"]]

    def _one(sh):
        try:
            return recon_span(sh["id"], day_from, day_to) if span else recon(sh["id"], day)
        except Exception:
            return None

    # 一家店要跑一遍 recon（0.1~0.7s），20 家串着跑就是 8 秒；并行 6 路降到 2 秒内
    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(_one, shops))

    rows = []
    for sh, r in zip(shops, results):
        if not r:
            continue
        s = r["summary"]
        # 「填了但算不出误差」有四种原因，概览要能说清是哪一种，
        # 不能一律写「等卡头」（第一次填、只抄表的店也被这么写，2026-12-01 改）
        st = {}
        for x in r["rows"]:
            st[x["status"]] = st.get(x["status"], 0) + 1
        # 各店列表要一眼看出「最差是哪台」和「几台真差了」：
        # max_diff 取绝对值最大的那台的差值（带正负），neg/pos 按容忍线分两侧
        diffs = [x["diff"] for x in r["rows"] if x.get("diff") is not None]
        # 正差/负差分开合计：两家店一正一负相抵，净额会看不出问题（2026-12-09 用户要）
        pos_sum = round(sum(d for d in diffs if d > 0), 1)
        neg_sum = round(sum(d for d in diffs if d < 0), 1)
        rows.append({
            "shop_id": sh["id"], "shop": sh["name"], "units": sh["units"],
            "ok": s["ok"], "diff_ok": s["diff_ok"], "diff_all": s["diff_all"],
            "big": s["big"], "warn": s["warn"],
            "total": s.get("total", sh["units"]),
            "unfilled": s.get("unfilled", 0),
            "filled": max(0, s.get("total", sh["units"]) - s.get("unfilled", 0)),
            "first": st.get("第一次填", 0),
            "nocards": st.get("卡头今天没有数据", 0) + st.get("卡头窗口内没有数据", 0),
            "fetchfail": st.get("卡头取数失败", 0),
            "back": st.get("码表比昨天小", 0),
            "manual": st.get("只抄表（无卡头）", 0),
            "max_diff": max(diffs, key=abs) if diffs else None,
            "neg": len([d for d in diffs if d <= -DIFF_TOL]),
            "pos": len([d for d in diffs if d >= DIFF_TOL]),
            "pos_sum": pos_sum, "neg_sum": neg_sum,
            # 异常币：上币在别的卡、下币从这张卡出（各卡差额相加）
            # down_sum = 本店下分折币合计；正常币 = down_sum − abn，占比 = abn ÷ 正常币
            "abn": round(s.get("abn") or 0, 1), "abn_n": s.get("abn_n") or 0,
            "down_sum": round(s.get("payout_out") or 0, 1),
            # 店级返奖率 = 100% − 下票折币 ÷ 上币；没上币或没下票（比如抓娃娃机）
            # 算出来是 100%，没意义，一律留空，别在列表里刷一片红
            "payout": (s.get("payout") if (s.get("payout_in") or 0) > 0
                       and (s.get("payout_out") or 0) > 0 else None),
        })
    tot = {
        "shops": len(rows),
        "units": sum(x["units"] for x in rows),
        "ok": sum(x["ok"] for x in rows),
        "diff_ok": round(sum(x["diff_ok"] for x in rows), 1),
        "diff_all": round(sum(x["diff_all"] for x in rows), 1),
        "big": sum(x["big"] for x in rows),
        "pos_sum": round(sum(x["pos_sum"] for x in rows), 1),
        "neg_sum": round(sum(x["neg_sum"] for x in rows), 1),
        "abn": round(sum(x["abn"] for x in rows), 1),
        "abn_n": sum(x["abn_n"] for x in rows),
        "down_sum": round(sum(x["down_sum"] for x in rows), 1),
    }
    out = {"day": day, "from": day_from if span else day, "to": day,
           "span": span, "rows": rows, "total": tot,
           "pay_lo": PAYOUT_LO, "pay_hi": PAYOUT_HI}
    with _OV_LOCK:
        if len(_OV_CACHE) > 32:
            _OV_CACHE.clear()
        _OV_CACHE[ck] = (time.time(), out)
    return out


# 各店列表 30 秒内的重复请求直接给缓存：改数据时清掉
_OV_CACHE = {}
_OV_LOCK = threading.Lock()
_OV_TTL = 30.0


def ov_cache_clear():
    with _OV_LOCK:
        _OV_CACHE.clear()
    with _OV_LOCK:
        _RECON_CACHE.clear()


def fill_group_names():
    """老库里没有集团名，用宝点会话补一次"""
    try:
        bd = baodian()
        m = {s["shopName"]: s.get("customerName") for s in bd.shops()}
    except Exception:
        return
    with conn() as c:
        for name, grp in m.items():
            if grp:
                c.execute("UPDATE shops SET group_name=? WHERE name=? AND "
                          "(group_name IS NULL OR group_name='')", (grp, name))


def _poss_from_map(pos: dict, comms) -> list:
    """单卡头的机器没 P 位时按 P1（2026-11-26）。

    """
    vals = [pos.get(c, "") for c in (comms or [])]
    if len(vals) == 1 and not vals[0]:
        return ["P1"]
    return vals

def _poss_one(cno: dict, comms_sorted) -> list:
    """单卡头的机器没录 P 位时按 P1 显示（2026-11-26 要求）。"""
    vals = [cno.get(x) or "" for x in (comms_sorted or [])]
    if len(vals) == 1 and not vals[0]:
        return ["P1"]
    return vals


def pos_labels(u, comms_sorted) -> list:
    """卡头 P 位一律按槽位顺序编 P1..Pn。

    以前照抄 comms.console_no，改一次卡头 ID（console_no 变空）就会按通讯ID重排，
    原来 P1 的那块跑到最后变成 P5/P10（2026-11-30 滁州店反馈）。
    """
    comms = [str(c) for c in (comms_sorted or [])]
    if len(comms) <= 1:
        return ["P%d" % (u.get("pos") or 1)]
    return ["P%d" % (i + 1) for i in range(len(comms))]


def pcomms_of(all_comms) -> list:
    """把通讯ID列表变成 [{p: 'P1'..'Pn', comm}]。

    系统里填的位置（console_no）只用来排序，显示一律按顺序 P1..Pn：
    后台数据常年不改，出现三个 2P、或者一个都没标，直接照抄会乱（2026-11-26 用户口径）。
    """
    ids = [str(c) for c in (all_comms or [])]
    if not ids:
        return []
    with conn() as c:
        rows = c.execute("SELECT comm_id, console_no FROM comms WHERE comm_id IN (%s)"
                         % ",".join("?" * len(ids)), ids).fetchall()
    pos = {str(r["comm_id"]): (r["console_no"] or "") for r in rows}
    ordered = sorted(ids, key=lambda cid: (pos.get(cid) or "~", cid))
    return [{"p": "P%d" % (i + 1), "comm": cid} for i, cid in enumerate(ordered)]


def unit_base(name: str) -> str:
    """机台名：去掉拆分后缀「(2)」「P2」和尾巴上的通讯ID。"""
    s = re.sub(r"\s*\(\d+\)\s*$", "", name or "").strip()
    s = re.sub(r"\s+\d{5,}$", "", s).strip()
    s = re.sub(r"\s+P\d+$", "", s).strip()
    return s or (name or "")


def _machine_groups(shop_id: str) -> list:
    """按机台归组：一台机一个码，组里是它的各块码表（P1..Pn）"""
    with conn() as c:
        units = [dict(r) for r in c.execute(
            "SELECT id,name,kind,pos,code FROM units WHERE shop_id=? AND active=1 "
            "ORDER BY COALESCE(kind,'pusher'), name, COALESCE(pos,99), id", (shop_id,))]
        comms = {}
        for r in c.execute(
                "SELECT m.unit_id, m.comm_id FROM comms m JOIN units u ON u.id=m.unit_id "
                "WHERE u.shop_id=? ORDER BY m.comm_id", (shop_id,)):
            comms.setdefault(r["unit_id"], []).append(str(r["comm_id"]))
    groups: dict[tuple, list] = {}
    for u in units:
        base = re.sub(r"\s*\(\d+\)\s*$", "", re.sub(r"\s+P\d+$", "", re.sub(r"\s+\d{5,}$", "", u["name"]))).strip() or u["name"]
        u["comms"] = comms.get(u["id"], [])
        groups.setdefault((u["kind"] or "pusher", base), []).append(u)
    out = []
    for (kind, base), us in groups.items():
        # P 位按卡头编：这台机的所有通讯ID排序后依次 P1..Pn。
        # 共用码表的机台（4 个卡头喂一块表）也是 P1..P4，只是读数只有一份。
        all_comms = sorted(cid for u in us for cid in (u.get("comms") or []))
        out.append({"kind": kind, "name": base, "units": us,
                    "code": us[0]["code"], "count": len(us),
                    "pcomms": pcomms_of(all_comms)})
    return out


_BD_POS_CACHE: dict = {}          # shop_id -> (取的时刻, {comm: P位})，缓存 6 小时


def _bd_pos_day(bd, shop: dict, day: str) -> list:
    """某天的 卡头 -> P 位：获分汇总（蓝票/彩票）+ 获币记录。

    下「币」的机台（动力火车这类）在获分汇总里一行都没有，只扫那一路会显示未标，
    同步时只能按设备清单顺序摆，P 位就错位了（2026-12-02 泰安二）。

    宝点偶发超时/空返回：失败重试一次，别把这一天静默丢掉——
    用户看到的就是「P 位没了」，会以为后台没配（2026-12-13 滁州小鸟天堂）。
    """
    out = []
    for fn in (bd.fetch_down, bd.fetch_coins):
        rows = None
        for attempt in (1, 2):
            try:
                rows = fn(shop, day)
                break
            except Exception:
                rows = None
                if attempt == 1:
                    time.sleep(0.3)
        for r in (rows or []):
            cid = str(r.get("commId") or "")
            cn = (r.get("consoleNo") or "").strip()
            if cid and cn:
                out.append((cid, cn))
    return out


def bd_pos_matrix(shop_id: str, days: int = 30) -> dict:
    """从宝点「下币记录」按天扫，凑 卡头 -> P 位（consoleNo）。

    逐天串行太慢（30 天要半分钟），改成并发拉；结果按门店缓存 6 小时。
    """
    hit = _BD_POS_CACHE.get(shop_id)
    if hit and time.time() - hit[0] < 6 * 3600:
        return dict(hit[1])
    shop = shop_of(shop_row(shop_id))
    bd = baodian(shop_id)
    from concurrent.futures import ThreadPoolExecutor

    day_list = [(date.today() - timedelta(days=i)).isoformat() for i in range(1, max(1, days) + 1)]
    pos: dict = {}

    def one(day: str):
        return _bd_pos_day(bd, shop, day)

    with ThreadPoolExecutor(max_workers=6) as ex:
        for pairs in ex.map(one, day_list):
            for cid, cn in pairs:
                pos.setdefault(cid, cn)
    _BD_POS_CACHE[shop_id] = (time.time(), dict(pos))
    return pos


def bd_pos_deep(shop_id: str, need: set, days: int = 180) -> dict:
    """近 30 天扫不到 P 位的卡头，再往前翻到 days 天补（机器停开一段时间很常见）。

    只在还有卡头没 P 位时调用；已经扫到的值不动。
    """
    hit = _BD_POS_CACHE.get(shop_id)
    pos = dict(hit[1]) if hit else {}
    missing = {c for c in (need or set()) if str(c) not in pos}
    if not missing:
        return pos
    shop = shop_of(shop_row(shop_id))
    bd = baodian(shop_id)
    # 逐天串行太慢（150 天要一分半），按 20 天一批并发扫，缺的补齐就停
    from concurrent.futures import ThreadPoolExecutor
    for start in range(31, max(31, days) + 1, 20):
        chunk = [(date.today() - timedelta(days=i)).isoformat()
                 for i in range(start, min(start + 20, max(31, days) + 1))]
        with ThreadPoolExecutor(max_workers=6) as ex:
            for pairs in ex.map(lambda d: _bd_pos_day(bd, shop, d), chunk):
                for cid, cn in pairs:
                    pos.setdefault(cid, cn)
        if missing <= set(pos):
            break
    _BD_POS_CACHE[shop_id] = (time.time(), dict(pos))
    return pos


def sync_pos(shop_id: str, days: int = 30) -> dict:
    """只同步 P 位（老按钮保留）：宝点怎么设，这里就怎么设。"""
    pos = bd_pos_matrix(shop_id, days)
    updated = 0
    ts = now()
    with conn() as c:
        for cid, cn in pos.items():
            cur = c.execute("SELECT console_no FROM comms WHERE comm_id=?", (cid,)).fetchone()
            if not cur:
                continue
            if (cur["console_no"] or "") == cn:
                continue
            c.execute("UPDATE comms SET console_no=?, updated_at=? WHERE comm_id=?",
                      (cn, ts, cid))
            updated += 1
        unknown = c.execute(
            "SELECT COUNT(*) FROM comms m JOIN units u ON u.id=m.unit_id "
            "WHERE u.shop_id=? AND (m.console_no IS NULL OR m.console_no='')",
            (shop_id,)).fetchone()[0]
    return {"ok": True, "scanned": len(pos), "updated": updated, "unknown": unknown}


# 宝点「项目分组」→ 本地两类码表（2026-11-26 用户定）
# 红票弹珠机：2026-11-26 用户要求收进来（鄂州 4 台西游弹珠机挂在这组）
BD_PACHINKO_TEAMS = ("弹珠机", "出珠弹珠机", "蓝票弹珠机", "红票弹珠机")
# 只认「推币机类」这个大类的子分组，别的一概不进码表（2026-11-26 用户口径）
BD_PUSHER_TEAMS = ("推币机", "其他推币机", "屏幕类", "连排推币类", "中岛推币类")

# 2026-11-27：宝点子类型里的这些名字原来没进白名单，导致推币机被整台丢掉
BD_PUSHER_TEAMS = tuple(BD_PUSHER_TEAMS) + ("\u5c4f\u5e55\u673a", "\u8fde\u6392\u63a8\u5e01\u673a", "\u4e2d\u5c9b\u63a8\u5e01\u7c7b", "\u4e2d\u5bfc\u63a8\u5e01\u7c7b", "\u5c4f\u5e55\u7c7b", "\u8fde\u6392\u63a8\u5e01\u7c7b")
BD_PACHINKO_TEAMS = tuple(BD_PACHINKO_TEAMS) + ("\u51fa\u73e0\u5f39\u73e0\u673a", "\u51fa\u70b9\u5f39\u73e0\u673a")
# 不做关键词兜底：名字像不等于就是，误判会把彩票机、儿童屏幕机拉进码表
TEAM_KIND_KW = ()


def _bd_team(raw) -> str:
    """projectTeamName 是 JSON 数组字符串，取第一个。"""
    try:
        v = json.loads(raw or "[]")
        if isinstance(v, list) and v:
            return str(v[0])
        if isinstance(v, str):
            return v
    except Exception:
        pass
    return str(raw or "")


def bd_device_list(shop_id: str) -> list:
    """宝点设备清单，只留要写码表的两类（弹珠机 / 推币机）。"""
    shop = shop_of(shop_row(shop_id))
    bd = baodian(shop_id)
    out = []
    unknown = {}
    page = 0
    while True:
        j = bd.post("/terminals/terminal/getlist",
                    {"page": page, "limit": 300, "filters": [], "sort": "desc",
                     "sortField": "deviceOrderBy"}, shop)
        rows = j.get("listData") or []
        for x in rows:
            team = _bd_team(x.get("projectTeamName"))
            # 2026-11-29 用户口径：推币机看子类型；弹珠机子类型或名字含「弹珠机」都收
            if team in BD_PACHINKO_TEAMS or ("弹珠机" in (x.get("deviceName") or "")):
                kind = "pachinko"
            elif team in BD_PUSHER_TEAMS:
                kind = "pusher"
            else:
                unknown.setdefault(team or "(没分组)", []).append(
                    (x.get("deviceName") or "").strip())
                continue

            comms = [c.strip() for c in str(x.get("commIds") or "").split(",") if c.strip()]
            # 脏数据：宝点里有 commIds 是 "0" 的（彩虹王国），不是真卡头，跳过
            comms = [c for c in comms if c.isdigit() and c != "0"]
            if not comms:
                continue
            out.append({"bd_id": x.get("id"), "name": (x.get("deviceName") or "").strip(),
                        "kind": kind, "team": team, "comms": comms,
                        "enabled": bool(x.get("isEnabled"))})
        page += 1
        if page >= int(j.get("totalPage") or 1) or not rows:
            break
        time.sleep(0.2)
    bd_device_list.unknown = unknown      # 给预览用：哪些分组没认出来
    return out


def _preview_rows(shop_id: str, devices: list, pos: dict) -> dict:
    """机台清单 + P 位 -> 弹窗表格用的行（含与本地比对）。"""
    with conn() as c:
        units = c.execute("SELECT id,name,kind,locked FROM units WHERE shop_id=? AND active=1",
                          (shop_id,)).fetchall()
        cmap = {}
        for r in c.execute("SELECT m.comm_id, m.unit_id FROM comms m JOIN units u ON u.id=m.unit_id "
                           "WHERE u.shop_id=?", (shop_id,)):
            cmap.setdefault(r["unit_id"], set()).add(str(r["comm_id"]))

    rows = []
    for d in devices:
        hit = next((u for u in units if cmap.get(u["id"], set()) & set(d["comms"])), None)
        if not hit:
            hit = next((u for u in units if (u["name"] or "").strip() == d["name"]), None)
        local, status = None, "new"
        if hit:
            uc = sorted(cmap.get(hit["id"], set()))
            same = ((hit["name"] or "").strip() == d["name"] and set(uc) == set(d["comms"]))
            status = "same" if same else "update"
            local = {"unit_id": hit["id"], "name": hit["name"], "kind": hit["kind"],
                     "comms": uc, "locked": bool(hit["locked"])}
        rows.append({"name": d["name"], "kind": d["kind"], "team": d.get("team"),
                     "comms": d["comms"], "pos": _poss_from_map(pos, d["comms"]),
                     "status": status, "local": local,
                     "local_name": (local or {}).get("name"),
                     "local_comms": (local or {}).get("comms") or [],
                     "merge": bool(local and len(d["comms"]) > len(local.get("comms") or []))})

    bd_comms = {c for d in devices for c in d["comms"]}
    orphan = []
    for u in units:
        uc = cmap.get(u["id"], set())
        if uc and not (uc & bd_comms):
            orphan.append({"unit_id": u["id"], "name": u["name"], "kind": u["kind"],
                           "comms": sorted(uc)})
    return {"rows": rows, "orphan": orphan, "pos_have": len(pos), "devices": len(devices)}


def bd_sync_preview(shop_id: str, days: int = 14) -> dict:
    """同步预览（同步版，保留给接口兼容用）。"""
    shop_id = guard_shop(shop_id)
    devices = bd_device_list(shop_id)
    pos = bd_pos_matrix(shop_id, days)
    need = {c for d in devices for c in d["comms"]}
    miss = need - set(pos)
    if miss and len(miss) * 10 > len(need) * 4:
        pos = bd_pos_deep(shop_id, need, 60)
    out = _preview_rows(shop_id, devices, pos)
    unknown = getattr(bd_device_list, "unknown", {}) or {}
    return {"ok": True, "rows": out["rows"], "orphan": out["orphan"],
            "unknown": [{"team": k, "machines": v} for k, v in sorted(unknown.items())],
            "pos_have": out["pos_have"], "devices": out["devices"], "days": days}


SYNC_JOBS: dict = {}
_JOBS_LOCK = threading.Lock()


def bd_sync_start(shop_id: str, days: int = 14) -> dict:
    """起一个后台任务去拉机台 + P 位，立刻返回 job_id（前端轮询进度）。"""
    shop_id = guard_shop(shop_id)
    job_id = "j%d" % int(time.time() * 1000)
    job = {"id": job_id, "state": "running", "done": 0, "total": 0,
           "rows": None, "orphan": None, "error": "", "t0": time.time()}
    with _JOBS_LOCK:
        SYNC_JOBS[job_id] = job
        for k in list(SYNC_JOBS)[:-20]:            # 只留最近 20 个
            SYNC_JOBS.pop(k, None)

    def work():
        try:
            prov = (shop_row(shop_id) or {}).get("provider") or "baodian"
            if prov in ("jingjian", "shiruan"):
                # 鲸舰/世软：机台从各自后台取（宝点那套接口不认这两家）
                import backend_sync
                out = backend_sync.preview_rows(shop_id, days)
                job["rows"] = out["rows"]
                job["orphan"] = out["orphan"]
                job["unknown"] = out.get("unknown") or []
                job["pos_have"] = out.get("pos_have") or 0
                job["days"] = days
                job["total"] = job["done"] = len(out["rows"])
                job["state"] = "done"
                return
            devices = bd_device_list(shop_id)
            job["total"] = len(devices)
            job["pos"] = 0
            need = {c for d in devices for c in d["comms"]}
            # 和「只同步 P 位」走同一套（并发 + 缓存），别再自己串行扫一遍：
            # 串行扫 14 天时某天超时就被吞掉，弹窗里 P 位凭空少了（2026-12-13 滁州）
            _BD_POS_CACHE.pop(shop_id, None)
            pos = bd_pos_matrix(shop_id, max(1, days))
            job["pos"] = len(pos)
            job["done"] = sum(1 for d in devices if any(c in pos for c in d["comms"]))
            miss = need - set(pos)
            if miss:
                pos = bd_pos_deep(shop_id, need, 180)
                job["pos"] = len(pos)
                job["done"] = sum(1 for d in devices if any(c in pos for c in d["comms"]))
            out = _preview_rows(shop_id, devices, pos)
            unknown = getattr(bd_device_list, "unknown", {}) or {}
            job["rows"] = out["rows"]
            job["orphan"] = out["orphan"]
            job["unknown"] = [{"team": k, "machines": v} for k, v in sorted(unknown.items())]
            job["pos_have"] = out["pos_have"]
            job["days"] = days
            job["state"] = "done"
        except Exception as e:                      # noqa: BLE001
            job["state"] = "error"
            job["error"] = str(e)[:300]

    threading.Thread(target=work, daemon=True).start()
    return {"ok": True, "job_id": job_id}


def bd_sync_progress(job_id: str) -> dict:
    with _JOBS_LOCK:
        job = SYNC_JOBS.get(job_id)
    if not job:
        raise RuntimeError("任务不存在或已过期")
    out = {"state": job["state"], "done": job["done"], "total": job["total"],
           "pos": job.get("pos") or 0, "error": job.get("error") or ""}
    if job["state"] == "done":
        out.update({"rows": job["rows"], "orphan": job["orphan"],
                    "unknown": job.get("unknown") or [],
                    "pos_have": job.get("pos_have") or 0,
                    "devices": job["total"], "days": job.get("days") or 14})
    return out


def delete_machine(shop_id: str, machine_id: int) -> dict:
    """彻底删除一台机台：码表位、卡头、归属、读数、照片、核对备注一起删。

    只有总部能删 —— 门店误删无法挽回，2026-11-30 用户口径。
    """
    if is_store_actor():
        raise AuthError("只有总部能删除机台，请联系总部")
    shop_id = guard_shop(shop_id)
    with conn() as c:
        m = c.execute("SELECT id,name FROM machines WHERE id=? AND shop_id=?",
                      (machine_id, shop_id)).fetchone()
        if not m:
            raise RuntimeError("找不到这台机台")
        uids = [r["id"] for r in c.execute(
            "SELECT id FROM units WHERE machine_id=? AND shop_id=?", (machine_id, shop_id))]
        n_read = n_photo = 0
        if uids:
            qm = ",".join("?" * len(uids))
            n_read = c.execute("SELECT COUNT(*) FROM readings WHERE unit_id IN (%s)" % qm,
                               uids).fetchone()[0]
            photos = [dict(r) for r in c.execute(
                "SELECT id,path FROM photos WHERE unit_id IN (%s)" % qm, uids)]
            n_photo = len(photos)
            for ph in photos:
                try:
                    f = PHOTO_DIR / ph["path"]
                    if f.exists():
                        f.unlink()
                except Exception:
                    pass
            c.execute("DELETE FROM photos WHERE unit_id IN (%s)" % qm, uids)
            c.execute("DELETE FROM readings WHERE unit_id IN (%s)" % qm, uids)
            c.execute("DELETE FROM recon_notes WHERE unit_id IN (%s)" % qm, uids)
            c.execute("DELETE FROM comm_owner WHERE unit_id IN (%s)" % qm, uids)
            c.execute("DELETE FROM comms WHERE unit_id IN (%s)" % qm, uids)
            c.execute("DELETE FROM units WHERE machine_id=?", (machine_id,))
        c.execute("DELETE FROM machines WHERE id=?", (machine_id,))
        c.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                  "VALUES(?,?,?,?,?,?,?,?)",
                  (now(), shop_id, date.today().isoformat(), None, "machine_delete",
                   m["name"], None, "删除机台：%s（读数 %d 条、照片 %d 张）"
                   % (m["name"], n_read, n_photo)))
    # 删完不清缓存，核对页还会列出这台机（2026-12-12）
    ov_cache_clear()
    log_op("machine", "删除机台「%s」（读数 %d 条、照片 %d 张）" % (
        m["name"], n_read, n_photo), shop_id=shop_id)
    return {"ok": True, "name": m["name"], "units": len(uids),
            "readings": n_read, "photos": n_photo}


def delete_hint(enabled=None) -> dict:
    """「删除前的提醒」开关：账号级，存在 meta 里。"""
    with conn() as c:
        row = c.execute("SELECT v FROM meta WHERE k='delete_hint_off'").fetchone()
        if enabled is not None:
            c.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('delete_hint_off',?)",
                      ("1" if not enabled else "0",))
            return {"ok": True, "hint": bool(enabled)}
        return {"ok": True, "hint": not (row and str(row["v"]) == "1")}


def bd_sync_apply(shop_id: str, items: list) -> dict:
    """把勾选的机台写进本地：一台机一次写完（名称/类型/卡头/P位都以后台为准）。"""
    shop_id = guard_shop(shop_id)
    created = updated = pos_n = 0
    skipped = []
    for it in items or []:
        name = (it.get("name") or "").strip()
        kind = it.get("kind")
        comms = [str(x).strip() for x in (it.get("comms") or []) if str(x).strip()]
        if not name or kind not in ("pusher", "pachinko") or not comms:
            continue
        uid = it.get("unit_id")
        pos_list = it.get("pos") or []
        pos_map = {cid: p for cid, p in zip(comms, pos_list) if p}
        res = save_unit({"shop_id": shop_id, "id": uid or None, "name": name,
                         "kind": kind, "comms": comms, "shared": False,
                         "_sync": True}, pos_map)
        skipped += res.get("skipped") or []
        if res.get("id") is None:
            continue
        if uid:
            updated += 1
        else:
            created += 1
        # P 位：跟卡头一一对应写进去（只写本店的卡头，别改到别家店的同名卡头）
        pos = it.get("pos") or []
        with conn() as c:
            for cid, p in zip(comms, pos):
                if p:
                    c.execute("UPDATE comms SET console_no=?, updated_at=? WHERE comm_id=? "
                              "AND unit_id IN (SELECT id FROM units WHERE shop_id=?)",
                              (p, now(), cid, shop_id))
                    pos_n += 1
    log_op("sync", "从后台同步机台：新增 %d、更新 %d、补 P 位 %d" % (
        created, updated, pos_n), shop_id=shop_id)
    return {"ok": True, "created": created, "updated": updated, "pos": pos_n,
            "merged": 0, "skipped": skipped}


def api_kinds(q) -> dict:
    """导航页：两类机台各多少台、今天填了几台、误差多少。"""
    sid = guard_shop((q.get("shop_id") or [meta_get("shop_id")])[0])
    day = (q.get("day") or [date.today().isoformat()])[0]
    out = []
    for kind, name in KINDS:
        ev = entry_view(sid, day, kind)
        rows = [r for r in ev["rows"] if r.get("active") is not False]
        filled = sum(1 for r in rows if r["in_r"] is not None or r["out_r"] is not None)
        rc = recon(sid, day, kind)
        s = rc.get("summary") or {}
        out.append({
            "kind": kind, "name": name,
            "units": len(rows), "filled": filled,
            "ok": s.get("ok", 0), "diff_ok": s.get("diff_ok", 0),
        })
    return {"day": day, "kinds": out}


def api_welcome_done(b: dict) -> dict:
    """第一次进来的引导弹窗，看过就记下来（按门店记）。"""
    shop_id = guard_shop(b["shop_id"])
    with conn() as c:
        c.execute("UPDATE shops SET units_confirmed=COALESCE(units_confirmed,?) WHERE id=?",
                  (now(), shop_id))
    return {"ok": True}


def api_me() -> dict:
    a = actor()
    if not a:
        raise AuthError("未登录")
    if a.get("type") == "staff" and not a.get("isHq") and not is_store_actor(a):
        raise AuthError("当前身份不能进码表：只有店长 / 管理组 / 技术可以")
    is_st = is_store_actor(a)
    own = resolve_shop(shop_identity(a)) if is_st else None
    shop = None
    if own:
        with conn() as c:
            r = c.execute("SELECT id,name,COALESCE(provider,'baodian') AS provider "
                          "FROM shops WHERE id=?", (own,)).fetchone()
            shop = dict(r) if r else None
    return {
        "type": a.get("type"),
        "isStore": is_st,
        "name": a.get("name"),
        "cwsj_name": a.get("storeName") or a.get("name"),
        "shop": shop,
        "bound": bool(own) if is_st else True,
    }


# 弹珠机按品牌选一种玩法，玩法决定抄哪几个数
PACHINKO_MODES = [
    ("swipe_bead_card", "刷卡出珠出卡", ["in_r", "p_tokens", "p_out", "p_cards"]),
    ("swipe_card", "刷卡出卡", ["in_r", "p_cards"]),
    ("bead_card", "投珠出卡", ["p_tokens", "p_cards"]),
    ("bead_out_card", "投珠出珠出卡", ["p_tokens", "p_out", "p_cards"]),
]
MODE_FIELDS = {k: v for k, _, v in PACHINKO_MODES}
DEFAULT_MODE = "swipe_bead_card"


def brand_mode(brand: str) -> str:
    if not brand:
        return DEFAULT_MODE
    with conn() as c:
        r = c.execute("SELECT flags FROM brand_flags WHERE brand=?", (brand,)).fetchone()
    if r and r["flags"]:
        try:
            m = (json.loads(r["flags"]) or {}).get("mode")
            if m in MODE_FIELDS:
                return m
        except Exception:
            pass
    return DEFAULT_MODE


_BRAND_TAILS = ("超级弹珠台", "弹珠台", "弹珠机", "多珠机", "推币机")


def unit_brand(name: str) -> str:
    """从机台名剥出机台品牌：塔兰弹珠机-001 → 塔兰。"""
    s0 = re.sub(r"\s+\d{5,}$", "", name or "").strip()
    # 拆出来的「机台名 P2」先去掉 P 后缀，否则最后只剩一个「P」被当成品牌
    s0 = re.sub(r"\s+P\d+$", "", s0).strip()
    s1 = re.sub(r"[-_ ]*\d+$", "", s0).strip()
    s1 = re.sub(r"\d+号$", "", s1).strip()
    s1 = re.sub(r"\d+人位$", "", s1).strip()
    for t in _BRAND_TAILS:
        if s1 == t:
            return t
        if s1.endswith(t):
            head = s1[: -len(t)].strip()
            if head:
                return head
    return s1 or s0 or (name or "")


def brand_of(u) -> str:
    """这台机属于哪个品牌：库里存的优先，没存才从机台名推。"""
    return (u.get("brand") or "").strip() or unit_brand((u.get("name") or ""))


def brand_list(shop_id: str = "") -> list:
    """当前有哪些机台品牌，各多少台，各自的设置。"""
    with conn() as c:
        if shop_id:
            rs = c.execute("SELECT name, brand FROM units WHERE kind='pachinko' AND active=1 "
                           "AND shop_id=?", (shop_id,)).fetchall()
        else:
            rs = c.execute("SELECT name, brand FROM units WHERE kind='pachinko' "
                           "AND active=1").fetchall()
    cnt = {}
    for r in rs:
        b = brand_of(dict(r))
        cnt[b] = cnt.get(b, 0) + 1
    with conn() as c:
        alias = {r["key"]: r["label"] for r in c.execute("SELECT key,label FROM brand_alias")}
    out = []
    for b in sorted(cnt):
        fl = brand_flags(b)
        out.append({"brand": b, "label": alias.get(b) or b, "units": cnt[b], **fl})
    return out


DEFAULT_UNIT = "coin"


def brand_unit(brand: str) -> str:
    """码表的「投币」数一律记币，投珠数另有一列，不再有「记珠」这种设置。"""
    return DEFAULT_UNIT


_BRAND_CACHE = {}
_FLAGS_CACHE = {}
_BRAND_LOCK = threading.Lock()
_RECON_CACHE = {}
_RECON_TTL = 3600.0


def brand_cache_clear():
    with _BRAND_LOCK:
        _BRAND_CACHE.clear()
        _FLAGS_CACHE.clear()


def _brand_json(brand: str) -> dict:
    """品牌玩法（模式/字段/隐藏投币…）。每次 recon 都要读，缓存起来，
    改设置时 clear，不然一个列表页能读上百次库（2026-12-10）。"""
    if not brand:
        return {}
    with _BRAND_LOCK:
        if brand in _BRAND_CACHE:
            return _BRAND_CACHE[brand]
    data = {}
    with conn() as c:
        r = c.execute("SELECT flags FROM brand_flags WHERE brand=?", (brand,)).fetchone()
    if r and r["flags"]:
        try:
            data = json.loads(r["flags"]) or {}
        except Exception:
            data = {}
    with _BRAND_LOCK:
        _BRAND_CACHE[brand] = data
    return data


def brand_out_incl(brand: str) -> bool:
    """总出珠里是否含「投币换出来的首出珠」。默认含（老机器都是含）。"""
    v = _brand_json(brand).get("out_incl")
    return True if v is None else bool(v)


def brand_per_coin(brand: str):
    """一币几珠（老位置，兼容）；现在主配置在门店参数 shops.beads_per_coin。"""
    v = _brand_json(brand).get("per_coin")
    try:
        return float(v) if v else None
    except Exception:
        return None


def brand_hide_in(brand: str) -> bool:
    """这个品牌的码表是不是不显示「投币数」（机器屏幕上没有这一项）。"""
    return bool(_brand_json(brand).get("hide_in"))


def brand_flags(brand: str) -> dict:
    """品牌玩法（模式/字段/隐藏投币/出奖口径）。列表页按机台要调几百次，缓存住；
    改设置时 brand_cache_clear()。"""
    key = str(brand or "")
    with _BRAND_LOCK:
        hit = _FLAGS_CACHE.get(key)
        if hit is not None:
            return hit
    m = brand_mode(brand)
    hide = brand_hide_in(brand)
    fields = [f for f in MODE_FIELDS[m] if not (hide and f == "in_r")]
    out = {"mode": m, "fields": fields, "unit": DEFAULT_UNIT, "hide_in": hide,
           "out_incl": brand_out_incl(brand), "per_coin": brand_per_coin(brand)}
    with _BRAND_LOCK:
        _FLAGS_CACHE[key] = out
    return out


def api_bd_status(q) -> dict:
    sid = one(q.get("shop_id"))
    if not sid:
        try:
            sid = resolve_shop(actor()) or ""
        except Exception:
            sid = ""
    return {"ok": True, **bd_alive(sid)}


def api_bd_start(b: dict) -> dict:
    """生成一个宝点登录二维码，扫完会另存成码表专用会话。"""
    sid = guard_shop(one(b.get("shop_id")) or (resolve_shop(actor()) or ""))
    r = bd_call("/api/start", {"sys": "baodian", "wait": 2, "key": "meter-" + sid})
    if not r.get("ok"):
        raise RuntimeError(r.get("error") or "生成二维码失败")
    return {"sid": r.get("sid"), "png": r.get("png") or "",
            "url": r.get("url") or "", "state": r.get("state") or ""}


def api_bd_poll(b: dict) -> dict:
    sid = (b.get("sid") or "").strip()
    if not sid:
        raise RuntimeError("缺 sid")
    shop_id = guard_shop(one(b.get("shop_id")) or (resolve_shop(actor()) or ""))
    r = bd_call("/api/status", {"sid": sid, "key": "meter-" + shop_id})
    out = {"ok": bool(r.get("ok")), "state": r.get("state") or "",
           "error": r.get("error") or "", "err": r.get("err") or ""}
    if r.get("state") == "ok" and out["ok"]:
        reset_baodian()
        out.update(bd_alive(shop_id))
    return out


def api_manage_devices(q) -> dict:
    """拉这家店最近几天的宝点设备，标出哪些已经加过了。"""
    sid = guard_shop((q.get("shop_id") or [""])[0] or (resolve_shop(actor()) or ""))
    days = int((q.get("days") or ["3"])[0])
    shop = shop_of(shop_row(sid))
    bd = baodian(sid)
    seen: dict = {}
    for i in range(1, days + 1):
        day = (date.today() - timedelta(days=i)).isoformat()
        try:
            devs = bd.fetch_up(shop, day)
        except Exception:
            continue
        for d in devs:
            cid = str(d.get("commId") or "")
            if not cid or cid in seen:
                continue
            seen[cid] = {
                "comm": cid,
                "name": d.get("deviceName") or "未命名",
                "team": d.get("projectTeamName") or "",
                "kind": kind_of(d.get("projectTeamName")) or "",
                "day": day,
            }
    with conn() as c:
        have = {str(r["comm_id"]) for r in c.execute(
            "SELECT m.comm_id FROM comms m JOIN units u ON u.id=m.unit_id "
            "WHERE u.shop_id=?", (sid,))}
        brands = [r["brand"] for r in c.execute(
            "SELECT DISTINCT brand FROM units WHERE shop_id=? AND brand IS NOT NULL "
            "AND brand<>'' ORDER BY brand", (sid,))]
    rows = list(seen.values())
    for v in rows:
        v["added"] = v["comm"] in have
    rows.sort(key=lambda x: (x["kind"], x["name"], x["comm"]))
    return {"rows": rows, "brands": brands}


def api_brand_list(q) -> dict:
    sid = (q.get("shop_id") or [""])[0]
    sh = shop_row(sid) or {}
    return {"rows": brand_list(sid),
            "modes": [[k, l] for k, l, _ in PACHINKO_MODES],
            "shop": {"id": sid, "name": sh.get("name"),
                     "bead_value": sh.get("bead_value"),
                     "card_value": sh.get("card_value"),
                     "beads_per_coin": sh.get("beads_per_coin")}}


def api_brand_flags(q) -> dict:
    brand = (q.get("brand") or [""])[0]
    return {"brand": brand, "flags": brand_flags(brand),
            "modes": [[k, label] for k, label, _ in PACHINKO_MODES]}


def save_brand_flags(b: dict) -> dict:
    brand = (b.get("brand") or "").strip()
    if not brand:
        raise RuntimeError("缺品牌名")
    # 门店只能改自己店里有的品牌
    if is_store():
        own = resolve_shop(actor())
        with conn() as _c:
            rows = [dict(r) for r in _c.execute(
                "SELECT name, brand FROM units WHERE shop_id=? AND kind='pachinko' AND active=1",
                (own,))]
        if brand not in {brand_of(x) for x in rows}:
            raise AuthError("这家店没有「%s」这个品牌，只能改本店有的品牌" % brand)
    label = (b.get("label") or "").strip()
    if label and label != brand:
        with conn() as c:
            c.execute("INSERT INTO brand_alias(key,label) VALUES(?,?) "
                      "ON CONFLICT(key) DO UPDATE SET label=excluded.label", (brand, label))
    elif label == brand:
        with conn() as c:
            c.execute("DELETE FROM brand_alias WHERE key=?", (brand,))
    mode = b.get("mode") or DEFAULT_MODE
    if mode not in MODE_FIELDS:
        raise RuntimeError("没有这种玩法")
    oi = b.get("out_incl")
    out_incl = True if oi in (None, "") else str(oi).lower() not in ("0", "false", "no", "off")
    hi = b.get("hide_in")
    hide_in = False if hi in (None, "") else str(hi).lower() not in ("0", "false", "no", "off")
    per = b.get("per_coin")          # 兼容老调用，前端已改到门店参数里填
    try:
        per = float(per) if per not in (None, "", 0, "0") else None
    except Exception:
        per = None
    with conn() as c:
        c.execute("INSERT INTO brand_flags(brand, flags) VALUES(?,?) "
                  "ON CONFLICT(brand) DO UPDATE SET flags=excluded.flags",
                  (brand, json.dumps({"mode": mode, "out_incl": out_incl,
                                      "hide_in": hide_in, "per_coin": per})))
    brand_cache_clear()
    log_op("shop", "品牌设置「%s」：%s%s%s" % (
        brand, dict((k, l) for k, l, _ in PACHINKO_MODES).get(mode, mode),
        "、含首出珠" if out_incl else "、只计中奖",
        "、隐藏投币" if hide_in else ""),
        shop_id=(resolve_shop(actor()) if is_store() else "") or "")
    return {"ok": True, "brand": brand, "flags": brand_flags(brand)}


def api_bootstrap():
    init_db()
    sid = meta_get("shop_id")
    if not sid and AUTOSEED:
        try:
            sid = ensure_shop(DEFAULT_SHOP)
            meta_set("shop_id", sid)
        except Exception:
            sid = None
    fill_group_names()
    # 隐藏集团只是不给看空壳店；一旦这家店有了机台，就该出现在列表里
    with conn() as _c:
        shops = [dict(r) for r in _c.execute(
            "SELECT s.* FROM shops s WHERE COALESCE(s.group_name,'') NOT IN (%s) "
            "OR EXISTS (SELECT 1 FROM units u WHERE u.shop_id=s.id AND u.active=1) "
            "ORDER BY s.group_name, s.name" % ",".join("?" * len(HIDDEN_GROUPS)),
            tuple(HIDDEN_GROUPS))]
    shops = [x for x in shops if (x.get("name") or "") not in HIDDEN_SHOPS]
    # 门店身份：只看得见自己这一家
    if is_store():
        own = resolve_shop(actor())
        if own:
            shops = [s for s in shops if s["id"] == own]
            sid = own
        else:
            shops = []
    if not sid and shops:
        sid = shops[0]["id"]          # 没记过就落到第一家店，前端才有 shop_id 可用
    units = units_of(sid) if sid else []
    bd_ok, bd_msg = True, ""
    try:
        baodian()
    except Exception as e:
        bd_ok, bd_msg = False, str(e)[:200]

    # 第一次进来：还没有机台清单就从宝点拉一份（按推币机大类推导）
    if sid and bd_ok and not units and AUTOSEED:
        try:
            info = sync_units_best(sid)
            units = units_of(sid)
            meta_set("units_src_day", info.get("day") or "")
        except Exception as e:
            bd_msg = f"拉机台清单失败: {str(e)[:160]}"

    bd_shops = []
    if bd_ok:
        try:
            bd_shops = [s["shopName"] for s in baodian().shops()]
        except Exception:
            bd_shops = []

    return {
        "shop_id": sid,
        "shops": shops,
        "bd_shops": bd_shops,
        "units": units,
        "dates": dates_with_data(sid) if sid else [],
        "baodian_ok": bd_ok,
        "baodian_msg": bd_msg,
        "today": date.today().isoformat(),
        "max_day": date.today().isoformat(),
        "edit_day": edit_day(),
        "scope_class": SCOPE_CLASS,
        "rate": RATE,
        "units_confirmed": (shop_row(sid) or {}).get("units_confirmed") if sid else None,
        "brand": (shop_row(sid) or {}).get("group_name") if sid else None,
        "brand_flags": brand_flags((shop_row(sid) or {}).get("group_name") or "") if sid else None,
    }


# ---------------------------------------------------------------- 基础资料维护
def manage_shops() -> list:
    require_hq()
    with conn() as c:
        rs = [dict(r) for r in c.execute(
            "SELECT s.*, (SELECT COUNT(*) FROM units u WHERE u.shop_id=s.id AND u.active=1) AS units "
            "FROM shops s WHERE COALESCE(s.group_name,'') NOT IN (%s) "
            "ORDER BY s.group_name, s.name" % ",".join("?" * len(HIDDEN_GROUPS)),
            tuple(HIDDEN_GROUPS))]
    return rs


def manage_units(shop_id: str) -> list:
    out = []
    seen_m = set()
    with conn() as c:
        us = [dict(r) for r in c.execute(
            "SELECT * FROM units WHERE shop_id=? ORDER BY active DESC, name", (shop_id,))]
        for u in us:
            u["comms"] = [dict(r) for r in c.execute(
                "SELECT comm_id, console_no FROM comms WHERE unit_id=? ORDER BY comm_id", (u["id"],))]
            m = c.execute("SELECT * FROM machines WHERE id=?", (u.get("machine_id") or 0,)).fetchone()
            if m:
                u["machine_id"] = m["id"]
                u["machine_name"] = m["name"]
                u["machine_shared"] = m["shared"]
                u["machine_code"] = m["code"]
                u["machine_slots"] = c.execute(
                    "SELECT COUNT(*) FROM units WHERE machine_id=?", (m["id"],)).fetchone()[0]
                # 共用一块码表的机台只露一行，卡头显示整台机的（和以前的页面一致）
                if m["shared"]:
                    if m["id"] in seen_m:
                        continue
                    seen_m.add(m["id"])
                    u["shared"] = 1
                    u["comms"] = [{"comm_id": x, "console_no": None}
                                  for x in machine_comms(m["id"])]
                    u["name"] = m["name"]
            else:
                # 机台行已经不在了（删机台/重建留下的悬空引用）：清掉，
                # 界面别把它当有效机台——否则「码表倍数」按钮会拿坏机台号去提交
                u["machine_id"] = None
            out.append(u)
    return out


def manage_machines(shop_id: str) -> list:
    """按机台名归组：一台机一个框，框里是它的卡头（通讯ID）。

    停用的机台也返回（active=False），设置页灰着显示，不能从列表里消失。
    """
    import re as _re
    shop_id = guard_shop(shop_id)
    us = manage_units(shop_id)
    groups: dict = {}
    for u in us:
        if u.get("machine_id"):
            key = ("m", u["machine_id"], u.get("machine_name") or u["name"])
        else:
            base = _re.sub(r"\s*\(\d+\)\s*$", "", _re.sub(r"\s+\d{5,}$", "", u["name"])).strip() or u["name"]
            key = ("n", base, base)
        groups.setdefault(key, []).append(u)
    out = []
    for (_, _, base), units in groups.items():
        units.sort(key=lambda x: (x.get("pos") or 1, x["name"]))
        comms = [c["comm_id"] for u in units for c in u["comms"]]
        # 卡头编号按机台里的槽位（units.pos），不按顺序现编：中间删掉一格时别把后面的号往前挤
        pcomms = []
        for u in units:
            cids = sorted(str(c["comm_id"]) for c in u["comms"])
            if len(cids) == 1:
                pcomms.append({"p": "P%d" % (u.get("pos") or len(pcomms) + 1),
                               "comm": cids[0]})
            else:
                # 共用码表：几个卡头都挂在同一个 unit 上，units.pos 只有一个值，
                # 照抄会让 4 个卡头全变成 P1。按 comms.console_no（槽位）编 P1..Pn；
                # 没标槽位的排最后，再按通讯ID。
                with conn() as c2:
                    rows2 = c2.execute("SELECT comm_id, console_no FROM comms WHERE comm_id IN (%s)"
                                       % ",".join("?" * len(cids)), cids).fetchall()
                slot = {str(r["comm_id"]): (pos_num(r["console_no"]) or 0) for r in rows2}
                for cid in sorted(cids, key=lambda x: (slot.get(x) or 999, x)):
                    pcomms.append({"p": "P%d" % (len(pcomms) + 1), "comm": cid})
        out.append({
            "key": base,
            "kind": (units[0].get("kind") or "pusher"),
            "brand": brand_of(units[0]) if (units[0].get("kind") == "pachinko") else None,
            "units": units,
            "comms": comms,
            "pcomms": pcomms,
            "heads": len(comms),
            "merged": len(units) == 1 and len(comms) > 1,
            "shared": any(bool(u["shared"]) for u in units),
            "active": any(bool(u["active"]) for u in units),
        })
    order = {k: i for i, (k, _) in enumerate(KINDS)}
    out.sort(key=lambda g: (order.get(g["kind"], 9), not g["active"], g["key"]))
    return out


def save_shop_values(b: dict) -> dict:
    """弹珠机的珠值 / 卡值 / 一币几珠，按店配置；留空就是没配。"""
    shop_id = guard_shop(b["shop_id"])

    def num(v):
        try:
            f = float(v)
            return f if f > 0 else None
        except Exception:
            return None

    bead, card = num(b.get("bead_value")), num(b.get("card_value"))
    per = num(b.get("beads_per_coin"))
    with conn() as c:
        c.execute("UPDATE shops SET bead_value=?, card_value=?, beads_per_coin=? WHERE id=?",
                  (bead, card, per, shop_id))
    # 珠值/卡值/一币几珠都会改核对页的率，缓存跟着清
    ov_cache_clear()
    bits = []
    if bead is not None:
        bits.append("珠值 %g" % bead)
    if card is not None:
        bits.append("卡值 %g" % card)
    if per is not None:
        bits.append("一币 %g 珠" % per)
    log_op("shop", "门店参数：" + ("、".join(bits) if bits else "已清空"),
           shop_id=shop_id)
    return {"ok": True, "bead_value": bead, "card_value": card,
            "beads_per_coin": per}


def save_shop(b: dict) -> dict:
    ov_cache_clear()
    require_hq()
    sid = b.get("id")
    name = (b.get("name") or "").strip()
    if not name:
        raise RuntimeError("门店名不能为空")
    with conn() as c:
        if sid:
            c.execute("UPDATE shops SET name=? WHERE id=?", (name, sid))
        else:
            bd_name = (b.get("baodian_name") or name).strip()
            bd = baodian()
            hit = next((x for x in bd.shops() if x["shopName"] == bd_name), None)
            if not hit:
                raise RuntimeError("宝点里找不到门店 %s" % bd_name)
            sid = hit["id"]
            c.execute("INSERT INTO shops(id,name,customer_id,shop_id,created_at) VALUES(?,?,?,?,?) "
                      "ON CONFLICT(id) DO UPDATE SET name=excluded.name",
                      (sid, name, hit["customerId"], hit["id"], now()))
    log_op("shop", ("修改门店名 →「%s」" if b.get("id") else "新增门店「%s」") % name,
           shop_id=sid)
    return {"ok": True, "id": sid}


def remove_shop(shop_id: str) -> dict:
    require_hq()
    with conn() as c:
        s = c.execute("SELECT name FROM shops WHERE id=?", (shop_id,)).fetchone()
        c.execute("DELETE FROM comms WHERE unit_id IN (SELECT id FROM units WHERE shop_id=?)",
                  (shop_id,))
        c.execute("DELETE FROM units WHERE shop_id=?", (shop_id,))
        c.execute("DELETE FROM readings WHERE shop_id=?", (shop_id,))
        c.execute("DELETE FROM card_daily WHERE shop_id=?", (shop_id,))
        c.execute("DELETE FROM shops WHERE id=?", (shop_id,))
    log_op("shop", "删除门店「%s」" % (s["name"] if s else shop_id), shop_id=shop_id)
    return {"ok": True}


def ensure_machine(c, shop_id: str, name: str, kind: str = "pusher") -> int:
    """按机台名拿机台 id，没有就建。"""
    base = machine_base(name)
    c.execute("INSERT OR IGNORE INTO machines(shop_id,name,kind,shared,active) VALUES(?,?,?,0,1)",
              (shop_id, base, kind))
    return c.execute("SELECT id FROM machines WHERE shop_id=? AND name=?",
                     (shop_id, base)).fetchone()["id"]


def rename_machine(c, shop_id: str, mid: int, name: str) -> str:
    """改一台机的名字：机台名 + 它下面所有码表位一起改，**不新建机台**（2026-11-26 修）。

    · 只改名字，不动 units.code（二维码贴纸已经贴出去了）
    · 撞到别家同名机台直接报错，不偷偷合并
    · 两段改名，避开 UNIQUE(shop_id,name)
    """
    new_base = machine_base(name) or name
    row = c.execute("SELECT name FROM machines WHERE id=?", (mid,)).fetchone()
    if not row:
        raise RuntimeError("找不到这台机")
    clash = c.execute("SELECT id FROM machines WHERE shop_id=? AND name=? AND id<>?",
                      (shop_id, new_base, mid)).fetchone()
    if clash:
        raise RuntimeError("已经有一台叫「%s」的机台了，改个别的名字" % new_base)
    units = [dict(r) for r in c.execute(
        "SELECT id, pos FROM units WHERE machine_id=? ORDER BY COALESCE(pos,99), id", (mid,))]
    for u in units:                                # 先全部挪成临时名，避免互相撞
        c.execute("UPDATE units SET name=? WHERE id=?", ("~ren-%d" % u["id"], u["id"]))
    c.execute("UPDATE machines SET name=? WHERE id=?", (new_base, mid))
    used = set()
    for i, u in enumerate(units, start=1):
        pos = u["pos"] or i
        while True:
            nm = new_base if pos == 1 else "%s P%d" % (new_base, pos)
            if nm not in used:
                break
            pos += 1
        used.add(nm)
        other = c.execute("SELECT id FROM units WHERE shop_id=? AND name=? AND id<>?",
                          (shop_id, nm, u["id"])).fetchone()
        if other:                                  # 别的机器/空壳占着这个名字，先挪开
            c.execute("UPDATE units SET name=? WHERE id=?", ("~old-%d" % other["id"], other["id"]))
        c.execute("UPDATE units SET name=?, pos=? WHERE id=?", (nm, pos, u["id"]))
    return new_base


def plan_slots(c, slots, comms, pos_map=None) -> list:
    """把提交的卡头排到槽位上：老卡头留自己那一格，新 ID 只填空出来的格子。

    以前按提交顺序从 P1 重排，删掉 P1 这一行再保存，后面整体往上顶，
    再建一个就排到最后——贴纸上的 P1 回不来（2026-11-30 滁州店反馈）。
    """
    mine = {}
    for u in slots:
        for r in c.execute("SELECT comm_id FROM comms WHERE unit_id=?", (u["id"],)):
            mine[str(r["comm_id"])] = u["pos"] or 0
    pm = pos_map or {}
    assign, used, loose = {}, set(), []
    for cid in comms:
        p = mine.get(cid) or pos_num(pm.get(cid))
        if p and p not in used:
            assign[cid] = p
            used.add(p)
        else:
            loose.append(cid)
    top = max([u["pos"] or 0 for u in slots] + [len(comms)] + [1])
    free = [p for p in range(1, top + 1) if p not in used]
    free += list(range(top + 1, top + 1 + max(0, len(loose) - len(free))))
    for cid, p in zip(loose, free):
        assign[cid] = p
        used.add(p)
    return sorted(((p, [cid]) for cid, p in assign.items()), key=lambda x: x[0])


def parse_slot_pairs(b) -> list | None:
    """前端提交的「槽位:通讯ID」清单；没带的走老逻辑。"""
    raw = b.get("slots")
    if not raw:
        return None
    items = raw if isinstance(raw, list) else str(raw).split(",")
    out = []
    for it in items:
        if isinstance(it, dict):
            p, cid = it.get("p"), it.get("comm")
        else:
            head, sep, cid = str(it).partition(":")
            p = head if sep else ""
        cid = str(cid or "").strip()
        try:
            p = int(p or 0)
        except Exception:
            p = 0
        if cid:
            out.append((p, cid))
    return out or None


def plan_explicit(c, slots, pairs, comms) -> list:
    """按「这一行填给哪个 P 位」落位：行里写的 P 位优先，新加的填空出来的最小格子。

    这样在两行之间调换通讯ID，保存后还在那两行；删一行也不会让后面的往上顶。
    """
    used, assign, loose = set(), {}, []
    for p, cid in pairs:
        if cid in assign:
            continue
        if p and p not in used:
            assign[cid] = p
            used.add(p)
        else:
            loose.append(cid)
    top = max([u["pos"] or 0 for u in slots] + [len(assign) + len(loose)] + [1])
    free = [p for p in range(1, top + 1) if p not in used]
    free += list(range(top + 1, top + 1 + max(0, len(loose) - len(free))))
    for cid, p in zip(loose, free):
        assign[cid] = p
        used.add(p)
    return sorted(((p, [cid]) for cid, p in assign.items()), key=lambda x: x[0])


def save_unit(b: dict, pos_map: dict | None = None) -> dict:
    ov_cache_clear()
    shop_id = guard_shop(b["shop_id"])
    name = (b.get("name") or "").strip()
    if not name:
        raise RuntimeError("机台名不能为空")
    kind = b.get("kind") if b.get("kind") in ("pusher", "pachinko") else None
    raw = b.get("comms") or ""
    if isinstance(raw, list):
        comms = [str(x).strip() for x in raw if str(x).strip()]
    else:
        comms = [x.strip() for x in str(raw).replace("，", ",").split(",") if x.strip()]
    # 不填通讯ID 就是「只抄表」的码表位。一家店里可能两种机并存
    # （嘻哈卡卡：20 台带卡头取数 + 36 台双胞胎纯抄表，2026-12-12），
    # 所以不再因为「本店取了数」就拒绝建无卡头机台。
    no_comm = not comms

    skipped = []
    with conn() as c:
        uid0 = int(b["id"]) if str(b.get("id") or "").strip() else 0
        # 卡头（通讯ID）已经属于别的门店时不许抢：宝点里留着搬走的旧设备记录，
        # 同号卡头会在两家店的后台清单里同时出现（浏阳 慢车道/夹机同学 8 个头，2026-11-27）。
        if comms:
            marks = ",".join("?" * len(comms))
            other = [r["comm_id"] for r in c.execute(
                "SELECT m.comm_id FROM comms m JOIN units u ON u.id=m.unit_id "
                "WHERE m.comm_id IN (%s) AND u.shop_id<>?" % marks, (*comms, shop_id))]
            if other:
                skipped = other
                comms = [x for x in comms if x not in other]
                if not comms:
                    return {"ok": True, "id": None, "machine_id": None, "slots": 0,
                            "name": name, "skipped": other}
        # 手工新增时不许重名：同名一律拒绝（后台同步/改名走别的入口）
        if b.get("strict") and not uid0:
            dup = c.execute("SELECT 1 FROM machines WHERE shop_id=? AND name=? LIMIT 1",
                            (shop_id, name)).fetchone()
            if dup:
                raise RuntimeError("已经有一台叫「%s」的机台了，换个名字" % name)
        if uid0:
            row = c.execute("SELECT * FROM units WHERE id=? AND shop_id=?",
                            (uid0, shop_id)).fetchone()
            if not row:
                raise RuntimeError("找不到这台码表")
            mid = row["machine_id"]
            if not mid:                            # 老数据：先挂到它自己的机台上
                mid = ensure_machine(c, shop_id, name, kind or "pusher")
                c.execute("UPDATE units SET machine_id=? WHERE id=?", (mid, uid0))
        else:
            mid = ensure_machine(c, shop_id, name, kind or "pusher")
        # 表单没带 kind 时沿用原来的（别把弹珠机改成推币机）
        if not kind:
            kind = (c.execute("SELECT kind FROM machines WHERE id=?", (mid,)).fetchone()["kind"]
                    or "pusher")
        # 改名（也顺手把码表位名字理成 base / base Pn）；不再新建一台机
        base = rename_machine(c, shop_id, mid, name)
        # 共用码表只认机台本身的标记（同步时按「屏幕机 / 凤凰城这类」打的），
        # 不能被表单里 cm.length>1 带来的 shared 随手翻成共用——否则一改这台机，
        # 4 块独立码表会被并成一块（2026-11-26 修）
        cur_shared = c.execute("SELECT shared FROM machines WHERE id=?", (mid,)).fetchone()["shared"]
        is_shared = 1 if cur_shared else 0      # 只认人工合并过的

        c.execute("UPDATE machines SET shared=?, active=1, kind=?, brand=? WHERE id=?",
                  (is_shared, kind, (b.get("brand") or "").strip() or None, mid))
        slots = [dict(r) for r in c.execute(
            "SELECT * FROM units WHERE machine_id=? ORDER BY COALESCE(pos,99), id", (mid,))]
        keep = set(comms)
        today = date.today().isoformat()
        # 换卡头 ID 时把这一格的 P 位带过去：旧通讯ID 一删，console_no 就丢了，
        # 页面按通讯ID重排，原来 P1 的块会跑到最后（2026-11-30 滁州店反馈）
        prev_cno = {}
        for u in slots:
            cn = [r["console_no"] for r in c.execute(
                "SELECT console_no FROM comms WHERE unit_id=? AND console_no IS NOT NULL "
                "AND console_no<>'' ORDER BY comm_id LIMIT 1", (u["id"],))]
            if cn:
                prev_cno[u["id"]] = cn[0]
        # 不在新清单里的卡头：解绑；位子留着但停用
        for u in slots:
            for r in c.execute("SELECT comm_id FROM comms WHERE unit_id=?", (u["id"],)):
                if r["comm_id"] not in keep:
                    c.execute("DELETE FROM comms WHERE comm_id=?", (r["comm_id"],))
                    c.execute("UPDATE comm_owner SET to_day=? WHERE comm_id=? AND to_day IS NULL",
                              (_tomorrow(today), r["comm_id"]))
        # 共用码表：几个卡头装一块表；不共用：一个卡头一个码表位
        if not comms:
            plan = [(1, [])]
        elif is_shared:
            plan = [(1, comms)]
        else:
            # 前端带了「第几行填谁」就按它落位；没带才按老逻辑猜
            pairs = parse_slot_pairs(b)
            plan = (plan_explicit(c, slots, pairs, comms) if pairs
                    else plan_slots(c, slots, comms, pos_map))
        assigned = set()
        first_id = None
        for pos, cids in plan:
            u = next((x for x in slots if (x["pos"] or 0) == pos), None)
            if u is None:
                nm = base if pos == 1 else "%s P%d" % (base, pos)
                c.execute("INSERT INTO units(shop_id,name,team,shared,active,locked,kind,pos,"
                          "machine_id,from_day,brand) VALUES(?,?,?,?,1,1,?,?,?,?,?) "
                          "ON CONFLICT(shop_id,name) DO UPDATE SET active=1, locked=1, "
                          "to_day=NULL, machine_id=excluded.machine_id, pos=excluded.pos",
                          (shop_id, nm, b.get("team"), is_shared, kind, pos, mid,
                           "2020-01-01",
                           (b.get("brand") or "").strip() or None))
                u = dict(c.execute("SELECT * FROM units WHERE shop_id=? AND name=?",
                                   (shop_id, nm)).fetchone())
                slots.append(u)
            c.execute("UPDATE units SET active=1, to_day=NULL, locked=1, machine_id=?, pos=?, "
                      "shared=? WHERE id=?", (mid, pos, is_shared, u["id"]))
            assigned.add(u["id"])
            if first_id is None:
                first_id = u["id"]
            for cid in cids:
                c.execute("INSERT INTO comms(comm_id,unit_id,console_no,team,device,updated_at) "
                          "VALUES(?,?,NULL,NULL,NULL,?) ON CONFLICT(comm_id) DO UPDATE SET "
                          "unit_id=excluded.unit_id, updated_at=excluded.updated_at",
                          (cid, u["id"], now()))
                if prev_cno.get(u["id"]):
                    c.execute("UPDATE comms SET console_no=? WHERE comm_id=? "
                              "AND (console_no IS NULL OR console_no='')",
                              (prev_cno[u["id"]], cid))
                comm_owner_set(c, cid, u["id"], shop_id, today)
        # 多出来的位子：没卡头没读数就删掉，有读数的停用
        for u in slots:
            if u["id"] in assigned:
                continue
            if c.execute("SELECT 1 FROM comms WHERE unit_id=?", (u["id"],)).fetchone():
                continue
            if c.execute("SELECT 1 FROM readings WHERE unit_id=?", (u["id"],)).fetchone():
                c.execute("UPDATE units SET active=0 WHERE id=?", (u["id"],))
                continue
            drop_unit(c, u["id"], first_id)
    if not b.get("_sync"):
        # 后台同步会一台一台调 save_unit，只记最后一条汇总（在 bd_sync_apply 里）
        n_comm = sum(len(cids) for _, cids in plan)
        log_op("machine", "%s机台「%s」（%d 个卡头）" % (
            "修改" if uid0 else "新增", base, n_comm), shop_id=shop_id)
    return {"ok": True, "id": first_id, "machine_id": mid,
            "slots": sum(len(cids) for _, cids in plan), "name": base,
            "skipped": skipped}


def merge_units(shop_id: str, ids: list, name: str = "", lock: bool = True) -> dict:
    ov_cache_clear()
    """把多台合成一台：通讯ID 合并，码表改成共用，其余单元删掉。"""
    import re as _re
    shop_id = guard_shop(shop_id)
    ids = [int(x) for x in (ids or [])]
    if len(ids) < 2:
        raise RuntimeError("至少选两台")
    marks = ",".join("?" * len(ids))
    with conn() as c:
        units = [dict(r) for r in c.execute(
            "SELECT * FROM units WHERE shop_id=? AND id IN (%s) ORDER BY id" % marks,
            (shop_id, *ids))]
        if len(units) < 2:
            raise RuntimeError("这些机台不属于这家店")
        keep = units[0]
        comms = [r["comm_id"] for r in c.execute(
            "SELECT comm_id FROM comms WHERE unit_id IN (%s)" % marks, tuple(ids))]
        new_name = (name or "").strip() or _re.sub(r"\s+\d{5,}$", "", keep["name"])
        c.execute("UPDATE units SET name=?, shared=1, locked=? WHERE id=?",
                  (new_name, 1 if lock else 0, keep["id"]))
        if keep.get("machine_id"):
            c.execute("UPDATE machines SET shared=1 WHERE id=?", (keep["machine_id"],))
        for cid in comms:
            c.execute("UPDATE comms SET unit_id=? WHERE comm_id=?", (keep["id"], cid))
            # 归属历史跟着改，否则核对页还按旧机台把几个卡头算成一台（2026-11-26）
            comm_owner_move(c, cid, keep["id"], shop_id, date.today().isoformat())
        # 历史读数迁到保留的那台（同一天已有时跳过）
        for u in units[1:]:
            for r in c.execute("SELECT day,in_r,out_r,note FROM readings WHERE unit_id=?",
                               (u["id"],)).fetchall():
                exists = c.execute("SELECT 1 FROM readings WHERE shop_id=? AND unit_id=? AND day=?",
                                   (shop_id, keep["id"], r["day"])).fetchone()
                if not exists:
                    c.execute("INSERT INTO readings(shop_id,unit_id,day,in_r,out_r,note,updated_at) "
                              "VALUES(?,?,?,?,?,?,?)",
                              (shop_id, keep["id"], r["day"], r["in_r"], r["out_r"], r["note"], now()))
            c.execute("DELETE FROM readings WHERE unit_id=?", (u["id"],))
            drop_unit(c, u["id"], keep["id"])
    log_op("machine", "合并机台「%s」等 %d 台 →「%s」" % (
        units[0]["name"], len(units), new_name), shop_id=shop_id)
    return {"ok": True, "id": keep["id"], "name": new_name, "comms": len(comms)}


def save_machine(b: dict) -> dict:
    """改一台机：名称 + 卡头清单（一台机多个码表位）。

    · 名字改的是「机台」，下面各码表位跟着改成 名字 / 名字 P2 …（不新建机台、不丢编号）
    · 不动合并状态：原来是共用一块表的还是共用，原来分开的还分开
    """
    ov_cache_clear()
    shop_id = guard_shop(b["shop_id"])
    ids = [int(x) for x in (b.get("ids") or [])]
    name = (b.get("name") or "").strip()
    if not name:
        raise RuntimeError("机台名不能为空")
    raw = b.get("comms") or ""
    comms = [x.strip() for x in str(raw).replace("，", ",").split(",") if x.strip()]
    if not comms:
        raise RuntimeError("至少要填一个通讯ID")
    if not ids:
        raise RuntimeError("没有指定机台")

    marks = ",".join("?" * len(ids))
    with conn() as c:
        units = [dict(r) for r in c.execute(
            "SELECT * FROM units WHERE shop_id=? AND id IN (%s) ORDER BY id" % marks,
            (shop_id, *ids))]
        if not units:
            raise RuntimeError("找不到这台机")
        mid = next((u["machine_id"] for u in units if u["machine_id"]), 0)
        if not mid:                                   # 老数据：先挂到机台上
            mid = ensure_machine(c, shop_id, name, b.get("kind") or "pusher")
            for u in units:
                c.execute("UPDATE units SET machine_id=? WHERE id=?", (mid, u["id"]))
        m_kind = c.execute("SELECT kind FROM machines WHERE id=?", (mid,)).fetchone()["kind"]
        kind = b.get("kind") if b.get("kind") in ("pusher", "pachinko") else (m_kind or "pusher")
        base = rename_machine(c, shop_id, mid, name)
        cur_shared = c.execute("SELECT shared FROM machines WHERE id=?", (mid,)).fetchone()["shared"]
        shared = 1 if (cur_shared or base in SHARED_DEFAULT) else 0
        c.execute("UPDATE machines SET shared=?, active=1, kind=?, brand=? WHERE id=?",
                  (shared, kind, (b.get("brand") or "").strip() or None, mid))

        slots = [dict(r) for r in c.execute(
            "SELECT * FROM units WHERE machine_id=? ORDER BY COALESCE(pos,99), id", (mid,))]
        keep = set(comms)
        prev_cno = {}
        for u in slots:
            cn = [r["console_no"] for r in c.execute(
                "SELECT console_no FROM comms WHERE unit_id=? AND console_no IS NOT NULL "
                "AND console_no<>'' ORDER BY comm_id LIMIT 1", (u["id"],))]
            if cn:
                prev_cno[u["id"]] = cn[0]
        for u in slots:                               # 不在清单里的卡头解绑
            for r in c.execute("SELECT comm_id FROM comms WHERE unit_id=?", (u["id"],)):
                if r["comm_id"] not in keep:
                    c.execute("DELETE FROM comms WHERE comm_id=?", (r["comm_id"],))
                    c.execute("UPDATE comm_owner SET to_day=? WHERE comm_id=? AND to_day IS NULL",
                              (_tomorrow(date.today().isoformat()), r["comm_id"]))

        pairs = parse_slot_pairs(b)
        plan = ([(1, comms)] if shared
                else (plan_explicit(c, slots, pairs, comms) if pairs
                      else plan_slots(c, slots, comms)))
        assigned = set()
        for pos, cids in plan:
            u = next((x for x in slots if (x["pos"] or 0) == pos), None)
            if u is None:
                nm = base if pos == 1 else "%s P%d" % (base, pos)
                c.execute("INSERT INTO units(shop_id,name,team,shared,active,locked,kind,pos,"
                          "machine_id,from_day,brand) VALUES(?,?,?,?,1,1,?,?,?,?,?) "
                          "ON CONFLICT(shop_id,name) DO UPDATE SET active=1, locked=1, "
                          "to_day=NULL, machine_id=excluded.machine_id, pos=excluded.pos",
                          (shop_id, nm, None, shared, (b.get("kind") or "pusher"), pos, mid,
                           date.today().isoformat(), (b.get("brand") or "").strip() or None))
                u = dict(c.execute("SELECT * FROM units WHERE shop_id=? AND name=?",
                                   (shop_id, nm)).fetchone())
                slots.append(u)
            c.execute("UPDATE units SET name=?, pos=?, active=1, to_day=NULL, locked=1, "
                      "machine_id=?, shared=?, brand=? WHERE id=?",
                      (base if pos == 1 else "%s P%d" % (base, pos), pos, mid, shared,
                       (b.get("brand") or "").strip() or None, u["id"]))
            assigned.add(u["id"])
            for cid in cids:
                c.execute("INSERT INTO comms(comm_id,unit_id,console_no,team,device,updated_at) "
                          "VALUES(?,?,NULL,NULL,NULL,?) ON CONFLICT(comm_id) DO UPDATE SET "
                          "unit_id=excluded.unit_id, updated_at=excluded.updated_at",
                          (cid, u["id"], now()))
                if prev_cno.get(u["id"]):
                    c.execute("UPDATE comms SET console_no=? WHERE comm_id=? "
                              "AND (console_no IS NULL OR console_no='')",
                              (prev_cno[u["id"]], cid))
                comm_owner_move(c, cid, u["id"], shop_id, date.today().isoformat())

        # 多出来的码表位：没卡头没读数就删，有读数的停用
        home_uid = min(assigned) if assigned else None
        for u in slots:
            if u["id"] in assigned:
                continue
            if c.execute("SELECT 1 FROM comms WHERE unit_id=?", (u["id"],)).fetchone():
                continue
            if c.execute("SELECT 1 FROM readings WHERE unit_id=?", (u["id"],)).fetchone():
                c.execute("UPDATE units SET active=0 WHERE id=?", (u["id"],))
                continue
            drop_unit(c, u["id"], home_uid)
    log_op("machine", "修改机台「%s」（%d 个卡头）" % (base, len(comms)),
           shop_id=shop_id)
    return {"ok": True, "machine_id": mid, "merged": bool(shared),
            "slots": sum(len(cids) for _, cids in plan)}


def split_unit(uid: int) -> dict:
    """把一个共用码表的单元拆回每卡头一个单元。"""
    ov_cache_clear()

    import re as _re
    with conn() as c:
        u = c.execute("SELECT * FROM units WHERE id=?", (uid,)).fetchone()
        if not u:
            raise RuntimeError("找不到这台机")
        guard_shop(u["shop_id"])
        shop_id = u["shop_id"]
        comms = [r["comm_id"] for r in c.execute(
            "SELECT comm_id FROM comms WHERE unit_id=? ORDER BY comm_id", (uid,))]
        if len(comms) < 2:
            raise RuntimeError("只有一个卡头，不用拆")
        base = _re.sub(r"\s*\(\d+\)\s*$", "", _re.sub(r"\s+\d{5,}$", "", u["name"])).strip() or u["name"]
        first = unique_unit_name(c, shop_id, base, skip_id=uid)
        c.execute("UPDATE units SET name=?, shared=0, locked=0 WHERE id=?", (first, uid))
        for cid in comms[1:]:
            label = unique_unit_name(c, shop_id, base)
            c.execute("INSERT INTO units(shop_id,name,team,shared,active,kind,brand) "
                      "VALUES(?,?,?,0,1,?,?) "
                      "ON CONFLICT(shop_id,name) DO UPDATE SET active=1, to_day=NULL, shared=0, "
                      "kind=excluded.kind, brand=excluded.brand",
                      (shop_id, label, u["team"], u["kind"], u["brand"]))
            nid = c.execute("SELECT id FROM units WHERE shop_id=? AND name=?",
                            (u["shop_id"], label)).fetchone()["id"]
            c.execute("UPDATE comms SET unit_id=? WHERE comm_id=?", (nid, cid))
            # 拆出去的卡头归属也要跟着走，否则核对页仍按原机台合并显示（2026-11-26）
            comm_owner_move(c, cid, nid, shop_id, date.today().isoformat())
    log_op("machine", "拆分共用码表「%s」为 %d 台" % (first, len(comms)),
           shop_id=shop_id)
    return {"ok": True, "units": len(comms)}


def retire_unit(uid: int, day: str | None = None) -> dict:
    """机台卖掉/撤掉：停用并记下停用日，历史那天仍能查到。"""
    ov_cache_clear()

    with conn() as c:
        row = c.execute("SELECT shop_id, name FROM units WHERE id=?", (uid,)).fetchone()
        if row:
            guard_shop(row["shop_id"])
        d = day or date.today().isoformat()
        # 停用当天它还在跑，从次日起才不再出现
        stop = _tomorrow(d)
        c.execute("UPDATE units SET active=0, to_day=? WHERE id=?", (stop, uid))
        c.execute("UPDATE comm_owner SET to_day=? WHERE unit_id=? AND (to_day IS NULL OR to_day>?)",
                  (stop, uid, stop))
    log_op("machine", "停用码表位「%s」" % (row["name"] if row else uid),
           shop_id=row["shop_id"] if row else "")
    return {"ok": True, "to_day": d}


def retire_machine(shop_id: str, machine_id: int, on: bool = True) -> dict:
    """整台机停用 / 启用：只改 active 和停用日，不删读数、卡头、照片。

    停用后设置页还看得到（灰着），核对页从次日起不再要求填写；启用即恢复。
    """
    ov_cache_clear()
    shop_id = guard_shop(shop_id)
    with conn() as c:
        mrow = c.execute("SELECT name FROM machines WHERE id=? AND shop_id=?",
                         (machine_id, shop_id)).fetchone()
        uids = [r["id"] for r in c.execute(
            "SELECT id FROM units WHERE machine_id=? AND shop_id=?", (machine_id, shop_id))]
        if not uids:
            raise RuntimeError("这台机不属于当前门店")
        if on:
            stop = _tomorrow(date.today().isoformat())
            qm = ",".join("?" * len(uids))
            c.execute("UPDATE units SET active=0, to_day=? WHERE machine_id=? AND shop_id=?",
                      (stop, machine_id, shop_id))
            c.execute("UPDATE machines SET active=0 WHERE id=?", (machine_id,))
            c.execute("UPDATE comm_owner SET to_day=? WHERE unit_id IN (%s) "
                      "AND (to_day IS NULL OR to_day>?)" % qm, (stop, *uids, stop))
        else:
            c.execute("UPDATE units SET active=1, to_day=NULL WHERE machine_id=? AND shop_id=?",
                      (machine_id, shop_id))
            c.execute("UPDATE machines SET active=1 WHERE id=?", (machine_id,))
    log_op("machine", "%s机台「%s」" % ("停用" if on else "启用",
                                      mrow["name"] if mrow else machine_id),
           shop_id=shop_id)
    return {"ok": True, "on": bool(on), "units": len(uids)}


def remove_unit(uid: int) -> dict:
    ov_cache_clear()
    with conn() as c:
        row = c.execute("SELECT shop_id, name FROM units WHERE id=?", (uid,)).fetchone()
        if row:
            guard_shop(row["shop_id"])
        today = date.today().isoformat()
        # 卡头归属封口，别在历史里继续挂着
        c.execute("UPDATE comm_owner SET to_day=? WHERE unit_id=? AND to_day IS NULL",
                  (today, uid))
        c.execute("DELETE FROM comms WHERE unit_id=?", (uid,))
        c.execute("DELETE FROM units WHERE id=?", (uid,))
    log_op("machine", "删除码表位「%s」" % (row["name"] if row else uid),
           shop_id=row["shop_id"] if row else "")
    return {"ok": True}


def confirm_units(shop_id: str, unit_ids: list) -> dict:
    """店长核对机台清单：勾上的启用，没勾的停用，并记确认时间"""
    ov_cache_clear()
    shop_id = guard_shop(shop_id)
    keep = set(int(x) for x in (unit_ids or []))
    with conn() as c:
        ids = [r["id"] for r in c.execute(
            "SELECT id FROM units WHERE shop_id=?", (shop_id,))]
        for uid in ids:
            if uid in keep:
                c.execute("UPDATE units SET active=1, to_day=NULL WHERE id=?", (uid,))
            else:
                c.execute("UPDATE units SET active=0 WHERE id=?", (uid,))
        c.execute("UPDATE shops SET units_confirmed=? WHERE id=?", (now(), shop_id))
        n = c.execute("SELECT COUNT(*) n FROM units WHERE shop_id=? AND active=1",
                      (shop_id,)).fetchone()["n"]
    log_op("machine", "确认机台清单：保留 %d 台" % n, shop_id=shop_id)
    return {"ok": True, "active": n}


def api_entry(q):
    sid = guard_shop((q.get("shop_id") or [meta_get("shop_id")])[0])
    day = (q.get("day") or [edit_day()])[0]
    kind = (q.get("kind") or ["pusher"])[0]
    out = entry_view(sid, day, kind)
    out["can_edit"] = can_edit(day)
    out["edit_day"] = edit_day()
    out["max_day"] = date.today().isoformat()
    return out


def api_machine_factor(b) -> dict:
    """码表倍数 = 币 ÷ 码表读数。门店能改自己店的机台，总部能改全部。

    机台归属一律以库里的 machines.shop_id 为准，不信前端传的 shop_id：
    设置页进的门店和顶栏选的门店可能不是同一家（2026-12-12）。
    倍数设错会把误差按倍数放大，所以每次改都写 audit，注明是门店还是总部改的。
    """
    mid = int(b["machine_id"])
    f = float(b.get("factor") or 1)
    if f <= 0:
        raise RuntimeError("倍数要大于 0")
    with conn() as c:
        m = c.execute("SELECT shop_id, name FROM machines WHERE id=?", (mid,)).fetchone()
    if not m:
        raise NotFound("这台机台已经不存在了，先在设置页同步或重新建一台")
    sid = guard_shop(m["shop_id"])          # 门店只能改自己店，别店机台 403
    who = "门店" if (actor() or {}).get("type") == "store" else "总部"
    with conn() as c:
        c.execute("UPDATE machines SET meter_factor=? WHERE id=?", (f, mid))
        c.execute("INSERT INTO audit(ts,shop_id,day,unit_id,field,old_v,new_v,note) "
                  "VALUES(?,?,?,?,?,?,?,?)",
                  (now(), sid, date.today().isoformat(), None,
                   "meter_factor", None, f, who + "设置码表倍数"))
    # 核对结果是缓存 1 小时的，不在这里清掉，改完倍数核对页还是旧数（2026-12-12）
    ov_cache_clear()
    log_op("machine", "码表倍数「%s」→ %g" % (m["name"], f), shop_id=sid)
    return {"ok": True, "factor": f}


PROVIDERS = [("baodian", "宝点"), ("jingjian", "鲸舰"), ("shiruan", "世软"), ("manual", "纯手工")]


def api_shop_provider(b) -> dict:
    """改门店取数方式（只有总部能改）。"""
    require_hq()
    sid = guard_shop(b["shop_id"])
    prov = (b.get("provider") or "").strip()
    if prov not in dict(PROVIDERS):
        raise RuntimeError("取数方式只能是 baodian / jingjian / shiruan / manual")
    with conn() as c:
        old = (c.execute("SELECT provider FROM shops WHERE id=?", (sid,)).fetchone() or {})
        c.execute("UPDATE shops SET provider=? WHERE id=?", (prov, sid))
    names = dict(PROVIDERS)
    log_op("shop", "取数方式 %s → %s" % (
        names.get((old["provider"] if old else None) or "baodian", "宝点"),
        names.get(prov, prov)), shop_id=sid)
    return {"ok": True, "provider": prov}


def api_recon_reset(b) -> dict:
    sid = guard_shop(b["shop_id"])
    day = (b.get("day") or "").strip()
    uid = int(b["unit_id"])
    if not day:
        raise RuntimeError("缺日期")
    # 只有总部能动
    if (actor() or {}).get("type") != "hq":
        raise AuthError("只有总部能标记码表归零")
    r = unit_reset_set(uid, day, bool(b.get("on", True)))
    with conn() as c:
        u = c.execute("SELECT name FROM units WHERE id=?", (uid,)).fetchone()
    log_op("recon", "%s码表清零：%s「%s」" % (
        "标记" if b.get("on", True) else "取消", day, u["name"] if u else uid),
        shop_id=sid)
    return r




def api_recon_note(b) -> dict:
    shop_id = guard_shop(b["shop_id"])
    return recon_note(shop_id, b["day"], int(b["unit_id"]),
                      (b.get("reason") or "").strip(), (b.get("note") or "").strip())


def api_recon_span(q) -> dict:
    """区间合计：一台机一行，最多 92 天。"""
    sid = guard_shop((q.get("shop_id") or [meta_get("shop_id")])[0])
    kind = (q.get("kind") or ["pusher"])[0]
    start = (q.get("from") or [edit_day()])[0]
    end = (q.get("to") or [start])[0]
    d0 = date.fromisoformat(start)
    d1 = date.fromisoformat(end)
    if d1 < d0:
        d0, d1 = d1, d0
    if (d1 - d0).days > 92:
        raise RuntimeError("一次最多看 92 天")
    return recon_span(sid, d0.isoformat(), d1.isoformat(), kind)


def api_recon_range(q) -> dict:
    """区间核对：一次取多天的行，给导出和「按天展开」用。最多 92 天。"""
    sid = guard_shop((q.get("shop_id") or [meta_get("shop_id")])[0])
    kind = (q.get("kind") or ["pusher"])[0]
    start = (q.get("from") or [edit_day()])[0]
    end = (q.get("to") or [start])[0]
    d0 = date.fromisoformat(start)
    d1 = date.fromisoformat(end)
    if d1 < d0:
        d0, d1 = d1, d0
    if (d1 - d0).days > 92:
        raise RuntimeError("一次最多 92 天")
    rows = []
    d = d0
    while d <= d1:
        day = d.isoformat()
        r = recon(sid, day, kind)
        for row in r["rows"]:
            rows.append({
                "day": day,
                "kind": row.get("kind") or kind,
                "unit_id": row.get("unit_id"),
                "name": row["name"],
                "comms": row.get("comms") or [],   # 卡头ID：共用码表时是多个
                "poss": row.get("poss") or [],     # 对应的 P 位，和 comms 一一对齐
                "fields": row.get("fields"),   # 页面按它决定显示哪几列，导出也照它
                "p": row.get("p"),             # 珠/出珠/出卡/中奖出珠都在这里
                "meter_in": row["meter_in"],
                "meter_out": row["meter_out"],
                "up": row["up"],
                "down": row["down"],
                "head": row["head"],
                "meter": row["meter"],
                "win_from": row.get("win_from") or day,
                "win_days": row.get("win_days") or 1,
                "win_missing": row.get("win_missing") or 0,
                "diff": row["diff"],
                "rate": row["rate"],
                "payout": row.get("payout"),
                "status": row["status"],
                "photos": row.get("photos", 0),
                "photos_expired": row.get("photos_expired", False),
                "reason": row.get("reason"),
                "reason_note": row.get("reason_note"),
            })
        d += timedelta(days=1)
    return {"from": d0.isoformat(), "to": d1.isoformat(), "kind": kind, "rows": rows}


def api_recon_abn(q) -> dict:
    """异常币名单：按机台合并（同一台机的几个 P 位加一起），再分 A/B/C。"""
    sid = guard_shop((q.get("shop_id") or [""])[0])
    d1 = (q.get("from") or [""])[0] or (q.get("day") or [date.today().isoformat()])[0]
    d2 = (q.get("to") or [""])[0] or d1
    with conn() as c:
        names = {str(r["id"]): r["name"] for r in c.execute(
            "SELECT id, name FROM units WHERE shop_id=?", (sid,))}
        raw = [dict(r) for r in c.execute(
            "SELECT unit_id, comm_id, ts, ts_to, member, amount, tier, n FROM abn_seg "
            "WHERE shop_id=? AND day BETWEEN ? AND ? ORDER BY ts", (sid, d1, d2))]

    # 一台机 4 个 P 位：判按 P 位，统计按机台 ——
    # 机台名去掉尾部「 P2/P3…」当同一台机（幸运财神 + P2+P3+P4 = 幸运财神），
    # 同机台 + 同会员 + 同档 的段合并成一行，金额相加
    def base_of(uid: str) -> str:
        nm = names.get(uid) or ""
        return re.sub(r"\s*P\d+\s*$", "", nm).strip() or nm

    merged = {}
    for r in raw:
        uid = str(r["unit_id"])
        key = (base_of(uid), r["member"], r["tier"])
        it = merged.get(key)
        if not it:
            it = {"name": key[0], "member": r["member"], "tier": r["tier"],
                  "amount": 0.0, "segs": 0, "n": 0, "ts": r["ts"], "ts_to": r["ts_to"],
                  "units": set(), "comms": set()}
            merged[key] = it
        it["amount"] = round(it["amount"] + (r["amount"] or 0), 1)
        it["segs"] += 1
        it["n"] += r["n"] or 0
        it["ts"] = min(it["ts"], r["ts"])
        it["ts_to"] = max(it["ts_to"], r["ts_to"] or r["ts"])
        it["units"].add(uid)
        if r["comm_id"]:
            it["comms"].add(str(r["comm_id"]))
    rows = []
    for it in merged.values():
        it["units"] = len(it["units"])
        it["comms"] = len(it["comms"])
        rows.append(it)
    rows.sort(key=lambda x: (-(x["amount"] or 0), x["name"]))

    def box(items):
        return {"segs": sum(x["segs"] for x in items),
                "amount": round(sum(x["amount"] or 0 for x in items), 1),
                "members": len({x["member"] for x in items if x["member"]})}

    tiers = {k: box([r for r in rows if r["tier"] == k]) for k in ("A", "B", "C")}
    return {"from": d1, "to": d2, "rows": rows[:500], "tiers": tiers,
            "total": box(rows), "truncated": len(rows) > 500}


def api_recon_crossday(b) -> dict:
    """按营业日重取这一天的卡头数据，再返回核对结果。"""
    sid = guard_shop(b["shop_id"])
    day = (b.get("day") or "").strip()
    if not day:
        raise RuntimeError("缺日期")
    if day > date.today().isoformat():
        raise RuntimeError("不能修正未来的日期")
    if is_store() and day not in editable_days():
        raise RuntimeError("门店只能修正今天和昨天")
    if in_multi_window(sid, day):
        # 周填的日子，卡头是按整段一次取的合计；单独重取某一天会把合计拆坏
        raise RuntimeError("这天是跨几天一起填的（卡头按整段合计），不能单天重取；"
                           "要重算请让门店重新提交这一天")
    r = fetch_crossday_day(sid, day)
    log_op("recon", "跨天修正：%s 重新取卡头数" % day, shop_id=sid)
    out = recon(sid, day, (b.get("kind") or "pusher"))
    out["fetch"] = r
    return out


def api_recon(q):
    sid = guard_shop((q.get("shop_id") or [meta_get("shop_id")])[0])
    day = (q.get("day") or [date.today().isoformat()])[0]
    kind = (q.get("kind") or ["pusher"])[0]
    return recon(sid, day, kind)


def api_audit(q):
    sid = guard_shop((q.get("shop_id") or [meta_get("shop_id")])[0])
    with conn() as c:
        rs = [dict(r) for r in c.execute(
            "SELECT a.*, u.name FROM audit a LEFT JOIN units u ON u.id=a.unit_id "
            "WHERE a.shop_id=? ORDER BY a.id DESC LIMIT 200", (sid,))]
    return {"rows": rs}


def api_oplog(q) -> dict:
    """系统操作日志：按日期 / 操作人 / 内容过滤，倒序分页。只有总部看得到全量。"""
    require_hq()
    frm, to = one(q.get("from")), one(q.get("to"))
    who, kw = one(q.get("actor")), one(q.get("q")).strip()
    try:
        page = max(1, int(one(q.get("page")) or 1))
    except Exception:
        page = 1
    try:
        size = min(200, max(10, int(one(q.get("size")) or 50)))
    except Exception:
        size = 50

    where, args = [], []
    if frm:
        where.append("o.day>=?")
        args.append(frm)
    if to:
        where.append("o.day<=?")
        args.append(to)
    if who and who != "全部":
        where.append("o.actor=?")
        args.append(who)
    if kw:
        like = "%" + kw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(o.detail LIKE ? ESCAPE '\\' OR o.actor LIKE ? ESCAPE '\\' "
                     "OR COALESCE(s.name,'') LIKE ? ESCAPE '\\')")
        args += [like, like, like]
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    base = "FROM oplog o LEFT JOIN shops s ON s.id=o.shop_id" + cond
    with conn() as c:
        total = c.execute("SELECT COUNT(*) " + base, tuple(args)).fetchone()[0]
        rows = [dict(r) for r in c.execute(
            "SELECT o.*, COALESCE(s.name,'') AS shop_name " + base
            + " ORDER BY o.id DESC LIMIT ? OFFSET ?",
            tuple(args) + (size, (page - 1) * size))]
        actors = [r["actor"] for r in c.execute(
            "SELECT actor, MAX(ts) m FROM oplog WHERE actor<>'' GROUP BY actor "
            "ORDER BY m DESC LIMIT 100")]
    for r in rows:
        r["group"] = OP_GROUPS.get(r["action"], r["action"])
    return {"rows": rows, "total": total, "page": page, "size": size,
            "actors": actors}


def main():
    port = int(os.environ.get("PORT") or 8765)
    init_db()
    try:
        n = cleanup_photos()
        if n:
            print(f"清理过期照片 {n} 张")
    except Exception as e:
        print("清理照片失败：", e)
    threading.Thread(target=photo_gc_loop, daemon=True).start()
    threading.Thread(target=warm_recon, daemon=True).start()   # 先算一遍，打开列表不用等
    host = os.environ.get("METER_HOST", "0.0.0.0")
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"码表核对 · http://127.0.0.1:{port}")
    if host == "0.0.0.0":
        import socket as _sk
        try:
            _s = _sk.socket(_sk.AF_INET, _sk.SOCK_DGRAM)
            _s.connect(("8.8.8.8", 80))
            lan = _s.getsockname()[0]
            _s.close()
            print(f"手机访问 · http://{lan}:{port}/")
        except Exception:
            pass
    srv.serve_forever()


if __name__ == "__main__":
    main()
