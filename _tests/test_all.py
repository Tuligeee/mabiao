# -*- coding: utf-8 -*-
"""码表核对 · 全量单元测试

在临时库上跑，不碰服务器和本地正式库。
用法：python _tests/test_all.py        （只跑）
      python _tests/test_all.py -v     （每条都打印）
"""
import os
import sys
import json
import shutil
import sqlite3
import tempfile
import traceback
import uuid
from pathlib import Path

APP = os.environ.get("METER_APP") or str(Path(__file__).resolve().parent.parent / "app")
sys.path.insert(0, APP)

VERBOSE = "-v" in sys.argv
TMP = os.environ.get("METER_TEST_TMP") or tempfile.mkdtemp(prefix="meter_test_")
os.makedirs(TMP, exist_ok=True)

import server as S                                    # noqa: E402

S.DB = Path(TMP) / "test.db"
S.init_db()
# 取数失败日志写到临时目录，别在仓库里留文件
S.BD_ERR_LOG = str(Path(TMP) / "bd_err.log")

RESULTS = []


# ----------------------------------------------------------------- 小工具
def mk_shop(name, provider="baodian", group=None, jj_base=None, jj_shop=None):
    sid = str(uuid.uuid4())
    with S.conn() as c:
        c.execute("INSERT INTO shops(id,name,created_at,provider,group_name,jj_base,jj_shop_id) "
                  "VALUES(?,?,?,?,?,?,?)", (sid, name, S.now(), provider, group, jj_base, jj_shop))
    S.ensure_codes()
    return sid


def mk_unit(shop_id, name, kind="pachinko", brand=None, from_day="1970-01-01",
            pos=None, active=1):
    with S.conn() as c:
        cur = c.execute(
            "INSERT INTO units(shop_id,name,kind,brand,from_day,active,pos,team) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (shop_id, name, kind, brand, from_day, active, pos, brand))
        uid = cur.lastrowid
    S.ensure_codes()
    return uid


def put_reading(shop_id, uid, day, **kw):
    S.save_readings(shop_id, day, [dict(unit_id=uid, **kw)])


def row_of(shop_id, day, name, kind="pachinko"):
    d = S.recon(shop_id, day, kind)
    for r in d["rows"]:
        if r["name"] == name:
            return r, d
    return None, d


def attach_comm(shop_id, uid, comm_id):
    """给机台挂一个卡头，并补上归属历史。"""
    with S.conn() as c:
        c.execute("INSERT OR REPLACE INTO comms(comm_id,unit_id,updated_at) VALUES(?,?,?)",
                  (comm_id, uid, S.now()))
        S.comm_owner_set(c, comm_id, uid, shop_id, "1970-01-01")


def card(shop_id, day, comm_id, up_native=0, up_give=0, down=0):
    with S.conn() as c:
        c.execute("INSERT OR REPLACE INTO card_daily(shop_id,day,comm_id,up_native,up_give,"
                  "up_a,up_b,down_qty,fetched_at) VALUES(?,?,?,?,?,0,0,?,?)",
                  (shop_id, day, comm_id, up_native, up_give, down, S.now()))


def card3(shop_id, day, comm_id, up_native=0, blue=0, red=0, coin=0):
    """三路下分：蓝票原始值 / 红票张数 / 币，按 10/50/1 折币落库。"""
    total = blue / S.RATE_BLUE + red / S.RATE_RED + coin / S.RATE_COIN
    with S.conn() as c:
        c.execute("INSERT OR REPLACE INTO card_daily(shop_id,day,comm_id,up_native,up_give,"
                  "up_a,up_b,down_qty,down_blue,down_red,down_coin,down_total,fetched_at) "
                  "VALUES(?,?,?,?,0,0,0,?,?,?,?,?,?)",
                  (shop_id, day, comm_id, up_native, blue, blue, red, coin, total, S.now()))


class Skip(Exception):
    pass


class Case:
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if et is Skip:
            RESULTS.append((self.name, "SKIP", str(ev)))
            if VERBOSE:
                print("  SKIP", self.name, str(ev))
            return True
        if et is None:
            RESULTS.append((self.name, "PASS", ""))
            if VERBOSE:
                print("  PASS", self.name)
        else:
            msg = "%s: %s" % (type(ev).__name__, str(ev)[:120])
            RESULTS.append((self.name, "FAIL", msg))
            print("  FAIL", self.name, "->", msg)
            if VERBOSE:
                traceback.print_exc()
        return True


def eq(a, b, why=""):
    assert a == b, "%s 期望 %r 实际 %r" % (why or "值不符", b, a)


# ================================================================= 一、门店与编码
def t_shops():
    sid = mk_shop("测试店-编码")
    d = S.shop_row(sid)
    assert d["code"].startswith("S"), "门店应自动分配 S 编号，实际 %r" % d["code"]
    u1 = mk_unit(sid, "甲弹珠机-001", brand="甲")
    u2 = mk_unit(sid, "甲弹珠机-002", brand="甲")
    with S.conn() as c:
        a = c.execute("SELECT code,pos FROM units WHERE id=?", (u1,)).fetchone()
        b = c.execute("SELECT code,pos FROM units WHERE id=?", (u2,)).fetchone()
    eq(a["code"], d["code"] + "-001", "第一台编码")
    eq(b["code"], d["code"] + "-002", "第二台编码")
    eq(a["pos"], 1, "第一台 P 位")
    eq(b["pos"], 2, "第二台 P 位")


def t_pos_stable():
    sid = mk_shop("测试店-P位")
    mk_unit(sid, "乙弹珠机-001", brand="乙")
    mk_unit(sid, "乙弹珠机-002", brand="乙")
    with S.conn() as c:
        before = {r["name"]: r["pos"] for r in c.execute(
            "SELECT name,pos FROM units WHERE shop_id=?", (sid,))}
    mk_unit(sid, "乙弹珠机-003", brand="乙", pos=None)
    with S.conn() as c:
        after = {r["name"]: r["pos"] for r in c.execute(
            "SELECT name,pos FROM units WHERE shop_id=?", (sid,))}
    for k, v in before.items():
        eq(after[k], v, "加机台后老机台 P 位不能动：" + k)
    eq(after["乙弹珠机-003"], 3, "新机台接在后面")


def t_brand_grouping():
    """同机型的 -001/-002 要归到一组，P 位连续。"""
    sid = mk_shop("测试店-分组")
    for i in range(1, 6):
        mk_unit(sid, "丙双胞胎弹珠机-%03d" % i, brand="丙")
    with S.conn() as c:
        pos = [r["pos"] for r in c.execute(
            "SELECT pos FROM units WHERE shop_id=? ORDER BY name", (sid,))]
    eq(pos, [1, 2, 3, 4, 5], "同机型 P 位应 1..5")


# ================================================================= 二、卡头归属历史
def t_comm_new_same_day():
    sid = mk_shop("测试店-新卡头")
    uid = mk_unit(sid, "丁弹珠机-001", brand="丁")
    S.comm_owner_set(None, "C001", uid, sid, "2026-03-10") if False else None
    with S.conn() as c:
        c.execute("INSERT INTO comms(comm_id,unit_id,updated_at) VALUES(?,?,?)",
                  ("C001", uid, S.now()))
        S.comm_owner_set(c, "C001", uid, sid, "2026-03-10")
    eq(S.comms_on(uid, "2026-03-10"), ["C001"], "新增卡头当天就生效")
    eq(S.comms_on(uid, "2026-03-09"), [], "新增前一天不该有")


def t_comm_move_next_day():
    sid = mk_shop("测试店-搬卡头")
    u1 = mk_unit(sid, "戊弹珠机-001", brand="戊")
    u2 = mk_unit(sid, "戊弹珠机-002", brand="戊")
    with S.conn() as c:
        c.execute("INSERT INTO comms(comm_id,unit_id,updated_at) VALUES(?,?,?)",
                  ("C002", u1, S.now()))
        S.comm_owner_set(c, "C002", u1, sid, "2026-03-01")
        # 3-10 搬到 u2
        S.comm_owner_set(c, "C002", u2, sid, "2026-03-10")
    eq(S.comms_on(u1, "2026-03-10"), ["C002"], "搬迁当天旧机台还算")
    eq(S.comms_on(u2, "2026-03-10"), [], "搬迁当天新机台先不算")
    eq(S.comms_on(u1, "2026-03-11"), [], "次日旧机台不算")
    eq(S.comms_on(u2, "2026-03-11"), ["C002"], "次日新机台算")


def t_comm_history_backfill():
    """历史那天要用当时的归属，不能用现在的。"""
    sid = mk_shop("测试店-历史归属")
    u1 = mk_unit(sid, "己弹珠机-001", brand="己")
    u2 = mk_unit(sid, "己弹珠机-002", brand="己")
    with S.conn() as c:
        c.execute("INSERT INTO comms(comm_id,unit_id,updated_at) VALUES(?,?,?)",
                  ("C003", u2, S.now()))
        S.comm_owner_set(c, "C003", u1, sid, "2026-01-01")
        S.comm_owner_set(c, "C003", u2, sid, "2026-06-01")
    eq(S.comms_on(u1, "2026-03-01"), ["C003"], "3 月还归旧机台")
    eq(S.comms_on(u2, "2026-03-01"), [], "3 月新机台还没有")


# ================================================================= 三、读数与增量
def t_first_fill():
    sid = mk_shop("测试店-首填")
    uid = mk_unit(sid, "庚弹珠机-001", brand="庚")
    put_reading(sid, uid, "2026-04-01", in_r=1000, out_r=10, p_tokens=500, p_out=480, p_cards=20)
    r, _ = row_of(sid, "2026-04-01", "庚弹珠机-001")
    eq(r["status"], "第一次填", "首填状态")
    eq(r["meter_in"], None, "首填没有前一天，投币增量应为空")


def t_normal_delta():
    sid = mk_shop("测试店-正常")
    uid = mk_unit(sid, "辛弹珠机-001", brand="辛")
    attach_comm(sid, uid, "C900")
    card(sid, "2026-04-02", "C900", up_native=300)
    put_reading(sid, uid, "2026-04-01", in_r=1000, out_r=10, p_tokens=500, p_out=480, p_cards=20)
    put_reading(sid, uid, "2026-04-02", in_r=1300, out_r=15, p_tokens=900, p_out=800, p_cards=90)
    r, _ = row_of(sid, "2026-04-02", "辛弹珠机-001")
    eq(r["status"], "正常", "状态")
    eq(r["meter_in"], 300, "投币增量")
    eq(r["p"]["tokens"], 400, "投珠增量")
    eq(r["p"]["out"], 320, "出珠增量")
    eq(r["p"]["cards"], 70, "出卡增量")


def t_backwards():
    sid = mk_shop("测试店-倒退")
    uid = mk_unit(sid, "壬弹珠机-001", brand="壬")
    attach_comm(sid, uid, "C901")
    card(sid, "2026-04-02", "C901", up_native=-200)
    put_reading(sid, uid, "2026-04-01", in_r=1000, out_r=10, p_tokens=500, p_out=480, p_cards=20)
    put_reading(sid, uid, "2026-04-02", in_r=800, out_r=9, p_tokens=400, p_out=380, p_cards=10)
    r, _ = row_of(sid, "2026-04-02", "壬弹珠机-001")
    eq(r["status"], "码表比昨天小", "倒退要报出来")
    eq(r["meter_in"], -200, "倒退增量照样算")


def t_bead_only_delta():
    """回归：只抄珠/卡、没有投币的店也要能算增量。"""
    sid = mk_shop("测试店-只抄珠")
    uid = mk_unit(sid, "癸双胞胎弹珠机-001", brand="癸")
    put_reading(sid, uid, "2026-04-01", p_tokens=100, p_out=90, p_cards=10)
    put_reading(sid, uid, "2026-04-02", p_tokens=250, p_out=200, p_cards=40)
    r, _ = row_of(sid, "2026-04-02", "癸双胞胎弹珠机-001")
    eq(r["p"]["tokens"], 150, "投珠增量必须算出来")
    eq(r["p"]["out"], 110, "出珠增量必须算出来")
    eq(r["p"]["cards"], 30, "出卡增量必须算出来")
    eq(r["meter_in"], None, "没投币就该是空")


def t_partial_field():
    """前一天某字段为空，只影响这个字段。"""
    sid = mk_shop("测试店-缺字段")
    uid = mk_unit(sid, "子弹珠机-001", brand="子")
    put_reading(sid, uid, "2026-04-01", in_r=1000, p_tokens=500)
    put_reading(sid, uid, "2026-04-02", in_r=1200, p_tokens=600, p_out=400, p_cards=30)
    r, _ = row_of(sid, "2026-04-02", "子弹珠机-001")
    eq(r["meter_in"], 200, "有值的字段照算")
    eq(r["p"]["tokens"], 100, "投珠照算")
    eq(r["p"]["out"], None, "前一天没出珠，出珠增量应为空")
    eq(r["p"]["cards"], None, "前一天没出卡，出卡增量应为空")


def t_reset():
    sid = mk_shop("测试店-归零")
    uid = mk_unit(sid, "丑弹珠机-001", brand="丑")
    attach_comm(sid, uid, "C902")
    card(sid, "2026-04-02", "C902", up_native=30)
    put_reading(sid, uid, "2026-04-01", in_r=1000, out_r=10, p_tokens=500, p_out=480, p_cards=20)
    put_reading(sid, uid, "2026-04-02", in_r=30, out_r=2, p_tokens=40, p_out=35, p_cards=5)
    S.unit_reset_set(uid, "2026-04-02", True)
    r, _ = row_of(sid, "2026-04-02", "丑弹珠机-001")
    eq(r["status"], "正常", "归零后不该报倒退")
    eq(r["meter_in"], 30, "归零当天 = 读数本身")
    eq(r["p"]["tokens"], 40, "珠也按归零算")


# ================================================================= 四、生命周期
def t_unit_from_day():
    sid = mk_shop("测试店-新机台")
    mk_unit(sid, "寅弹珠机-001", brand="寅", from_day="2026-05-10")
    eq(len(S.recon(sid, "2026-05-09", "pachinko")["rows"]), 0, "上机前不该出现")
    eq(len(S.recon(sid, "2026-05-10", "pachinko")["rows"]), 1, "当天出现")


def t_unit_retire():
    sid = mk_shop("测试店-停用")
    uid = mk_unit(sid, "卯弹珠机-001", brand="卯")
    S.retire_unit(uid, "2026-05-20")
    days = [r["name"] for r in S.recon(sid, "2026-05-20", "pachinko")["rows"]]
    assert "卯弹珠机-001" in days, "停用当天还要在"
    days2 = [r["name"] for r in S.recon(sid, "2026-05-21", "pachinko")["rows"]]
    assert "卯弹珠机-001" not in days2, "次日起不在"


def t_unit_retired_today_hidden():
    """停用当天还没填数：核对页不再占位；历史日期照旧。"""
    sid = mk_shop("测试店-停用当天")
    uid = mk_unit(sid, "巳弹珠机-001", brand="巳")
    today = S.date.today().isoformat()
    S.retire_unit(uid, today)
    names = [r["name"] for r in S.recon(sid, today, "pachinko")["rows"]]
    assert "巳弹珠机-001" not in names, "停用当天没填数，核对页不该再占位"
    prev = (S.date.fromisoformat(today) - S.timedelta(days=1)).isoformat()
    names2 = [r["name"] for r in S.recon(sid, prev, "pachinko")["rows"]]
    assert "巳弹珠机-001" in names2, "历史日期仍要留着"


def t_split_owner():
    """拆分后归属跟着走：当天核对就按卡头分开，不再合成一台。"""
    sid = mk_shop("测试店-拆分归属")
    uid = mk_unit(sid, "午弹珠机-001", brand="午")
    attach_comm(sid, uid, "4001")
    attach_comm(sid, uid, "4002")
    with S.conn() as c:
        c.execute("UPDATE units SET shared=1 WHERE id=?", (uid,))
    today = S.date.today().isoformat()

    before = [r for r in S.recon(sid, today, "pachinko")["rows"] if r["name"].startswith("午弹珠机")]
    eq(len(before), 1, "拆之前是一台")
    eq(before[0]["comm_count"], 2, "两个卡头")

    S.split_unit(uid)
    after = [r for r in S.recon(sid, today, "pachinko")["rows"] if r["name"].startswith("午弹珠机")]
    eq(len(after), 2, "拆完两台")
    eq(sorted(r["comm_count"] for r in after), [1, 1], "一台一个卡头")


def t_merge_owner():
    """合并后归属跟着走：两个卡头并成一台，当天核对就一行。"""
    sid = mk_shop("测试店-合并归属")
    a = mk_unit(sid, "未弹珠机-001", brand="未")
    b = mk_unit(sid, "未弹珠机-002", brand="未")
    attach_comm(sid, a, "4101")
    attach_comm(sid, b, "4102")
    S.merge_units(sid, [a, b])
    today = S.date.today().isoformat()
    rows = [r for r in S.recon(sid, today, "pachinko")["rows"] if r["name"].startswith("未弹珠机")]
    eq(len(rows), 1, "合并后一台")
    eq(rows[0]["comm_count"], 2, "两个卡头")


def t_merge_keeps_history():
    """合并前那几天的卡头归属也要搬过来，否则历史只算 P1（2026-12-02 潍坊）。"""
    sid = mk_shop("测试店-合并历史")
    a = mk_unit(sid, "申弹珠机-001", brand="申")
    b = mk_unit(sid, "申弹珠机-002", brand="申")
    attach_comm(sid, a, "4201")
    attach_comm(sid, b, "4202")
    put_reading(sid, a, "2026-06-01", in_r=0, out_r=0)
    put_reading(sid, a, "2026-06-02", in_r=100, out_r=0)
    card(sid, "2026-06-02", "4201", down=1000)
    card(sid, "2026-06-02", "4202", down=1000)
    S.merge_units(sid, [a, b])
    r, _ = row_of(sid, "2026-06-02", "申弹珠机-001")
    eq(r["comm_count"], 2, "合并前的日子两个卡头都还算着")
    eq(round(r["down"]), 200, "下分是两台之和（1000+1000 蓝票 ÷10）")


# ================================================================= 五、弹珠机玩法
def t_shared_reading_family():
    """共用码表：旧读数散在别的码表位上时，基准取整台机最近那条，别拿占位的 0。

    余干天虹凤凰城就是这样：11-30 的真读数填在 P2 那块，P1 留了 0；12-01 改填 P1，
    系统拿 P1 的 0 当基准，误差一下变成 -58,493。
    """
    sid = mk_shop("测试店-共用读数")
    p1 = mk_unit(sid, "凤凰城", "pusher")
    p2 = mk_unit(sid, "凤凰城 P2", "pusher")
    p3 = mk_unit(sid, "凤凰城 P3", "pusher")
    for i, uid in enumerate((p1, p2, p3), 1):
        attach_comm(sid, uid, "51%02d" % i)
    with S.conn() as c:
        cur = c.execute("INSERT INTO machines(shop_id,name,kind,shared) VALUES(?,?,?,1)",
                        (sid, "凤凰城", "pusher"))
        mid = cur.lastrowid
        c.execute("UPDATE units SET machine_id=? WHERE id IN (?,?,?)", (mid, p1, p2, p3))
    # 11-29 / 11-30 的真读数在 P2，P1/P3 是占位的 0；12-01 才填到 P1
    put_reading(sid, p2, "2026-11-29", in_r=407200, out_r=500000)
    put_reading(sid, p1, "2026-11-30", in_r=0, out_r=0)
    put_reading(sid, p2, "2026-11-30", in_r=622060, out_r=500000)
    put_reading(sid, p3, "2026-11-30", in_r=0, out_r=0)
    put_reading(sid, p1, "2026-12-01", in_r=783640, out_r=500000)
    card(sid, "2026-12-01", "5101", up_native=161580)
    r, _ = row_of(sid, "2026-12-01", "凤凰城", kind="pusher")
    eq(r["win_days"], 1, "只算 12-01 一天")
    eq(r["meter_in"], 161580, "基准取 11-30 的真读数 622,060，不是占位的 0")
    eq(r["up"], 161580, "卡头当天上币")
    eq(r["diff"], 0, "两边对得上")


def t_four_fields_win():
    sid = mk_shop("测试店-四字段")
    S.save_brand_flags({"brand": "辰", "mode": "swipe_bead_card", "unit": "coin", "per_coin": 5})
    uid = mk_unit(sid, "辰弹珠机-001", brand="辰")
    put_reading(sid, uid, "2026-06-01", in_r=100, p_tokens=500, p_out=400, p_cards=10)
    put_reading(sid, uid, "2026-06-02", in_r=200, p_tokens=1600, p_out=1500, p_cards=20)
    r, _ = row_of(sid, "2026-06-02", "辰弹珠机-001")
    eq(r["meter_in"], 100, "投币增量")
    eq(r["p"]["tokens"], 1100, "投珠增量")
    eq(r["p"]["win"], 1100 - 100 * 5, "中奖出珠 = 出珠增量 − 投币增量×一币几珠")


def t_three_fields_no_win():
    """投珠出珠玩法（没有投币计数器）：没有首出珠，总出珠就是中奖出珠。"""
    sid = mk_shop("测试店-三字段")
    S.save_brand_flags({"brand": "巳", "mode": "bead_out_card", "unit": "coin", "per_coin": None})
    uid = mk_unit(sid, "巳双胞胎弹珠机-001", brand="巳")
    put_reading(sid, uid, "2026-06-01", p_tokens=100, p_out=90, p_cards=10)
    put_reading(sid, uid, "2026-06-02", p_tokens=300, p_out=280, p_cards=30)
    r, _ = row_of(sid, "2026-06-02", "巳双胞胎弹珠机-001")
    eq(r["fields"], ["p_tokens", "p_out", "p_cards"], "三字段玩法")
    eq(r["p"]["win"], 190, "没有投币：中奖出珠 = 总出珠增量")
    eq(r["p"]["keep"], 10, "实际收珠 = 投珠 200 - 中奖 190")
    eq(round(r["p"]["rate"], 4), 0.95, "返珠率 = 中奖 190 / 投珠 200")


def t_per_coin_default_one():
    """四字段玩法没配一币几珠：按 1 币 1 珠算，不留空。"""
    sid = mk_shop("测试店-一币一珠")
    S.save_brand_flags({"brand": "亥", "mode": "swipe_bead_card", "unit": "coin", "per_coin": None})
    uid = mk_unit(sid, "亥弹珠机-001", brand="亥")
    put_reading(sid, uid, "2026-06-01", in_r=100, p_tokens=500, p_out=400, p_cards=10)
    put_reading(sid, uid, "2026-06-02", in_r=200, p_tokens=1600, p_out=1500, p_cards=20)
    r, _ = row_of(sid, "2026-06-02", "亥弹珠机-001")
    eq(r["p"]["win"], 1100 - 100 * 1, "没配一币几珠：首出按 1 币 1 珠")
    eq(r["p"]["per_coin_eff"], 1.0, "实际生效的一币几珠")


def t_coin_field_but_missing_reading():
    """玩法里有投币、这天却没抄：算不出中奖，留空，不拿总出珠顶。"""
    sid = mk_shop("测试店-投币漏抄")
    S.save_brand_flags({"brand": "戌", "mode": "swipe_bead_card", "unit": "coin", "per_coin": 5})
    uid = mk_unit(sid, "戌弹珠机-001", brand="戌")
    put_reading(sid, uid, "2026-06-01", p_tokens=500, p_out=400, p_cards=10)
    put_reading(sid, uid, "2026-06-02", p_tokens=1600, p_out=1500, p_cards=20)
    r, _ = row_of(sid, "2026-06-02", "戌弹珠机-001")
    eq(r["p"]["win"], None, "投币没抄：中奖留空")


def t_snapshot_per_coin():
    """改品牌配置后，历史读数仍按当时的一币几珠算。"""
    sid = mk_shop("测试店-快照")
    S.save_brand_flags({"brand": "午", "mode": "swipe_bead_card", "unit": "coin", "per_coin": 5})
    uid = mk_unit(sid, "午弹珠机-001", brand="午")
    put_reading(sid, uid, "2026-06-01", in_r=100, p_tokens=500, p_out=400, p_cards=10)
    put_reading(sid, uid, "2026-06-02", in_r=200, p_tokens=1600, p_out=1500, p_cards=20)
    S.save_brand_flags({"brand": "午", "mode": "swipe_bead_card", "unit": "coin", "per_coin": 99})
    r, _ = row_of(sid, "2026-06-02", "午弹珠机-001")
    eq(r["p"]["win"], 1100 - 100 * 5, "历史快照不能被新配置改掉")


def t_out_only_win():
    """只计中奖的机器：总出珠就是中奖，不用一币几珠。"""
    sid = mk_shop("测试店-只计中奖")
    S.save_brand_flags({"brand": "未", "mode": "swipe_bead_card", "out_incl": False})
    uid = mk_unit(sid, "未弹珠机-001", brand="未")
    put_reading(sid, uid, "2026-08-01", in_r=100, p_tokens=500, p_out=300, p_cards=10)
    put_reading(sid, uid, "2026-08-02", in_r=300, p_tokens=1200, p_out=800, p_cards=40)
    r, _ = row_of(sid, "2026-08-02", "未弹珠机-001")
    eq(r["p"]["win"], 500, "只计中奖：中奖出珠 = 总出珠增量")
    eq(r["p"]["keep"], 200, "实际收珠 = 投珠 700 - 中奖 500")


def t_card_and_cost_rate():
    """出卡率 = 出卡 ÷ 中奖出珠；成本率 = 卡成本 ÷ (实际收珠 × 珠值)。"""
    sid = mk_shop("测试店-两率")
    S.save_brand_flags({"brand": "申", "mode": "swipe_bead_card", "out_incl": False})
    S.save_shop_values({"shop_id": sid, "bead_value": 0.5, "card_value": 0.2})
    uid = mk_unit(sid, "申弹珠机-001", brand="申")
    put_reading(sid, uid, "2026-09-01", in_r=100, p_tokens=500, p_out=300, p_cards=10)
    put_reading(sid, uid, "2026-09-02", in_r=300, p_tokens=1200, p_out=800, p_cards=60)
    r, _ = row_of(sid, "2026-09-02", "申弹珠机-001")
    p = r["p"]
    eq(p["win"], 500, "中奖出珠")
    eq(p["cards"], 50, "出卡增量")
    eq(round(p["card_rate"], 4), 0.1, "出卡率 = 50 ÷ 500")
    # 实际收珠 = 700 − 500 = 200；营收 = 200×0.5 = 100；成本 = 50×0.2 = 10
    eq(round(p["cost_rate"], 4), 0.1, "成本率 = 10 ÷ 100")


def t_rate_blank_when_missing():
    """没配珠值卡值、或中奖为 0 时，两率留空不报错。"""
    sid = mk_shop("测试店-两率空")
    S.save_brand_flags({"brand": "酉", "mode": "swipe_bead_card", "out_incl": False})
    uid = mk_unit(sid, "酉弹珠机-001", brand="酉")
    put_reading(sid, uid, "2026-10-01", in_r=100, p_tokens=500, p_out=0, p_cards=5)
    put_reading(sid, uid, "2026-10-02", in_r=200, p_tokens=600, p_out=0, p_cards=9)
    r, _ = row_of(sid, "2026-10-02", "酉弹珠机-001")
    eq(r["p"]["win"], 0, "中奖 0")
    eq(r["p"]["card_rate"], None, "中奖 0 时出卡率留空")
    eq(r["p"]["cost_rate"], None, "没配珠值卡值时成本率留空")


# ================================================================= 六、取数分流
def t_manual_skip():
    sid = mk_shop("测试店-纯手工", provider="manual")
    r = S.fetch_day(sid, "2026-07-01")
    eq(r.get("provider"), "manual", "纯手工门店")
    assert "skipped" in r, "纯手工应直接跳过"
    with S.conn() as c:
        n = c.execute("SELECT COUNT(*) n FROM card_daily WHERE shop_id=?", (sid,)).fetchone()["n"]
    eq(n, 0, "不应写卡头数据")


def t_jingjian_fetch():
    import types
    fake = types.ModuleType("jingjian")
    fake.DEFAULT_BASE = "http://fake"
    fake.day_summary = lambda base, shop, day, chain="": [
        {"machine": "未弹珠机-001", "coins": 4400, "count": 45},
        {"machine": "娃娃机-001", "coins": 300, "count": 3},
    ]
    fake.day_consoles = lambda base, shop, day, chain="", day_to="": [
        {"machine": "未弹珠机-001", "pos": 1, "console_id": "c1", "coins": 4400,
         "count": 45, "out_coins": 0, "winning": 0},
        {"machine": "娃娃机-001", "pos": 1, "console_id": "c2", "coins": 300,
         "count": 3, "out_coins": 0, "winning": 0},
    ]
    sys.modules["jingjian"] = fake
    try:
        sid = mk_shop("测试店-鲸舰", provider="jingjian", jj_base="http://fake", jj_shop="23738")
        r = S.fetch_day(sid, "2026-07-02")
        eq(r.get("provider"), "jingjian", "鲸舰门店")
        eq(r.get("machines"), 2, "应落 2 台")
        with S.conn() as c:
            row = c.execute("SELECT coins FROM machine_daily WHERE shop_id=? AND machine_name=?",
                            (sid, "未弹珠机-001")).fetchone()
        eq(row["coins"], 4400, "投币额原样落库（不除 100）")
    finally:
        sys.modules.pop("jingjian", None)


def t_jingjian_match():
    sid = mk_shop("测试店-鲸舰匹配", provider="jingjian")
    uid = mk_unit(sid, "未弹珠机-001", brand="未")
    mk_unit(sid, "未弹珠机-002", brand="未")
    with S.conn() as c:
        c.execute("INSERT INTO machine_daily(shop_id,day,machine_name,coins,play_count,fetched_at) "
                  "VALUES(?,?,?,?,?,?)", (sid, "2026-07-03", "未弹珠机-001", 930, 3, S.now()))
    r, _ = row_of(sid, "2026-07-03", "未弹珠机-001")
    eq(r["up"], 930, "同名机台取到卡头上币")
    r2, _ = row_of(sid, "2026-07-03", "未弹珠机-002")
    eq(r2["up"], None, "没有对应机台就没有上币")
    eq(r2["status"], "今天还没填", "没填读数")


# ================================================================= 七、冻结
def t_store_isolation():
    sid_a = mk_shop("测试店-甲店")
    sid_b = mk_shop("测试店-乙店")
    S.ACTOR.me = {"id": "ST01", "name": "测试店-甲店",
                  "type": "store", "shop": sid_a}
    try:
        try:
            S.guard_shop(sid_b)
            eq(True, False, "越权访问应拒绝")
        except S.AuthError:
            pass
        eq(S.guard_shop(sid_a), sid_a, "自己店能访问")
        eq(S.guard_shop(""), sid_a, "不带 shop_id 时默认自己店")
    finally:
        S.ACTOR.me = None
    # 完全没绑定的账号要拒绝
    S.ACTOR.me = {"id": "ST99", "name": "没绑店", "type": "store", "shop": None}
    try:
        try:
            S.guard_shop(sid_a)
            eq(True, False, "未绑定的账号应拒绝")
        except S.AuthError:
            pass
    finally:
        S.ACTOR.me = None


def t_comm_not_stolen():
    """同号卡头出现在两家店的后台清单里时，同步不能把别家店的卡头抢过来。"""
    a = mk_shop("测试店-抢卡头甲")
    b = mk_shop("测试店-抢卡头乙")
    S.save_unit({"shop_id": a, "name": "甲机", "kind": "pusher", "comms": "901234"})
    res = S.save_unit({"shop_id": b, "name": "乙机", "kind": "pusher", "comms": "901234"})
    eq(res.get("skipped"), ["901234"], "重复卡头被跳过")
    with S.conn() as c:
        own = c.execute("SELECT u.shop_id FROM comms m JOIN units u ON u.id=m.unit_id "
                        "WHERE m.comm_id='901234'").fetchone()[0]
    eq(own, a, "卡头仍归第一家")


def t_store_cannot_set_provider():
    sid = mk_shop("测试店-越权")
    S.ACTOR.me = {"id": "ST02", "name": "x", "type": "store", "shop": sid}
    try:
        try:
            S.api_shop_provider({"shop_id": sid, "provider": "manual"})
            eq(True, False, "店长不该改得了取数方式")
        except S.AuthError:
            pass
    finally:
        S.ACTOR.me = None
    S.api_shop_provider({"shop_id": sid, "provider": "manual"})
    eq(S.shop_row(sid)["provider"], "manual", "总部能改")


def t_provider_validation():
    sid = mk_shop("测试店-非法值")
    try:
        S.api_shop_provider({"shop_id": sid, "provider": "whatever"})
        eq(True, False, "非法值应报错")
    except RuntimeError:
        pass


def t_store_can_set_factor():
    """码表倍数：门店能改自己店的机台，别家店拒绝；按机台真实归属放行。"""
    a = mk_shop("测试店-倍数甲")
    b = mk_shop("测试店-倍数乙")
    ra = S.save_unit({"shop_id": a, "name": "甲推币机", "kind": "pusher", "comms": "903101"})
    rb = S.save_unit({"shop_id": b, "name": "乙推币机", "kind": "pusher", "comms": "903102"})
    mid_a, mid_b = ra["machine_id"], rb["machine_id"]
    S.ACTOR.me = {"id": "ST05", "name": "测试店-倍数甲", "type": "store", "shop": a}
    try:
        r = S.api_machine_factor({"shop_id": a, "machine_id": mid_a, "factor": 0.01})
        eq(r["factor"], 0.01, "门店能改自己店的倍数")
        with S.conn() as c:
            f = c.execute("SELECT meter_factor FROM machines WHERE id=?", (mid_a,)).fetchone()[0]
            note = c.execute("SELECT note FROM audit WHERE field='meter_factor' "
                             "ORDER BY rowid DESC LIMIT 1").fetchone()[0]
        eq(f, 0.01, "倍数落库")
        eq(note, "门店设置码表倍数", "audit 记明是门店改的")
        # 前端把门店选错也不影响：一律按机台真实归属判
        S.api_machine_factor({"shop_id": b, "machine_id": mid_a, "factor": 1})
        with S.conn() as c:
            eq(c.execute("SELECT meter_factor FROM machines WHERE id=?",
                         (mid_a,)).fetchone()[0], 1, "传错 shop_id 也能改自己的机台")
        try:
            S.api_machine_factor({"shop_id": a, "machine_id": mid_b, "factor": 2})
            eq(True, False, "不该改得了别家店的机台")
        except S.AuthError:
            pass
    finally:
        S.ACTOR.me = None
    S.api_machine_factor({"machine_id": mid_b, "factor": 2})
    with S.conn() as c:
        eq(c.execute("SELECT meter_factor FROM machines WHERE id=?",
                     (mid_b,)).fetchone()[0], 2, "总部仍能改")
    # 填写页行上带出机台号和倍数，手机端才能点开
    row = S.entry_view(a, "2026-07-03", "pusher")["rows"][0]
    eq(row["machine_id"], mid_a, "填写页带机台号")
    eq(row["meter_factor"], 1, "填写页带当前倍数")


def t_factor_refresh_recon():
    """改倍数要立刻反映到核对页：核对结果缓存 1 小时，不清缓存就一直看旧数。"""
    sid = mk_shop("测试店-倍数刷新")
    r = S.save_unit({"shop_id": sid, "name": "刷新推币机", "kind": "pusher", "comms": "903201"})
    uid, mid = r["id"], r["machine_id"]
    put_reading(sid, uid, "2026-07-02", in_r=1000, out_r=0)
    put_reading(sid, uid, "2026-07-03", in_r=2000, out_r=0)
    r1, _ = row_of(sid, "2026-07-03", "刷新推币机", kind="pusher")
    eq(r1["meter"], 1000, "先按 ×1 算")
    S.api_machine_factor({"machine_id": mid, "factor": 2})
    r2, _ = row_of(sid, "2026-07-03", "刷新推币机", kind="pusher")
    eq(r2["meter"], 2000, "改完倍数核对立刻变（缓存已清）")
    S.api_machine_factor({"machine_id": mid, "factor": 1})


def t_mixed_manual_unit():
    """一家店里可以既有取数机台、也有只抄表的机台（嘻哈卡卡 2026-12-12）。"""
    sid = mk_shop("测试店-混合机台", provider="jingjian")
    S.save_unit({"shop_id": sid, "name": "带卡头机", "kind": "pachinko", "comms": "903301"})
    r2 = S.save_unit({"shop_id": sid, "name": "只抄表机", "kind": "pachinko", "comms": ""})
    eq(bool(r2.get("id")), True, "取数店也能建无卡头机台")
    put_reading(sid, r2["id"], "2026-07-02", p_tokens=100, p_out=50, p_cards=1)
    put_reading(sid, r2["id"], "2026-07-03", p_tokens=200, p_out=50, p_cards=1)
    row, _ = row_of(sid, "2026-07-03", "只抄表机")
    eq(row["status"], "只抄表（无卡头）", "无卡头机台仍标只抄表")


def t_dangling_machine():
    """机台行被删后 units.machine_id 悬空：设置页不再当有效机台，改倍数回 404。"""
    sid = mk_shop("测试店-悬空归属")
    uid = mk_unit(sid, "悬空机", kind="pusher")
    with S.conn() as c:
        c.execute("UPDATE units SET machine_id=999999 WHERE id=?", (uid,))
    rows = S.manage_units(sid)
    eq(rows[0]["machine_id"], None, "悬空的机台号被清掉")
    try:
        S.api_machine_factor({"machine_id": 999999, "factor": 2})
        eq(True, False, "悬空机台不该改得了")
    except S.NotFound:
        pass


# ================================================================= 九、其他
# 二维码出图用例随功能一起下线（2026-12-03 删掉了 qr_label_png），不再有 case


def t_entry_payload():
    sid = mk_shop("测试店-录入")
    uid = mk_unit(sid, "酉弹珠机-001", brand="酉")
    put_reading(sid, uid, "2026-09-01", in_r=10, p_tokens=100)
    e = S.api_entry({"shop_id": [sid], "day": ["2026-09-01"], "kind": ["pachinko"]})
    eq(len(e["rows"]), 1, "录入行数")
    eq(e["rows"][0]["unit_id"], uid, "机台 id")


def t_summary_counts():
    sid = mk_shop("测试店-汇总")
    u1 = mk_unit(sid, "戌弹珠机-001", brand="戌")
    u2 = mk_unit(sid, "戌弹珠机-002", brand="戌")
    u3 = mk_unit(sid, "戌弹珠机-003", brand="戌")
    for i, u in enumerate((u1, u2, u3), 1):
        attach_comm(sid, u, "C90%d" % i)
        card(sid, "2026-10-02", "C90%d" % i, up_native=10)
    for u, v in ((u1, 100), (u2, 200), (u3, 300)):
        put_reading(sid, u, "2026-10-01", in_r=v, p_tokens=1000)
        put_reading(sid, u, "2026-10-02", in_r=v + 10, p_tokens=1100)
    _, d = row_of(sid, "2026-10-02", "戌弹珠机-001")
    eq(d["summary"]["total"], 3, "总台数")
    eq(d["summary"]["ok"], 3, "正常台数")


def t_store_can_edit():
    sid = mk_shop("测试店-可编辑")
    uid = mk_unit(sid, "亥弹珠机-001", brand="亥")
    S.ACTOR.me = {"id": "ST03", "name": "测试店-可编辑", "type": "store", "shop": sid}
    try:
        import datetime as _dt
        today = _dt.date.today().isoformat()
        yday = S.edit_day()
        eq(S.can_edit(today), True, "今天可以填（晚上关店当天填）")
        eq(S.can_edit(yday), True, "昨天可以填")
        eq(S.can_edit("2020-01-01"), False, "前天及更早不能填")
        try:
            S.save_readings(sid, "2020-01-01", [{"unit_id": uid, "in_r": 1}])
            eq(True, False, "门店填老日期应被拒")
        except RuntimeError:
            pass
    finally:
        S.ACTOR.me = None
    eq(S.can_edit("2020-01-01"), True, "总部不受限制")


def t_baodian_routing():
    """宝点门店照样走宝点，不被鲸舰逻辑影响。"""
    calls = []

    class FakeBd:
        def shops(self):
            return [{"shopName": "测试店-宝点取数", "id": "BD-Shop-1"}]

        def fetch_up(self, shop, day, day_to=""):
            calls.append("up")
            return [{"commId": "C800", "actualNativeCoinNum": 100, "actualGiveCoinNum": 20,
                     "giveCoinA": 0, "giveCoinB": 0, "deviceName": "宝点机-001"}]

        def fetch_down(self, shop, day, day_to=""):
            calls.append("blue")
            return [{"commId": "C800", "integralQuantity": 100, "consoleNo": "P1"}]

        def fetch_tickets(self, shop, day, day_to=""):
            calls.append("red")
            return [{"commId": "C800", "amount": 50, "consoleNo": "P1"}]

        def fetch_coins(self, shop, day, day_to=""):
            calls.append("coin")
            return [{"commId": "C800", "amount": 2, "consoleNo": "P1"}]

    orig = S.baodian
    S.baodian = lambda sid="": FakeBd()
    try:
        sid = mk_shop("测试店-宝点取数", provider="baodian")
        S.fetch_day(sid, "2026-07-04")
        eq(calls, ["up", "blue", "red", "coin"], "宝点门店要调上币 + 三路下分")
        with S.conn() as c:
            row = c.execute("SELECT up_native,up_give,down_blue,down_red,down_coin,down_total "
                            "FROM card_daily WHERE shop_id=? AND comm_id='C800'",
                            (sid,)).fetchone()
        eq(row["up_native"], 100, "上币落库")
        eq(row["up_give"], 20, "赠送落库")
        eq(row["down_blue"], 100, "蓝票原始值落库")
        eq(row["down_red"], 50, "红票张数落库")
        eq(row["down_coin"], 2, "币落库")
        eq(row["down_total"], 13, "下分折币 = 100/10 + 50/50 + 2")
    finally:
        S.baodian = orig


def t_recon_asset_mix():
    """推币机三路下分：蓝/10 + 红/50 + 币/1，卡头收币 = 上币 − 合计。"""
    sid = mk_shop("测试店-三资产")
    uid = mk_unit(sid, "凤凰城", "pusher")
    attach_comm(sid, uid, "C960")
    put_reading(sid, uid, "2026-11-23", in_r=0, out_r=0)
    put_reading(sid, uid, "2026-11-24", in_r=100, out_r=0)
    card3(sid, "2026-11-24", "C960", up_native=100, blue=100, red=50, coin=2)
    r = S.recon(sid, "2026-11-24", "pusher")["rows"][0]
    eq(r["down_blue"], 100, "蓝票原始值")
    eq(r["down_red"], 50, "红票张数")
    eq(r["down_coin"], 2, "币")
    eq(r["down"], 13, "下分合计 = 10 + 1 + 2")
    eq(r["head"], 87, "卡头收币 = 100 − 13")
    eq(r["diff"], -13, "误差 = 87 − 100")


def t_summary_error_rows():
    """有误差的行也要算进误差合计；否则汇总恒为 0（2026-12-01 修）。"""
    sid = mk_shop("测试店-误差汇总")
    uid = mk_unit(sid, "凤凰城", "pusher")
    attach_comm(sid, uid, "C970")
    put_reading(sid, uid, "2026-11-23", in_r=0, out_r=0)
    put_reading(sid, uid, "2026-11-24", in_r=218, out_r=0)
    card3(sid, "2026-11-24", "C970", up_native=100)
    d = S.recon(sid, "2026-11-24", "pusher")
    r = d["rows"][0]
    eq(r["status"], "有误差", "100 − 218 = -118，超过容忍线，状态应为有误差")
    eq(r["diff"], -118, "单行误差")
    eq(d["summary"]["diff_ok"], -118, "误差合计要包含有误差行")
    eq(d["summary"]["ok"], 1, "可核对台数要包含有误差行")


def t_conn_closes():
    """with conn() 退出时连接必须真的关闭，否则每请求漏 2~3 个 fd（2026-12-09 stg Errno 24）。"""
    with S.conn() as c:
        c.execute("SELECT 1")
    try:
        c.execute("SELECT 1")
    except Exception as e:                     # sqlite3.ProgrammingError: closed database
        assert "closed" in str(e).lower(), "关掉以后的报错不对：%r" % (e,)
    else:
        raise AssertionError("with conn() 退出后连接还开着")


def t_diff_tolerance():
    """误差 <100 不报「有误差」，≥100 才报（2026-12-09 用户口径）。"""
    sid = mk_shop("测试店-误差容忍")
    uid = mk_unit(sid, "凤凰城", "pusher")
    attach_comm(sid, uid, "C971")
    put_reading(sid, uid, "2026-11-23", in_r=0, out_r=0)
    # 差 99：算正常，但仍计入误差合计
    put_reading(sid, uid, "2026-11-24", in_r=119, out_r=0)
    card3(sid, "2026-11-24", "C971", up_native=100, blue=800)
    d = S.recon(sid, "2026-11-24", "pusher")
    r = d["rows"][0]
    eq(r["diff"], -99, "20 − 119")
    eq(r["status"], "正常", "差 99 在容忍线内，应为正常")
    eq(d["summary"]["diff_ok"], -99, "容忍线内的差仍计入合计")
    eq(d["tol"], 100, "核对接口要下发容忍线")
    # 差正好 100：报有误差
    put_reading(sid, uid, "2026-11-24", in_r=120, out_r=0)
    d2 = S.recon(sid, "2026-11-24", "pusher")
    eq(d2["rows"][0]["diff"], -100, "20 − 120")
    eq(d2["rows"][0]["status"], "有误差", "到 100 就要报")


def t_inactive_unused_hidden():
    """停用且从未填过数的空壳，历史日期也不该再出现在核对页。"""
    sid = mk_shop("测试店-停用空壳")
    uid = mk_unit(sid, "停用弹珠机-001", "pachinko", brand="停", active=0)
    attach_comm(sid, uid, "C980")
    d = S.recon(sid, "2026-11-20", "pachinko")
    eq([r for r in d["rows"] if r["unit_id"] == uid], [], "停用且从未填过的不出现")
    uid2 = mk_unit(sid, "停用弹珠机-002", "pachinko", brand="停", active=0)
    attach_comm(sid, uid2, "C981")
    put_reading(sid, uid2, "2026-11-20", in_r=10, p_tokens=100)
    d2 = S.recon(sid, "2026-11-20", "pachinko")
    assert [r for r in d2["rows"] if r["unit_id"] == uid2], "停用前填过的历史行要保留"


def t_machine_retire_visible():
    """停用整台机：设置列表里还在（active=False），启用后恢复。"""
    sid = mk_shop("测试店-停用机台")
    uid = mk_unit(sid, "凤凰城", "pusher")
    attach_comm(sid, uid, "C990")
    with S.conn() as c:
        cur = c.execute("INSERT INTO machines(shop_id,name,kind,active) VALUES(?,?,?,1)",
                        (sid, "凤凰城", "pusher"))
        mid = cur.lastrowid
        c.execute("UPDATE units SET machine_id=? WHERE id=?", (mid, uid))
    S.retire_machine(sid, mid, True)
    g = [x for x in S.manage_machines(sid) if x["key"] == "凤凰城"][0]
    eq(g["active"], False, "停用后设置列表里还在，只是 active=False")
    with S.conn() as c:
        row = c.execute("SELECT active,to_day FROM units WHERE id=?", (uid,)).fetchone()
    eq(row["active"], 0, "码表位停用")
    assert row["to_day"], "停用要记停用日"
    S.retire_machine(sid, mid, False)
    g2 = [x for x in S.manage_machines(sid) if x["key"] == "凤凰城"][0]
    eq(g2["active"], True, "启用后恢复")
    with S.conn() as c:
        row2 = c.execute("SELECT active,to_day FROM units WHERE id=?", (uid,)).fetchone()
    eq(row2["active"], 1, "码表位启用")
    eq(row2["to_day"], None, "启用要清停用日")


def t_reactivate_clears_to_day():
    """停用后再编辑机台 / 确认清单重新启用，不能留着停用日；填写页和核对页要一致。"""
    sid = mk_shop("测试店-重新启用")
    res = S.save_unit({"shop_id": sid, "name": "凤凰城", "kind": "pusher",
                       "comms": "T9011,T9012"})
    mid = res["machine_id"]
    with S.conn() as c:
        ids = [r["id"] for r in c.execute(
            "SELECT id FROM units WHERE machine_id=? ORDER BY id", (mid,))]
    eq(len(ids), 2, "两个码表位")

    S.retire_machine(sid, mid, True)
    with S.conn() as c:
        rows = c.execute("SELECT active,to_day FROM units WHERE machine_id=?",
                         (mid,)).fetchall()
    assert all(r["active"] == 0 and r["to_day"] for r in rows), "停用后应 active=0 且有停用日"

    # 停用后编辑机台（保存）会重新启用，必须把停用日清掉
    S.save_machine({"shop_id": sid, "ids": ids, "name": "凤凰城", "kind": "pusher",
                    "comms": "T9011,T9012"})
    with S.conn() as c:
        rows = c.execute("SELECT active,to_day FROM units WHERE id IN (?,?)",
                         tuple(ids)).fetchall()
    assert all(r["active"] == 1 and r["to_day"] is None for r in rows), "编辑机台重新启用要清停用日"

    today = S.date.today().isoformat()
    rec = sorted(r["unit_id"] for r in S.recon(sid, today, "pusher")["rows"])
    ent = sorted(r["unit_id"] for r in S.entry_view(sid, today, "pusher")["rows"])
    eq(rec, ent, "核对页与填写页的机台要一致")

    # 确认清单里重新勾上也要清停用日
    S.retire_machine(sid, mid, True)
    S.confirm_units(sid, ids)
    with S.conn() as c:
        rows = c.execute("SELECT active,to_day FROM units WHERE id IN (?,?)",
                         tuple(ids)).fetchall()
    assert all(r["active"] == 1 and r["to_day"] is None for r in rows), "确认清单重新启用要清停用日"

    # 后台同步走的 save_unit 重新启用，同样要清停用日
    S.retire_machine(sid, mid, True)
    S.save_unit({"id": ids[0], "shop_id": sid, "name": "凤凰城", "kind": "pusher",
                 "comms": "T9011,T9012"})
    with S.conn() as c:
        rows = c.execute("SELECT active,to_day FROM units WHERE id IN (?,?)",
                         tuple(ids)).fetchall()
    assert all(r["active"] == 1 and r["to_day"] is None for r in rows), "同步重新启用要清停用日"

    # 老数据自愈：启用中的码表位不该还挂着停用日
    with S.conn() as c:
        c.execute("UPDATE units SET to_day='2026-12-10' WHERE id=?", (ids[0],))
    S.ensure_codes()
    with S.conn() as c:
        row = c.execute("SELECT to_day FROM units WHERE id=?", (ids[0],)).fetchone()
    eq(row["to_day"], None, "启动迁移要清掉启用中的陈旧停用日")


def t_crossday_fetch():
    """跨天修正：四路按窗口重取，只替换当天 card_daily。"""
    sid = mk_shop("测试店-跨天")
    uid = mk_unit(sid, "凤凰城", "pusher")
    attach_comm(sid, uid, "C995")
    put_reading(sid, uid, "2026-11-30", in_r=100, out_r=0)
    with S.conn() as c:
        c.execute("INSERT INTO card_daily(shop_id,day,comm_id,up_native,up_give,up_a,up_b,"
                  "down_qty,down_blue,down_red,down_coin,down_total,fetched_at) "
                  "VALUES(?,?,?,0,0,0,0,0,0,0,0,999,'old')", (sid, "2026-11-30", "C995"))

    class FakeBD:
        def post(self, path, body, shop):
            if "consumption/details" in path:
                return {"listData": [{"commId": "C995", "actualNativeCoinNum": 100,
                                      "actualGiveCoinNum": 20}]}
            if "sport_integral_log" in path:
                return {"listData": [{"commId": "C995", "integralQuantity": 300}]}
            if "payout/tickets/log" in path:
                return {"listData": [{"commId": "C995", "amount": 50}]}
            if "payout/coins/log" in path:
                return {"listData": [{"commId": "C995", "amount": 5}]}
            return {"listData": []}

    old_bd, old_shop = S.baodian, S.shop_of
    S.baodian = lambda sid: FakeBD()
    S.shop_of = lambda d: {"id": "x", "name": "测试"}
    try:
        r = S.fetch_crossday_day(sid, "2026-11-30")
    finally:
        S.baodian, S.shop_of = old_bd, old_shop
    with S.conn() as c:
        row = c.execute("SELECT * FROM card_daily WHERE shop_id=? AND day=? AND comm_id=?",
                        (sid, "2026-11-30", "C995")).fetchone()
    eq(r["rows"], 1, "一个卡头")
    eq(row["up_native"], 100, "上币原生")
    eq(row["up_give"], 20, "上币赠送")
    eq(row["down_blue"], 300, "蓝票")
    eq(row["down_red"], 50, "红票")
    eq(row["down_coin"], 5, "币")
    eq(row["down_total"], 36, "下分 = 30 + 1 + 5")


def t_shiruan_ticks():
    """世软（南昌二）：红票 Tick_Num ÷50 落 card_daily，按机位对 P 位。"""
    import shiruan
    orig = shiruan.day_summary
    shiruan.day_summary = lambda day, sid, **kw: [{
        "machine": "M-SR-1", "coins": 100, "ticks": 500, "count": 3,
        "name": "凤凰城", "base": "", "pos": 1, "sort": "娱乐机"}]
    try:
        sid = mk_shop("测试店-世软", provider="shiruan", jj_shop="0696873")
        S.fetch_shiruan_day(sid, "2026-11-24")
        with S.conn() as c:
            row = c.execute("SELECT up_native,down_red,down_total FROM card_daily "
                            "WHERE shop_id=? AND comm_id='M-SR-1'", (sid,)).fetchone()
        eq(row["up_native"], 100, "投币落上币")
        eq(row["down_red"], 500, "红票原始值")
        eq(row["down_total"], 10, "红票 ÷50")
    finally:
        shiruan.day_summary = orig


def t_recon_range():
    sid = mk_shop("测试店-区间")
    uid = mk_unit(sid, "亥弹珠机-002", brand="亥")
    attach_comm(sid, uid, "C910")
    for d, v in (("2026-11-01", 100), ("2026-11-02", 130), ("2026-11-03", 160)):
        put_reading(sid, uid, d, in_r=v, p_tokens=1000)
        card(sid, d, "C910", up_native=30)
    r = S.api_recon_range({"shop_id": [sid], "kind": ["pachinko"],
                          "from": ["2026-11-01"], "to": ["2026-11-03"]})
    days = sorted({x["day"] for x in r.get("rows", [])})
    eq(days, ["2026-11-01", "2026-11-02", "2026-11-03"], "区间应覆盖 3 天")
    # 导出要跟核对页同列：区间行必须带上玩法字段和珠/卡指标
    row = [x for x in r["rows"] if x["day"] == "2026-11-02"][0]
    eq(row["kind"], "pachinko", "区间行带机型")
    assert row["fields"], "区间行要带玩法字段"
    assert row["p"] is not None, "区间行要带珠/卡指标"
    eq(row["p"]["tokens"], 0, "投珠两天一样 → 增量 0")
    eq(row["status"], "正常", "有卡头有读数 → 正常")


def t_week_fill():
    """隔一周才填一次：宝点侧按整段累加，码表侧照旧取上次读数到今天。"""
    sid = mk_shop("测试店-周填")
    uid = mk_unit(sid, "周弹珠机-001", brand="周")
    attach_comm(sid, uid, "C930")
    put_reading(sid, uid, "2026-11-01", in_r=100, p_tokens=1000)
    # 窗口 11-02 ~ 11-08 每天都有流水：上币 10、下分 10（单位 0.1 币）
    for i in range(2, 9):
        d = "2026-11-%02d" % i
        card(sid, d, "C930", up_native=10, down=10)
        S.card_fetch_set(sid, d, 1, 1)
    put_reading(sid, uid, "2026-11-08", in_r=170, p_tokens=1000)
    r, _ = row_of(sid, "2026-11-08", "周弹珠机-001")
    eq(r["win_days"], 7, "窗口应覆盖 7 天")
    eq(r["win_from"], "2026-11-02", "窗口从上次填的次日算起")
    eq(r["up"], 70, "7 天上币累加")
    eq(r["down"], 7, "7 天下分累加后 ÷10")
    eq(r["meter_in"], 70, "码表增量照旧是差值")
    eq(r["head"], 70, "弹珠机卡头投币 = 上币（不扣下分）")
    eq(r["status"], "正常", "区间取齐 → 正常")


def t_week_missing():
    """窗口里有一天没取到数：不给数、状态点出来，别拿半截数比。"""
    sid = mk_shop("测试店-周填缺数")
    uid = mk_unit(sid, "缺弹珠机-001", brand="缺")
    attach_comm(sid, uid, "C940")
    put_reading(sid, uid, "2026-10-01", in_r=100)
    for i in range(2, 8):
        d = "2026-10-%02d" % i
        card(sid, d, "C940", up_native=10)
        if i != 4:
            S.card_fetch_set(sid, d, 1, 1)
    put_reading(sid, uid, "2026-10-07", in_r=170)
    r, _ = row_of(sid, "2026-10-07", "缺弹珠机-001")
    eq(r["win_days"], 6, "窗口 10-02 ~ 10-07 共 6 天")
    eq(r["win_missing"], 1, "缺一天")
    eq(r["up"], None, "缺数时不给上币")
    eq(r["head"], None, "缺数时不给卡头投币")
    assert r["status"].startswith("窗口内有"), "状态要报缺数，实际 %r" % r["status"]


def t_week_legacy_single_day():
    """没有 win_from 的旧数据：保持原来的单日口径，历史结果不变。"""
    sid = mk_shop("测试店-旧数据")
    uid = mk_unit(sid, "旧弹珠机-001", brand="旧")
    attach_comm(sid, uid, "C950")
    with S.conn() as c:
        for d, v in (("2026-08-01", 100), ("2026-08-08", 170)):
            c.execute("INSERT INTO readings(shop_id,unit_id,day,in_r,updated_at) "
                      "VALUES(?,?,?,?,?)", (sid, uid, d, v, S.now()))
    card(sid, "2026-08-08", "C950", up_native=40)
    r, _ = row_of(sid, "2026-08-08", "旧弹珠机-001")
    eq(r["win_days"], 1, "没 win_from → 单日口径")
    eq(r["up"], 40, "只用当天上币")
    eq(r["meter_in"], 70, "码表仍是跨天差值")


def t_fetch_window_days():
    """日填：只补「上次填的次日 ~ 今天」；取过的日子不重复拉。"""
    sid = mk_shop("测试店-窗口补数")
    uid = mk_unit(sid, "窗弹珠机-001", brand="窗")
    attach_comm(sid, uid, "C960")
    put_reading(sid, uid, "2026-09-07", in_r=10)
    put_reading(sid, uid, "2026-09-08", in_r=80)
    seen = []

    def fake_fetch(shop_id, day, day_to=""):
        seen.append(day_to or day)
        S.card_fetch_set(shop_id, day_to or day, 1, 1)
        return {"up_rows": 1, "down_rows": 0,
                "_up": [{"commId": "C960", "actualNativeCoinNum": 10, "deviceName": "窗机"}],
                "_down": []}

    orig = S.fetch_day
    S.fetch_day = fake_fetch
    try:
        r = S.fetch_window(sid, "2026-09-08")
        eq(seen, ["2026-09-07", "2026-09-08"], "当天 + 自愈上次首填那天")
        eq(r["days"], 1, "单日窗口")
        seen.clear()
        r2 = S.fetch_window(sid, "2026-09-08")
        eq(seen, [], "取过的日子不再拉")
        eq(r2["skipped"], 2, "第二次全跳过")
        # 40 天没填：超过上限直接拒，别在提交里憋着
        put_reading(sid, uid, "2026-10-20", in_r=200)
        try:
            S.fetch_window(sid, "2026-10-20")
        except RuntimeError as e:
            assert "上限" in str(e), "超上限要提示，实际 %r" % str(e)
        else:
            raise AssertionError("40 天窗口应该被拒")
    finally:
        S.fetch_day = orig


def t_range_replaces_days():
    """按区间取时，窗口里原来的逐日行要清掉，否则合计算两遍。"""
    import types
    fake = types.ModuleType("jingjian")
    fake.DEFAULT_BASE = "http://fake"
    fake.day_consoles = lambda base, shop, day, chain="", day_to="": [
        {"machine": "区弹珠机-001", "pos": 1, "console_id": "c1", "coins": 900,
         "count": 9, "out_coins": 0, "winning": 0},
    ]
    sys.modules["jingjian"] = fake
    try:
        sid = mk_shop("测试店-区间覆盖", provider="jingjian", jj_base="http://fake", jj_shop="23738")
        with S.conn() as c:
            for d in ("2026-11-30", "2026-12-01", "2026-12-02"):
                c.execute("INSERT OR REPLACE INTO machine_daily(shop_id,day,machine_name,coins,"
                          "play_count,fetched_at) VALUES(?,?,?,?,?,?)",
                          (sid, d, "区弹珠机-001", 100, 1, S.now()))
        S.fetch_day(sid, "2026-11-30", "2026-12-02")
        with S.conn() as c:
            got = [dict(x) for x in c.execute(
                "SELECT day, coins FROM machine_daily WHERE shop_id=? ORDER BY day", (sid,))]
        eq([x["day"] for x in got], ["2026-12-02"], "只留最后一天一行")
        eq(got[0]["coins"], 900, "落的是整段合计")
    finally:
        sys.modules.pop("jingjian", None)

    class FakeBd:
        def shops(self):
            return [{"shopName": "测试店-区间覆盖-宝点", "id": "BD-9001"}]

        def fetch_up(self, shop, day, day_to=""):
            return [{"commId": "C900", "actualNativeCoinNum": 700, "giveCoinA": 0,
                     "giveCoinB": 0, "deviceName": "宝点机"}]

        def fetch_down(self, shop, day, day_to=""):
            return []

        def fetch_tickets(self, shop, day, day_to=""):
            return []

        def fetch_coins(self, shop, day, day_to=""):
            return []

    orig = S.baodian
    S.baodian = lambda sid="": FakeBd()
    try:
        sid = mk_shop("测试店-区间覆盖-宝点", provider="baodian")
        with S.conn() as c:
            for d in ("2026-11-30", "2026-12-01", "2026-12-02"):
                c.execute("INSERT OR REPLACE INTO card_daily(shop_id,day,comm_id,up_native,up_give,"
                          "up_a,up_b,down_qty,fetched_at) VALUES(?,?,?,?,0,0,0,0,?)",
                          (sid, d, "C900", 100, S.now()))
        S.fetch_day(sid, "2026-11-30", "2026-12-02")
        with S.conn() as c:
            got = [dict(x) for x in c.execute(
                "SELECT day, up_native FROM card_daily WHERE shop_id=? ORDER BY day", (sid,))]
        eq([x["day"] for x in got], ["2026-12-02"], "宝点也只留最后一天")
        eq(got[0]["up_native"], 700, "宝点落整段合计")
    finally:
        S.baodian = orig


def t_crossday_weekly_blocked():
    """周填的日子不给点跨天修正：卡头是整段合计，单天重取会算两遍。"""
    sid = mk_shop("测试店-跨天周填")
    uid = mk_unit(sid, "跨弹珠机-001", brand="跨")
    put_reading(sid, uid, "2026-09-01", in_r=10)
    put_reading(sid, uid, "2026-09-08", in_r=80)
    eq(S.recon(sid, "2026-09-08")["crossday_ok"], False, "周填窗口不能单天重取")
    assert S.in_multi_window(sid, "2026-09-03"), "窗口中间那天也算被并进去"

    daily = mk_shop("测试店-跨天日填")
    u2 = mk_unit(daily, "跨弹珠机-002", brand="跨")
    put_reading(daily, u2, "2026-09-07", in_r=10)
    put_reading(daily, u2, "2026-09-08", in_r=80)
    eq(S.recon(daily, "2026-09-08")["crossday_ok"], True, "日填照旧能修正")


def t_fetch_window_range():
    """一周填一次：整段一次取合计，只落最后一天，不逐天写库。"""
    sid = mk_shop("测试店-周填区间")
    uid = mk_unit(sid, "周弹珠机-001", brand="周")
    attach_comm(sid, uid, "C980")
    put_reading(sid, uid, "2026-09-01", in_r=10)
    put_reading(sid, uid, "2026-09-08", in_r=80)
    calls = []

    def fake_fetch(shop_id, day, day_to=""):
        calls.append((day, day_to or day))
        S.card_fetch_set(shop_id, day_to or day, 1, 1)
        return {"up_rows": 1, "down_rows": 0, "_up": [], "_down": []}

    orig = S.fetch_day
    S.fetch_day = fake_fetch
    try:
        r = S.fetch_window(sid, "2026-09-08")
        eq(calls, [("2026-09-02", "2026-09-08")], "整段一次取，不逐天")
        eq(r["days"], 7, "窗口 7 天")
        eq(r.get("range"), True, "走区间口径")
        with S.conn() as c:
            got = [x["day"] for x in c.execute(
                "SELECT day FROM card_fetch WHERE shop_id=? AND ok=1 ORDER BY day", (sid,))]
        eq(got, ["2026-09-%02d" % i for i in range(2, 9)], "窗口里每天都算取过")
        calls.clear()
        r2 = S.fetch_window(sid, "2026-09-08")
        eq(calls, [], "同一窗口不再取")
        eq(r2["fetched"], 0, "第二次全跳过")
    finally:
        S.fetch_day = orig


def t_week_base_snapshot():
    """窗口中间后补一条读数：后面那行从补的那天次日算起，不再重复算。"""
    sid = mk_shop("测试店-窗口基准")
    uid = mk_unit(sid, "基弹珠机-001", brand="基")
    attach_comm(sid, uid, "C970")
    put_reading(sid, uid, "2026-12-01", in_r=100)
    put_reading(sid, uid, "2026-12-08", in_r=170)
    for i in range(2, 9):
        d = "2026-12-%02d" % i
        card(sid, d, "C970", up_native=10)
        S.card_fetch_set(sid, d, 1, 1)
    # 总部事后往窗口中间补了一条（12-02~12-04 共 30，所以补 130）
    with S.conn() as c:
        c.execute("DELETE FROM readings WHERE shop_id=? AND unit_id=? AND day='2026-12-04'",
                  (sid, uid))
    put_reading(sid, uid, "2026-12-04", in_r=130)
    r, _ = row_of(sid, "2026-12-08", "基弹珠机-001")
    eq(r["win_from"], "2026-12-05", "补了 12-04，这行就从 12-05 算起")
    eq(r["win_days"], 4, "12-05 ~ 12-08 共 4 天")
    eq(r["meter_in"], 40, "基准是补进来的 12-04 那条 130")
    eq(r["up"], 40, "只算 12-05 ~ 12-08 的上币")
    eq(r["diff"], 0, "两边对得上")
    # 补进来的那天自己也只算 12-02~12-04，两天口径不重叠
    r4, _ = row_of(sid, "2026-12-04", "基弹珠机-001")
    eq(r4["meter_in"], 30, "12-04 减 12-01 的 100")
    eq(r4["up"], 30, "12-02 ~ 12-04 的上币")
    eq(r4["diff"], 0, "补的那天也对得上")


def t_backfill_no_double():
    """补填中间那天后，后面那天只算自己（萍乡 12-01 的坑：11-30 被算两遍）。"""
    sid = mk_shop("测试店-补填")
    uid = mk_unit(sid, "补推币机-001", kind="pusher")
    attach_comm(sid, uid, "C990")
    for d, up in (("2026-11-29", 30), ("2026-11-30", 30), ("2026-12-01", 40)):
        card(sid, d, "C990", up_native=up)
        S.card_fetch_set(sid, d, 1, 1)
    # 顺序照萍乡来：11-29 先填（而且抄成了 11-30 的值），12-01 接着填，11-30 第二天才补
    put_reading(sid, uid, "2026-11-29", in_r=130, out_r=0)
    put_reading(sid, uid, "2026-12-01", in_r=170, out_r=0)
    r0, _ = row_of(sid, "2026-12-01", "补推币机-001", kind="pusher")
    eq(r0["win_days"], 2, "补填前：窗口跨 11-30 ~ 12-01")
    eq(r0["meter_in"], 40, "补填前：基数还是被抄错的 11-29")
    eq(r0["diff"], 30, "补填前：11-30 那天被算成误差")
    put_reading(sid, uid, "2026-11-30", in_r=130, out_r=0)
    r, _ = row_of(sid, "2026-12-01", "补推币机-001", kind="pusher")
    eq(r["win_from"], "2026-12-01", "补填后：窗口缩到当天")
    eq(r["win_days"], 1, "不能再把 11-30 算一遍")
    eq(r["up"], 40, "只算 12-01 的上币")
    eq(r["meter_in"], 40, "减的是 11-30 的 130")
    eq(r["diff"], 0, "两边对得上")
    # 11-30 自己那行也只算一天，不跨到 11-29
    r30, _ = row_of(sid, "2026-11-30", "补推币机-001", kind="pusher")
    eq(r30["win_days"], 1, "11-30 只算自己")
    eq(r30["up"], 30, "11-30 当天的上币")


def t_unfilled_meta():
    """没填的机台带上「上次哪天填的」，汇总里也数得出来——混周期显示要用。"""
    sid = mk_shop("测试店-未填标记")
    u1 = mk_unit(sid, "填弹珠机-001", brand="填")
    u2 = mk_unit(sid, "没弹珠机-001", brand="没")
    attach_comm(sid, u1, "C980")
    attach_comm(sid, u2, "C981")
    put_reading(sid, u1, "2026-10-01", in_r=100)
    put_reading(sid, u1, "2026-10-02", in_r=150)
    card(sid, "2026-10-02", "C980", up_native=50)
    d = S.recon(sid, "2026-10-03", "pachinko")
    eq(d["summary"]["unfilled"], 2, "两天后都没填 → 2 台未填")
    r1 = [r for r in d["rows"] if r["name"] == "填弹珠机-001"][0]
    eq(r1["last_fill"], "2026-10-02", "上次填 10-02")
    eq(r1["last_days"], 1, "隔 1 天")
    r2 = [r for r in d["rows"] if r["name"] == "没弹珠机-001"][0]
    eq(r2["last_fill"], None, "没填过就没有上次")


# ============================================== 宝点接口：空响应要重试，报错要人话
class _FakeResp:
    def __init__(self, content, status=200, ctype="application/json"):
        self.content = content
        self.status_code = status
        self.headers = {"Content-Type": ctype}

    def json(self):
        return json.loads(self.content.decode("utf-8"))


def _with_fake_bd(seq, fn, calls=None):
    """把 requests.Session.post 换成按 seq 依次返回的假实现。

    calls 传一个 dict 就能在异常之后仍读到调用次数。
    """
    import requests
    calls = calls if calls is not None else {}
    calls["n"] = 0

    def fake(self, url, **kw):
        i = calls["n"]
        calls["n"] += 1
        item = seq[min(i, len(seq) - 1)]
        if isinstance(item, Exception):
            raise item
        return item

    orig = requests.Session.post
    requests.Session.post = fake
    try:
        return fn()
    finally:
        requests.Session.post = orig


def t_bd_post_retry():
    """空体/网关页重试两次；一直不通要给人话，不是 Python 异常。"""
    import requests
    bd = object.__new__(S.Baodian)
    bd.d = {"token": "t"}
    shop = {"id": "s1", "customerId": "c1"}

    def once():
        return bd.post("/x/coinoutplay/list", {}, shop)

    calls = {}
    out = _with_fake_bd([_FakeResp(b""), _FakeResp(b'{"listData":[1]}')], once, calls)
    eq(calls["n"], 2, "空体一次后重试成功")
    eq(out["listData"], [1], "拿到重试后的数据")

    def always_empty():
        return bd.post("/x/coinoutplay/list", {}, shop)

    err = ""
    try:
        _with_fake_bd([_FakeResp(b"")], always_empty)
    except Exception as e:
        err = str(e)
    assert "暂时不可用" in err, "空响应要报人话，实际：%r" % err
    assert "Expecting value" not in err, "不能再把 JSON 解析异常甩出来"

    def timeout_then_ok():
        return bd.post("/x/coinoutplay/list", {}, shop)

    calls2 = {}
    out2 = _with_fake_bd([requests.exceptions.ReadTimeout("t"),
                          _FakeResp(b'{"listData":[]}')], timeout_then_ok, calls2)
    eq(calls2["n"], 2, "超时一次后重试成功")
    eq(out2["listData"], [], "重试拿到空列表")


def t_bd_post_auth():
    """401/403 不重试，直接提示重新登录。"""
    bd = object.__new__(S.Baodian)
    bd.d = {"token": "t"}
    shop = {"id": "s1", "customerId": "c1"}

    def boom():
        return bd.post("/x/coinoutplay/list", {}, shop)

    err = ""
    calls = {}
    try:
        _with_fake_bd([_FakeResp(b"", 401)], boom, calls)
    except Exception as e:
        err = str(e)
    eq(calls["n"], 1, "401 不重试")
    assert "登录态失效" in err, "401 要给登录提示，实际：%r" % err


def t_fetch_fail_status():
    """取数失败要和「机器没玩」分开：一个红的一个灰的。"""
    sid = mk_shop("测试店-取数失败")
    uid = mk_unit(sid, "取数失败机", "pusher")
    attach_comm(sid, uid, "C9901")
    put_reading(sid, uid, "2026-10-10", in_r=100, out_r=0)
    put_reading(sid, uid, "2026-10-11", in_r=150, out_r=0)
    put_reading(sid, uid, "2026-10-12", in_r=190, out_r=0)

    S.card_fetch_set(sid, "2026-10-11", 0, 0, "Expecting value")
    d = S.recon(sid, "2026-10-11", None)
    r0 = [x for x in d["rows"] if x["unit_id"] == uid][0]
    eq(r0["status"], "卡头取数失败", "取数失败的日子单独报")
    eq(d["summary"]["fetch_failed"], 1, "summary 要数得出来没取到的台数")

    S.card_fetch_set(sid, "2026-10-12", 1, 0, "")
    d2 = S.recon(sid, "2026-10-12", None)
    r1 = [x for x in d2["rows"] if x["unit_id"] == uid][0]
    eq(r1["status"], "卡头窗口内没有数据", "拉过但没数仍是灰的")
    eq(d2["summary"]["fetch_failed"], 0, "没失败就别报")


def t_bd_err_log():
    """失败日志：一行一条，记状态码和返回体开头，不记令牌。"""
    p = S.BD_ERR_LOG
    if os.path.exists(p):
        os.remove(p)
    S._bd_log({"ts": "2026-12-05 22:51:04", "shop": "测试店", "ep": "coinoutplay/list",
               "try": 1, "status": 502, "ms": 812, "bytes": 166,
               "ctype": "text/html", "head": "<html>502 Bad Gateway</html>", "err": ""})
    S._bd_log({"ts": "2026-12-05 22:51:06", "shop": "测试店", "ep": "coinoutplay/list",
               "try": 2, "status": 200, "ms": 90021, "bytes": 0,
               "ctype": "", "head": "", "err": "空响应"})
    lines = [ln for ln in open(p, encoding="utf-8").read().splitlines() if ln.strip()]
    eq(len(lines), 2, "一次失败一行")
    rec = json.loads(lines[0])
    eq(rec["status"], 502, "要记 HTTP 状态码")
    eq(rec["bytes"], 166, "要记返回字节数")
    assert "token" not in json.dumps(rec).lower(), "不能记令牌"
    assert "sign" not in json.dumps(rec).lower(), "不能记签名"


def t_bd_cache_reload():
    """盘上登录态换了（定时续期）→ 缓存里的令牌作废，要重建，不能一直 401。"""
    made = {"n": 0}

    class Fake:
        d = {"token": "t"}

        def __init__(self, shop_id=""):
            made["n"] += 1
            self.n = made["n"]
            self.token = "t%d" % self.n

    orig_cls, orig_stamp = S.Baodian, S._bd_sess_stamp
    stamp = [["m", 1]]
    S.Baodian = Fake
    S._bd_sess_stamp = lambda p: stamp[0]
    S._BD_BY_SHOP.clear()
    S._BD_STAMP.clear()
    try:
        b1 = S.baodian("sh-x")
        b2 = S.baodian("sh-x")
        assert b1 is b2, "盘上没换就复用同一个实例"
        stamp[0] = ["m", 2]                 # 续期了
        b3 = S.baodian("sh-x")
        assert b3 is not b1, "盘上换了令牌要重建实例"
        eq(made["n"], 2, "只重建一次")
    finally:
        S.Baodian = orig_cls
        S._bd_sess_stamp = orig_stamp
        S._BD_BY_SHOP.clear()
        S._BD_STAMP.clear()


def t_login_v2():
    """宝点登录要走 v2 验证码：提交 captchaId，绝不能再带 codeid。"""
    import base64 as _b64

    import baodian_login as BL

    gif = _b64.b64encode(b"GIF89a").decode()
    calls = []

    def fake_post(path, body, *a, **kw):
        calls.append((path, dict(body or {})))
        if path.endswith("/captcha/v2"):
            return 200, {"success": True,
                         "data": {"captchaId": "a" * 64,
                                  "image": "data:image/gif;base64," + gif,
                                  "expiresIn": 120}}
        if path.endswith("/login/pwd"):
            ok = "captchaId" in body and "codeid" not in body
            return 200, {"success": ok, "data": {"token": {"accessToken": "a.b.c"}}}
        return 200, {}

    orig_post, orig_ocr = BL._post, BL._recognize_gif
    BL._post = fake_post
    BL._recognize_gif = lambda raw: ("abcd", {"abcd": 6})
    try:
        res = BL.http_login(cfg={"baodian": {"username": "u", "password": "p"}},
                            retries=2, want_shops=False)
        eq(res["token"], "a.b.c", "要拿到 token")
        paths = [c[0] for c in calls]
        assert any(p.endswith("/captcha/v2") for p in paths), "要走 v2 取验证码"
        assert not any(p.endswith("/login/captcha") for p in paths), "不能再打旧 v1 接口"
        pwd = [c[1] for c in calls if c[0].endswith("/login/pwd")][0]
        eq(pwd.get("captchaId"), "a" * 64, "登录要带 captchaId")
        assert "codeid" not in pwd, "不能再带 codeid"
    finally:
        BL._post, BL._recognize_gif = orig_post, orig_ocr


def t_login_jj_manager():
    """鲸舰走新登录接口：manager/login/account（不要验证码）→ switch/shop 换门店 token。"""
    import jingjian as JJ

    calls = []

    def fake_plain(base, path, body, timeout=25):
        calls.append(("plain", path, dict(body)))
        return {"success": True, "code": 0,
                "data": {"token": "acct.tok.en", "shopId": 23549}}

    def fake_request(base, method, path_qs, body=None, token=""):
        calls.append(("signed", path_qs, dict(body or {})))
        if path_qs.endswith("/basic/manager/login/switch/shop"):
            return {"success": True, "code": 0, "data": {"token": "shop.tok.en"}}
        return {"success": False, "msg": "未预期的接口 " + path_qs}

    orig = (JJ._request, JJ._plain_post, JJ._login_hosts, JJ._creds, JJ._save)
    JJ._request, JJ._plain_post = fake_request, fake_plain
    JJ._login_hosts = lambda sid, base: ["http://shop.local"]
    JJ._creds = lambda: ("u", "p")
    JJ._save = lambda d: None
    try:
        tok = JJ.login_shop("23738", "11141", "http://shop.local")
        eq(tok, "shop.tok.en", "要换到门店 token")
        plain = [c for c in calls if c[0] == "plain"][0]
        assert plain[1].endswith("/basic/manager/login/account"), "先走新登录接口"
        eq(set(plain[2]), {"userName", "password"}, "新接口只带账密，不带验证码/deviceId")
        sw = [c for c in calls if c[0] == "signed"][0]
        eq(sw[2].get("shopId"), 23738, "选门店要带目标门店号")
    finally:
        (JJ._request, JJ._plain_post, JJ._login_hosts, JJ._creds, JJ._save) = orig


def t_login_jj_captcha():
    """新接口要是也要验证码：退回旧接口，候选先用 check 验，验中才登录。"""
    import jingjian as JJ

    caps, logins, checks = [], [], []
    ocr = [["aaaa"], ["3g2a"]]        # 第一张图候选全错，第二张认出对的

    def fake_plain(base, path, body, timeout=25):
        if "manager/login/account" in path:
            return {"success": False, "code": 88, "msg": "请输入安全图形验证码"}
        return {"success": False, "msg": "未预期的接口 " + path}

    def fake_safetycode(base=""):
        caps.append(1)
        return "uid-%d" % len(caps), b"GIF89a"

    def fake_ocr(raw):
        return ocr.pop(0) if ocr else []

    def fake_check(uid, code, base=""):
        checks.append((uid, code))
        return code == "3g2a"

    def fake_request(base, method, path_qs, body=None, token=""):
        if path_qs.endswith("/basic/login/account"):
            logins.append(dict(body or {}))
            ok = body.get("safetyCode") == "3g2a" and body.get("uid") == "uid-2"
            return {"success": ok, "msg": "" if ok else "安全图形验证码输入错误",
                    "data": {"token": "acct.tok.en"}}
        if path_qs.endswith("/basic/login/switch/chain"):
            return {"success": True, "data": {"token": "acct.tok.en"}}
        if path_qs.endswith("/basic/login/shop"):
            return {"success": True, "data": {"authCode": "A1", "url": "http://shop.local"}}
        if path_qs.endswith("/basic/manager/login/authcode"):
            return {"success": True, "data": {"token": "shop.tok.en"}}
        return {"success": False, "msg": "未预期的接口 " + path_qs}

    orig = (JJ._request, JJ._plain_post, JJ._login_hosts, JJ.safetycode,
            JJ.ocr_candidates, JJ.validate_safetycode, JJ._creds, JJ._save)
    JJ._request, JJ._plain_post = fake_request, fake_plain
    JJ._login_hosts = lambda sid, base: ["http://shop.local"]
    JJ.safetycode, JJ.ocr_candidates = fake_safetycode, fake_ocr
    JJ.validate_safetycode = fake_check
    JJ._creds = lambda: ("u", "p")
    JJ._save = lambda d: None
    try:
        tok = JJ.login_shop("23738", "11141", "http://shop.local")
        eq(tok, "shop.tok.en", "要换到门店 token")
        eq(len(caps), 2, "候选全对不上要换一张验证码，不能拿它去撞登录")
        eq(len(logins), 1, "只有验中的那张才提交登录")
        eq(logins[0].get("safetyCode"), "3g2a", "登录要带验中的 safetyCode")
        eq(logins[0].get("uid"), "uid-2", "uid 要跟这张验证码配对")
        assert ("uid-1", "aaaa") in checks, "先验候选再登录"
    finally:
        (JJ._request, JJ._plain_post, JJ._login_hosts, JJ.safetycode,
         JJ.ocr_candidates, JJ.validate_safetycode, JJ._creds, JJ._save) = orig


CASES = [
    ("门店编号与机台编码自动分配", t_shops),
    ("加机台后老 P 位不变", t_pos_stable),
    ("同机型 P 位连续", t_brand_grouping),
    ("新卡头当天生效", t_comm_new_same_day),
    ("卡头搬迁次日起效", t_comm_move_next_day),
    ("历史那天用当时归属", t_comm_history_backfill),
    ("首次填：状态第一次填", t_first_fill),
    ("正常两天：增量正确", t_normal_delta),
    ("读数倒退要报出来", t_backwards),
    ("只抄珠卡也能算增量（回归）", t_bead_only_delta),
    ("缺字段只影响该字段", t_partial_field),
    ("归零当天按读数本身算", t_reset),
    ("机台上机日之前不出现", t_unit_from_day),
    ("停用当天在、次日起不在", t_unit_retire),
    ("停用当天没填数就不占位", t_unit_retired_today_hidden),
    ("拆分后核对按卡头分开", t_split_owner),
    ("合并后核对并成一台", t_merge_owner),
    ("合并后历史归属跟着搬", t_merge_keeps_history),
    ("共用码表基准取整台机", t_shared_reading_family),
    ("四字段玩法算中奖出珠", t_four_fields_win),
    ("三字段玩法：总出珠就是中奖", t_three_fields_no_win),
    ("没配一币几珠按 1 算", t_per_coin_default_one),
    ("投币没抄则中奖留空", t_coin_field_but_missing_reading),
    ("改一币几珠不影响历史", t_snapshot_per_coin),
    ("只计中奖的机器中奖=总出珠", t_out_only_win),
    ("出卡率与成本率", t_card_and_cost_rate),
    ("两率缺值留空", t_rate_blank_when_missing),
    ("纯手工门店不取数", t_manual_skip),
    ("鲸舰取数落机台日汇总", t_jingjian_fetch),
    ("鲸舰按机台名对上上币", t_jingjian_match),
    ("店长只能碰自己店", t_store_isolation),
    ("同号卡头不被别家店抢走", t_comm_not_stolen),
    ("店长不能改取数方式", t_store_cannot_set_provider),
    ("门店能改自己店的码表倍数", t_store_can_set_factor),
    ("悬空机台归属不当有效机台", t_dangling_machine),
    ("改倍数核对页立刻变", t_factor_refresh_recon),
    ("一店兼容取数机与只抄表机", t_mixed_manual_unit),
    ("取数方式非法值被拒", t_provider_validation),
    ("录入接口返回机台行", t_entry_payload),
    ("核对汇总台数正确", t_summary_counts),
    ("门店可填今天和昨天", t_store_can_edit),
    ("宝点门店仍走宝点", t_baodian_routing),
    ("推币机三路下分折币", t_recon_asset_mix),
    ("有误差也进误差合计", t_summary_error_rows),
    ("误差 100 以内不报", t_diff_tolerance),
    ("连接用完就关", t_conn_closes),
    ("停用空壳不再出现", t_inactive_unused_hidden),
    ("停用机台仍在设置里", t_machine_retire_visible),
    ("重新启用清掉停用日", t_reactivate_clears_to_day),
    ("跨天修正四路重取", t_crossday_fetch),
    ("世软红票 ÷50 落库", t_shiruan_ticks),
    ("区间核对覆盖每一天", t_recon_range),
    ("周填：整段上币累加", t_week_fill),
    ("周填：缺数不给半截数", t_week_missing),
    ("旧数据保持单日口径", t_week_legacy_single_day),
    ("提交只补上次填到今天", t_fetch_window_days),
    ("周填：一次取整段", t_fetch_window_range),
    ("周填：不许单天重取", t_crossday_weekly_blocked),
    ("区间取数覆盖旧逐日行", t_range_replaces_days),
    ("窗口里补数缩到补的那天", t_week_base_snapshot),
    ("补填中间天后不双算", t_backfill_no_double),
    ("未填机台带上次填报", t_unfilled_meta),
    ("宝点空响应要重试且报人话", t_bd_post_retry),
    ("宝点 401 不重试、提示重登", t_bd_post_auth),
    ("取数失败单独报状态", t_fetch_fail_status),
    ("取数失败日志一行一条", t_bd_err_log),
    ("登录态续期后缓存要重建", t_bd_cache_reload),
    ("宝点登录走 v2 验证码", t_login_v2),
    ("鲸舰走新登录接口", t_login_jj_manager),
    ("鲸舰登录过图形验证码", t_login_jj_captcha),
]


def main():
    print("临时库:", S.DB)
    for name, fn in CASES:
        with Case(name):
            fn()
    passed = sum(1 for _, st, _ in RESULTS if st == "PASS")
    skipped = sum(1 for _, st, _ in RESULTS if st == "SKIP")
    failed = [(n, m) for n, st, m in RESULTS if st == "FAIL"]
    print("\n" + "=" * 60)
    print("通过 %d / %d（跳过 %d）" % (passed, len(RESULTS), skipped))
    if failed:
        print("\n失败明细:")
        for n, m in failed:
            print("  -", n, "|", m)
    print("=" * 60)
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
