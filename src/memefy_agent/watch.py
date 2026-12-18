"""Shared latest-meme state bridge and terminal side-pane watcher (memefy-watch)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

from memefy_agent.media import (
    TerminalProfile,
    _read_valid_png,
    detect_terminal_profile,
    encode_iterm2_image,
    encode_kitty_image,
    render_ansi_halfblock,
    render_unicode_blocks,
)

ALLOWED_RENDERERS = ("auto", "iterm2", "kitty", "ansi", "blocks")


def default_state_file() -> Path:
    """Return the shared state file path for the latest selected meme."""
    env_override = os.environ.get("MEMEFY_STATE_FILE", "").strip()
    if env_override:
        return Path(env_override).expanduser()
    return Path.home() / ".memefy" / "latest.json"


def write_latest_meme(
    meme_path: str | Path,
    *,
    mood: str = "",
    alt: str = "",
    state_file: Path | str | None = None,
) -> Path | None:
    """Atomically publish the latest meme path and metadata to state_file."""
    target = Path(state_file).expanduser() if state_file else default_state_file()
    resolved = Path(meme_path).expanduser().resolve()
    payload = {
        "path": str(resolved),
        "mood": mood,
        "alt": alt,
        "timestamp": time.time(),
    }
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".latest-", suffix=".json.tmp", dir=str(target.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except OSError:
        return None
    return target


def read_latest_meme(state_file: Path | str | None = None) -> dict[str, Any] | None:
    """Read and validate the latest meme state record, returning None if invalid."""
    target = Path(state_file).expanduser() if state_file else default_state_file()
    try:
        if not target.is_file():
            return None
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    raw_path = data.get("path")
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    meme_file = Path(raw_path).expanduser()
    try:
        if not meme_file.is_file():
            return None
    except OSError:
        return None
    return data


def _encode_iterm2_file(path: Path, width_cells: int = 20) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if not raw:
        return None
    return encode_iterm2_image(raw, path.name, width_cells=max(4, width_cells))


def render_watch_frame(
    image_path: str | Path,
    *,
    renderer: str = "auto",
    width: int = 20,
    profile: TerminalProfile | None = None,
) -> tuple[str, str]:
    """Render an image for a terminal pane using native protocols or ANSI/Unicode fallback."""
    path = Path(image_path).expanduser()
    mode = renderer.strip().lower()
    if mode not in ALLOWED_RENDERERS:
        mode = "auto"

    prof = profile or detect_terminal_profile()

    if mode == "iterm2":
        encoded = _encode_iterm2_file(path, width_cells=width)
        if encoded is not None:
            return encoded, "iterm2"
    elif mode == "kitty":
        png_bytes = _read_valid_png(str(path))
        if png_bytes is not None:
            return encode_kitty_image(png_bytes), "kitty"
    elif mode == "ansi":
        ansi = render_ansi_halfblock(path, width=width)
        if ansi is not None:
            return ansi, "ansi"
    elif mode == "blocks":
        blocks = render_unicode_blocks(path, width=width)
        if blocks is not None:
            return blocks, "blocks"
    else:
        if prof.supports_iterm2:
            encoded = _encode_iterm2_file(path, width_cells=width)
            if encoded is not None:
                return encoded, "iterm2"
        if prof.supports_kitty:
            png_bytes = _read_valid_png(str(path))
            if png_bytes is not None:
                return encode_kitty_image(png_bytes), "kitty"
        ansi = render_ansi_halfblock(path, width=width)
        if ansi is not None:
            return ansi, "ansi"

    blocks = render_unicode_blocks(path, width=width)
    if blocks is not None:
        return blocks, "blocks"
    return str(path), "plain"


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for memefy-watch."""
    parser = argparse.ArgumentParser(
        prog="memefy-watch",
        description="Watch ~/.memefy/latest.json and display memes in a terminal side pane.",
    )
    parser.add_argument(
        "--state-file",
        default=None,
        help="Path to latest.json state file (default: ~/.memefy/latest.json).",
    )
    parser.add_argument(
        "--renderer",
        choices=ALLOWED_RENDERERS,
        default="auto",
        help="Image renderer backend (default: auto).",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=20,
        help="Width in terminal cells for iTerm2/ANSI/block renderers (default: 20).",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.3,
        help="Polling interval in seconds (default: 0.3).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Render the current meme in state-file once and exit.",
    )
    parser.add_argument(
        "--image",
        default=None,
        help="Render a specific image file immediately and exit.",
    )
    return parser


def _clear_and_print(content: str) -> None:
    sys.stdout.write("\x1b[2J\x1b[H" + content + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    """Execute memefy-watch."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.image:
        frame, _ = render_watch_frame(
            args.image, renderer=args.renderer, width=args.width
        )
        sys.stdout.write(frame + "\n")
        sys.stdout.flush()
        return 0

    state_path = (
        Path(args.state_file).expanduser() if args.state_file else default_state_file()
    )

    if args.once:
        record = read_latest_meme(state_path)
        if record is None:
            return 1
        frame, _ = render_watch_frame(
            record["path"], renderer=args.renderer, width=args.width
        )
        sys.stdout.write(frame + "\n")
        sys.stdout.flush()
        return 0

    last_key: tuple[float, str, Any] | None = None
    _clear_and_print(f"memefy-watch: waiting for {state_path} ...")
    try:
        while True:
            if state_path.is_file():
                try:
                    mtime = state_path.stat().st_mtime
                except OSError:
                    mtime = 0.0
                record = read_latest_meme(state_path)
                if record is not None:
                    key = (mtime, str(record["path"]), record.get("timestamp"))
                    if key != last_key:
                        last_key = key
                        frame, _ = render_watch_frame(
                            record["path"], renderer=args.renderer, width=args.width
                        )
                        _clear_and_print(frame)
            time.sleep(max(0.05, args.interval))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
