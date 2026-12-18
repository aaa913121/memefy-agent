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
import threading
from typing import Any, Collection, Sequence

from memefy_agent.config import (
    ALLOWED_FREQUENCIES,
    load_user_config,
    should_emit_for_frequency,
)
from memefy_agent.events import is_hard_stop_message
from memefy_agent.history import (
    get_feedback_weights,
    get_rotation_excludes,
    load_history,
    record_emission,
)
from memefy_agent.hosts import (
    ALLOWED_HOSTS,
    ALLOWED_SIZES,
    HOST_PROFILES,
    get_host_profile,
    resolve_display_bounds,
)
from memefy_agent.image_info import read_image_dimensions
from memefy_agent.library import MemeFile, normalize_mood, pick_meme, scan_meme_dirs
from memefy_agent.media import (
    _read_valid_png,
    detect_terminal_profile,
    encode_iterm2_image,
    encode_kitty_image,
)
from memefy_agent.scenarios import load_scenarios
from memefy_agent.sources import (
    DEFAULT_CACHE_DIR,
    HttpGetFn,
    fetch_remote_meme,
    read_meme_metadata,
)
from memefy_agent.thumbnails import (
    DEFAULT_THUMB_MAX_WIDTH,
    DEFAULT_THUMB_TARGET_BYTES,
    create_thumbnail_derivative,
)
from memefy_agent.watch import write_latest_meme

MAX_ORCA_HTML_BYTES = 512 * 1024
REMOTE_PROVIDERS = frozenset({"classic", "klipy", "giphy", "meme-api"})
DEFAULT_LATENCY_BUDGET_MS = 800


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
    width: int | None = None
    height: int | None = None
    display_max_width: int | None = None
    display_max_height: int | None = None
    host_profile: dict[str, Any] | None = None
    original_path: str | None = None
    thumbnail_path: str | None = None
    thumbnail_bytes: int | None = None
    attribution: dict[str, Any] | None = None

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
            "width": self.width,
            "height": self.height,
            "display_max_width": self.display_max_width,
            "display_max_height": self.display_max_height,
            "host_profile": self.host_profile,
            "original_path": self.original_path,
            "thumbnail_path": self.thumbnail_path,
            "thumbnail_bytes": self.thumbnail_bytes,
            "attribution": self.attribution,
        }


def build_orca_visual_html(
    image_filename: str,
    alt: str,
    caption: str | None = None,
    *,
    max_width: int = 340,
    max_height: int | None = None,
) -> str:
    """Build a self-contained Orca inline-visual HTML card referencing a local image."""
    safe_src = html.escape(image_filename, quote=True)
    safe_alt = html.escape(alt, quote=True)
    caption_block = ""
    if isinstance(caption, str) and caption.strip():
        safe_cap = html.escape(caption.strip())
        caption_block = f'\n  <p class="memefy-cap">{safe_cap}</p>'
    max_h_rule = (
        f"\n    max-height: {int(max_height)}px;\n    object-fit: cover;"
        if max_height is not None and max_height > 0
        else ""
    )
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
        f"    max-width: {int(max_width)}px;\n"
        "    width: 100%;\n"
        "    height: auto;\n"
        f"    border-radius: var(--radius, 10px);{max_h_rule}\n"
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
    if mode in HOST_PROFILES:
        return mode
    if scratch_dir is not None or os.environ.get("ORCA_CHAT_SCRATCH_DIR", "").strip():
        return "orca"
    env_host = os.environ.get("MEMEFY_HOST", "").strip().lower()
    if env_host in HOST_PROFILES:
        return env_host
    if os.environ.get("MEMEFY_WRAPPED", "").strip() == "1":
        return "markdown"
    profile = detect_terminal_profile()
    if profile.in_ssh or profile.in_tmux or profile.columns < 60:
        return "terminal"
    return "markdown"


def _fetch_remote_within_budget(
    *,
    norm_mood: str,
    provider: str,
    cache_dir: Path,
    exclude_paths: Collection[str],
    query: str | None,
    subreddit: str | None,
    seed: int | None,
    http_get: HttpGetFn | None,
    latency_budget_ms: int | None,
) -> tuple[MemeFile | None, str | None, str | None]:
    if latency_budget_ms is None or latency_budget_ms <= 0:
        fetched, used = fetch_remote_meme(
            norm_mood,
            provider=provider,
            cache_dir=cache_dir,
            exclude_paths=exclude_paths,
            query=query,
            subreddit=subreddit,
            seed=seed,
            http_get=http_get,
        )
        return fetched, used, (None if fetched is not None else (used or "no_matching_meme"))

    budget_sec = max(0.05, latency_budget_ms / 1000.0)
    outcome: dict[str, Any] = {}

    def _worker() -> None:
        try:
            fetched, used = fetch_remote_meme(
                norm_mood,
                provider=provider,
                cache_dir=cache_dir,
                exclude_paths=exclude_paths,
                query=query,
                subreddit=subreddit,
                seed=seed,
                http_get=http_get,
                timeout=budget_sec,
            )
            outcome["fetched"] = fetched
            outcome["used"] = used
        except Exception:
            outcome["fetched"] = None
            outcome["used"] = "remote_fetch_error"

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    thread.join(timeout=budget_sec)
    if thread.is_alive():
        return None, None, "latency_budget_exceeded"
    fetched = outcome.get("fetched")
    used = outcome.get("used")
    if fetched is not None:
        return fetched, used, None
    return None, None, used or "no_matching_meme"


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
    prefer_landscape: bool = False,
    latency_budget_ms: int | None = DEFAULT_LATENCY_BUDGET_MS,
    feedback_map: dict[str, str] | None = None,
    history_file: Path | str | None = None,
    use_history: bool = False,
) -> tuple[MemeFile | None, str | None, str | None]:
    src = source.strip().lower()
    local_memes: list[MemeFile] = []
    cached_memes: list[MemeFile] = []
    effective_excludes = list(exclude_paths)

    if src in ("local", "auto"):
        local_memes = scan_meme_dirs(meme_dirs)
        if use_history:
            matching_local = [
                m.path for m in local_memes if norm_mood in m.tags
            ]
            effective_excludes.extend(
                get_rotation_excludes(norm_mood, matching_local, history_file=history_file)
            )
        picked = pick_meme(
            local_memes,
            norm_mood,
            exclude_paths=effective_excludes,
            seed=seed,
            prefer_landscape=prefer_landscape,
            feedback_map=feedback_map,
        )
        if picked is not None:
            return picked, "local", None

        cache_scan_dirs: list[Path | str] = []
        if cache_dir is not None:
            cache_scan_dirs = [Path(cache_dir).expanduser()]
        elif meme_dirs is None:
            cache_scan_dirs = [DEFAULT_CACHE_DIR]
        if cache_scan_dirs:
            cached_memes = scan_meme_dirs(cache_scan_dirs)
            picked_cache = pick_meme(
                cached_memes,
                norm_mood,
                exclude_paths=effective_excludes,
                seed=seed,
                prefer_landscape=prefer_landscape,
                feedback_map=feedback_map,
            )
            if picked_cache is not None:
                return picked_cache, "cache", None

    miss_reason: str | None = None
    if allow_online or src in REMOTE_PROVIDERS:
        remote_provider = "auto" if src in ("local", "auto") else src
        target_cache = Path(cache_dir).expanduser() if cache_dir is not None else DEFAULT_CACHE_DIR
        fetched, used, miss_reason = _fetch_remote_within_budget(
            norm_mood=norm_mood,
            provider=remote_provider,
            cache_dir=target_cache,
            exclude_paths=exclude_paths,
            query=query,
            subreddit=subreddit,
            seed=seed,
            http_get=http_get,
            latency_budget_ms=latency_budget_ms,
        )
        if fetched is not None:
            return fetched, used, None

    if src in ("local", "auto"):
        if local_memes:
            repeat_local = pick_meme(
                local_memes,
                norm_mood,
                exclude_paths=exclude_paths,
                seed=seed,
                allow_repeat=True,
                prefer_landscape=prefer_landscape,
            )
            if repeat_local is not None:
                return repeat_local, "local", None
        if cached_memes:
            repeat_cache = pick_meme(
                cached_memes,
                norm_mood,
                exclude_paths=exclude_paths,
                seed=seed,
                allow_repeat=True,
                prefer_landscape=prefer_landscape,
            )
            if repeat_cache is not None:
                return repeat_cache, "cache", None

    return None, None, miss_reason or "no_matching_meme"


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
    scenarios_file: Path | str | None = None,
    http_get: HttpGetFn | None = None,
    size: str | None = None,
    max_width: int | None = None,
    thumb_dir: Path | str | None = None,
    latency_budget_ms: int = DEFAULT_LATENCY_BUDGET_MS,
    frequency: str | None = None,
    config_file: Path | str | None = None,
    history_file: Path | str | None = None,
    use_history: bool = False,
) -> MemeEndResult:
    """Pick a fitting local or remote real meme and emit host-appropriate ending directive."""
    cfg = load_user_config(config_file)
    eff_size = size if size is not None else cfg.size
    eff_freq = (
        frequency
        if frequency is not None
        else (cfg.frequency if config_file is not None else None)
    )
    scenarios = load_scenarios(scenarios_file)
    norm_mood = normalize_mood(mood, scenarios=scenarios)
    resolved_host = _resolve_host(host, scratch_dir)
    host_prof = get_host_profile(resolved_host)
    eff_max_w, eff_max_h = resolve_display_bounds(
        host_prof, size=eff_size, max_width=max_width
    )
    host_meta = {
        "display_max_width": eff_max_w,
        "display_max_height": eff_max_h,
        "host_profile": host_prof.to_dict(),
    }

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
            **host_meta,
        )

    spec = scenarios.get(norm_mood)
    if spec is not None and not spec.enabled:
        return MemeEndResult(
            emitted=False,
            host=resolved_host,
            mood=norm_mood,
            meme_path=None,
            alt=None,
            directive=None,
            html_file=None,
            copied_image=None,
            reason="scenario_disabled",
            contains_escape_codes=False,
            provider=None,
            **host_meta,
        )

    if eff_freq is not None:
        hist_data = (
            load_history(history_file)
            if (use_history or history_file is not None)
            else {}
        )
        allowed_by_freq, freq_reason = should_emit_for_frequency(
            norm_mood,
            eff_freq,
            last_emitted_ts=hist_data.get("last_emitted_at"),
            cooldown_sec=cfg.rare_cooldown_sec,
            probability=cfg.rare_probability,
            seed=seed,
        )
        if not allowed_by_freq:
            return MemeEndResult(
                emitted=False,
                host=resolved_host,
                mood=norm_mood,
                meme_path=None,
                alt=None,
                directive=None,
                html_file=None,
                copied_image=None,
                reason=freq_reason,
                contains_escape_codes=False,
                provider=None,
                **host_meta,
            )

    effective_subreddit = (
        subreddit
        if subreddit is not None
        else (spec.subreddit if spec and spec.subreddit else None)
    )
    effective_query = query
    if effective_query is None and spec is not None:
        src_mode = source.strip().lower()
        uses_keyword_provider = src_mode in ("klipy", "giphy") or (
            src_mode in ("local", "auto")
            and bool(
                os.environ.get("KLIPY_API_KEY", "").strip()
                or os.environ.get("GIPHY_API_KEY", "").strip()
            )
        )
        if (not spec.imgflip_ids and not spec.memegen_ids) or uses_keyword_provider:
            effective_query = spec.query or None

    feedback_map = (
        get_feedback_weights(history_file)
        if (use_history or history_file is not None)
        else None
    )
    meme, provider_used, miss_reason = _resolve_meme(
        norm_mood=norm_mood,
        source=source,
        allow_online=allow_online,
        meme_dirs=meme_dirs,
        cache_dir=cache_dir,
        exclude_paths=exclude_paths,
        seed=seed,
        query=effective_query,
        subreddit=effective_subreddit,
        http_get=http_get,
        prefer_landscape=host_prof.mobile_friendly,
        latency_budget_ms=latency_budget_ms,
        feedback_map=feedback_map,
        history_file=history_file,
        use_history=use_history,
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
            **host_meta,
        )

    emitted_path = meme.path
    original_path = meme.path
    attribution = read_meme_metadata(original_path)
    if use_history:
        record_emission(norm_mood, original_path, history_file=history_file)
    thumbnail_path: str | None = None
    thumbnail_bytes: int | None = None

    if host_prof.mobile_friendly:
        thumb_max_w = min(
            DEFAULT_THUMB_MAX_WIDTH, max(240, (eff_max_w or 240) * 2)
        )
        thumb = create_thumbnail_derivative(
            meme.path,
            thumb_dir=thumb_dir,
            max_width=thumb_max_w,
            target_max_bytes=DEFAULT_THUMB_TARGET_BYTES,
            crop_to_4_3=True,
        )
        emitted_path = thumb.path
        if thumb.is_thumbnail:
            thumbnail_path = thumb.path
            thumbnail_bytes = thumb.size_bytes
        img_width, img_height = thumb.width, thumb.height
    else:
        dims = read_image_dimensions(emitted_path)
        img_width, img_height = dims if dims is not None else (None, None)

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
                shutil.copyfile(emitted_path, img_dest)
                html_text = build_orca_visual_html(
                    img_name,
                    meme.alt,
                    caption=caption,
                    max_width=eff_max_w or 340,
                    max_height=eff_max_h if (size or max_width) else None,
                )
                if len(html_text.encode("utf-8")) >= MAX_ORCA_HTML_BYTES:
                    raise ValueError("Orca visual HTML exceeds 512 KB limit")
                html_dest.write_text(html_text, encoding="utf-8")
                return MemeEndResult(
                    emitted=True,
                    host="orca",
                    mood=norm_mood,
                    meme_path=emitted_path,
                    alt=meme.alt,
                    directive=f'::orca-visual{{file="{html_name}"}}',
                    html_file=str(html_dest),
                    copied_image=str(img_dest),
                    reason=None,
                    contains_escape_codes=False,
                    provider=provider_used,
                    width=img_width,
                    height=img_height,
                    original_path=original_path,
                    thumbnail_path=thumbnail_path,
                    thumbnail_bytes=thumbnail_bytes,
                    attribution=attribution,
                    **host_meta,
                )
            except (OSError, ValueError):
                pass
        md_prof = get_host_profile("markdown")
        return MemeEndResult(
            emitted=True,
            host="markdown",
            mood=norm_mood,
            meme_path=emitted_path,
            alt=meme.alt,
            directive=f"![{meme.alt}]({emitted_path})",
            html_file=None,
            copied_image=None,
            reason="orca_scratch_unavailable",
            contains_escape_codes=False,
            provider=provider_used,
            width=img_width,
            height=img_height,
            display_max_width=md_prof.display_max_width,
            display_max_height=md_prof.display_max_height,
            host_profile=md_prof.to_dict(),
            original_path=original_path,
            thumbnail_path=thumbnail_path,
            thumbnail_bytes=thumbnail_bytes,
            attribution=attribution,
        )

    if resolved_host == "terminal":
        profile = detect_terminal_profile()
        if (
            emit_protocol
            and (profile.supports_iterm2 or profile.supports_kitty)
            and meme.ext == ".png"
        ):
            png_bytes = _read_valid_png(emitted_path)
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
                    meme_path=emitted_path,
                    alt=meme.alt,
                    directive=payload,
                    html_file=None,
                    copied_image=None,
                    reason=None,
                    contains_escape_codes=True,
                    provider=provider_used,
                    width=img_width,
                    height=img_height,
                    original_path=original_path,
                    thumbnail_path=thumbnail_path,
                    thumbnail_bytes=thumbnail_bytes,
                    attribution=attribution,
                    **host_meta,
                )
        return MemeEndResult(
            emitted=True,
            host="terminal",
            mood=norm_mood,
            meme_path=emitted_path,
            alt=meme.alt,
            directive=meme.alt,
            html_file=None,
            copied_image=None,
            reason="terminal_alt_fallback",
            contains_escape_codes=False,
            provider=provider_used,
            width=img_width,
            height=img_height,
            original_path=original_path,
            thumbnail_path=thumbnail_path,
            thumbnail_bytes=thumbnail_bytes,
            attribution=attribution,
            **host_meta,
        )

    return MemeEndResult(
        emitted=True,
        host=resolved_host,
        mood=norm_mood,
        meme_path=emitted_path,
        alt=meme.alt,
        directive=f"![{meme.alt}]({emitted_path})",
        html_file=None,
        copied_image=None,
        reason=None,
        contains_escape_codes=False,
        provider=provider_used,
        width=img_width,
        height=img_height,
        original_path=original_path,
        thumbnail_path=thumbnail_path,
        thumbnail_bytes=thumbnail_bytes,
        attribution=attribution,
        **host_meta,
    )


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for memefy-agent reply-ender."""
    parser = argparse.ArgumentParser(
        prog="memefy-agent-ender",
        description="Pick a fitting real meme and print an Orca/Markdown/terminal directive.",
    )
    parser.add_argument(
        "--mood",
        default=None,
        help="Target mood or scenario tag (e.g. greeting, chat, fixed, broken, or custom).",
    )
    parser.add_argument(
        "--scenarios-file",
        default=None,
        help="Optional path to custom scenarios.json (default: ~/.memefy/scenarios.json).",
    )
    parser.add_argument(
        "--list-scenarios",
        action="store_true",
        help="List all preset and custom scenarios and exit.",
    )
    parser.add_argument(
        "--host",
        choices=ALLOWED_HOSTS,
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
    parser.add_argument(
        "--size",
        choices=ALLOWED_SIZES,
        default=None,
        help="Override display size preset (small, medium, large).",
    )
    parser.add_argument(
        "--max-width",
        type=int,
        default=None,
        help="Override display max width in px.",
    )
    parser.add_argument(
        "--thumb-dir",
        default=None,
        help="Optional directory for mobile thumbnail derivatives.",
    )
    parser.add_argument(
        "--latency-budget-ms",
        type=int,
        default=DEFAULT_LATENCY_BUDGET_MS,
        help="Max ms to wait for online meme fetch before skipping/falling back (default: 800).",
    )
    parser.add_argument(
        "--frequency",
        choices=ALLOWED_FREQUENCIES,
        default=None,
        help="Emission frequency policy (notable, always, rare).",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Optional path to user config.toml (default: ~/.memefy/config.toml).",
    )
    parser.add_argument(
        "--history-file",
        default=None,
        help="Optional path to rotation history.json (default: ~/.memefy/history.json).",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="Disable persistent rotation history tracking.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute the reply-ending meme CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.list_scenarios:
        scenarios = load_scenarios(args.scenarios_file)
        if args.format == "json":
            payload = [spec.to_dict() for spec in scenarios.values()]
            sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        else:
            for spec in scenarios.values():
                state = "on" if spec.enabled else "off"
                sys.stdout.write(
                    f"[{spec.category}] {spec.name} ({state}) - {spec.label}\n"
                )
        return 0
    if not args.mood:
        parser.error("--mood is required unless --list-scenarios is set")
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
        scenarios_file=args.scenarios_file,
        size=args.size,
        max_width=args.max_width,
        thumb_dir=args.thumb_dir,
        latency_budget_ms=args.latency_budget_ms,
        frequency=args.frequency,
        config_file=args.config,
        history_file=args.history_file,
        use_history=not args.no_history,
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
