#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自绘应用图标（不依赖任何第三方图形素材）。

图案：深色圆角方块 + 橙色终端提示符「>_」，代表「远程控制台」。
输出：
  android/res/mipmap-*/ic_launcher.png            各密度 legacy 图标
  android/res/drawable-xxxhdpi/ic_launcher_foreground.png  自适应前景（108dp 安全区）
  android/res/drawable-xxhdpi/ic_glyph.png        原生界面小字形
  web/logo.png / web/icon-192.png / web/icon-512.png
  logs/icon-preview.png                           预览（不入库）

依赖：Pillow（pip install pillow）
"""
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "android", "res")
WEB = os.path.join(ROOT, "web")
PREVIEW = os.path.join(ROOT, "logs", "icon-preview.png")

S = 1024  # 超采样画布

TILE = (19, 19, 22, 255)
TILE_EDGE = (38, 38, 43, 255)
ACCENT = (255, 122, 26, 255)
LIGHT = (233, 233, 236, 255)

STROKE = 0.082 * S
CHEVRON = [(0.315 * S, 0.355 * S), (0.515 * S, 0.500 * S), (0.315 * S, 0.645 * S)]
UNDERSCORE = [(0.555 * S, 0.645 * S), (0.735 * S, 0.645 * S)]


def ensure(path):
    os.makedirs(path, exist_ok=True)


def round_caps(draw, pts, width, fill):
    """线段 + 两端圆头。"""
    draw.line(pts, fill=fill, width=int(round(width)), joint="curve")
    r = width / 2
    for x, y in pts:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def draw_glyph():
    """透明底字形。"""
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    round_caps(d, CHEVRON, STROKE, ACCENT)
    round_caps(d, UNDERSCORE, STROKE, LIGHT)
    return im.crop(im.getbbox())


def draw_tile():
    """完整圆角方块图标。"""
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    radius = 0.225 * S
    edge = max(2, int(round(0.012 * S)))
    d.rounded_rectangle((0, 0, S - 1, S - 1), radius=radius, fill=TILE,
                        outline=TILE_EDGE, width=edge)
    glyph = draw_glyph()
    scale = 0.56 * S / glyph.width
    glyph = glyph.resize((round(glyph.width * scale), round(glyph.height * scale)), Image.LANCZOS)
    im.alpha_composite(glyph, ((S - glyph.width) // 2, (S - glyph.height) // 2))
    return im


def fit_glyph(glyph, box, target):
    """把字形缩放到 target 边长内，居中贴到 box×box 透明画布。"""
    scale = target / max(glyph.size)
    g = glyph.resize((max(1, round(glyph.width * scale)),
                      max(1, round(glyph.height * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    canvas.alpha_composite(g, ((box - g.width) // 2, (box - g.height) // 2))
    return canvas


def main():
    tile = draw_tile()
    glyph = draw_glyph()

    for density, size in {"mdpi": 48, "hdpi": 72, "xhdpi": 96,
                          "xxhdpi": 144, "xxxhdpi": 192}.items():
        d = os.path.join(RES, "mipmap-" + density)
        ensure(d)
        tile.resize((size, size), Image.LANCZOS).save(os.path.join(d, "ic_launcher.png"))
    print("legacy mipmaps ok")

    ensure(os.path.join(RES, "drawable-xxxhdpi"))
    fit_glyph(glyph, 432, 240).save(
        os.path.join(RES, "drawable-xxxhdpi", "ic_launcher_foreground.png"))

    ensure(os.path.join(RES, "drawable-xxhdpi"))
    fit_glyph(glyph, 192, 176).save(os.path.join(RES, "drawable-xxhdpi", "ic_glyph.png"))

    ensure(WEB)
    fit_glyph(glyph, 128, 120).save(os.path.join(WEB, "logo.png"))
    tile.resize((192, 192), Image.LANCZOS).save(os.path.join(WEB, "icon-192.png"))
    tile.resize((512, 512), Image.LANCZOS).save(os.path.join(WEB, "icon-512.png"))

    # 预览：方块 + 圆形自适应示意
    prev = Image.new("RGBA", (760, 560), (11, 11, 12, 255))
    t192 = tile.resize((192, 192), Image.LANCZOS)
    prev.alpha_composite(t192, (60, 80))
    fg = fit_glyph(glyph, 432, 224)
    circle = Image.new("RGBA", (432, 432), (0, 0, 0, 0))
    mask = Image.new("L", (432, 432), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 431, 431), fill=255)
    bg = Image.new("RGBA", (432, 432), (11, 11, 12, 255))
    bg.alpha_composite(fg)
    circle.paste(bg, (0, 0), mask)
    prev.alpha_composite(circle, (300, 64))
    ensure(os.path.dirname(PREVIEW))
    prev.save(PREVIEW)
    print("done ->", PREVIEW)


if __name__ == "__main__":
    main()
