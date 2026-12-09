"""生成智语 PWA 图标与浏览器 Favicon（护眼青蓝渐变圆角 + 白色对话气泡 + 声波三柱 + 暖杏守护点），纯标准库。

用法：node scripts/py.mjs scripts/make_icons.py
输出：apps/web/public/icons/icon-192.png / icon-512.png / apple-touch-icon.png + apps/web/app/icon.png
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "apps" / "web" / "public" / "icons"
APP_ICON = ROOT / "apps" / "web" / "app" / "icon.png"

C1 = (0x2E, 0x90, 0xB2)
C2 = (0x16, 0x56, 0x6E)
WAVE_DARK = (0x1D, 0x6F, 0x8A)
WAVE_LIGHT = (0x2E, 0x90, 0xB2)
APRICOT = (0xF3, 0xB2, 0x64)
SS = 2


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def in_round_box(x: float, y: float, x0: float, y0: float, x1: float, y1: float, r: float) -> bool:
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def in_triangle(px: float, py: float, ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> bool:
    d1 = (px - bx) * (ay - by) - (ax - bx) * (py - by)
    d2 = (px - cx) * (by - cy) - (bx - cx) * (py - cy)
    d3 = (px - ax) * (cy - ay) - (cx - ax) * (py - ay)
    has_neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    has_pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (has_neg and has_pos)


def render(size: int, rounded: bool) -> bytes:
    w = h = size
    rows: list[bytes] = []
    n = SS * SS
    for y in range(h):
        row = bytearray()
        for x in range(w):
            r_ = g_ = b_ = a_ = 0
            for sy in range(SS):
                for sx in range(SS):
                    px = (x + (sx + 0.5) / SS) / w
                    py = (y + (sy + 0.5) / SS) / h
                    if rounded and not in_round_box(px, py, 0.03, 0.03, 0.97, 0.97, 0.24):
                        continue
                    t = min(1.0, max(0.0, 0.65 * py + 0.35 * px))
                    cr = int(lerp(C1[0], C2[0], t))
                    cg = int(lerp(C1[1], C2[1], t))
                    cb = int(lerp(C1[2], C2[2], t))

                    # 对话气泡主体 + 左下小尾角
                    in_bubble = (
                        in_round_box(px, py, 0.24, 0.22, 0.76, 0.66, 0.14)
                        or in_triangle(px, py, 0.24, 0.54, 0.24, 0.76, 0.44, 0.64)
                    )
                    if in_bubble:
                        cr, cg, cb = 255, 255, 255
                        # 三根声波柱
                        if in_round_box(px, py, 0.36, 0.38, 0.43, 0.52, 0.032):
                            cr, cg, cb = WAVE_DARK
                        elif in_round_box(px, py, 0.465, 0.31, 0.535, 0.57, 0.032):
                            cr, cg, cb = WAVE_DARK
                        elif in_round_box(px, py, 0.57, 0.36, 0.64, 0.53, 0.032):
                            cr, cg, cb = WAVE_LIGHT

                    # 右上暖杏守护点 + 青蓝描边
                    d2 = (px - 0.75) ** 2 + (py - 0.25) ** 2
                    if d2 <= 0.085 ** 2:
                        cr, cg, cb = APRICOT
                    elif d2 <= 0.115 ** 2:
                        cr, cg, cb = WAVE_DARK

                    r_ += cr
                    g_ += cg
                    b_ += cb
                    a_ += 255
            row += bytes((r_ // n, g_ // n, b_ // n, a_ // n))
        rows.append(bytes(row))
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "icon-192.png").write_bytes(render(192, rounded=True))
    (OUT / "icon-512.png").write_bytes(render(512, rounded=True))
    (OUT / "apple-touch-icon.png").write_bytes(render(180, rounded=False))
    APP_ICON.write_bytes(render(192, rounded=True))
    print("[icons] 已更新智语青蓝声波品牌图标 (192/512/apple-touch/favicon)")


if __name__ == "__main__":
    main()
