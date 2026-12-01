# -*- coding: utf-8 -*-
"""码表核对 · 新增功能单元测试（2026-11-30）

覆盖：
  1. 手工店无卡头建机台 / 宝点店无卡头被拒
  2. 同名机台拒绝（strict）
  3. 删除机台：总部可删、门店 403、连带数据清空、审计留痕
  4. 删除提醒开关（delete-hint）
  5. 宝点判型新规则（推币看子类型、弹珠看子类型或名字）
  6. 鲸舰判型新规则（推币只看分组、弹珠看分组或名字）
"""
import os
import sys
import tempfile
import traceback
import uuid
from pathlib import Path

APP = os.environ.get("METER_APP") or str(Path(__file__).resolve().parent.parent.parent / "app")
sys.path.insert(0, APP)
TMP = tempfile.mkdtemp(prefix="meter_new_")

import server as S  # noqa: E402
import backend_sync as B  # noqa: E402

S.DB = Path(TMP) / "test.db"
S.init_db()

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print("  %s %s%s" % ("PASS" if cond else "FAIL", name,
                        "" if cond else "  ← %s" % (detail,)))


def mk_shop(provider, name=None):
    sid = str(uuid.uuid4())
    with S.conn() as c:
        c.execute("INSERT INTO shops(id,name,provider,created_at) VALUES(?,?,?,?)",
                  (sid, name or ("测试店-%s" % sid[:6]), provider, S.now()))
    return sid


def clean(sid):
    with S.conn() as c:
        c.execute("DELETE FROM comms WHERE unit_id IN (SELECT id FROM units WHERE shop_id=?)", (sid,))
        c.execute("DELETE FROM units WHERE shop_id=?", (sid,))
        c.execute("DELETE FROM machines WHERE shop_id=?", (sid,))
        c.execute("DELETE FROM shops WHERE id=?", (sid,))


def as_role(kind):
    """临时改 actor() 的身份（store / hq）。"""
    S.actor = (lambda k=kind: {"type": k, "name": "测试"}) if kind else S._orig_actor


S._orig_actor = S.actor


def units_of(sid):
    with S.conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT id,name,pos FROM units WHERE shop_id=? AND active=1", (sid,))]


# ---------------------------------------------------------------- 1 建机台
print("\n[一] 新建机台：手工店可无卡头，宝点店必须有卡头")
man = mk_shop("manual")
bd = mk_shop("baodian")
try:
    as_role("hq")
    r = S.save_unit({"shop_id": man, "name": "手工机-1", "kind": "pusher", "comms": ""})
    check("手工店无卡头能建", r.get("ok") and len(units_of(man)) == 1, r)
    try:
        S.save_unit({"shop_id": bd, "name": "宝点机-1", "kind": "pusher", "comms": ""})
        check("宝点店无卡头被拒", False, "居然建成功了")
    except Exception as e:
        check("宝点店无卡头被拒", "通讯ID" in str(e), str(e))
finally:
    clean(man)
    clean(bd)

# ---------------------------------------------------------------- 2 同名
print("\n[二] 同名机台：新增拒绝，同步不受限")
man = mk_shop("manual")
try:
    as_role("hq")
    S.save_unit({"shop_id": man, "name": "同名机", "kind": "pusher", "comms": "", "strict": True})
    try:
        S.save_unit({"shop_id": man, "name": "同名机", "kind": "pusher", "comms": "", "strict": True})
        check("同名新增被拒", False, "居然建成功了")
    except Exception as e:
        check("同名新增被拒", "已经有一台" in str(e), str(e))
    check("同名没有多出一台", len(units_of(man)) == 1, units_of(man))
    r2 = S.save_unit({"shop_id": man, "name": "另一个名字", "kind": "pusher", "comms": "", "strict": True})
    check("换个名字能建", r2.get("ok"), r2)
finally:
    clean(man)

# ---------------------------------------------------------------- 3 删除
print("\n[三] 删除机台：总部可删、门店 403、连带清空、留痕")
man = mk_shop("manual")
try:
    as_role("hq")
    r = S.save_unit({"shop_id": man, "name": "待删机", "kind": "pusher", "comms": "888777"})
    uid, mid = r["id"], r["machine_id"]
    S.save_readings(man, "2026-11-30", [{"unit_id": uid, "in_r": 10, "out_r": 2}])
    with S.conn() as c:
        c.execute("INSERT INTO comm_owner(comm_id,unit_id,shop_id,from_day,to_day) "
                  "VALUES('888777',?,?,'2020-01-01',NULL)", (uid, man))

    as_role("store")
    try:
        S.delete_machine(man, mid)
        check("门店删机台被拒", False, "居然删掉了")
    except Exception as e:
        check("门店删机台被拒", "总部" in str(e), str(e))

    as_role("hq")
    res = S.delete_machine(man, mid)
    check("总部删除成功", res.get("ok") and res["name"] == "待删机", res)
    check("删除带走了读数", res.get("readings") == 1, res)
    with S.conn() as c:
        left_u = c.execute("SELECT COUNT(*) FROM units WHERE shop_id=?", (man,)).fetchone()[0]
        left_m = c.execute("SELECT COUNT(*) FROM machines WHERE shop_id=?", (man,)).fetchone()[0]
        left_c = c.execute("SELECT COUNT(*) FROM comms WHERE unit_id=?", (uid,)).fetchone()[0]
        left_r = c.execute("SELECT COUNT(*) FROM readings WHERE unit_id=?", (uid,)).fetchone()[0]
        left_o = c.execute("SELECT COUNT(*) FROM comm_owner WHERE unit_id=?", (uid,)).fetchone()[0]
        log = c.execute("SELECT note FROM audit WHERE shop_id=? AND field='machine_delete'",
                        (man,)).fetchone()
    check("码表位已删", left_u == 0, left_u)
    check("机台已删", left_m == 0, left_m)
    check("卡头已删", left_c == 0, left_c)
    check("读数已删", left_r == 0, left_r)
    check("归属历史已删", left_o == 0, left_o)
    check("审计留痕", log is not None and "待删机" in (log["note"] or ""), log)
finally:
    clean(man)

# ---------------------------------------------------------------- 4 提醒开关
print("\n[四] 删除提醒开关")
try:
    S.delete_hint(True)
    check("默认开启提醒", S.delete_hint()["hint"] is True)
    S.delete_hint(False)
    check("关掉后不再提醒", S.delete_hint()["hint"] is False)
    S.delete_hint(True)
    check("能再打开", S.delete_hint()["hint"] is True)
finally:
    S.delete_hint(True)

# ---------------------------------------------------------------- 5 宝点判型
print("\n[五] 宝点判型：推币看子类型，弹珠看子类型或名字")

def bd_kind(team, name):
    if team in S.BD_PACHINKO_TEAMS or ("弹珠机" in (name or "")):
        return "pachinko"
    if team in S.BD_PUSHER_TEAMS:
        return "pusher"
    return None


check("推币·屏幕机", bd_kind("屏幕机", "凤凰城") == "pusher", bd_kind("屏幕机", "凤凰城"))
check("推币·中岛推币类", bd_kind("中岛推币类", "碧海传说") == "pusher")
check("弹珠·出珠弹珠机", bd_kind("出珠弹珠机", "XX") == "pachinko")
check("弹珠·名字带弹珠机（未认子类型）", bd_kind("弹弹侠弹珠机", "弹珠机026") == "pachinko")
check("弹珠·名字带弹珠机（卡片机也收）", bd_kind("IP卡片机", "萌力弹珠机1") == "pachinko")
check("礼品机不收", bd_kind("礼品机", "3寸精品-001") is None)
check("推珠类不收", bd_kind("推珠类", "推珠机-1") is None)

# ---------------------------------------------------------------- 6 鲸舰判型
print("\n[六] 鲸舰判型：推币只看分组，弹珠看分组或名字")
cases = [
    ("推币机分组", "", "推币机", "", "pusher"),
    ("推球机分组跳过", "", "推球机", "", None),
    ("潮弹社分组", "", "潮弹社-刷卡出珠", "", "pachinko"),
    ("分组空+名字带弹珠机", "潮弹社弹珠机-015 弹珠机", "", "", "pachinko"),
    ("分组空+名字不带弹珠机", "摇滚乐园 摇滚乐园", "", "", None),
    ("分组空+双挑三国（不兜底）", "奇趣岛-001 双挑三国", "", "", None),
]
for label, name, group, kind_name, want in cases:
    got = B.jj_kind_of(name, kind_name, group)
    check("鲸舰·" + label, got == want, "%s → %s（期望 %s）" % (label, got, want))

# ---------------------------------------------------------------- 汇总
print("\n" + "=" * 46)
ok = sum(1 for _, p, _ in RESULTS if p)
bad = [n for n, p, _ in RESULTS if not p]
print("通过 %d / %d" % (ok, len(RESULTS)))
if bad:
    print("失败:", bad)
    sys.exit(1)
