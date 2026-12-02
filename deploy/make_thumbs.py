#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量生成缩略图：/opt/cwsj/data/uploads -> thumbs/*.webp（保留相对路径，扩展名换 .webp）

设计约束（对应生产环境）：
  · 服务器没有 ImageMagick / sharp，只有 python3 + PIL；
  · 幂等：已存在的缩略图跳过，中断可续跑；
  · 只读源目录，只写目标目录，不碰 uploads；
  · 跳过非图片、跳过已损坏文件，最后打印失败清单。

用法：
  python3 make_thumbs.py --src /opt/cwsj/data/uploads --dst /tmp/thumbs --size 160 --workers 4
  python3 make_thumbs.py ... --limit 300 --dry     # 试跑，不落盘
"""
import argparse, io, os, sys, time, traceback
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

EXTS = ('.jpg', '.jpeg', '.png', '.webp')
Image.MAX_IMAGE_PIXELS = 200_000_000


def walk(src):
    for root, _dirs, files in os.walk(src):
        for name in files:
            if name.lower().endswith(EXTS):
                full = os.path.join(root, name)
                yield full, os.path.relpath(full, src)


def out_path(dst, rel, size):
    base = os.path.splitext(rel)[0] + '.webp'
    return os.path.join(dst, str(size), base)


def convert(src_file, rel, dst, size, quality, dry):
    dst_file = out_path(dst, rel, size)
    if os.path.exists(dst_file) and not dry:
        return ('skip', 0, 0)
    in_size = os.path.getsize(src_file)
    if dry:
        return ('dry', in_size, 0)
    im = Image.open(src_file)
    im.load()
    if im.mode not in ('RGB', 'L'):
        im = im.convert('RGB')
    w, h = im.size
    scale = min(1.0, float(size) / max(w, h))
    if scale < 1.0:
        im = im.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.LANCZOS)
    os.makedirs(os.path.dirname(dst_file), exist_ok=True)
    tmp = dst_file + '.part'
    im.save(tmp, 'WEBP', quality=quality, method=4)
    os.replace(tmp, dst_file)
    return ('ok', in_size, os.path.getsize(dst_file))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--dst', required=True)
    ap.add_argument('--size', type=int, default=160)
    ap.add_argument('--quality', type=int, default=72)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()

    jobs = list(walk(a.src))
    if a.limit:
        jobs = jobs[:a.limit]
    print('files=%d src=%s dst=%s size=%d q=%d workers=%d dry=%s'
          % (len(jobs), a.src, a.dst, a.size, a.quality, a.workers, a.dry), flush=True)

    n_ok = n_skip = 0
    bytes_in = bytes_out = 0
    failed = []
    t0 = time.time()

    def work(job):
        src_file, rel = job
        try:
            return ('done',) + convert(src_file, rel, a.dst, a.size, a.quality, a.dry) + (rel,)
        except Exception as e:
            return ('fail', 0, 0, '%s: %s' % (rel, e))

    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for i, res in enumerate(ex.map(work, jobs), 1):
            kind = res[0]
            if kind == 'fail':
                failed.append(res[3])
            elif res[1] == 'ok':
                n_ok += 1; bytes_in += res[2]; bytes_out += res[3]
            elif res[1] == 'skip':
                n_skip += 1
            elif res[1] == 'dry':
                bytes_in += res[2]
            if i % 500 == 0:
                el = time.time() - t0
                print('  %d/%d  %.0f/s  delta=%.1f%%' % (i, len(jobs), i / el,
                      100.0 * bytes_out / bytes_in if bytes_in else 0), flush=True)

    el = time.time() - t0
    print('---')
    print('ok=%d skip=%d fail=%d' % (n_ok, n_skip, len(failed)))
    print('elapsed=%.1fs  rate=%.1f/s' % (el, (n_ok + n_skip) / el if el else 0))
    if bytes_in:
        print('in=%.1f MB out=%.1f MB  ratio=%.2f%%  avg=%.1f KB'
              % (bytes_in / 1048576, bytes_out / 1048576,
                 100.0 * bytes_out / bytes_in, bytes_out / max(1, n_ok) / 1024))
    for f in failed[:20]:
        print('FAIL', f)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
