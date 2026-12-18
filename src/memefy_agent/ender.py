"""Reply-ending meme renderer and CLI for Orca, Markdown UI, and terminals."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import html
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
from typing import Any, Collection, Sequence

from memefy_agent.events import is_hard_stop_message
from memefy_agent.library import MemeFile, normalize_mood, pick_meme, scan_meme_dirs
from memefy_agent.media import (
    _read_valid_png,
    detect_terminal_profile,
    encode_iterm2_image,
    encode_kitty_image,
)
from memefy_agent.sources import DEFAULT_CACHE_DIR, HttpGetFn, fetch_remote_meme
from memefy_agent.watch import write_latest_meme

MAX_ORCA_HTML_BYTES = 512 * 1024
REMOTE_PROVIDERS = frozenset({"classic", "klipy", "giphy", "meme-api"})


@dataclass(frozen=True)
class MemeEndResult:
    """Result of selecting and formatting a reply-ending meme."""

    emitted: bool
    host: str
    mood: str
    meme_path: str | None
    alt: str | None
    directive: str | None
    html_file: str | None
    copied_image: str | None
    reason: str | None
    contains_escape_codes: bool
    provider: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize result into a JSON-compatible dictionary."""
        return {
            "emitted": self.emitted,
            "host": self.host,
            "mood": self.mood,
            "meme_path": self.meme_path,
            "alt": self.alt,
            "directive": self.directive,
            "html_file": self.html_file,
            "copied_image": self.copied_image,
            "reason": self.reason,
            "contains_escape_codes": self.contains_escape_codes,
            "provider": self.provider,
        }


def build_orca_visual_html(
    image_filename: str, alt: str, caption: str | None = None
) -> str:
    """Build a self-contained Orca inline-visual HTML card referencing a local image."""
    safe_src = html.escape(image_filename, quote=True)
    safe_alt = html.escape(alt, quote=True)
    caption_block = ""
    if isinstance(caption, str) and caption.strip():
        safe_cap = html.escape(caption.strip())
        caption_block = f'\n  <p class="memefy-cap">{safe_cap}</p>'
    return (
        "<!doctype html>\n"
        '<html lang="zh-Hant">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        "<style>\n"
        "  html, body {\n"
        "    margin: 0;\n"
        "    padding: 0;\n"
        "    background: transparent;\n"
        "  }\n"
        "  .memefy-img {\n"
        "    display: block;\n"
        "    max-width: 340px;\n"
        "    width: 100%;\n"
        "    height: auto;\n"
        "    border-radius: var(--radius, 10px);\n"
        "  }\n"
        "  .memefy-cap {\n"
        "    margin: 6px 0 0 0;\n"
        "    font-family: var(--font-sans, system-ui, -apple-system, sans-serif);\n"
        "    font-size: 12px;\n"
        "    line-height: 1.4;\n"
        "    color: var(--muted-foreground, #666666);\n"
        "  }\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f'  <img class="memefy-img" src="{safe_src}" alt="{safe_alt}">'
        f"{caption_block}\n"
        "</body>\n"
        "</html>\n"
    )


def _resolve_host(host: str, scratch_dir: Path | str | None) -> str:
    mode = host.strip().lower()
    if mode in ("orca", "markdown", "terminal"):
        return mode
    if scratch_dir is not None or os.environ.get("ORCA_CHAT_SCRATCH_DIR", "").strip():
        return "orca"
    profile = detect_terminal_profile()
    if profile.in_ssh or profile.in_tmux or profile.columns < 60:
        return "terminal"
    return "markdown"


def _resolve_meme(
    *,
    norm_mood: str,
    source: str,
    allow_online: bool,
    meme_dirs: Sequence[Path | str] | None,
    cache_dir: Path | str | None,
    exclude_paths: Collection[str],
    seed: int | None,
    query: str | None,
    subreddit: str | None,
    http_get: HttpGetFn | None,
) -> tuple[MemeFile | None, str | None, str | None]:
    src = source.strip().lower()
    if src in ("local", "auto"):
        memes = scan_meme_dirs(meme_dirs)
        picked = pick_meme(memes, norm_mood, exclude_paths=exclude_paths, seed=seed)
        if picked is not None:
            return picked, "local", None

    if allow_online or src in REMOTE_PROVIDERS:
        remote_provider = "auto" if src in ("local", "auto") else src
        target_cache = Path(cache_dir).expanduser() if cache_dir is not None else DEFAULT_CACHE_DIR
        fetched, used = fetch_remote_meme(
            norm_mood,
            provider=remote_provider,
            cache_dir=target_cache,
            exclude_paths=exclude_paths,
            query=query,
            subreddit=subreddit,
            seed=seed,
            http_get=http_get,
        )
        if fetched is not None:
            return fetched, used, None
        return None, None, used or "no_matching_meme"

    return None, None, "no_matching_meme"


def render_meme_ender(
    *,
    mood: str,
    host: str = "auto",
    source: str = "local",
    allow_online: bool = False,
    meme_dirs: Sequence[Path | str] | None = None,
    cache_dir: Path | str | None = None,
    scratch_dir: Path | str | None = None,
    exclude_paths: Collection[str] = (),
    caption: str | None = None,
    message: str = "",
    hard_stop: bool = False,
    seed: int | None = None,
    emit_protocol: bool = False,
    query: str | None = None,
    subreddit: str | None = None,
    http_get: HttpGetFn | None = None,
) -> MemeEndResult:
    """Pick a fitting local or remote real meme and emit host-appropriate ending directive."""
    norm_mood = normalize_mood(mood)
    resolved_host = _resolve_host(host, scratch_dir)

    # Hard-stop ALWAYS executes first: zero filesystem writes and zero network calls.
    if hard_stop or is_hard_stop_message(message):
        return MemeEndResult(
            emitted=False,
            host=resolved_host,
            mood=norm_mood,
            meme_path=None,
            alt=None,
            directive=None,
            html_file=None,
            copied_image=None,
            reason="hard_stop",
            contains_escape_codes=False,
            provider=None,
        )

    meme, provider_used, miss_reason = _resolve_meme(
        norm_mood=norm_mood,
        source=source,
        allow_online=allow_online,
        meme_dirs=meme_dirs,
        cache_dir=cache_dir,
        exclude_paths=exclude_paths,
        seed=seed,
        query=query,
        subreddit=subreddit,
        http_get=http_get,
    )
    if meme is None:
        return MemeEndResult(
            emitted=False,
            host=resolved_host,
            mood=norm_mood,
            meme_path=None,
            alt=None,
            directive=None,
            html_file=None,
            copied_image=None,
            reason=miss_reason or "no_matching_meme",
            contains_escape_codes=False,
            provider=None,
        )

    if resolved_host == "orca":
        raw_scratch = (
            Path(scratch_dir)
            if scratch_dir is not None
            else Path(os.environ.get("ORCA_CHAT_SCRATCH_DIR", "").strip())
            if os.environ.get("ORCA_CHAT_SCRATCH_DIR", "").strip()
            else None
        )
        if raw_scratch is not None:
            try:
                raw_scratch.mkdir(parents=True, exist_ok=True)
                hex_id = secrets.token_hex(4)
                img_name = f"memefy-img-{hex_id}{meme.ext}"
                html_name = f"memefy-card-{hex_id}.html"
                img_dest = raw_scratch / img_name
                html_dest = raw_scratch / html_name
                shutil.copyfile(meme.path, img_dest)
                html_text = build_orca_visual_html(img_name, meme.alt, caption=caption)
                if len(html_text.encode("utf-8")) >= MAX_ORCA_HTML_BYTES:
                    raise ValueError("Orca visual HTML exceeds 512 KB limit")
                html_dest.write_text(html_text, encoding="utf-8")
                return MemeEndResult(
                    emitted=True,
                    host="orca",
                    mood=norm_mood,
                    meme_path=meme.path,
                    alt=meme.alt,
                    directive=f'::orca-visual{{file="{html_name}"}}',
                    html_file=str(html_dest),
                    copied_image=str(img_dest),
                    reason=None,
                    contains_escape_codes=False,
                    provider=provider_used,
                )
            except (OSError, ValueError):
                pass
        return MemeEndResult(
            emitted=True,
            host="markdown",
            mood=norm_mood,
            meme_path=meme.path,
            alt=meme.alt,
            directive=f"![{meme.alt}]({meme.path})",
            html_file=None,
            copied_image=None,
            reason="orca_scratch_unavailable",
            contains_escape_codes=False,
            provider=provider_used,
        )

    if resolved_host == "terminal":
        profile = detect_terminal_profile()
        if (
            emit_protocol
            and (profile.supports_iterm2 or profile.supports_kitty)
            and meme.ext == ".png"
        ):
            png_bytes = _read_valid_png(meme.path)
            if png_bytes is not None:
                payload = (
                    encode_iterm2_image(png_bytes, meme.name)
                    if profile.supports_iterm2
                    else encode_kitty_image(png_bytes)
                )
                return MemeEndResult(
                    emitted=True,
                    host="terminal",
                    mood=norm_mood,
                    meme_path=meme.path,
                    alt=meme.alt,
                    directive=payload,
                    html_file=None,
                    copied_image=None,
                    reason=None,
                    contains_escape_codes=True,
                    provider=provider_used,
                )
        return MemeEndResult(
            emitted=True,
            host="terminal",
            mood=norm_mood,
            meme_path=meme.path,
            alt=meme.alt,
            directive=meme.alt,
            html_file=None,
            copied_image=None,
            reason="terminal_alt_fallback",
            contains_escape_codes=False,
            provider=provider_used,
        )

    return MemeEndResult(
        emitted=True,
        host="markdown",
        mood=norm_mood,
        meme_path=meme.path,
        alt=meme.alt,
        directive=f"![{meme.alt}]({meme.path})",
        html_file=None,
        copied_image=None,
        reason=None,
        contains_escape_codes=False,
        provider=provider_used,
    )


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for memefy-agent reply-ender."""
    parser = argparse.ArgumentParser(
        prog="memefy-agent-ender",
        description="Pick a fitting real meme and print an Orca/Markdown/terminal directive.",
    )
    parser.add_argument(
        "--mood",
        required=True,
        help="Target mood or folder tag (e.g. fixed, broken, waiting, claimed, or custom).",
    )
    parser.add_argument(
        "--host",
        choices=("auto", "orca", "markdown", "terminal"),
        default="auto",
        help="Target rendering host (default: auto).",
    )
    parser.add_argument(
        "--source",
        choices=("local", "auto", "classic", "klipy", "giphy", "meme-api"),
        default="local",
        help="Meme source priority (default: local).",
    )
    parser.add_argument(
        "--allow-online",
        action="store_true",
        help="Allow fetching from online real-meme providers if local folder has no match.",
    )
    parser.add_argument(
        "--meme-dir",
        action="append",
        default=None,
        help="Optional local meme directory (repeatable; overrides default discovery).",
    )
    parser.add_argument(
        "--cache-dir",
        default=None,
        help="Optional cache directory for online fetched memes.",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="Optional abstract search keyword for KLIPY/GIPHY.",
    )
    parser.add_argument(
        "--subreddit",
        default=None,
        help="Optional subreddit for meme-api.com (default: ProgrammerHumor).",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Meme file path to exclude to avoid consecutive repeats (repeatable).",
    )
    parser.add_argument(
        "--caption",
        default=None,
        help="Optional short caption under the Orca image.",
    )
    parser.add_argument(
        "--message",
        default="",
        help="Optional reply message checked against security/release hard-stop rules.",
    )
    parser.add_argument(
        "--hard-stop",
        action="store_true",
        help="Force hard-stop silence (emits nothing).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional deterministic random seed for picking.",
    )
    parser.add_argument(
        "--emit-protocol",
        action="store_true",
        help="Allow iTerm2/Kitty escape sequences on local supported terminals.",
    )
    parser.add_argument(
        "--format",
        choices=("directive", "json"),
        default="directive",
        help="Output format (default: directive).",
    )
    parser.add_argument(
        "--state-file",
        default=None,
        help="Optional path to publish latest.json for memefy-watch / memefy-hud.",
    )
    parser.add_argument(
        "--no-state",
        action="store_true",
        help="Do not update latest.json state file.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute the reply-ending meme CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    res = render_meme_ender(
        mood=args.mood,
        host=args.host,
        source=args.source,
        allow_online=args.allow_online,
        meme_dirs=args.meme_dir,
        cache_dir=args.cache_dir,
        exclude_paths=args.exclude,
        caption=args.caption,
        message=args.message,
        hard_stop=args.hard_stop,
        seed=args.seed,
        emit_protocol=args.emit_protocol,
        query=args.query,
        subreddit=args.subreddit,
    )
    if res.emitted and res.meme_path and not args.no_state:
        write_latest_meme(
            res.meme_path,
            mood=res.mood,
            alt=res.alt or "",
            state_file=args.state_file,
        )
    if args.format == "json":
        sys.stdout.write(json.dumps(res.to_dict(), ensure_ascii=False, indent=2) + "\n")
        return 0
    if res.emitted and res.directive:
        sys.stdout.write(res.directive + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
