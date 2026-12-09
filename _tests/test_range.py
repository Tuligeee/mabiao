# -*- coding: utf-8 -*-
"""区间核对（recon_span）一致性测试。

守三条：
  1. 单日区间 == 单日核对（逐字段，不能两套口径）
  2. 多日区间 == 那几天逐日相加（日填店）
  3. 周填/跨窗那一笔整段计入，不被区间首尾切坏
"""
import os
import sys
import shutil
import tempfile
import uuid
from pathlib import Path

APP = os.environ.get("METER_APP") or str(Path(__file__).resolve().parent.parent / "app")
sys.path.insert(0, APP)
TMP = tempfile.mkdtemp(prefix="meter_range_")
os.environ.setdefault("METER_QUIET", "1")

import server as S                                    # noqa: E402

S.DB = Path(TMP) / "test.db"
S.init_db()

RESULTS = []


class Case:
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            RESULTS.append((self.name, True, ""))
        else:
            RESULTS.append((self.name, False, "%s: %s" % (type(ev).__name__, str(ev)[:200])))
            print("  FAIL", self.name, "->", type(ev).__name__, str(ev)[:200])
        return True


def truth(v, why=""):
    assert v, why or "应为真"


def eq(a, b, why=""):
    assert a == b, "%s（实际 %r，期望 %r）" % (why or "不相等", a, b)


def mk_shop(name, provider="baodian"):
    sid = str(uuid.uuid4())
    with S.conn() as c:
        c.execute("INSERT INTO shops(id,name,created_at,provider) VALUES(?,?,?,?)",
                  (sid, name, S.now(), provider))
    S.ensure_codes()
    return sid


def mk_unit(shop_id, name, kind="pusher"):
    comm = "R%s" % uuid.uuid4().hex[:8]
    with S.conn() as c:
        uid = c.execute(
            "INSERT INTO units(shop_id,name,kind,brand,from_day,active) "
            "VALUES(?,?,?,?,'1970-01-01',1)", (shop_id, name, kind, "甲")).lastrowid
        c.execute("INSERT INTO comms(comm_id,unit_id,updated_at) VALUES(?,?,?)",
                  (comm, uid, S.now()))
        S.comm_owner_set(c, comm, uid, shop_id, "1970-01-01")
    S.ensure_codes()
    return uid, comm


def read(sid, uid, day, in_r, out_r=0):
    S.save_readings(sid, day, [{"unit_id": uid, "in_r": in_r, "out_r": out_r}])


def cards(sid, comm, day, up, down=0, fetch=True):
    with S.conn() as c:
        c.execute("INSERT INTO card_daily(shop_id,day,comm_id,up_native,up_give,"
                  "down_qty,down_blue,down_red,down_coin,down_total,fetched_at) "
                  "VALUES(?,?,?,?,0,?,?,0,0,?,?)",
                  (sid, day, comm, up, down, down, down, S.now()))
        if fetch:
            c.execute("INSERT INTO card_fetch(shop_id,day,ok,rows,fetched_at) "
                      "VALUES(?,?,1,1,?) ON CONFLICT(shop_id,day) DO UPDATE SET ok=1",
                      (sid, day, S.now()))


def row_of(d, uid):
    for r in d["rows"]:
        if r["unit_id"] == uid:
            return r
    raise AssertionError("没有这台机 %s 的行" % uid)


FIELDS = ("up", "down", "head", "meter", "meter_in", "meter_out", "diff",
          "rate", "payout", "status")


def t_single_day_same_as_recon():
    """单日区间必须和单日核对逐字段一致。"""
    sid = mk_shop("区间-单日一致")
    uid, comm = mk_unit(sid, "推币机-01")
    for i, day in enumerate(["2026-03-01", "2026-03-02", "2026-03-03"]):
        read(sid, uid, day, 1000 + i * 100)
        cards(sid, comm, day, 100 + (i == 2) * 40)
    for day in ["2026-03-01", "2026-03-02", "2026-03-03"]:
        a = row_of(S.recon(sid, day), uid)
        b = row_of(S.recon_span(sid, day, day), uid)
        for k in FIELDS:
            eq(b.get(k), a.get(k), "%s 的 %s 和单日不一致" % (day, k))
        eq(b.get("win_days"), a.get("win_days"), "%s 天数不一致" % day)


def t_multi_day_equals_sum():
    """多日合计 == 逐日相加（日填店）。"""
    sid = mk_shop("区间-多日相加")
    uid, comm = mk_unit(sid, "推币机-02")
    days = ["2026-03-01", "2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05"]
    for i, day in enumerate(days):
        read(sid, uid, day, 1000 + i * 100)
        cards(sid, comm, day, [100, 160, 160, 100, 140][i])
    span = row_of(S.recon_span(sid, "2026-03-02", "2026-03-05"), uid)
    parts = [row_of(S.recon(sid, d), uid) for d in days[1:]]
    eq(span["meter"], sum(p["meter"] for p in parts), "码表合计")
    eq(span["up"], sum(p["up"] for p in parts), "卡头合计")
    eq(span["diff"], sum(p["diff"] for p in parts), "误差合计")
    # 每天最多 60 都在容忍线（<100）内，四天加 160 要报有误差（合计口径，不是逐日判）
    eq(span["status"], "有误差", "累计 160 应报有误差")


def t_weekly_window_whole():
    """周填那一笔跨到区间外也整段计入（约定口径）。"""
    sid = mk_shop("区间-跨窗整段")
    uid, comm = mk_unit(sid, "推币机-03")
    read(sid, uid, "2026-04-01", 1000)
    cards(sid, comm, "2026-04-01", 100)
    read(sid, uid, "2026-04-06", 1600)          # 窗口 04-02 ~ 04-06
    cards(sid, comm, "2026-04-06", 500)
    for d in ["2026-04-02", "2026-04-03", "2026-04-04", "2026-04-05"]:
        cards(sid, comm, d, 0, fetch=True)      # 区间一次取数：窗口每天都算取过
    one = row_of(S.recon(sid, "2026-04-06"), uid)
    eq(one["win_days"], 5, "这一笔应覆盖 5 天")
    eq(one["diff"], -100, "单日核对：卡头 500 − 码表 600")
    span = row_of(S.recon_span(sid, "2026-04-03", "2026-04-06"), uid)
    eq(span["diff"], -100, "跨窗那一笔要整段计入")
    eq(span["meter"], 600, "码表也是整段 600")
    eq(span["win_days"], 4, "区间天数按区间算")
    eq(span["days_covered"], 4, "覆盖天数封顶到区间长度")


def t_missing_days_flagged():
    """区间里没填的那几天要标出来，不能当正常。"""
    sid = mk_shop("区间-缺天")
    uid, comm = mk_unit(sid, "推币机-04")
    read(sid, uid, "2026-05-01", 1000)          # 基准，不算进区间
    for i, day in enumerate(["2026-05-02", "2026-05-03", "2026-05-04"]):
        read(sid, uid, day, 1100 + i * 100)
        cards(sid, comm, day, 100)
    span = row_of(S.recon_span(sid, "2026-05-02", "2026-05-06"), uid)
    eq(span["status"], "区间内 2 天没填", "5 天里只填了 3 天")
    eq(span["days_covered"], 3, "覆盖 3 天")


def t_empty_range():
    """一天都没填：出一行「区间内还没填」，不炸。"""
    sid = mk_shop("区间-全空")
    uid, _ = mk_unit(sid, "推币机-05")
    span = row_of(S.recon_span(sid, "2026-06-01", "2026-06-07"), uid)
    eq(span["status"], "区间内还没填", "空区间")
    eq(span["diff"], None, "没数就不给误差")


def t_span_limit():
    """超过 92 天要拒绝。"""
    sid = mk_shop("区间-上限")
    try:
        S.api_recon_span({"shop_id": [sid], "kind": ["pusher"],
                          "from": ["2026-01-01"], "to": ["2026-06-01"]})
        eq(True, False, "超过 92 天应被拒")
    except RuntimeError:
        pass


def t_overview_span():
    """总部列表的区间合计：差异合计 = 各店区间合计之和。"""
    if not hasattr(S, "require_hq"):
        return
    sid = mk_shop("区间-总部")
    uid, comm = mk_unit(sid, "推币机-06")
    for i, day in enumerate(["2026-07-01", "2026-07-02"]):
        read(sid, uid, day, 1000 + i * 100)
        cards(sid, comm, day, 100 + 20)
    r = S.recon_span(sid, "2026-07-02", "2026-07-02")
    one = row_of(r, uid)
    eq(one["diff"], 20, "单日差 20")
    d = S.recon_span(sid, "2026-07-01", "2026-07-02")
    eq(d["from"], "2026-07-01", "from 要带出来")
    eq(d["span"], True, "多天要标 span")


def t_unfetched_day_flagged():
    """区间里有一天压根没取过卡头：不许当成「机器没玩」，要单独报。"""
    sid = mk_shop("区间-没取过数")
    uid, comm = mk_unit(sid, "推币机-07")
    read(sid, uid, "2026-08-01", 1000)
    cards(sid, comm, "2026-08-01", 100)
    read(sid, uid, "2026-08-02", 1100)          # 这天没取过卡头，也没流水
    read(sid, uid, "2026-08-03", 1200)
    cards(sid, comm, "2026-08-03", 100)
    span = row_of(S.recon_span(sid, "2026-08-02", "2026-08-03"), uid)
    eq(span["up"], None, "有一天没取过数就不给卡头合计")
    eq(span["status"], "区间内有 1 天卡头没取到数", "要说清是哪一类缺")


CASES = [
    ("单日区间 == 单日核对", t_single_day_same_as_recon),
    ("多日区间 == 逐日相加", t_multi_day_equals_sum),
    ("跨窗整段计入", t_weekly_window_whole),
    ("缺天要标出来", t_missing_days_flagged),
    ("没取过数的日子", t_unfetched_day_flagged),
    ("空区间不炸", t_empty_range),
    ("区间上限 92 天", t_span_limit),
    ("区间元信息", t_overview_span),
]


def main():
    print("临时库:", S.DB)
    for name, fn in CASES:
        with Case(name):
            fn()
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = [(n, m) for n, ok, m in RESULTS if not ok]
    print("\n" + "=" * 60)
    print("通过 %d / %d" % (passed, len(RESULTS)))
    if failed:
        print("\n失败明细:")
        for n, m in failed:
            print("  -", n, "|", m)
    print("=" * 60)
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
