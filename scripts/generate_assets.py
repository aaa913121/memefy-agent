"""Generate deterministic 128x128 RGBA PNG sticker assets and manifest using stdlib only."""

from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import zlib

SIZE = 128
RGBA = tuple[int, int, int, int]
ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "assets"
STICKERS_DIR = ASSETS_DIR / "stickers"

WHITE: RGBA = (255, 255, 255, 255)
CREAM: RGBA = (252, 248, 236, 255)
DARK_INK: RGBA = (32, 38, 48, 255)
CONE_ORANGE: RGBA = (245, 130, 32, 255)
GOLD: RGBA = (250, 212, 92, 255)


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack("!I", len(payload)) + tag + payload + struct.pack("!I", crc)


def _encode_rgba_png(width: int, height: int, pixels: bytearray) -> bytes:
    stride = width * 4
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # PNG filter type 0 (None)
        start = y * stride
        rows.extend(pixels[start : start + stride])
    ihdr = struct.pack("!IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def _new_canvas(size: int = SIZE, bg: RGBA = (0, 0, 0, 0)) -> bytearray:
    buf = bytearray(size * size * 4)
    if bg[3] != 0:
        for i in range(0, len(buf), 4):
            buf[i : i + 4] = bytes(bg)
    return buf


def _put_pixel(buf: bytearray, size: int, x: int, y: int, color: RGBA) -> None:
    if 0 <= x < size and 0 <= y < size:
        idx = (y * size + x) * 4
        buf[idx : idx + 4] = bytes(color)


def _draw_rounded_badge(
    buf: bytearray,
    size: int,
    margin: int,
    radius: int,
    fill: RGBA,
    border: RGBA,
    border_w: int = 5,
) -> None:
    x0, y0 = margin, margin
    x1, y1 = size - 1 - margin, size - 1 - margin
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            dx = max(x0 + radius - x, 0, x - (x1 - radius))
            dy = max(y0 + radius - y, 0, y - (y1 - radius))
            dist = math.hypot(dx, dy)
            if dist <= radius:
                if (
                    x < x0 + border_w
                    or x > x1 - border_w
                    or y < y0 + border_w
                    or y > y1 - border_w
                    or dist > radius - border_w
                ):
                    _put_pixel(buf, size, x, y, border)
                else:
                    _put_pixel(buf, size, x, y, fill)


def _draw_circle(
    buf: bytearray, size: int, cx: float, cy: float, radius: float, color: RGBA
) -> None:
    r2 = radius * radius
    for y in range(max(0, int(cy - radius) - 1), min(size, int(cy + radius) + 2)):
        for x in range(max(0, int(cx - radius) - 1), min(size, int(cx + radius) + 2)):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r2:
                _put_pixel(buf, size, x, y, color)


def _draw_ring(
    buf: bytearray,
    size: int,
    cx: float,
    cy: float,
    outer_r: float,
    inner_r: float,
    color: RGBA,
) -> None:
    o2, i2 = outer_r * outer_r, inner_r * inner_r
    for y in range(max(0, int(cy - outer_r) - 1), min(size, int(cy + outer_r) + 2)):
        for x in range(max(0, int(cx - outer_r) - 1), min(size, int(cx + outer_r) + 2)):
            d2 = (x - cx) ** 2 + (y - cy) ** 2
            if i2 <= d2 <= o2:
                _put_pixel(buf, size, x, y, color)


def _draw_rect(
    buf: bytearray, size: int, x0: int, y0: int, x1: int, y1: int, color: RGBA
) -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            _put_pixel(buf, size, x, y, color)


def _draw_segment(
    buf: bytearray,
    size: int,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    color: RGBA,
) -> None:
    dx, dy = x1 - x0, y1 - y0
    len2 = dx * dx + dy * dy
    steps = max(1, int(math.hypot(dx, dy) * 2))
    if len2 == 0:
        _draw_circle(buf, size, x0, y0, radius, color)
        return
    for i in range(steps + 1):
        t = i / steps
        _draw_circle(buf, size, x0 + dx * t, y0 + dy * t, radius, color)


def _draw_trapezoid(
    buf: bytearray,
    size: int,
    top_y: int,
    bot_y: int,
    top_half_w: float,
    bot_half_w: float,
    cx: float,
    color: RGBA,
) -> None:
    span = max(1, bot_y - top_y)
    for y in range(top_y, bot_y + 1):
        t = (y - top_y) / span
        hw = top_half_w + (bot_half_w - top_half_w) * t
        for x in range(int(cx - hw), int(cx + hw) + 1):
            _put_pixel(buf, size, x, y, color)


def _render_fix_passed() -> bytearray:
    buf = _new_canvas()
    _draw_rounded_badge(buf, SIZE, 8, 22, (34, 158, 92, 255), (20, 110, 62, 255))
    _draw_segment(buf, SIZE, 34, 66, 56, 88, 7.5, WHITE)
    _draw_segment(buf, SIZE, 56, 88, 94, 42, 7.5, WHITE)
    return buf


def _render_test_failed() -> bytearray:
    buf = _new_canvas()
    _draw_rounded_badge(buf, SIZE, 8, 22, (56, 84, 122, 255), (36, 56, 84, 255))
    # Magnifying glass lens & handle
    _draw_ring(buf, SIZE, 58, 56, 26, 19, WHITE)
    _draw_segment(buf, SIZE, 76, 74, 96, 94, 6.0, WHITE)
    # Deadpan bug inside lens
    _draw_circle(buf, SIZE, 58, 58, 10, GOLD)
    _draw_circle(buf, SIZE, 58, 46, 5, DARK_INK)
    _draw_segment(buf, SIZE, 46, 54, 70, 54, 1.8, DARK_INK)
    _draw_segment(buf, SIZE, 46, 62, 70, 62, 1.8, DARK_INK)
    return buf


def _render_handoff_delivered() -> bytearray:
    buf = _new_canvas()
    _draw_rounded_badge(buf, SIZE, 8, 22, (217, 138, 38, 255), (160, 96, 20, 255))
    # Envelope / parcel
    _draw_rect(buf, SIZE, 28, 40, 100, 88, CREAM)
    _draw_segment(buf, SIZE, 28, 42, 64, 68, 3.2, (160, 96, 20, 255))
    _draw_segment(buf, SIZE, 100, 42, 64, 68, 3.2, (160, 96, 20, 255))
    _draw_rect(buf, SIZE, 28, 40, 100, 44, (160, 96, 20, 255))
    _draw_rect(buf, SIZE, 28, 84, 100, 88, (160, 96, 20, 255))
    return buf


def _render_handoff_claimed() -> bytearray:
    buf = _new_canvas()
    _draw_rounded_badge(buf, SIZE, 8, 22, (24, 148, 158, 255), (14, 100, 108, 255))
    # Twin relay rings
    _draw_ring(buf, SIZE, 49, 64, 21, 14, WHITE)
    _draw_ring(buf, SIZE, 79, 64, 21, 14, GOLD)
    _draw_segment(buf, SIZE, 56, 86, 64, 94, 4.0, WHITE)
    _draw_segment(buf, SIZE, 64, 94, 78, 80, 4.0, WHITE)
    return buf


def _render_blocked() -> bytearray:
    buf = _new_canvas()
    _draw_rounded_badge(buf, SIZE, 8, 22, (182, 54, 48, 255), (126, 32, 28, 255))
    # Traffic cone with white stripe
    _draw_trapezoid(buf, SIZE, 30, 88, 7, 25, 64, CONE_ORANGE)
    _draw_trapezoid(buf, SIZE, 52, 66, 13.5, 18, 64, WHITE)
    _draw_rect(buf, SIZE, 32, 86, 96, 95, CREAM)
    return buf


ASSET_SPECS = [
    {
        "id": "fix_passed",
        "render": _render_fix_passed,
        "alt": "[圖片：綠色通關徽章，標示修復與測試通過]",
        "kaomoji_fallback": "(￣^￣)ゞ",
        "scenarios": ["fix_passed", "done"],
    },
    {
        "id": "test_failed",
        "render": _render_test_failed,
        "alt": "[圖片：冷靜盯著小蟲的圖示，標示測試失敗待排查]",
        "kaomoji_fallback": "(・_・)",
        "scenarios": ["test_failed"],
    },
    {
        "id": "handoff_delivered",
        "render": _render_handoff_delivered,
        "alt": "[圖片：已送達桌面的交接包裹圖示，等待對方領取]",
        "kaomoji_fallback": "( ˘ω˘ )っ",
        "scenarios": ["handoff_delivered"],
    },
    {
        "id": "handoff_claimed",
        "render": _render_handoff_claimed,
        "alt": "[圖片：已領取接棒的雙環標記，標示對方已接手]",
        "kaomoji_fallback": "(ง •̀_•́)ง",
        "scenarios": ["handoff_claimed"],
    },
    {
        "id": "blocked",
        "render": _render_blocked,
        "alt": "[圖片：橘紅色施工三角錐圖示，標示外部依賴受阻]",
        "kaomoji_fallback": "(›´ω`‹ )",
        "scenarios": ["blocked", "board_post"],
    },
]


def main() -> int:
    STICKERS_DIR.mkdir(parents=True, exist_ok=True)
    manifest_assets = []
    for spec in ASSET_SPECS:
        asset_id = spec["id"]
        rel_file = f"stickers/{asset_id}.png"
        out_path = ASSETS_DIR / rel_file
        canvas = spec["render"]()
        out_path.write_bytes(_encode_rgba_png(SIZE, SIZE, canvas))
        manifest_assets.append(
            {
                "id": asset_id,
                "file": rel_file,
                "source": "original:generated-by-scripts/generate_assets.py",
                "license": "MIT",
                "alt": spec["alt"],
                "kaomoji_fallback": spec["kaomoji_fallback"],
                "scenarios": spec["scenarios"],
                "approved": True,
                "width": SIZE,
                "height": SIZE,
            }
        )

    manifest = {
        "schema_version": "1.0",
        "assets": manifest_assets,
    }
    (ASSETS_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Generated {len(manifest_assets)} assets under {ASSETS_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
