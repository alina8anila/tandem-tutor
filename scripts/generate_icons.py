"""Генерує PNG-іконки PWA без сторонніх бібліотек.

Запуск: python scripts/generate_icons.py
"""

import struct
import zlib
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent.parent / "static" / "icons"

BG = (15, 23, 42)
AMBER = (245, 158, 11)
CYAN = (34, 211, 238)


def _blend(base, top, alpha):
    return tuple(round(b + (t - b) * alpha) for b, t in zip(base, top))


def _circle_alpha(x, y, cx, cy, radius, aa=1.4):
    distance = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
    return max(0.0, min(1.0, (radius - distance) / aa + 0.5))


def _render(size, scale=1.0):
    center = size / 2
    offset = 0.13 * size * scale
    radius = 0.255 * size * scale
    a = (center - offset, center + offset)
    b = (center + offset, center - offset)

    rows = []
    for y in range(size):
        t = y / max(1, size - 1)
        base = (
            round(BG[0] + 8 * t),
            round(BG[1] + 12 * t),
            round(BG[2] + 20 * t),
        )
        row = bytearray([0])
        for x in range(size):
            color = base
            alpha_a = _circle_alpha(x, y, a[0], a[1], radius)
            if alpha_a:
                color = _blend(color, AMBER, alpha_a * 0.94)
            alpha_b = _circle_alpha(x, y, b[0], b[1], radius)
            if alpha_b:
                color = _blend(color, CYAN, alpha_b * 0.94)
            row += bytes((*color, 255))
        rows.append(bytes(row))
    return b"".join(rows)


def _chunk(kind, data):
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def write_png(path, size, scale=1.0):
    raw = _render(size, scale)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, 9))
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    print(f"{path.relative_to(OUT_DIR.parent.parent)} — {size}x{size}")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_png(OUT_DIR / "icon-192.png", 192)
    write_png(OUT_DIR / "icon-512.png", 512)
    write_png(OUT_DIR / "maskable-512.png", 512, scale=0.78)
    write_png(OUT_DIR / "apple-touch-icon-180.png", 180)
    write_png(OUT_DIR / "favicon-32.png", 32)


if __name__ == "__main__":
    main()
