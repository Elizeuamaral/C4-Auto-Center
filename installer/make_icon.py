#!/usr/bin/env python3
"""Gera o ícone da marca C4 (ICO multi-tamanho + PNG) só com a
biblioteca padrão — sem Pillow e sem fonte do sistema.

É a fonte versionada dos assets (A6): um clone limpo gera
``assets/c4-auto-center.ico`` e ``assets/c4-auto-center.png``
deterministicamente, sem binário versionado e sem dependência.

Uso: python3 installer/make_icon.py [--saida PASTA]
"""
from __future__ import annotations

import argparse
import struct
import zlib
from pathlib import Path

NAVY = (20, 31, 46, 255)      # #141F2E
ORANGE = (232, 106, 23, 255)  # #E86A17
WHITE = (255, 255, 255, 255)
TRANSPARENT = (0, 0, 0, 0)
SIZES = [16, 24, 32, 48, 64, 128, 256]


def _inside_rounded(x, y, size, radius):
    corners = ((radius, radius, x < radius and y < radius),
               (size - radius - 1, radius,
                x >= size - radius and y < radius),
               (radius, size - radius - 1,
                x < radius and y >= size - radius),
               (size - radius - 1, size - radius - 1,
                x >= size - radius and y >= size - radius))
    for cx, cy, active in corners:
        if active:
            return (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2
    return True


def _seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return ((px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2) ** 0.5


def render_rgba(size: int) -> bytes:
    """Pixels RGBA do ícone no tamanho pedido (supersampling 4x)."""
    import math
    scale = 4
    big = size * scale
    radius = int(big * 0.22)
    band = int(big * 0.16)

    def sample(x, y):
        if not _inside_rounded(x, y, big, radius):
            return TRANSPARENT
        u, v = x / big, y / big
        # "C": anel com abertura à direita.
        du, dv = u - 0.315, (v - 0.405) * 1.08
        dist = math.hypot(du, dv)
        angle = abs(math.degrees(math.atan2(dv, du)))
        if 0.088 <= dist <= 0.158 and angle > 42:
            return WHITE
        # "4": diagonal, barra horizontal e haste vertical.
        thick = 0.034
        if (_seg_dist(u, v, 0.735, 0.235, 0.555, 0.495) <= thick
                or _seg_dist(u, v, 0.525, 0.495, 0.805, 0.495) <= thick
                or _seg_dist(u, v, 0.735, 0.235, 0.735, 0.615) <= thick):
            return WHITE
        if y >= big - band:
            return ORANGE
        return NAVY

    out = bytearray()
    for y in range(size):
        for x in range(size):
            totals = [0, 0, 0, 0]
            for dy in range(scale):
                for dx in range(scale):
                    px = sample(x * scale + dx, y * scale + dy)
                    for i in range(4):
                        totals[i] += px[i]
            out.extend(v // (scale * scale) for v in totals)
    return bytes(out)


def png_bytes(size: int, rgba: bytes) -> bytes:
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + rgba[y * size * 4:(y + 1) * size * 4]
                   for y in range(size))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def ico_bytes(images: dict) -> bytes:
    """ICO com PNGs embutidos (aceito do Windows Vista em diante)."""
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, payload = b"", b""
    for size in sorted(images):
        data = images[size]
        entries += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32,
            len(data), offset)
        payload += data
        offset += len(data)
    return header + entries + payload


def generate_assets(dest: Path) -> tuple[Path, Path]:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    images = {size: png_bytes(size, render_rgba(size)) for size in SIZES}
    ico = dest / "c4-auto-center.ico"
    png = dest / "c4-auto-center.png"
    ico.write_bytes(ico_bytes(images))
    png.write_bytes(images[max(SIZES)])
    return ico, png


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--saida", default=None,
                        help="pasta dos assets (padrão: assets/ do projeto)")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    dest = Path(args.saida) if args.saida else root / "assets"
    for path in generate_assets(dest):
        print(path, path.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
