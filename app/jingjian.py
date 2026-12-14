# -*- coding: utf-8 -*-
"""鲸舰取数（码表核对用）。

只要机台级「投币额」——鲸舰的投币额就是投币数（次数只是交易笔数）。
出珠/出卡在鲸舰里没有，只能从机器屏幕抄。

sign = MD5(timestamp \\n nonce \\n 参数串 \\n token)
GET 参数串 = query 按 key 排序拼 &；POST = 紧凑 JSON body
token 放 /opt/taocan/.cache/jingjian.json，绑店（一店一份），约 17 小时到期 → 账密重登。

登录走两条路（2026-12-14 更新）：
  1. 新接口（默认）：{门店子域}/basic/manager/login/account {"userName","password"}
     → /basic/manager/login/switch/shop {"shopId": …} → 门店 token。**不要验证码**。
     只在门店子域上有，jt.jingjianx.vip 是 404。
  2. 旧接口 /basic/login/account 现在一律回 code 88（要图形验证码），只有新接口也
     不通时才退回：generate/safetycode/v2 → ocr_vote.py 出候选 → safetycode/check 验
     → 验中才登录。验证码识别借日报那个装了 ddddocr 的 venv 跑。
"""
import base64
import hashlib
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

TOKEN_FILE = os.environ.get("JJ_TOKEN_FILE") or "/opt/taocan/.cache/jingjian.json"
DEFAULT_BASE = os.environ.get("JJ_BASE") or "http://jt.jingjianx.vip"
JSON_KW = {"separators": (",", ":"), "ensure_ascii": False}
CRED_FILE = os.environ.get("BD_CRED_FILE") or "/opt/taocan/.cache/baodian_account.json"
JT = os.environ.get("JJ_LOGIN_BASE") or "http://jt.jingjianx.vip"
NONCE = "mabiao01"
# 鲸舰登录验证码要 ddddocr，码表服务那个 python3 没装，借日报那份 venv 跑（和宝点登录同一套）
OCR_PY = os.environ.get("JJ_OCR_PY") or "/opt/日报自动化_服务器部署包/.venv/bin/python"
OCR_SCRIPT = os.environ.get("JJ_OCR_SCRIPT") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ocr_vote.py")


class JingjianError(RuntimeError):
    pass


def _md5(t: str) -> str:
    return hashlib.md5(t.encode("utf-8")).hexdigest()


def _sign(ts: str, nonce: str, param: str, token: str) -> str:
    return _md5("%s\n%s\n%s\n%s" % (ts, nonce, param, token))


def _param_get(query: str) -> str:
    if not query:
        return ""
    return "&".join(sorted(query.split("&")))


def _load() -> dict:
    try:
        with open(TOKEN_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(d: dict) -> None:
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


def _request(base: str, method: str, path_qs: str, body=None, token: str = "") -> dict:
    path, _, query = path_qs.partition("?")
    if method.upper() == "GET":
        param = _param_get(query)
        payload = None
    else:
        param = json.dumps(body or {}, **JSON_KW)
        payload = param.encode("utf-8")
    ts = str(int(time.time() * 1000))
    req = urllib.request.Request(
        base.rstrip("/") + path_qs,
        data=payload,
        method=method.upper(),
        headers={
            "Authorization": "Bearer " + token,
            "nonce": NONCE,
            "timestamp": ts,
            "sign": _sign(ts, NONCE, param, token),
            "content-type": "application/json;charset=UTF-8",
            "User-Agent": "Mozilla/5.0 meter-check",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise JingjianError("鲸舰 HTTP %s: %s" % (e.code, path))
    except urllib.error.URLError as e:
        raise JingjianError("鲸舰网络异常: %s" % (e.reason,))


def _plain_post(base: str, path: str, body: dict, timeout: int = 25) -> dict:
    """不带签名头的 POST。取验证码用这个（浏览器里也是裸请求，带 Bearer 空串反而多余）。"""
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=json.dumps(body, **JSON_KW).encode("utf-8"),
        method="POST",
        headers={"content-type": "application/json;charset=UTF-8",
                 "User-Agent": "Mozilla/5.0 meter-check"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise JingjianError("鲸舰 HTTP %s: %s" % (e.code, path))
    except urllib.error.URLError as e:
        raise JingjianError("鲸舰网络异常: %s" % (e.reason,))


def safetycode(base: str = "") -> tuple:
    """取一张图形验证码：返回 (uid, GIF 字节)。

    鲸舰 2026-12-14 起账密登录必须过它，缺了直接回 code 88。
    端点是 /basic/common/generate/safetycode/v2 {"scene": 0}（和宝点 v2 同一个套路）。
    """
    r = _plain_post(base or JT, "/basic/common/generate/safetycode/v2", {"scene": 0})
    if not r.get("success"):
        raise JingjianError("鲸舰取验证码失败：%r" % (r.get("msg"),))
    d = r.get("data") or {}
    uid = str(d.get("uid") or "")
    img = d.get("safetyCodeBase64") or ""
    if not uid or not isinstance(img, str) or not img.startswith("data:image"):
        raise JingjianError("鲸舰验证码结构异常：%r" % (str(d)[:120],))
    return uid, base64.b64decode(img.split(",", 1)[1])


def ocr_candidates(raw: bytes) -> list:
    """用装了 ddddocr 的 venv 识别验证码，返回候选（票数高的在前，可能为空）。"""
    if not os.path.exists(OCR_SCRIPT):
        raise JingjianError("鲸舰要图形验证码，但 OCR 脚本不在：%s" % OCR_SCRIPT)
    try:
        p = subprocess.run([OCR_PY, OCR_SCRIPT], input=raw, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=90)
    except Exception as exc:
        raise JingjianError("鲸舰验证码识别调用失败：%s" % (exc,))
    text = (p.stdout or b"").decode("utf-8", "replace").strip()
    if not text:
        raise JingjianError("鲸舰验证码识别没输出：%s"
                            % ((p.stderr or b"").decode("utf-8", "replace")[-160:],))
    try:
        d = json.loads(text.splitlines()[-1])
    except Exception:
        raise JingjianError("鲸舰验证码识别结果不是 JSON：%s" % (text[:160],))
    return [str(c).strip().lower() for c in (d.get("candidates") or []) if str(c).strip()]


def validate_safetycode(uid: str, code: str, base: str = ""):
    """用鲸舰自己的校验接口验这张图读得对不对：True / False；接口不可用返回 None。

    前端也是「先 check 再登录」。验错不消耗登录次数，所以拿几个候选逐个验很划算；
    登录尝试才会被记次数（宝点那边有 retry 惩罚，鲸舰同理），别拿去赌。
    """
    try:
        r = _plain_post(base or JT, "/basic/common/safetycode/check",
                        {"scene": 0, "uid": uid, "safetyCode": code})
    except JingjianError:
        return None
    return bool(r.get("success"))


def _creds() -> tuple:
    with open(CRED_FILE, encoding="utf-8") as f:
        d = json.load(f)
    return (d.get("username") or "").strip(), d.get("password") or ""


def _save_shop_token(shop_id, tok: str, base: str, chain_id: str = "") -> str:
    d = _load()
    d.setdefault("tokens", {})[str(shop_id)] = {
        "token": tok, "saved_at": time.time(), "base": base, "chain_id": chain_id}
    _save(d)
    return tok


def _login_hosts(shop_id, base: str) -> list:
    """能登录的门店子域（按优先级）：传入的 base → 缓存里别家店的域名 → 按门店号猜。

    鲸舰的 `/basic/manager/login/account` 只在门店子域上，jt（登录主域）上是 404；
    所以 base 传成主域时得从缓存/门店号里找一个真域名。
    """
    out, seen = [], set()

    def add(h):
        h = (h or "").strip().rstrip("/")
        if not h or "jt.jingjianx.vip" in h or h in seen:
            return
        seen.add(h)
        out.append(h)

    add(base)
    for ent in (_load().get("tokens") or {}).values():
        add((ent or {}).get("base"))
    if shop_id:
        add("http://%s.jjtx.jingjianx.vip" % shop_id)
    return out


def _manager_login(shop_id, host: str) -> str:
    """2026-12-14 起的主力登录：门店子域 manager/login/account → switch/shop。

    只要账密，**不要图形验证码**，也不带 deviceId/remark；返回绑在这家店上的 token。
    旧接口 /basic/login/account 现在一律回 code 88（要验证码），所以先走这条。
    """
    user, pwd = _creds()
    if not user or not pwd:
        raise JingjianError("没有鲸舰账号凭据：%s" % CRED_FILE)
    r = _plain_post(host, "/basic/manager/login/account",
                    {"userName": user, "password": pwd})
    if r.get("code") == 88:
        raise JingjianError("鲸舰新登录接口也要验证码了")
    if not r.get("success"):
        raise JingjianError("鲸舰登录失败：%r" % (r.get("msg"),))
    tok = (r.get("data") or {}).get("token") or ""
    if not tok:
        raise JingjianError("鲸舰登录没返回 token")
    sw = _request(host, "POST", "/basic/manager/login/switch/shop",
                  {"shopId": int(shop_id)}, token=tok)
    if not sw.get("success"):
        raise JingjianError("鲸舰选门店失败：%r" % (sw.get("msg"),))
    shop_tok = (sw.get("data") or {}).get("token") or ""
    if not shop_tok:
        raise JingjianError("鲸舰选门店没返回门店 token")
    return shop_tok


def login_shop(shop_id, chain_id, base: str = "", retries: int = 4,
               codes: int = 10) -> str:
    """账密直登换某家店 token。

    先走新接口（manager/login/account + switch/shop，不要验证码）；不通再退回旧接口
    （/basic/login/account，要 safetyCode + uid，验证码用 ocr_vote.py 认 + check 验）。
    鲸舰的 token 分两层：账号 token 调不了数据，必须换成门店 token。
    """
    last = ""
    for host in _login_hosts(shop_id, base):
        try:
            return _save_shop_token(shop_id, _manager_login(shop_id, host), host, chain_id)
        except JingjianError as exc:
            last = str(exc)
    try:
        return _legacy_login_shop(shop_id, chain_id, base, retries, codes)
    except JingjianError as exc:
        raise JingjianError("%s（新接口：%s）" % (exc, last or "没有可用域名"))


def _legacy_login_shop(shop_id, chain_id, base: str = "", retries: int = 4,
                       codes: int = 10) -> str:
    """旧登录链路（2026-12-14 起要图形验证码）：过验证码 → 登录 → 切集团 → 选门店 → 换 token。

    safetyCode + uid 缺了直接 code 88；验证码交给 ocr_vote.py 出候选，
    再用 safetycode/check 逐个验（验错不算登录次数），验中才提交登录。
    """
    user, pwd = _creds()
    if not user or not pwd:
        raise JingjianError("没有鲸舰账号凭据：%s" % CRED_FILE)
    tok, last = "", ""
    for _ in range(max(1, retries)):
        uid, raw = safetycode()
        cands = ocr_candidates(raw)[:max(1, codes)]
        if not cands:
            last = "验证码一张图没读出候选"
            continue
        picked, verified = "", False
        for c in cands:
            ok = validate_safetycode(uid, c)
            if ok:
                picked, verified = c, True
                break
            if ok is None:               # 校验接口不可用：退化成直接提交最高票
                break
            verified = True
        if not picked:
            if verified:                 # 候选全对不上：换一张图，别耗登录次数
                last = "验证码候选全对不上"
                continue
            picked = cands[0]
        body = {"deviceId": "mabiao", "userName": user, "password": pwd,
                "rightKey": "1", "metaType": 1, "authScene": 2, "remark": "码表核对",
                "safetyCode": picked, "uid": uid}
        r = _request(JT, "POST", "/basic/login/account", body, token="")
        if r.get("success"):
            tok = (r.get("data") or {}).get("token") or ""
            if tok:
                break
            last = "鲸舰登录成功但没返回 token"
            continue
        msg = str(r.get("msg") or "")
        last = "鲸舰登录失败：%r" % (msg,)
        if "验证码" not in msg:          # 密码错之类，换了验证码也没用
            raise JingjianError(last)
        time.sleep(0.5)
    if not tok:
        raise JingjianError(last or "鲸舰登录失败")
    if chain_id:
        sw = _request(JT, "POST", "/basic/login/switch/chain", {"chainId": int(chain_id)}, token=tok)
        tok = (sw.get("data") or {}).get("token") or tok
    sp = _request(JT, "POST", "/basic/login/shop",
                  {"chainId": int(chain_id or 0), "shopId": int(shop_id)}, token=tok)
    auth = (sp.get("data") or {}).get("authCode") or ""
    if not auth:
        raise JingjianError("鲸舰选门店失败：%r" % (sp.get("msg"),))
    host = base or (sp.get("data") or {}).get("url") or ""
    acr = _request(host, "POST", "/basic/manager/login/authcode", {"authCode": auth}, token=tok)
    shop_tok = (acr.get("data") or {}).get("token") or ""
    if not shop_tok:
        raise JingjianError("鲸舰换门店 token 失败：%r" % (acr.get("msg"),))
    return _save_shop_token(shop_id, shop_tok, host, chain_id)


def token(base: str = DEFAULT_BASE, shop_id: str = "", chain_id: str = "") -> str:
    """取某家店的可用 token（鲸舰 token 绑店，一店一份）；不新鲜就账密重登。

    2026-12-14 起新登录接口不要验证码、token 约 17 小时；refresh 出来的 token 不能用
    （2026-11-26 实测 401），所以不再试 refresh，到点直接重登。12 小时当保鲜线留余量。
    """
    d = _load()
    key = str(shop_id or "")
    ent = (d.get("tokens") or {}).get(key) or {}
    if not ent and d.get("token"):
        ent = d                      # 兼容旧的单 token 结构
        if key:                      # 认领到当前门店，下次直接命中
            d.setdefault("tokens", {})[key] = {
                "token": d["token"], "saved_at": d.get("saved_at") or 0,
                "base": d.get("base") or base}
            _save(d)
    tok = (ent.get("token") or "").strip()
    saved = float(ent.get("saved_at") or 0)
    if tok and saved and (time.time() - saved) < 12 * 3600:
        return tok
    return login_shop(str(shop_id or ""), str(chain_id or ""), base)


def save_initial(tok: str, base: str = DEFAULT_BASE, shop_id: str = "") -> dict:
    d = _load()
    d.setdefault("tokens", {})[str(shop_id or "")] = {
        "token": tok.strip(), "saved_at": time.time(), "base": base}
    _save(d)
    return {"ok": True, "shop_id": str(shop_id or "")}


def machine_consoles(base: str, shop_id, day_from: str, day_to: str, chain_id: str = "",
                     max_pages: int = 8) -> list:
    """机台 + 卡头清单：从消费明细里取「机台 / P位(consoleNo) / 通讯ID(commId)」。

    汇总接口只有机台级金额；明细接口 /machineplaylog/export 才带 consoleNo 和 commId。
    先用汇总拿机台（含当天没玩的），再按 machineId 过滤明细，逐台收集它的机位。
    返回 [{machine, machineNo, kind, consoles:[{p, comm}]}]
    """
    tok = token(base, shop_id, chain_id)
    body = {"startDate": day_from, "endDate": day_to, "KindIdStr": "", "isCalculate": True}
    r = _request(base, "POST", "/device/manager/machineplaylog/getsummarylist", body, token=tok)
    if not r.get("success"):
        raise JingjianError("鲸舰汇总接口失败: %r" % (r.get("msg"),))
    out = []
    for m in r.get("data") or []:
        mid = m.get("machineId")
        name = (m.get("machineName") or "").strip()
        if not mid or not name:
            continue
        consoles = {}
        for pi in range(1, max_pages + 1):
            q = {"startDate": day_from, "endDate": day_to, "KindIdStr": "", "isCalculate": True,
                 "machineId": mid, "pageIndex": pi, "pageSize": 200}
            try:
                rr = _request(base, "POST", "/device/manager/machineplaylog/export", q, token=tok)
            except JingjianError:
                break
            rows = rr.get("data") or []
            before = len(consoles)
            for x in rows:
                cno = str(x.get("consoleNo") or "").strip().upper()
                cid = x.get("commId")
                if cno and cid:
                    consoles.setdefault(cno, str(cid))
            if len(rows) < 20 or len(consoles) == before:
                break
        out.append({"machine": name, "machineNo": m.get("machineNo"),
                    "kind": m.get("kindName"),
                    "consoles": [{"p": p, "comm": consoles[p]} for p in sorted(consoles)]})
    return out


def day_consoles(base: str, shop_id, day: str, chain_id: str = "", day_to: str = "") -> list:
    """按 P 位取一天（或一段）的机台汇总 → [{machine, pos, console_id, coins, ...}]。

    鲸舰的「机台消费汇总」有两种口径：按机台 / 按 P 位。
    码表是按 P 位核对的，所以这里走 P 位接口。
    门店一周才填一次码表时，直接传 day_to，接口按区间给合计（实测=逐日相加）。
    """
    tok = token(base, shop_id, chain_id)
    body = {"startDate": day, "endDate": day_to or day, "KindIdStr": "", "isCalculate": True}
    path = "/device/manager/machineplaylog/getconsolesummarylist"
    try:
        r = _request(base, "POST", path, body, token=tok)
        if not r.get("success"):
            raise JingjianError("鲸舰P位汇总失败: %r" % (r.get("msg"),))
    except JingjianError as exc:
        if "401" not in str(exc) or not chain_id:
            raise
        tok = login_shop(shop_id, chain_id, base)
        r = _request(base, "POST", path, body, token=tok)
    out = []
    for x in (r.get("data") or []):
        mach = str(x.get("machineName") or "").strip()
        if not mach:
            continue
        digits = "".join(ch for ch in str(x.get("consoleNo") or "") if ch.isdigit())
        out.append({
            "machine": mach,
            "pos": int(digits) if digits else 1,
            "console_id": x.get("consoleId"),
            "coins": float(x.get("inTotalAmount") or 0),
            "count": float(x.get("inTotalCount") or 0),
            "out_coins": float(x.get("outNativeCoin1TotalAmount") or 0),
            "winning": float(x.get("winningCoins") or 0),
        })
    out.sort(key=lambda r: (r["machine"], r["pos"]))
    return out


def day_summary(base: str, shop_id, day: str, chain_id: str = "") -> list:
    """一天一店的机台汇总 → [{machine, coins, count}]。"""
    tok = token(base, shop_id, chain_id)
    body = {"startDate": day, "endDate": day, "KindIdStr": "", "isCalculate": True}
    try:
        r = _request(base, "POST", "/device/manager/machineplaylog/getsummarylist", body, token=tok)
        if not r.get("success"):
            raise JingjianError("鲸舰汇总接口失败: %r" % (r.get("msg"),))
    except JingjianError as exc:
        # token 被服务端拒了（过期/换设备）→ 用账密重登一次再试
        if "401" not in str(exc) or not chain_id:
            raise
        tok = login_shop(shop_id, chain_id, base)
        r = _request(base, "POST", "/device/manager/machineplaylog/getsummarylist", body, token=tok)
    rows = r.get("data") or []
    out = []
    for x in rows:
        sid = x.get("shopId")
        if shop_id and sid and str(sid) != str(shop_id):
            continue           # 只留本店
        out.append({
            "machine": str(x.get("machineName") or "").strip(),
            "coins": float(x.get("inTotalAmount") or 0),
            "count": float(x.get("inTotalCount") or 0),
        })
    return out
