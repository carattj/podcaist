#!/usr/bin/env python3
"""Generate the podcast cover art (site/public/cover.png) - stdlib only.

Renders a 1400x1400 gradient with a centered audio-waveform motif.
Run:  python3 scripts/make_cover.py [output.png]
"""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

SIZE = 1400
BARS = 24

TOP = (124, 92, 255)     # accent violet
BOTTOM = (24, 18, 56)    # deep indigo
BAR = (255, 255, 255)


def lerp(a: int, b: int, t: float) -> int:
    return int(a + (b - a) * t)


def gradient(y: int) -> tuple[int, int, int]:
    t = y / (SIZE - 1)
    return (lerp(TOP[0], BOTTOM[0], t), lerp(TOP[1], BOTTOM[1], t), lerp(TOP[2], BOTTOM[2], t))


def bar_heights(n: int) -> list[float]:
    heights: list[float] = []
    for i in range(n):
        mid = abs(i - (n - 1) / 2) / ((n - 1) / 2)  # 0 center -> 1 edge
        base = 1.0 - 0.55 * mid
        wiggle = (pow(i, 3) % 7) / 7.0
        wiggle2 = (pow(i, 5) % 11) / 11.0
        heights.append(base * (0.55 + 0.45 * (wiggle * 0.6 + wiggle2 * 0.4)))
    return heights


def render() -> bytearray:
    pixels = bytearray()
    center = SIZE // 2
    bar_w = SIZE // (BARS * 2)
    heights = bar_heights(BARS)

    bars: list[tuple[int, int, int, int]] = []  # x0, x1, y0, y1
    total_w = BARS * bar_w + (BARS - 1) * (bar_w // 2)
    x = (SIZE - total_w) // 2
    for h in heights:
        half = int(h * (SIZE * 0.34))
        bars.append((x, x + bar_w, center - half, center + half))
        x += bar_w + bar_w // 2

    for y in range(SIZE):
        bg = gradient(y)
        row = bytearray()
        for x in range(SIZE):
            color = bg
            for x0, x1, y0, y1 in bars:
                if x0 <= x < x1 and y0 <= y < y1:
                    edge = min(x - x0, x1 - 1 - x)
                    alpha = 1.0 if edge >= 3 else 0.45 + 0.55 * (edge / 3)
                    color = (
                        int(bg[0] + (BAR[0] - bg[0]) * alpha),
                        int(bg[1] + (BAR[1] - bg[1]) * alpha),
                        int(bg[2] + (BAR[2] - bg[2]) * alpha),
                    )
                    break
            row += bytes(color)
        pixels += b"\x00" + row
    return pixels


def write_png(path: Path, pixels: bytearray) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", zlib.compress(bytes(pixels), 6))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "site" / "public" / "cover.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    write_png(out, render())
    print(f"cover written: {out} ({out.stat().st_size / 1024:.0f} KiB)")


if __name__ == "__main__":
    main()
