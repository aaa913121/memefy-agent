"""Transparent PTY proxy (memefy-wrap) for single-window iTerm2/SSH meme display."""

from __future__ import annotations

import argparse
import base64
import fcntl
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
    rf"🖼\ufe0f?\s*Image:[\s\S]{{0,160}}?→\s*(/[\s\S]{{1,400}}?{_IMAGE_EXT_RE})(?=\s|$|[\"'`)\]])",
    re.IGNORECASE,
)
_IMAGE_PREFIX_RE = re.compile(r"🖼\ufe0f?\s*Image:", re.IGNORECASE)
_BLANK_LINE_RE = re.compile(r"\n[ \t]*\r?\n")
_FRAME_EMOJI_BYTES = "🖼".encode("utf-8")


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
    h = max(2, int(height_cells))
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

    _MAX_BUFFER_BYTES = 1536
    _BUFFER_TIMEOUT_SEC = 0.15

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

    def _should_abort_buffer(self, cleaned: str, now: float) -> bool:
        if len(self._buf) > self._MAX_BUFFER_BYTES:
            return True
        if now - self._buf_started >= self._BUFFER_TIMEOUT_SEC:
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
        if self._buffering and (ts - self._buf_started >= self._BUFFER_TIMEOUT_SEC):
            out.extend(self._buf)
            self._buf.clear()
            self._buffering = False
        if self._prefix_hold and (ts - self._prefix_started >= self._BUFFER_TIMEOUT_SEC):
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

    cols = _sync_winsize(stdin_fd, master_fd) if is_tty else 80

    def _on_sigwinch(_signum: int, _frame: Any) -> None:
        nonlocal cols
        if is_tty:
            cols = _sync_winsize(stdin_fd, master_fd)

    prev_sigwinch = signal.getsignal(signal.SIGWINCH)
    signal.signal(signal.SIGWINCH, _on_sigwinch)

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
            width_cells=width,
            height_cells=height,
            row=row,
        )
        if data:
            os.write(stdout_fd, data)
            last_injected_path = img_path
            last_injected_at = now

    use_inline_filter = mode == "inline" and stream_detect
    stream_filter = (
        InlineImageStreamFilter(
            renderer=renderer, width_cells=width, height_cells=height
        )
        if use_inline_filter
        else None
    )

    rolling_text = ""
    try:
        if old_tty_attrs is not None:
            tty.setraw(stdin_fd)

        watch_fds = [master_fd, stdin_fd] if is_tty else [master_fd]
        while True:
            timeout = 0.05 if (stream_filter and stream_filter.is_buffering) else 0.2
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
                        os.write(stdout_fd, out)
                else:
                    os.write(stdout_fd, chunk)
                    if stream_detect:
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
                    os.write(stdout_fd, flushed)

            if is_tty and stdin_fd in ready:
                try:
                    user_bytes = os.read(stdin_fd, 1024)
                except OSError:
                    break
                if not user_bytes:
                    break
                os.write(master_fd, user_bytes)

            if not use_inline_filter:
                sig = _state_signature(target_state)
                if sig is not None and sig != last_state_sig:
                    last_state_sig = sig
                    record = read_latest_meme(target_state)
                    if record and isinstance(record.get("path"), str):
                        _maybe_inject(record["path"])

        if stream_filter is not None:
            tail = stream_filter.flush()
            if tail:
                os.write(stdout_fd, tail)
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
    return run_pty_proxy(
        cmd,
        renderer=args.renderer,
        mode=args.mode,
        width=args.width,
        height=args.height,
        row=args.row,
        state_file=state_path,
        stream_detect=not args.no_stream_detect,
    )


if __name__ == "__main__":
    sys.exit(main())
