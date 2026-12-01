# -*- coding: utf-8 -*-
"""以工作区临时目录跑某个测试文件。

本机沙箱下：默认 TEMP 不可写、tempfile.mkdtemp() 建出来的目录连自己也写不进去，
所以这里把 tempdir 指到工作区，并把 mkdtemp 换成普通 os.makedirs。
只改临时目录位置，不改任何断言。
"""
import os
import runpy
import sys
import tempfile
import uuid

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.join(HERE, "_tmp", "qa")


def _mkdtemp(suffix="", prefix="tmp", dir=None):
    d = os.path.join(dir or tempfile.gettempdir(), prefix + uuid.uuid4().hex[:8] + suffix)
    os.makedirs(d, exist_ok=True)
    return d


tempfile.tempdir = ROOT
tempfile.mkdtemp = _mkdtemp        # 绕开 0700 ACL 建不出可写目录的问题
os.environ["TMPDIR"] = ROOT
os.environ["PYTHONIOENCODING"] = "utf-8"
print("[qa] temp root =", ROOT)
sys.argv = [os.path.join(HERE, "_tests", sys.argv[1])] + sys.argv[2:]
runpy.run_path(sys.argv[0], run_name="__main__")
