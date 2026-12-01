# -*- coding: utf-8 -*-
"""体检①：找出「HTML 里用了、CSS 里没定义」的类（这类就是上次标题挤成一团的根因）。"""
import io
import re

p = r"_design\码表核对-原型.html"
s = io.open(p, encoding="utf-8").read()

css = s[:s.find("</style>")]
body = s[s.find("</style>"):]

defined = set(re.findall(r"\.([a-zA-Z][\w-]*)", css))
used = set()
for m in re.findall(r'class="([^"]+)"', body):
    for c in m.split():
        if "${" not in c:
            used.add(c)

ghost = sorted(c for c in used - defined if not c.startswith("is-"))
print("CSS 定义类数:", len(defined))
print("HTML 使用类数:", len(used))
print("用了但没定义的类（=会掉样式）:", ghost if ghost else "无")

# 反向：定义了但完全没用到的（死样式）
unused = sorted(c for c in defined - used if c not in
                {"num", "muted", "neg", "demo", "stage", "frame", "top", "brand", "nav", "topr",
                 "chip", "iconbtn", "body", "card", "row", "pill", "seg", "btn", "tbtn", "fchip",
                 "kchips", "kchip", "ftools", "fwrap", "fscroll", "ftbl", "fbar", "stDot", "ph",
                 "acc", "rgroup", "mfold", "rsn__k", "rchips", "rchip", "rnote", "rsave", "rsaved",
                 "heat-head", "mcell", "macc__b", "macc__nums", "mgroup", "posTag", "fields", "f",
                 "photo", "bar", "actbar", "scrim", "drawer", "filters", "log", "day", "ev",
                 "split", "matrix", "mx", "todo__row", "dot", "badge", "hqhead", "params",
                 "params__h", "params__row", "pf", "edit", "save", "tabbar", "empty", "grid",
                 "toast", "prev", "kvrow", "sect", "stats", "stat", "mtx", "task"})
print("定义了但没用到（可疑）：", unused if unused else "无")
