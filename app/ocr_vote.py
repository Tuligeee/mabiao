#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证码识别：给「不走浏览器」的登录用（鲸舰 safetycode / 宝点 v2 同款）。

两家是同一个厂商（bdszh）的同一套验证码：100×44、6 帧动图、4 位字母数字。
字符帧间抖动、还压着干扰线，单帧必然缺笔画，所以：

    逐帧 + 暗色叠图 → 每张跑两个模型 × 几种二值化 → 收集候选，按票数排序

这里只负责「给出候选」，不做「猜一个最像的」：鲸舰还有个
/basic/common/safetycode/check 可以先验一张图对不对（前端也是先 check 再登录），
调用方拿候选逐个验，验不中换一张，比拿低置信结果去撞登录安全得多
（登录失败次数后台会记，验证码校验不会）。

用法（必须在装了 ddddocr 的 venv 里跑，码表服务那个 python3 没装）：

    /opt/日报自动化_服务器部署包/.venv/bin/python ocr_vote.py < captcha.gif

输出一行 JSON：
    {"code": "k4xh", "confident": true, "candidates": ["k4xh", "k4+h", ...],
     "votes": {"k4xh": 6}}
"""
from __future__ import annotations

import io
import json
import sys
from collections import Counter, defaultdict

CHARSET = "0123456789abcdefghijklmnopqrstuvwxyz"
WIDTH = 4                     # 验证码固定 4 位
MAX_CANDIDATES = 10           # 交给 check 逐个验的上限
_confident_votes = 2          # 整串完全一致至少 2 票
_per_char_share = 0.5         # 逐位投票：每位份额到 50% 才采信

_engines = None


def _ocr_engines():
    """两个模型：默认模型细笔画稳，beta 模型抗扭曲。"""
    global _engines
    if _engines is None:
        import ddddocr
        _engines = (ddddocr.DdddOcr(show_ad=False),
                    ddddocr.DdddOcr(show_ad=False, beta=True))
    return _engines


def _clean(code) -> str:
    return "".join(ch for ch in (code or "").lower() if ch in CHARSET)


def _ocr_variants(raw: bytes) -> list:
    """同一张图：两个模型 + 几种二值化，各出候选。"""
    from PIL import Image

    outs = []

    def add(text):
        code = _clean(text)
        if len(code) == WIDTH:
            outs.append(code)

    for engine in _ocr_engines():
        try:
            add(engine.classification(raw))
        except Exception:
            pass
    try:
        im = Image.open(io.BytesIO(raw)).convert("L")
        for scale, th in ((3, 110), (3, 150), (4, 185)):
            big = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
            big = big.point(lambda p, t=th: 255 if p > t else 0)
            buf = io.BytesIO()
            big.save(buf, format="PNG")
            for engine in _ocr_engines():
                try:
                    add(engine.classification(buf.getvalue()))
                except Exception:
                    pass
    except Exception:
        pass
    return outs


def _image_blobs(raw: bytes) -> list:
    """动图拆成多张候选：逐帧 + 几张暗色叠图；静图原样返回。"""
    from PIL import Image

    try:
        im = Image.open(io.BytesIO(raw))
    except Exception:
        return [raw]
    frames = getattr(im, "n_frames", 1)
    if frames <= 1:
        return [raw]

    blobs, imgs = [], []
    for i in range(frames):
        try:
            im.seek(i)
            frame = im.convert("RGB")
        except Exception:
            continue
        imgs.append(frame)
        buf = io.BytesIO()
        frame.save(buf, format="PNG")
        blobs.append(buf.getvalue())

    try:
        from PIL import ImageChops

        gray = [f.convert("L") for f in imgs]
        for sub in (gray[0::2], gray):
            if len(sub) < 2:
                continue
            acc = sub[0].copy()
            for g in sub[1:]:
                acc = ImageChops.darker(acc, g)      # 取最暗 = 笔画叠加
            buf = io.BytesIO()
            acc.convert("RGB").save(buf, format="PNG")
            blobs.append(buf.getvalue())
    except Exception:
        pass
    return blobs


def _ocr_probs(raw: bytes):
    """带概率的 OCR：返回 (字符串, 每位 {字符: 概率} 列表)。"""
    chars, probs = [], []
    for engine in _ocr_engines():
        try:
            res = engine.classification(raw, probability=True)
        except Exception:
            continue
        c, p = [], []
        for item in (res or {}).get("probability") or []:
            allowed = {str(k).lower(): v for k, v in item.items()
                       if str(k).lower() in CHARSET}
            if not allowed:
                continue
            c.append(max(allowed, key=allowed.get))
            p.append(allowed)
        if len(c) == WIDTH:
            return "".join(c), p
    return "".join(chars), probs


def recognize(raw: bytes) -> dict:
    """识别一张验证码，返回候选（票数高的在前）。候选为空表示这张图没读出东西。"""
    votes: Counter = Counter()
    mass = [defaultdict(float) for _ in range(WIDTH)]

    for blob in _image_blobs(raw):
        for code in _ocr_variants(blob):
            votes[code] += 1
        try:
            code, probs = _ocr_probs(blob)
        except Exception:
            continue
        if len(code) != WIDTH:
            continue
        for i, item in enumerate(probs[:WIDTH]):
            total = sum(item.values()) or 1.0
            for ch, p in item.items():
                mass[i][ch] += p / total          # 归一化累加，免得个别帧概率尺度失衡

    # 逐位加权的那条也当一个候选：整串都被读错时它常常是对的
    by_pos, pos_confident = "", bool(mass and all(mass))
    if pos_confident:
        for i in range(WIDTH):
            total = sum(mass[i].values())
            ch, w = max(mass[i].items(), key=lambda kv: kv[1])
            by_pos += ch
            if not total or w / total < _per_char_share:
                pos_confident = False
        votes[by_pos] += 0.5

    ranked = [c for c, _ in sorted(votes.items(), key=lambda kv: (-kv[1], kv[0]))
              if len(c) == WIDTH]
    confident = bool(ranked and votes[ranked[0]] >= _confident_votes) or pos_confident
    return {"code": ranked[0] if ranked else "", "confident": confident,
            "candidates": ranked[:MAX_CANDIDATES], "votes": dict(votes)}


def main() -> int:
    raw = sys.stdin.buffer.read()
    if not raw:
        print(json.dumps({"code": "", "confident": False, "candidates": [], "votes": {},
                          "error": "stdin 没有图"}, ensure_ascii=False))
        return 2
    try:
        out = recognize(raw)
    except Exception as exc:                       # 模型/依赖问题也要说清楚
        print(json.dumps({"code": "", "confident": False, "candidates": [], "votes": {},
                          "error": str(exc)[:200]}, ensure_ascii=False))
        return 3
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
