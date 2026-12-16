#!/usr/bin/env python3
"""Gera o ícone da marca C4 (ICO multi-tamanho + PNG) com Pillow.

Uso: python3 installer/make_icon.py
Saída: assets/c4-auto-center.ico e assets/c4-auto-center.png
"""
import os

from PIL import Image, ImageDraw, ImageFont

NAVY = (20, 31, 46, 255)      # #141F2E
ORANGE = (232, 106, 23, 255)  # #E86A17
WHITE = (255, 255, 255, 255)
SIZES = [16, 24, 32, 48, 64, 128, 256]


def draw(size):
    scale = 4
    canvas = size * scale
    img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    radius = int(canvas * 0.22)
    d.rounded_rectangle([0, 0, canvas - 1, canvas - 1], radius=radius,
                        fill=NAVY)
    # faixa laranja na base
    band = int(canvas * 0.16)
    d.rounded_rectangle([0, canvas - band, canvas - 1, canvas - 1],
                        radius=radius, fill=ORANGE)
    d.rectangle([0, canvas - band, canvas - 1, canvas - band + radius],
                fill=ORANGE)
    # texto C4
    font = None
    for candidate in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"):
        if os.path.isfile(candidate):
            font = ImageFont.truetype(candidate, int(canvas * 0.46))
            break
    if font is None:
        font = ImageFont.load_default()
    d.text((canvas / 2, canvas * 0.42), "C4", font=font, fill=WHITE,
           anchor="mm")
    return img.resize((size, size), Image.LANCZOS)


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assets = os.path.join(root, "assets")
    os.makedirs(assets, exist_ok=True)
    images = [draw(size) for size in SIZES]
    ico_path = os.path.join(assets, "c4-auto-center.ico")
    images[-1].save(ico_path, format="ICO",
                    sizes=[(s, s) for s in SIZES])
    png_path = os.path.join(assets, "c4-auto-center.png")
    images[-1].save(png_path, format="PNG")
    print(ico_path, os.path.getsize(ico_path), "bytes")
    print(png_path, os.path.getsize(png_path), "bytes")


if __name__ == "__main__":
    main()
