"""Per-episode dated cover art (stdlib only).

Renders the show motif (gradient + audio waveform) with the episode date in a
hand-embedded 5x7 pixel font.  Output is deterministic: the same date always
produces identical bytes.

Two outputs:
  * square episode cover 1400x1400  -> site/public/episodes/{date}.png
  * YouTube banner 1280x720         -> generated on demand for video frame
                                       and thumbnail
"""

from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path

TOP = (124, 92, 255)     # accent violet (same as the show cover)
BOTTOM = (24, 18, 56)     # deep indigo
WHITE = (255, 255, 255)
SHADOW = (16, 12, 40)

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Classic 5x7 LED font - rows of 5-bit values, most significant bit = left.
FONT: dict[str, tuple[int, ...]] = {
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E),
    "1": (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "2": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F),
    "3": (0x0E, 0x11, 0x01, 0x06, 0x01, 0x11, 0x0E),
    "4": (0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02),
    "5": (0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E),
    "6": (0x0C, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E),
    "7": (0x1F, 0x01, 0x02, 0x04, 0x04, 0x04, 0x04),
    "8": (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E),
    "9": (0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
    "-": (0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00),
}

SQ_SIZE = 1400
SQ_BARS = 24
SQ_CENTER = int(SQ_SIZE * 0.45)
SQ_MAX_HALF = int(SQ_SIZE * 0.34)
SQ_TEXT_SCALE = 14
SQ_TEXT_Y = 1180

YT_W, YT_H = 1280, 720
YT_BARS = 18
YT_CENTER = int(YT_H * 0.42)
YT_MAX_HALF = int(YT_H * 0.30)
YT_TEXT_SCALE = 6
YT_TEXT_Y = 550


class CoverArtError(RuntimeError):
    pass


def _lerp(a: int, b: int, t: float) -> int:
    return int(a + (b - a) * t)


def _gradient_rows(height: int) -> list[tuple[int, int, int]]:
    rows = []
    for y in range(height):
        t = y / (height - 1)
        rows.append(
            (
                _lerp(TOP[0], BOTTOM[0], t),
                _lerp(TOP[1], BOTTOM[1], t),
                _lerp(TOP[2], BOTTOM[2], t),
            )
        )
    return rows


def _bar_heights(n: int) -> list[float]:
    """Deterministic pseudo-random waveform heights (same motif as show cover)."""
    heights = []
    for i in range(n):
        mid = abs(i - (n - 1) / 2) / ((n - 1) / 2)
        base = 1.0 - 0.55 * mid
        wiggle = (pow(i, 3) % 7) / 7.0
        wiggle2 = (pow(i, 5) % 11) / 11.0
        heights.append(base * (0.55 + 0.45 * (wiggle * 0.6 + wiggle2 * 0.4)))
    return heights


def text_size(text: str, scale: int) -> tuple[int, int]:
    """Total size in pixels: per-glyph 5*scale + 4 gaps, letter spacing 2*scale."""
    width = len(text) * (5 * scale + 4) + (len(text) - 1) * 2 * scale
    height = 7 * scale + 6
    return width, height


def _text_layer(text: str, w: int, h: int, x0: int, y0: int, scale: int) -> bytearray:
    layer = bytearray(w * h)
    unknown = set(text) - set(FONT)
    if unknown:
        raise CoverArtError(f"unsupported characters for cover text: {sorted(unknown)}")
    x = x0
    for ch in text:
        rows = FONT[ch]
        for row_i, bits in enumerate(rows):
            y = y0 + row_i * (scale + 1)
            for col in range(5):
                if bits & (1 << (4 - col)):
                    px = x + col * (scale + 1)
                    for dy in range(scale):
                        base = (y + dy) * w + px
                        for dx in range(scale):
                            layer[base + dx] = 1
        x += 5 * scale + 4 + 2 * scale
    return layer


def _bars_layer(w: int, h: int, n: int, center: int, max_half: int) -> bytearray:
    layer = bytearray(w * h)
    bar_w = w // (n * 2)
    gap = bar_w // 2
    total = n * bar_w + (n - 1) * gap
    x = (w - total) // 2
    for height in _bar_heights(n):
        half = int(height * max_half)
        y0, y1 = center - half, center + half
        for y in range(max(0, y0), min(h, y1)):
            row_base = y * w
            for px in range(x, x + bar_w):
                edge = min(px - x, x + bar_w - 1 - px)
                alpha = 255 if edge >= 3 else int(255 * (0.45 + 0.55 * edge / 3))
                layer[row_base + px] = alpha
        x += bar_w + gap
    return layer


def _render(
    w: int,
    h: int,
    *,
    text: str,
    text_scale: int,
    text_y: int,
    n_bars: int,
    center: int,
    max_half: int,
) -> bytearray:
    gradient = _gradient_rows(h)
    bars = _bars_layer(w, h, n_bars, center, max_half)
    tw, _th = text_size(text, text_scale)
    tx = (w - tw) // 2
    text_l = _text_layer(text, w, h, tx, text_y, text_scale)
    off = max(2, text_scale // 3)
    shadow_l = _text_layer(text, w, h, tx + off, text_y + off, text_scale)

    pixels = bytearray()
    for y in range(h):
        bg = gradient[y]
        row = bytearray(w * 3)
        base = y * w
        for x in range(w):
            idx = base + x
            if text_l[idx]:
                color = WHITE
            elif shadow_l[idx]:
                color = SHADOW
            else:
                alpha = bars[idx]
                if alpha:
                    a = alpha / 255.0
                    color = (
                        int(bg[0] + (WHITE[0] - bg[0]) * a),
                        int(bg[1] + (WHITE[1] - bg[1]) * a),
                        int(bg[2] + (WHITE[2] - bg[2]) * a),
                    )
                else:
                    color = bg
            pos = x * 3
            row[pos] = color[0]
            row[pos + 1] = color[1]
            row[pos + 2] = color[2]
        pixels += b"\x00" + row
    return pixels


def _write_png(path: Path, pixels: bytearray, w: int, h: int) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", zlib.compress(bytes(pixels), 6))
    png += chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def _validate_date(date_str: str) -> None:
    if not DATE_RE.match(date_str):
        raise CoverArtError(f"date must be YYYY-MM-DD, got: {date_str!r}")


def render_episode_cover(date_str: str, out_path: Path) -> Path:
    """Square 1400x1400 episode cover with the date plate."""
    _validate_date(date_str)
    pixels = _render(
        SQ_SIZE,
        SQ_SIZE,
        text=date_str,
        text_scale=SQ_TEXT_SCALE,
        text_y=SQ_TEXT_Y,
        n_bars=SQ_BARS,
        center=SQ_CENTER,
        max_half=SQ_MAX_HALF,
    )
    _write_png(Path(out_path), pixels, SQ_SIZE, SQ_SIZE)
    return Path(out_path)


def render_youtube_banner(date_str: str, out_path: Path) -> Path:
    """1280x720 banner used as video frame and thumbnail."""
    _validate_date(date_str)
    pixels = _render(
        YT_W,
        YT_H,
        text=date_str,
        text_scale=YT_TEXT_SCALE,
        text_y=YT_TEXT_Y,
        n_bars=YT_BARS,
        center=YT_CENTER,
        max_half=YT_MAX_HALF,
    )
    _write_png(Path(out_path), pixels, YT_W, YT_H)
    return Path(out_path)
