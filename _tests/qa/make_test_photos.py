# -*- coding: utf-8 -*-
"""造几张「码表读数」风格的照片，给鄂州店填数测试拍照上传用。"""
import os
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = os.path.join(os.path.expanduser("~"), "Desktop", "码表测试照片")
os.makedirs(OUT, exist_ok=True)

FONT = None
for p in (r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc",
          r"C:\Windows\Fonts\simhei.ttf"):
    if os.path.exists(p):
        FONT = p
        break

# (文件名, 机台, P位, 入, 出)
SAMPLES = [
    ("01_凤凰城_P1", "凤凰城", "P1", 1234567, 1000000),
    ("02_凤凰城_P2", "凤凰城", "P2", 987654, 880000),
    ("03_可乐风暴_P1", "可乐风暴", "P1", 512345, 501234),
    ("04_碧海传说_P3", "碧海传说", "P3", 2345678, 2100000),
    ("05_法老也疯狂_P4", "法老也疯狂", "P4", 765432, 700000),
]


def make(name, machine, pos, vin, vout):
    W, H = 1200, 800
    img = Image.new("RGB", (W, H), (28, 30, 34))
    d = ImageDraw.Draw(img)
    # 机台标签
    f_big = ImageFont.truetype(FONT, 78) if FONT else ImageFont.load_default()
    f_mid = ImageFont.truetype(FONT, 46) if FONT else ImageFont.load_default()
    f_sm = ImageFont.truetype(FONT, 34) if FONT else ImageFont.load_default()
    d.text((60, 50), "%s  %s" % (machine, pos), font=f_mid, fill=(160, 200, 255))
    # 两块机械计数器
    for i, (label, val) in enumerate((("入", vin), ("出", vout))):
        y = 190 + i * 300
        d.rounded_rectangle([60, y, W - 60, y + 210], radius=18,
                            outline=(90, 95, 105), width=3, fill=(18, 19, 22))
        d.text((90, y + 20), label, font=f_mid, fill=(140, 145, 155))
        text = "{:,}".format(val)
        x = 180
        for ch in text:
            if ch.isdigit():
                d.rounded_rectangle([x, y + 40, x + 68, y + 160], radius=8,
                                    fill=(235, 235, 225))
                d.text((x + 12, y + 50), ch, font=f_big, fill=(20, 20, 20))
                x += 76
            else:
                d.text((x + 4, y + 96), ch, font=f_mid, fill=(200, 200, 200))
                x += 40
    d.text((60, H - 80), "测试用图 · %s" % name, font=f_sm, fill=(110, 115, 125))
    # 轻微噪点 + 模糊，看起来像手机拍的
    px = img.load()
    for _ in range(9000):
        x, y = random.randint(0, W - 1), random.randint(0, H - 1)
        r, g, b = px[x, y]
        k = random.randint(-14, 14)
        px[x, y] = (max(0, r + k), max(0, g + k), max(0, b + k))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    path = os.path.join(OUT, name + ".jpg")
    img.save(path, "JPEG", quality=88)
    return path


for s in SAMPLES:
    print(make(*s))
print("\n目录:", OUT)
