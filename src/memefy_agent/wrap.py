"""Transparent PTY proxy (memefy-wrap) for single-window iTerm2/SSH meme display."""

from __future__ import annotations

import argparse
import base64
import codecs
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import struct
import sys
import termios
import time
import tty
from typing import Any
import unicodedata

from memefy_agent.media import (
    _read_valid_png,
    encode_kitty_image,
    render_ansi_halfblock,
)
from memefy_agent.watch import default_state_file, read_latest_meme

_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_ANSI_TOKEN_RE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
)
_TRAILING_RESET_RE = re.compile(
    r"(?:\x1b\[[0-?]*[ -/]*m|\x1b\]8;;[^\x07\x1b]*(?:\x07|\x1b\\))+"
)
_IMAGE_EXT_RE = r"\.(?:png|jpe?g|gif|webp|avif|bmp|svg)"
_IMAGE_LINE_RE = re.compile(
    rf"🖼\ufe0f?\s*Image:[\s\S]{{0,240}}?→\s*(/[\s\S]{{1,400}}?{_IMAGE_EXT_RE})(?=\s|$|[\"'`)\]])",
    re.IGNORECASE,
)
_IMAGE_PREFIX_RE = re.compile(r"🖼\ufe0f?\s*Image:", re.IGNORECASE)
_BLANK_LINE_RE = re.compile(r"\n[ \t]*\r?\n")
_FRAME_EMOJI_BYTES = "🖼".encode("utf-8")
DEFAULT_INLINE_IDLE_SEC = 0.55
DEFAULT_INLINE_REPAINT_COOLDOWN_SEC = 0.8


def _resolve_inline_idle_sec() -> float:
    raw = os.environ.get("MEMEFY_INLINE_IDLE_MS", "").strip()
    if not raw:
        return DEFAULT_INLINE_IDLE_SEC
    try:
        ms = float(raw)
    except ValueError:
        return DEFAULT_INLINE_IDLE_SEC
    return max(0.1, min(5.0, ms / 1000.0))


def strip_ansi(text: str) -> str:
    """Remove CSI and OSC ANSI escape sequences from terminal output."""
    return _OSC_RE.sub("", _CSI_RE.sub("", text))


def _strip_ansi_with_map(text: str) -> tuple[str, list[int]]:
    """Strip CSI/OSC sequences while mapping each retained char index to text."""
    stripped_parts: list[str] = []
    index_map: list[int] = []
    pos = 0
    for match in _ANSI_TOKEN_RE.finditer(text):
        start, end = match.span()
        if start > pos:
            chunk = text[pos:start]
            stripped_parts.append(chunk)
            index_map.extend(range(pos, start))
        pos = end
    if pos < len(text):
        chunk = text[pos:]
        stripped_parts.append(chunk)
        index_map.extend(range(pos, len(text)))
    return "".join(stripped_parts), index_map


def _resolve_candidate_path(raw: str) -> str | None:
    """Resolve a raw extracted path (including soft-wrapped lines) if it exists."""
    candidates = (
        raw.strip().strip("\"'`"),
        re.sub(r"[ \t]*\r?\n[ \t]*", "", raw).strip().strip("\"'`"),
        re.sub(r"\s+", "", raw).strip().strip("\"'`"),
    )
    for candidate in candidates:
        if not candidate:
            continue
        try:
            if Path(candidate).is_file():
                return candidate
        except OSError:
            continue
    return None


def find_image_span(text: str) -> tuple[int, int, str] | None:
    """Find the first valid '🖼 Image: ... → /path' span in text as (start, end, path)."""
    cleaned, index_map = _strip_ansi_with_map(text)
    for match in _IMAGE_LINE_RE.finditer(cleaned):
        resolved = _resolve_candidate_path(match.group(1))
        if resolved is None:
            continue
        start_c, end_c = match.span()
        if start_c >= len(index_map) or end_c <= start_c:
            continue
        raw_start = index_map[start_c]
        raw_end = index_map[end_c - 1] + 1
        trailing = _TRAILING_RESET_RE.match(text, raw_end)
        if trailing is not None:
            raw_end = trailing.end()
        return raw_start, raw_end, resolved
    return None


def extract_image_path_from_text(text: str) -> str | None:
    """Extract an existing local image path from an agy CLI '🖼 Image: ... → /path' line."""
    cleaned = strip_ansi(text)
    matches = _IMAGE_LINE_RE.findall(cleaned)
    for raw in reversed(matches):
        resolved = _resolve_candidate_path(raw)
        if resolved is not None:
            return resolved
    return None


def encode_iterm2_sized(
    image_path: str | Path,
    *,
    width_cells: int = 18,
    height_cells: int = 8,
) -> str | None:
    """Encode an image or animated GIF as an iTerm2 inline image escape sequence."""
    path = Path(image_path).expanduser()
    if not path.is_file():
        return None
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if not raw:
        return None
    b64_name = base64.b64encode(path.name.encode("utf-8")).decode("ascii")
    b64_data = base64.b64encode(raw).decode("ascii")
    w = max(2, int(width_cells))
    h = max(1, int(height_cells))
    return (
        f"\x1b]1337;File=name={b64_name};size={len(raw)};"
        f"inline=1;width={w};height={h};preserveAspectRatio=1:{b64_data}\x07"
    )


def _encode_payload(
    image_path: str | Path,
    *,
    renderer: str = "iterm2",
    width_cells: int = 18,
    height_cells: int = 8,
) -> tuple[str, str | None]:
    kind = renderer.strip().lower()
    payload: str | None = None
    if kind == "iterm2":
        payload = encode_iterm2_sized(
            image_path, width_cells=width_cells, height_cells=height_cells
        )
    elif kind == "kitty":
        png_bytes = _read_valid_png(str(image_path))
        if png_bytes is not None:
            payload = encode_kitty_image(png_bytes)
    elif kind == "ansi":
        payload = render_ansi_halfblock(image_path, width=max(8, width_cells))
    return kind, payload


def build_inline_replacement(
    image_path: str | Path,
    *,
    renderer: str = "iterm2",
    width_cells: int = 18,
    height_cells: int = 8,
) -> bytes | None:
    """Build inline terminal image bytes to replace an '🖼 Image: ...' line in-place."""
    _, payload = _encode_payload(
        image_path,
        renderer=renderer,
        width_cells=width_cells,
        height_cells=height_cells,
    )
    if not payload:
        return None
    return f"\x1b[0m{payload}\x1b[0m".encode("utf-8")


def build_image_injection(
    image_path: str | Path,
    *,
    renderer: str = "iterm2",
    mode: str = "inline",
    cols: int = 80,
    width_cells: int = 18,
    height_cells: int = 8,
    row: int = 2,
) -> bytes | None:
    """Build raw terminal bytes to inject an image in overlay or inline mode."""
    kind, payload = _encode_payload(
        image_path,
        renderer=renderer,
        width_cells=width_cells,
        height_cells=height_cells,
    )

    if not payload:
        return None

    if mode == "inline":
        return f"\r\n{payload}\r\n".encode("utf-8")

    col = max(1, cols - max(2, width_cells) - 1)
    start_row = max(1, row)
    if kind == "ansi" and "\n" in payload:
        lines = payload.splitlines()
        positioned = "".join(
            f"\x1b[{start_row + idx};{col}H{line}" for idx, line in enumerate(lines)
        )
        return f"\x1b7{positioned}\x1b8".encode("utf-8")
    return f"\x1b7\x1b[{start_row};{col}H{payload}\x1b8".encode("utf-8")


class InlineImageStreamFilter:
    """Stream filter that replaces '🖼 Image: ... → /path' spans with inline images."""

    _MAX_BUFFER_BYTES = 8192
    _PREFIX_TIMEOUT_SEC = 0.2
    _MATCH_TIMEOUT_SEC = 2.5

    def __init__(
        self,
        *,
        renderer: str = "iterm2",
        width_cells: int = 18,
        height_cells: int = 8,
    ) -> None:
        self._renderer = renderer
        self._width_cells = width_cells
        self._height_cells = height_cells
        self._prefix_hold = bytearray()
        self._prefix_started = 0.0
        self._buf = bytearray()
        self._buf_started = 0.0
        self._buffering = False

    @property
    def is_buffering(self) -> bool:
        """Return True while buffering a potential image marker or UTF-8 prefix."""
        return self._buffering or bool(self._prefix_hold)

    def _trailing_prefix_len(self, data: bytes) -> int:
        max_len = min(len(_FRAME_EMOJI_BYTES) - 1, len(data))
        for k in range(max_len, 0, -1):
            if data.endswith(_FRAME_EMOJI_BYTES[:k]):
                return k
        return 0

    def _current_timeout(self, cleaned: str) -> float:
        return (
            self._MATCH_TIMEOUT_SEC
            if _IMAGE_PREFIX_RE.match(cleaned)
            else self._PREFIX_TIMEOUT_SEC
        )

    def _should_abort_buffer(self, cleaned: str, now: float) -> bool:
        if len(self._buf) > self._MAX_BUFFER_BYTES:
            return True
        if now - self._buf_started >= self._current_timeout(cleaned):
            return True
        if _BLANK_LINE_RE.search(cleaned):
            return True
        if len(cleaned) >= 16 and not _IMAGE_PREFIX_RE.match(cleaned):
            return True
        return False

    def feed(self, chunk: bytes, now: float | None = None) -> bytes:
        """Consume raw PTY bytes and return filtered bytes safe to write to stdout."""
        ts = time.monotonic() if now is None else now
        out = bytearray()
        pending = bytes(self._prefix_hold) + chunk
        self._prefix_hold.clear()

        while pending:
            if not self._buffering:
                idx = pending.find(_FRAME_EMOJI_BYTES)
                if idx == -1:
                    hold_len = self._trailing_prefix_len(pending)
                    if hold_len:
                        out.extend(pending[:-hold_len])
                        self._prefix_hold.extend(pending[-hold_len:])
                        self._prefix_started = ts
                    else:
                        out.extend(pending)
                    break
                out.extend(pending[:idx])
                self._buffering = True
                self._buf.clear()
                self._buf_started = ts
                pending = pending[idx:]
                continue

            self._buf.extend(pending)
            pending = b""
            text = bytes(self._buf).decode("utf-8", errors="surrogateescape")
            span = find_image_span(text)
            if span is not None:
                raw_start, raw_end, img_path = span
                replacement = build_inline_replacement(
                    img_path,
                    renderer=self._renderer,
                    width_cells=self._width_cells,
                    height_cells=self._height_cells,
                )
                out.extend(text[:raw_start].encode("utf-8", errors="surrogateescape"))
                if replacement is not None:
                    out.extend(replacement)
                else:
                    out.extend(
                        text[raw_start:raw_end].encode("utf-8", errors="surrogateescape")
                    )
                rest = text[raw_end:].encode("utf-8", errors="surrogateescape")
                self._buf.clear()
                self._buffering = False
                pending = rest
                continue

            cleaned = strip_ansi(text)
            if self._should_abort_buffer(cleaned, ts):
                out.extend(self._buf)
                self._buf.clear()
                self._buffering = False

        return bytes(out)

    def poll_flush(self, now: float | None = None) -> bytes:
        """Flush buffered bytes if the match timeout has elapsed."""
        ts = time.monotonic() if now is None else now
        out = bytearray()
        if self._buffering:
            cleaned = strip_ansi(bytes(self._buf).decode("utf-8", errors="surrogateescape"))
            if ts - self._buf_started >= self._current_timeout(cleaned):
                out.extend(self._buf)
                self._buf.clear()
                self._buffering = False
        if self._prefix_hold and (ts - self._prefix_started >= self._PREFIX_TIMEOUT_SEC):
            out.extend(self._prefix_hold)
            self._prefix_hold.clear()
        return bytes(out)

    def flush(self) -> bytes:
        """Flush any remaining buffered bytes at EOF."""
        out = bytes(self._buf) + bytes(self._prefix_hold)
        self._buf.clear()
        self._prefix_hold.clear()
        self._buffering = False
        return out


def _char_display_width(ch: str) -> int:
    if not ch or ch in ("\ufe0e", "\ufe0f", "\u200d"):
        return 0
    if unicodedata.category(ch) in ("Mn", "Mc", "Me"):
        return 0
    code = ord(ch)
    if 0x1F300 <= code <= 0x1FAFF:
        return 2
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    return 1


class TerminalScreen:
    """Lightweight VT100/ANSI screen tracker for idle-time inline image replacement."""

    def __init__(self, rows: int = 24, cols: int = 80) -> None:
        self.rows = max(4, int(rows))
        self.cols = max(10, int(cols))
        self.cur_row = 0
        self.cur_col = 0
        self.in_sync_update = False
        self._cur_sgr = ""
        self._saved_cursor = (0, 0)
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._state = "normal"
        self._csi_buf = ""
        self._osc_buf = ""
        self._chars: list[list[str]] = []
        self._sgrs: list[list[str]] = []
        self._reset_grid()

    def _reset_grid(self) -> None:
        self._chars = [[" "] * self.cols for _ in range(self.rows)]
        self._sgrs = [[""] * self.cols for _ in range(self.rows)]

    def resize(self, rows: int, cols: int) -> None:
        new_rows = max(4, int(rows))
        new_cols = max(10, int(cols))
        if new_rows == self.rows and new_cols == self.cols:
            return
        old_chars = self._chars
        old_sgrs = self._sgrs
        self.rows = new_rows
        self.cols = new_cols
        self._reset_grid()
        copy_rows = min(len(old_chars), new_rows)
        start_old = max(0, len(old_chars) - copy_rows)
        for idx in range(copy_rows):
            src_c = old_chars[start_old + idx]
            src_s = old_sgrs[start_old + idx]
            limit = min(len(src_c), new_cols)
            self._chars[idx][:limit] = src_c[:limit]
            self._sgrs[idx][:limit] = src_s[:limit]
        self.cur_row = max(0, min(self.rows - 1, self.cur_row - start_old))
        self.cur_col = max(0, min(self.cols - 1, self.cur_col))

    def _scroll_up(self, count: int = 1) -> None:
        for _ in range(count):
            self._chars.pop(0)
            self._sgrs.pop(0)
            self._chars.append([" "] * self.cols)
            self._sgrs.append([""] * self.cols)

    def _scroll_down(self, count: int = 1) -> None:
        for _ in range(count):
            self._chars.pop()
            self._sgrs.pop()
            self._chars.insert(0, [" "] * self.cols)
            self._sgrs.insert(0, [""] * self.cols)

    def _newline(self) -> None:
        if self.cur_row >= self.rows - 1:
            self._scroll_up(1)
        else:
            self.cur_row += 1

    def _clear_row(self, row: int, start_col: int = 0, end_col: int | None = None) -> None:
        if not (0 <= row < self.rows):
            return
        end = self.cols if end_col is None else min(self.cols, end_col)
        for c in range(max(0, start_col), end):
            self._chars[row][c] = " "
            self._sgrs[row][c] = ""

    def _put_char(self, ch: str) -> None:
        w = _char_display_width(ch)
        if w == 0:
            # Attach zero-width modifiers (like \ufe0f) to the preceding cell if possible.
            col = self.cur_col - 1
            row = self.cur_row
            if col >= 0:
                if self._chars[row][col] == "" and col - 1 >= 0:
                    col -= 1
                if self._chars[row][col] != " ":
                    self._chars[row][col] += ch
            return

        if self.cur_col + w > self.cols:
            self.cur_col = 0
            self._newline()

        row = self.cur_row
        col = self.cur_col
        # Clean up any wide character we are partially overwriting.
        if self._chars[row][col] == "" and col - 1 >= 0:
            self._chars[row][col - 1] = " "
            self._sgrs[row][col - 1] = ""
        if col + 1 < self.cols and self._chars[row][col + 1] == "":
            self._chars[row][col + 1] = " "
            self._sgrs[row][col + 1] = ""

        self._chars[row][col] = ch
        self._sgrs[row][col] = self._cur_sgr
        if w == 2 and col + 1 < self.cols:
            if col + 2 < self.cols and self._chars[row][col + 2] == "":
                self._chars[row][col + 2] = " "
                self._sgrs[row][col + 2] = ""
            self._chars[row][col + 1] = ""
            self._sgrs[row][col + 1] = self._cur_sgr
        self.cur_col = min(self.cols, col + w)

    def _parse_params(self, raw: str, default: int = 1) -> list[int]:
        if not raw:
            return [default]
        out: list[int] = []
        for part in raw.split(";"):
            if part.isdigit():
                out.append(int(part))
            else:
                out.append(default)
        return out

    def _handle_csi(self, raw_seq: str, final: str) -> None:
        if raw_seq.startswith("?"):
            if raw_seq == "?2026":
                if final == "h":
                    self.in_sync_update = True
                elif final == "l":
                    self.in_sync_update = False
            elif raw_seq in ("?1049", "?1047", "?47") and final in ("h", "l"):
                self._reset_grid()
                self.cur_row = 0
                self.cur_col = 0
            return

        if final == "m":
            if not raw_seq or raw_seq == "0":
                self._cur_sgr = ""
            else:
                self._cur_sgr = f"\x1b[{raw_seq}m"
            return

        if final == "A":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self.cur_row = max(0, self.cur_row - n)
        elif final == "B":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self.cur_row = min(self.rows - 1, self.cur_row + n)
        elif final == "C":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self.cur_col = min(self.cols - 1, self.cur_col + n)
        elif final == "D":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self.cur_col = max(0, self.cur_col - n)
        elif final == "E":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self.cur_row = min(self.rows - 1, self.cur_row + n)
            self.cur_col = 0
        elif final == "F":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self.cur_row = max(0, self.cur_row - n)
            self.cur_col = 0
        elif final == "G":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self.cur_col = max(0, min(self.cols - 1, n - 1))
        elif final in ("H", "f"):
            parts = self._parse_params(raw_seq, 1)
            r = parts[0] if len(parts) >= 1 else 1
            c = parts[1] if len(parts) >= 2 else 1
            self.cur_row = max(0, min(self.rows - 1, r - 1))
            self.cur_col = max(0, min(self.cols - 1, c - 1))
        elif final == "K":
            mode = self._parse_params(raw_seq, 0)[0]
            if mode == 0:
                self._clear_row(self.cur_row, self.cur_col, self.cols)
            elif mode == 1:
                self._clear_row(self.cur_row, 0, self.cur_col + 1)
            elif mode == 2:
                self._clear_row(self.cur_row, 0, self.cols)
        elif final == "J":
            mode = self._parse_params(raw_seq, 0)[0]
            if mode == 0:
                self._clear_row(self.cur_row, self.cur_col, self.cols)
                for r in range(self.cur_row + 1, self.rows):
                    self._clear_row(r)
            elif mode == 1:
                for r in range(0, self.cur_row):
                    self._clear_row(r)
                self._clear_row(self.cur_row, 0, self.cur_col + 1)
            elif mode in (2, 3):
                self._reset_grid()
                if mode == 2:
                    self.cur_row = 0
                    self.cur_col = 0
        elif final == "L":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            for _ in range(min(n, self.rows - self.cur_row)):
                self._chars.pop()
                self._sgrs.pop()
                self._chars.insert(self.cur_row, [" "] * self.cols)
                self._sgrs.insert(self.cur_row, [""] * self.cols)
        elif final == "M":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            for _ in range(min(n, self.rows - self.cur_row)):
                self._chars.pop(self.cur_row)
                self._sgrs.pop(self.cur_row)
                self._chars.append([" "] * self.cols)
                self._sgrs.append([""] * self.cols)
        elif final == "S":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self._scroll_up(n)
        elif final == "T":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self._scroll_down(n)
        elif final == "d":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self.cur_row = max(0, min(self.rows - 1, n - 1))
        elif final == "`":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self.cur_col = max(0, min(self.cols - 1, n - 1))
        elif final == "X":
            n = max(1, self._parse_params(raw_seq, 1)[0])
            self._clear_row(self.cur_row, self.cur_col, self.cur_col + n)
        elif final == "s":
            self._saved_cursor = (self.cur_row, self.cur_col)
        elif final == "u":
            self.cur_row, self.cur_col = self._saved_cursor

    def feed(self, data: bytes) -> None:
        """Feed raw PTY bytes into the screen model."""
        text = self._decoder.decode(data, final=False)
        for ch in text:
            if self._state == "normal":
                if ch == "\x1b":
                    self._state = "esc"
                elif ch == "\r":
                    self.cur_col = 0
                elif ch == "\n":
                    self._newline()
                elif ch == "\b":
                    self.cur_col = max(0, self.cur_col - 1)
                elif ch == "\t":
                    next_tab = min(self.cols - 1, ((self.cur_col // 8) + 1) * 8)
                    self.cur_col = next_tab
                elif ord(ch) >= 32:
                    self._put_char(ch)
            elif self._state == "esc":
                if ch == "[":
                    self._state = "csi"
                    self._csi_buf = ""
                elif ch == "]":
                    self._state = "osc"
                    self._osc_buf = ""
                elif ch == "7":
                    self._saved_cursor = (self.cur_row, self.cur_col)
                    self._state = "normal"
                elif ch == "8":
                    self.cur_row, self.cur_col = self._saved_cursor
                    self._state = "normal"
                elif ch in ("(", ")", "*", "+"):
                    self._state = "charset"
                elif ch in ("P", "_"):
                    self._state = "osc"
                    self._osc_buf = ""
                else:
                    self._state = "normal"
            elif self._state == "charset":
                self._state = "normal"
            elif self._state == "csi":
                if "@" <= ch <= "~":
                    self._handle_csi(self._csi_buf, ch)
                    self._state = "normal"
                else:
                    self._csi_buf += ch
            elif self._state == "osc":
                if ch == "\x07":
                    self._state = "normal"
                elif ch == "\x1b":
                    self._state = "osc_esc"
                else:
                    self._osc_buf += ch
            elif self._state == "osc_esc":
                self._state = "normal"

    def _screen_text_with_offsets(self) -> tuple[str, list[int]]:
        row_strings: list[str] = []
        row_offsets: list[int] = []
        pos = 0
        for r in range(self.rows):
            line = "".join(self._chars[r]).rstrip()
            row_offsets.append(pos)
            row_strings.append(line)
            pos += len(line) + 1
        return "\n".join(row_strings), row_offsets

    def visible_image_paths(self) -> set[str]:
        """Return all resolved existing image paths currently visible on screen."""
        screen_text, _ = self._screen_text_with_offsets()
        paths: set[str] = set()
        for match in _IMAGE_LINE_RE.finditer(screen_text):
            resolved = _resolve_candidate_path(match.group(1))
            if resolved is not None:
                paths.add(resolved)
        return paths

    def find_image_block(
        self, exclude_paths: set[str] | None = None
    ) -> tuple[int, int, str] | None:
        """Find the bottom-most visible '🖼 Image: ... → /path' block as (start_row, end_row, path)."""
        screen_text, row_offsets = self._screen_text_with_offsets()

        def _row_at(offset: int) -> int:
            for r in range(self.rows - 1, -1, -1):
                if offset >= row_offsets[r]:
                    return r
            return 0

        matches = list(_IMAGE_LINE_RE.finditer(screen_text))
        for match in reversed(matches):
            resolved = _resolve_candidate_path(match.group(1))
            if resolved is None:
                continue
            if exclude_paths and resolved in exclude_paths:
                continue
            start_row = _row_at(match.start())
            end_row = _row_at(max(match.start(), match.end() - 1))
            return start_row, end_row, resolved
        return None

    def last_non_empty_row(self) -> int:
        for r in range(self.rows - 1, -1, -1):
            if any(c not in (" ", "") for c in self._chars[r]):
                return r
        return 0

    def render_rows(self, start_row: int, end_row: int) -> list[str]:
        """Render rows [start_row..end_row] with preserved SGR colors."""
        rendered: list[str] = []
        for r in range(max(0, start_row), min(self.rows - 1, end_row) + 1):
            last_col = -1
            for c in range(self.cols - 1, -1, -1):
                if self._chars[r][c] not in (" ", "") or self._sgrs[r][c]:
                    last_col = c
                    break
            if last_col < 0:
                rendered.append("")
                continue
            parts: list[str] = []
            cur_sgr = ""
            for c in range(last_col + 1):
                ch = self._chars[r][c]
                if ch == "":
                    continue
                sgr = self._sgrs[r][c]
                if sgr != cur_sgr:
                    parts.append(sgr if sgr else "\x1b[0m")
                    cur_sgr = sgr
                parts.append(ch)
            if cur_sgr:
                parts.append("\x1b[0m")
            rendered.append("".join(parts))
        return rendered

    def clear_rows(self, start_row: int, end_row: int) -> None:
        """Clear rows [start_row..end_row] so the replaced marker is not matched again."""
        for r in range(max(0, start_row), min(self.rows - 1, end_row) + 1):
            self._clear_row(r)

    def apply_inline_replacement(
        self,
        start_row: int,
        end_row: int,
        image_rows: int,
        bottom_row: int,
        target_offset: int | None,
    ) -> None:
        """Synchronize screen buffer and cursor after replacing [start_row..end_row] with an image."""
        img_h = max(1, int(image_rows))
        prefix_chars = self._chars[:start_row]
        prefix_sgrs = self._sgrs[:start_row]
        image_chars = [[" "] * self.cols for _ in range(img_h)]
        image_sgrs = [[""] * self.cols for _ in range(img_h)]
        has_prompt = bottom_row > end_row
        prompt_chars = self._chars[end_row + 1 : bottom_row + 1] if has_prompt else []
        prompt_sgrs = self._sgrs[end_row + 1 : bottom_row + 1] if has_prompt else []

        combined_chars = prefix_chars + image_chars + prompt_chars
        combined_sgrs = prefix_sgrs + image_sgrs + prompt_sgrs
        overflow = max(0, len(combined_chars) - self.rows)
        if overflow > 0:
            combined_chars = combined_chars[overflow:]
            combined_sgrs = combined_sgrs[overflow:]
        while len(combined_chars) < self.rows:
            combined_chars.append([" "] * self.cols)
            combined_sgrs.append([""] * self.cols)

        self._chars = combined_chars
        self._sgrs = combined_sgrs
        if prompt_chars and target_offset is not None and 0 <= target_offset < len(prompt_chars):
            self.cur_row = max(
                0, min(self.rows - 1, start_row + img_h + target_offset - overflow)
            )
        else:
            self.cur_row = max(0, min(self.rows - 1, start_row + img_h - overflow))
            self.cur_col = 0


def _build_screen_inline_replacement_entry(
    screen: TerminalScreen,
    *,
    renderer: str = "iterm2",
    width_cells: int = 18,
    height_cells: int = 8,
    exclude_paths: set[str] | None = None,
    lock_height: bool = True,
) -> tuple[bytes, str] | None:
    """Replace the visible '🖼 Image: ... → /path' marker in-place and return (patch, path)."""
    found = screen.find_image_block(exclude_paths=exclude_paths)
    if found is None:
        return None
    start_row, end_row, img_path = found
    block_rows = max(1, end_row - start_row + 1)
    last_non_empty = screen.last_non_empty_row()
    has_below = last_non_empty > end_row or screen.cur_row > end_row
    bottom_row = max(last_non_empty, screen.cur_row) if has_below else end_row
    prompt_rows = screen.render_rows(end_row + 1, bottom_row) if has_below else []
    effective_height = max(1, int(height_cells))
    if has_below:
        if lock_height:
            effective_height = min(effective_height, block_rows)
        else:
            effective_height = min(effective_height, max(2, screen.rows - len(prompt_rows) - 1))

    kind, payload = _encode_payload(
        img_path,
        renderer=renderer,
        width_cells=width_cells,
        height_cells=effective_height,
    )
    if not payload:
        return None

    image_rows = (
        max(1, payload.count("\n") + 1) if kind == "ansi" else effective_height
    )

    up = screen.cur_row - start_row
    seq: list[str] = ["\x1b[?2026h"]
    if up > 0:
        seq.append(f"\x1b[{up}A\r")
    elif up < 0:
        seq.append(f"\x1b[{-up}B\r")
    else:
        seq.append("\r")
    seq.append("\x1b[J")
    seq.append(f"\x1b[0m{payload}\x1b[0m\r\n")

    target_offset: int | None = None
    if prompt_rows:
        seq.append("\r\n".join(prompt_rows))
        target_offset = screen.cur_row - (end_row + 1)
        if 0 <= target_offset < len(prompt_rows):
            back_up = (len(prompt_rows) - 1) - target_offset
            if back_up > 0:
                seq.append(f"\x1b[{back_up}A")
            seq.append("\r")
            if screen.cur_col > 0:
                seq.append(f"\x1b[{screen.cur_col}C")

    seq.append("\x1b[?2026l")
    screen.apply_inline_replacement(
        start_row,
        end_row,
        image_rows,
        bottom_row,
        target_offset if prompt_rows else None,
    )
    return "".join(seq).encode("utf-8"), img_path


def build_screen_inline_replacement(
    screen: TerminalScreen,
    *,
    renderer: str = "iterm2",
    width_cells: int = 18,
    height_cells: int = 8,
    exclude_paths: set[str] | None = None,
    lock_height: bool = True,
) -> bytes | None:
    """Replace the visible '🖼 Image: ... → /path' marker in-place while preserving any prompt below."""
    entry = _build_screen_inline_replacement_entry(
        screen,
        renderer=renderer,
        width_cells=width_cells,
        height_cells=height_cells,
        exclude_paths=exclude_paths,
        lock_height=lock_height,
    )
    return entry[0] if entry is not None else None


def _write_all(fd: int, data: bytes) -> None:
    """Write all bytes to fd, handling partial writes, EINTR, and EAGAIN."""
    view = memoryview(data)
    offset = 0
    total = len(view)
    while offset < total:
        try:
            written = os.write(fd, view[offset:])
        except InterruptedError:
            continue
        except BlockingIOError:
            select.select([], [fd], [], 0.1)
            continue
        if written <= 0:
            raise OSError("short write returned 0 bytes")
        offset += written


def _get_winsize(fd: int) -> tuple[int, int] | None:
    try:
        packed = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\x00" * 8)
        rows, cols, _, _ = struct.unpack("HHHH", packed)
        return rows, cols
    except OSError:
        return None


def _sync_winsize(src_fd: int, dst_fd: int) -> int:
    try:
        packed = fcntl.ioctl(src_fd, termios.TIOCGWINSZ, b"\x00" * 8)
        fcntl.ioctl(dst_fd, termios.TIOCSWINSZ, packed)
        _, cols, _, _ = struct.unpack("HHHH", packed)
        return cols if cols > 0 else 80
    except OSError:
        return shutil.get_terminal_size((80, 24)).columns


def _effective_overlay_width(width: int, cols: int) -> int:
    """Clamp overlay width so narrow split panes keep enough readable space."""
    return max(2, min(int(width), max(8, int(cols) // 3)))


def _state_signature(state_file: Path) -> tuple[float, Any] | None:
    try:
        if not state_file.is_file():
            return None
        mtime = state_file.stat().st_mtime
    except OSError:
        return None
    record = read_latest_meme(state_file)
    if record is None:
        return None
    return (mtime, record.get("timestamp"))


def run_pty_proxy(
    cmd: list[str],
    *,
    renderer: str = "iterm2",
    mode: str = "inline",
    width: int = 18,
    height: int = 8,
    row: int = 2,
    state_file: Path | None = None,
    stream_detect: bool = True,
    lock_height: bool = True,
) -> int:
    """Run cmd inside a transparent PTY and inject meme images on trigger."""
    target_state = state_file or default_state_file()
    last_state_sig = _state_signature(target_state)
    last_injected_path: str | None = None
    last_injected_at = 0.0

    stdin_fd = sys.stdin.fileno()
    stdout_fd = sys.stdout.fileno()
    is_tty = os.isatty(stdin_fd)
    old_tty_attrs = termios.tcgetattr(stdin_fd) if is_tty else None

    pid, master_fd = pty.fork()
    if pid == 0:
        os.environ["MEMEFY_WRAPPED"] = "1"
        os.execvp(cmd[0], cmd)

    winsize = _get_winsize(stdin_fd) if is_tty else None
    rows, cols = winsize if winsize else (24, 80)
    if is_tty:
        cols = _sync_winsize(stdin_fd, master_fd)
        winsize = _get_winsize(stdin_fd)
        if winsize:
            rows, cols = winsize

    is_stdout_tty = os.isatty(stdout_fd)
    use_inline_screen = mode == "inline" and stream_detect and is_tty and is_stdout_tty
    use_inline_filter = mode == "inline" and stream_detect and not use_inline_screen
    use_overlay_pin = mode == "overlay" and is_tty and is_stdout_tty
    screen = TerminalScreen(rows=rows, cols=cols) if use_inline_screen else None
    stream_filter = (
        InlineImageStreamFilter(
            renderer=renderer, width_cells=width, height_cells=height
        )
        if use_inline_filter
        else None
    )

    active_overlay_path: str | None = None
    overlay_dirty = False
    last_output_at = 0.0

    def _on_sigwinch(_signum: int, _frame: Any) -> None:
        nonlocal cols, rows, overlay_dirty, last_output_at
        if is_tty:
            cols = _sync_winsize(stdin_fd, master_fd)
            ws = _get_winsize(stdin_fd)
            if ws:
                rows, cols = ws
            if screen is not None:
                screen.resize(rows, cols)
            if use_overlay_pin and active_overlay_path is not None:
                overlay_dirty = True
                last_output_at = time.monotonic()

    prev_sigwinch = signal.getsignal(signal.SIGWINCH)
    signal.signal(signal.SIGWINCH, _on_sigwinch)

    replaced_at: dict[str, float] = {}
    repaint_retry_at = 0.0
    inline_idle_sec = _resolve_inline_idle_sec()
    debug_log_path = os.environ.get("MEMEFY_WRAP_DEBUG_LOG", "").strip()

    def _paint_overlay(img_path: str) -> None:
        data = build_image_injection(
            img_path,
            renderer=renderer,
            mode="overlay",
            cols=cols,
            width_cells=_effective_overlay_width(width, cols),
            height_cells=height,
            row=row,
        )
        if data:
            _write_all(stdout_fd, data)

    def _maybe_inject(img_path: str) -> None:
        nonlocal last_injected_path, last_injected_at
        now = time.monotonic()
        if img_path == last_injected_path and (now - last_injected_at) < 2.0:
            return
        data = build_image_injection(
            img_path,
            renderer=renderer,
            mode=mode,
            cols=cols,
            width_cells=_effective_overlay_width(width, cols) if mode == "overlay" else width,
            height_cells=height,
            row=row,
        )
        if data:
            _write_all(stdout_fd, data)
            last_injected_path = img_path
            last_injected_at = now

    def _maybe_replace_screen_inline(
        now: float | None = None, *, bypass_cooldown: bool = False
    ) -> bool:
        if screen is None or screen.in_sync_update:
            return True
        ts = time.monotonic() if now is None else now
        cooldown_paths = (
            set()
            if bypass_cooldown
            else {
                p
                for p, t in replaced_at.items()
                if (ts - t) < DEFAULT_INLINE_REPAINT_COOLDOWN_SEC
            }
        )
        pre_block = (
            screen.find_image_block(exclude_paths=cooldown_paths)
            if debug_log_path
            else None
        )
        entry = _build_screen_inline_replacement_entry(
            screen,
            renderer=renderer,
            width_cells=width,
            height_cells=height,
            exclude_paths=cooldown_paths,
            lock_height=lock_height,
        )
        if entry is not None:
            patch, img_path = entry
            _write_all(stdout_fd, patch)
            replaced_at[img_path] = ts
            if debug_log_path and pre_block is not None:
                try:
                    record = {
                        "path": img_path,
                        "start_row": pre_block[0],
                        "end_row": pre_block[1],
                        "cur_row_after": screen.cur_row,
                        "rows": screen.rows,
                        "cols": screen.cols,
                    }
                    with Path(debug_log_path).expanduser().open(
                        "a", encoding="utf-8"
                    ) as fh:
                        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                except OSError:
                    pass
            return True
        return not (cooldown_paths and screen.find_image_block() is not None)

    rolling_text = ""
    try:
        if old_tty_attrs is not None:
            tty.setraw(stdin_fd)

        watch_fds = [master_fd, stdin_fd] if is_tty else [master_fd]
        while True:
            idle_pending = (
                (screen is not None and (last_output_at > 0.0 or repaint_retry_at > 0.0))
                or (stream_filter is not None and stream_filter.is_buffering)
                or (use_overlay_pin and overlay_dirty and active_overlay_path is not None)
            )
            timeout = 0.05 if idle_pending else 0.2
            try:
                ready, _, _ = select.select(watch_fds, [], [], timeout)
            except InterruptedError:
                continue

            if master_fd in ready:
                try:
                    chunk = os.read(master_fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                if stream_filter is not None:
                    out = stream_filter.feed(chunk)
                    if out:
                        _write_all(stdout_fd, out)
                else:
                    _write_all(stdout_fd, chunk)
                    if screen is not None:
                        screen.feed(chunk)
                        reappeared = (
                            screen.find_image_block()
                            if not screen.in_sync_update
                            else None
                        )
                        if reappeared is not None and reappeared[2] in replaced_at:
                            _maybe_replace_screen_inline(
                                time.monotonic(), bypass_cooldown=True
                            )
                            last_output_at = 0.0
                            repaint_retry_at = 0.0
                        else:
                            last_output_at = time.monotonic()
                            repaint_retry_at = 0.0
                    elif use_overlay_pin:
                        last_output_at = time.monotonic()
                        if active_overlay_path is not None:
                            overlay_dirty = True
                        if stream_detect:
                            rolling_text = (
                                rolling_text + chunk.decode("utf-8", errors="ignore")
                            )[-4096:]
                            found = extract_image_path_from_text(rolling_text)
                            if found:
                                active_overlay_path = found
                                overlay_dirty = True
                                rolling_text = ""
                    elif stream_detect:
                        rolling_text = (
                            rolling_text + chunk.decode("utf-8", errors="ignore")
                        )[-4096:]
                        found = extract_image_path_from_text(rolling_text)
                        if found:
                            _maybe_inject(found)
                            rolling_text = ""

            if stream_filter is not None:
                flushed = stream_filter.poll_flush()
                if flushed:
                    _write_all(stdout_fd, flushed)

            now = time.monotonic()
            if (
                screen is not None
                and last_output_at > 0.0
                and (now - last_output_at) >= inline_idle_sec
                and not screen.in_sync_update
            ):
                done = _maybe_replace_screen_inline(now)
                last_output_at = 0.0
                repaint_retry_at = 0.0 if done else now + 0.15

            if (
                screen is not None
                and repaint_retry_at > 0.0
                and now >= repaint_retry_at
                and not screen.in_sync_update
            ):
                done = _maybe_replace_screen_inline(now)
                repaint_retry_at = 0.0 if done else now + 0.15

            if (
                use_overlay_pin
                and overlay_dirty
                and active_overlay_path is not None
                and (time.monotonic() - last_output_at) >= 0.22
            ):
                _paint_overlay(active_overlay_path)
                overlay_dirty = False
                last_output_at = 0.0

            if is_tty and stdin_fd in ready:
                try:
                    user_bytes = os.read(stdin_fd, 1024)
                except OSError:
                    break
                if not user_bytes:
                    break
                if screen is not None and (b"\r" in user_bytes or b"\n" in user_bytes):
                    replaced_at.clear()
                _write_all(master_fd, user_bytes)

            if not use_inline_filter:
                sig = _state_signature(target_state)
                if sig is not None and sig != last_state_sig:
                    last_state_sig = sig
                    record = read_latest_meme(target_state)
                    if record and isinstance(record.get("path"), str):
                        if use_inline_screen:
                            replaced_at.pop(record["path"], None)
                        elif use_overlay_pin:
                            candidate = record["path"]
                            if Path(candidate).is_file():
                                active_overlay_path = candidate
                                overlay_dirty = True
                                if last_output_at == 0.0:
                                    _paint_overlay(active_overlay_path)
                                    overlay_dirty = False
                        else:
                            _maybe_inject(record["path"])

        if stream_filter is not None:
            tail = stream_filter.flush()
            if tail:
                _write_all(stdout_fd, tail)
        if screen is not None:
            _maybe_replace_screen_inline()
        if use_overlay_pin and overlay_dirty and active_overlay_path is not None:
            _paint_overlay(active_overlay_path)
    finally:
        signal.signal(signal.SIGWINCH, prev_sigwinch)
        if old_tty_attrs is not None:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, old_tty_attrs)
        try:
            os.close(master_fd)
        except OSError:
            pass

    _, status = os.waitpid(pid, 0)
    if os.WIFEXITED(status):
        return os.WEXITSTATUS(status)
    if os.WIFSIGNALED(status):
        return 128 + os.WTERMSIG(status)
    return 1


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for memefy-wrap."""
    parser = argparse.ArgumentParser(
        prog="memefy-wrap",
        description="Wrap a CLI (like agy) in a transparent PTY to inject inline memes in iTerm2/SSH.",
    )
    parser.add_argument(
        "--renderer",
        choices=("iterm2", "kitty", "ansi"),
        default="iterm2",
        help="Image protocol to inject (default: iterm2).",
    )
    parser.add_argument(
        "--mode",
        choices=("overlay", "inline"),
        default="inline",
        help="inline (at end of reply, default) or overlay (top-right corner).",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=18,
        help="Image width in terminal cells (default: 18).",
    )
    parser.add_argument(
        "--height",
        type=int,
        default=8,
        help="Image height in terminal cells (default: 8).",
    )
    parser.add_argument(
        "--row",
        type=int,
        default=2,
        help="Top row for overlay mode (default: 2).",
    )
    parser.add_argument(
        "--state-file",
        default=None,
        help="Path to latest.json state file (default: ~/.memefy/latest.json).",
    )
    parser.add_argument(
        "--no-stream-detect",
        action="store_true",
        help="Disable detecting '🖼 Image: ... → /path' from wrapped stdout.",
    )
    parser.add_argument(
        "--no-lock-height",
        action="store_true",
        help="Allow inline images to expand taller than the replaced text rows (may shift TUI layouts).",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Command to wrap (e.g. agy).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute memefy-wrap."""
    parser = build_parser()
    args = parser.parse_args(argv)
    cmd = list(args.command)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        parser.print_help()
        return 2

    state_path = (
        Path(args.state_file).expanduser() if args.state_file else default_state_file()
    )
    env_lock = os.environ.get("MEMEFY_INLINE_LOCK_HEIGHT", "").strip().lower()
    lock_height = (not args.no_lock_height) and (env_lock not in ("0", "false", "no", "off"))
    return run_pty_proxy(
        cmd,
        renderer=args.renderer,
        mode=args.mode,
        width=args.width,
        height=args.height,
        row=args.row,
        state_file=state_path,
        stream_detect=not args.no_stream_detect,
        lock_height=lock_height,
    )


if __name__ == "__main__":
    sys.exit(main())
