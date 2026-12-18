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

from memefy_agent.media import (
    _read_valid_png,
    encode_kitty_image,
    render_ansi_halfblock,
)
from memefy_agent.watch import default_state_file, read_latest_meme

_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_IMAGE_LINE_RE = re.compile(r"🖼\s*Image:[\s\S]{0,120}?→\s*(/[^\r\n]+)")


def strip_ansi(text: str) -> str:
    """Remove CSI and OSC ANSI escape sequences from terminal output."""
    return _OSC_RE.sub("", _CSI_RE.sub("", text))


def extract_image_path_from_text(text: str) -> str | None:
    """Extract an existing local image path from an agy CLI '🖼 Image: ... → /path' line."""
    cleaned = strip_ansi(text)
    matches = _IMAGE_LINE_RE.findall(cleaned)
    for raw in reversed(matches):
        candidate = raw.strip().strip("\"'`")
        if candidate and Path(candidate).is_file():
            return candidate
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
    if not state_file.is_file():
        return None
    try:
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

    rolling_text = ""
    try:
        if old_tty_attrs is not None:
            tty.setraw(stdin_fd)

        watch_fds = [master_fd, stdin_fd] if is_tty else [master_fd]
        while True:
            try:
                ready, _, _ = select.select(watch_fds, [], [], 0.2)
            except InterruptedError:
                continue

            if master_fd in ready:
                try:
                    chunk = os.read(master_fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                os.write(stdout_fd, chunk)
                if stream_detect:
                    rolling_text = (
                        rolling_text + chunk.decode("utf-8", errors="ignore")
                    )[-4096:]
                    found = extract_image_path_from_text(rolling_text)
                    if found:
                        _maybe_inject(found)
                        rolling_text = ""

            if is_tty and stdin_fd in ready:
                try:
                    user_bytes = os.read(stdin_fd, 1024)
                except OSError:
                    break
                if not user_bytes:
                    break
                os.write(master_fd, user_bytes)

            sig = _state_signature(target_state)
            if sig is not None and sig != last_state_sig:
                last_state_sig = sig
                record = read_latest_meme(target_state)
                if record and isinstance(record.get("path"), str):
                    _maybe_inject(record["path"])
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
