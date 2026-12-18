"""Zero-dependency image header dimension parser and safety validation."""

from __future__ import annotations

from pathlib import Path
import struct

MAX_IMAGE_DIMENSION = 4096
MAX_IMAGE_PIXELS = 4096 * 4096

_SOF_MARKERS = frozenset(
    {
        0xC0,
        0xC1,
        0xC2,
        0xC3,
        0xC5,
        0xC6,
        0xC7,
        0xC9,
        0xCA,
        0xCB,
        0xCD,
        0xCE,
        0xCF,
    }
)
_STANDALONE_JPEG_MARKERS = frozenset({0x01, 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8})


def _parse_png_dimensions(raw: bytes) -> tuple[int, int] | None:
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", raw[16:24])
    if width <= 0 or height <= 0:
        return None
    return width, height


def _parse_gif_dimensions(raw: bytes) -> tuple[int, int] | None:
    if len(raw) < 10 or not raw.startswith((b"GIF87a", b"GIF89a")):
        return None
    width, height = struct.unpack("<HH", raw[6:10])
    if width <= 0 or height <= 0:
        return None
    return width, height


def _parse_webp_dimensions(raw: bytes) -> tuple[int, int] | None:
    if len(raw) < 16 or raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
        return None
    chunk_type = raw[12:16]
    if chunk_type == b"VP8 ":
        if len(raw) < 30 or raw[23:26] != b"\x9d\x01\x2a":
            return None
        raw_w, raw_h = struct.unpack("<HH", raw[26:30])
        width = raw_w & 0x3FFF
        height = raw_h & 0x3FFF
        return (width, height) if width > 0 and height > 0 else None
    if chunk_type == b"VP8L":
        if len(raw) < 25 or raw[20] != 0x2F:
            return None
        (bits,) = struct.unpack("<I", raw[21:25])
        width = (bits & 0x3FFF) + 1
        height = ((bits >> 14) & 0x3FFF) + 1
        return (width, height) if width > 0 and height > 0 else None
    if chunk_type == b"VP8X":
        if len(raw) < 30:
            return None
        width = int.from_bytes(raw[24:27], "little") + 1
        height = int.from_bytes(raw[27:30], "little") + 1
        return (width, height) if width > 0 and height > 0 else None
    return None


def _parse_jpeg_dimensions(raw: bytes) -> tuple[int, int] | None:
    if len(raw) < 4 or raw[:2] != b"\xff\xd8":
        return None
    pos = 2
    size = len(raw)
    while pos < size:
        while pos < size and raw[pos] != 0xFF:
            pos += 1
        while pos < size and raw[pos] == 0xFF:
            pos += 1
        if pos >= size:
            return None
        marker = raw[pos]
        pos += 1
        if marker in (0xD9, 0xDA):  # EOI / SOS
            return None
        if marker in _STANDALONE_JPEG_MARKERS:
            continue
        if pos + 2 > size:
            return None
        (seg_len,) = struct.unpack(">H", raw[pos : pos + 2])
        if seg_len < 2 or pos + seg_len > size:
            return None
        if marker in _SOF_MARKERS:
            if seg_len < 7 or pos + 7 > size:
                return None
            height, width = struct.unpack(">HH", raw[pos + 3 : pos + 7])
            if width <= 0 or height <= 0:
                return None
            return width, height
        pos += seg_len
    return None


def parse_image_dimensions(data: bytes) -> tuple[int, int] | None:
    """Parse (width, height) from PNG, GIF, JPEG, or WebP bytes without external deps."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 10:
        return None
    raw = bytes(data)
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return _parse_png_dimensions(raw)
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return _parse_gif_dimensions(raw)
    if raw[:4] == b"RIFF" and len(raw) >= 12 and raw[8:12] == b"WEBP":
        return _parse_webp_dimensions(raw)
    if raw[:2] == b"\xff\xd8":
        return _parse_jpeg_dimensions(raw)
    return None


def read_image_dimensions(
    path: Path | str, max_read_bytes: int = 65536
) -> tuple[int, int] | None:
    """Read image header bytes from disk and return (width, height) or None."""
    try:
        with Path(path).expanduser().open("rb") as fh:
            raw = fh.read(max(64, int(max_read_bytes)))
    except OSError:
        return None
    return parse_image_dimensions(raw)


def validate_image_dimensions(
    data: bytes,
    *,
    max_dimension: int = MAX_IMAGE_DIMENSION,
    max_pixels: int = MAX_IMAGE_PIXELS,
    require_dimensions: bool = False,
) -> tuple[bool, tuple[int, int] | None, str | None]:
    """Validate parsed image dimensions against safety ceilings."""
    dims = parse_image_dimensions(data)
    if dims is None:
        if require_dimensions:
            return False, None, "corrupt_image_header"
        return True, None, None
    width, height = dims
    if width > max_dimension or height > max_dimension:
        return False, dims, "dimension_exceeds_limit"
    if width * height > max_pixels:
        return False, dims, "pixels_exceed_limit"
    return True, dims, None
