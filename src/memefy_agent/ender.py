"""Reply-ending meme renderer and CLI for Orca, Markdown UI, and terminals."""

from __future__ import annotations

import argparse
from collections import Counter
import random
import re
from dataclasses import dataclass, replace
import hashlib
import html
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
from typing import Any, Callable, Collection, Mapping, Sequence

from memefy_agent.catalog import (
    CatalogEntry,
    catalog_entry_to_meme_file,
    download_catalog_entry,
    find_cached_for_catalog_entry,
    load_preloaded_catalog,
    pick_catalog_entry,
)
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
    record_refresh_trigger,
    should_trigger_background_refresh,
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
    _is_safe_https_url,
    fetch_remote_meme,
    read_meme_metadata,
)
from memefy_agent.thumbnails import (
    DEFAULT_THUMB_MAX_WIDTH,
    DEFAULT_THUMB_TARGET_BYTES,
    create_thumbnail_derivative,
)
from memefy_agent.vision import apply_tags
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
    attribution_text: str | None = None
    background_refresh_triggered: bool = False
    background_refresh_reason: str | None = None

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
            "attribution_text": self.attribution_text,
            "background_refresh_triggered": self.background_refresh_triggered,
            "background_refresh_reason": self.background_refresh_reason,
        }


def _attribution_link(attribution: Mapping[str, Any] | None) -> tuple[str | None, str | None]:
    if not isinstance(attribution, Mapping):
        return None, None
    label = str(
        attribution.get("attribution")
        or attribution.get("source_label")
        or attribution.get("provider")
        or ""
    ).strip()
    if not label:
        return None, None
    url: str | None = None
    for key in ("post_url", "source_url"):
        candidate = attribution.get(key)
        if isinstance(candidate, str) and _is_safe_https_url(candidate):
            url = candidate.strip()
            break
    return label, url


def format_attribution_markdown(attribution: Mapping[str, Any] | None) -> str | None:
    """Format mandatory source attribution as a compact Markdown footer line."""
    label, url = _attribution_link(attribution)
    if not label:
        return None
    if url:
        return f"<sub>{label} ([source]({url}))</sub>"
    return f"<sub>{label}</sub>"


def format_attribution_plain(attribution: Mapping[str, Any] | None) -> str | None:
    """Format mandatory source attribution as plain text."""
    label, url = _attribution_link(attribution)
    if not label:
        return None
    if url:
        return f"{label} ({url})"
    return label


def build_orca_visual_html(
    image_filename: str,
    alt: str,
    caption: str | None = None,
    *,
    max_width: int = 340,
    max_height: int | None = None,
    attribution_text: str | None = None,
    attribution_url: str | None = None,
) -> str:
    """Build a self-contained Orca inline-visual HTML card referencing a local image or HTTPS URL."""
    safe_src = html.escape(image_filename, quote=True)
    safe_alt = html.escape(alt, quote=True)
    caption_block = ""
    if isinstance(caption, str) and caption.strip():
        safe_cap = html.escape(caption.strip())
        caption_block = f'\n  <p class="memefy-cap">{safe_cap}</p>'
    attr_block = ""
    if isinstance(attribution_text, str) and attribution_text.strip():
        safe_attr = html.escape(attribution_text.strip())
        if isinstance(attribution_url, str) and _is_safe_https_url(attribution_url):
            safe_url = html.escape(attribution_url.strip(), quote=True)
            attr_block = (
                f'\n  <p class="memefy-attr">{safe_attr} '
                f'(<a href="{safe_url}" target="_blank" rel="noopener noreferrer">source</a>)</p>'
            )
        else:
            attr_block = f'\n  <p class="memefy-attr">{safe_attr}</p>'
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
        "  .memefy-attr {\n"
        "    margin: 4px 0 0 0;\n"
        "    font-family: var(--font-sans, system-ui, -apple-system, sans-serif);\n"
        "    font-size: 11px;\n"
        "    line-height: 1.3;\n"
        "    color: var(--muted-foreground, #888888);\n"
        "  }\n"
        "  .memefy-attr a { color: inherit; }\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f'  <img class="memefy-img" src="{safe_src}" alt="{safe_alt}">'
        f"{caption_block}"
        f"{attr_block}\n"
        "</body>\n"
        "</html>\n"
    )


_NATIVE_IMAGE_TERM_PROGRAMS = frozenset({"vscode", "cursor", "windsurf"})


def is_supported_image_host_env(
    env: Mapping[str, str] | None = None,
) -> tuple[bool, str]:
    """Detect whether the current environment supports native or explicitly wrapped memes.

    Returns (supported, host_or_reason). Plain terminals without Orca, a native-image
    IDE/GUI, MEMEFY_WRAPPED=1, MEMEFY_HOST, or MEMEFY_ALLOW_PLAIN_TERMINAL=1 return
    (False, "unsupported_terminal") so memefy-ender stays silent instead of emitting
    broken/noisy markdown in plain terminals.
    """
    env_map = os.environ if env is None else env
    # An explicit MEMEFY_HOST always wins over auto-detected hosts such as Orca.
    env_host = env_map.get("MEMEFY_HOST", "").strip().lower()
    if env_host in HOST_PROFILES:
        return True, env_host
    if env_map.get("ORCA_CHAT_SCRATCH_DIR", "").strip():
        return True, "orca"
    if env_map.get("MEMEFY_WRAPPED", "").strip() == "1":
        return True, "markdown"
    allow_plain = env_map.get("MEMEFY_ALLOW_PLAIN_TERMINAL", "").strip().lower()
    if allow_plain in ("1", "true", "yes", "on"):
        return True, "markdown"
    term_prog = env_map.get("TERM_PROGRAM", "").strip().lower()
    if (
        term_prog in _NATIVE_IMAGE_TERM_PROGRAMS
        or env_map.get("ANTIGRAVITY_IDE", "").strip()
        or env_map.get("ANTIGRAVITY_APP", "").strip()
    ):
        return True, "markdown"
    return False, "unsupported_terminal"


def _resolve_host(host: str, scratch_dir: Path | str | None) -> str:
    mode = host.strip().lower()
    if mode in HOST_PROFILES:
        return mode
    if scratch_dir is not None:
        return "orca"
    env_host = os.environ.get("MEMEFY_HOST", "").strip().lower()
    if env_host in HOST_PROFILES:
        return env_host
    if os.environ.get("ORCA_CHAT_SCRATCH_DIR", "").strip():
        return "orca"
    supported, resolved = is_supported_image_host_env()
    if supported:
        return resolved
    return "terminal"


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
                # Multi-MB GIFs rarely fit the foreground budget; background sync fetches them.
                gif_ratio=0.0,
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


def _local_rotation_pool(local, cached, mood, entries):
    """Use curated tags even when the cache folder predates a correction."""
    by_id = {e.id: e for e in entries}
    matches = []
    catalog_copies = set()
    titles = set()
    other = []
    for item in cached:
        if by_id and Path(item.path).parent.parent.name == "catalog":
            key = (read_meme_metadata(item.path) or {}).get("catalog_id")
            entry = by_id.get(key) if isinstance(key, str) else None
            if entry:
                # Classic downloads and catalog copies share a content hash suffix.
                catalog_copies.add(item.name.rsplit("-", 1)[-1])
                title = re.sub(r"[^\w]", "", entry.title.casefold())
                if mood in entry.moods and title not in titles:
                    titles.add(title)
                    matches.append(replace(item, tags=entry.moods, alt=entry.title))
                continue
        other.append(item)
    personal = []
    for item in [*local, *other]:
        if mood not in item.tags:
            continue
        if (item.name.startswith("classic-") and Path(item.path).parent.parent.name == "classic"
                and item.name.rsplit("-", 1)[-1] in catalog_copies):
            continue
        personal.append(item)
    matches = personal + matches

    # Hash only equal-size candidates. Copies across packs should rotate once.
    sizes = Counter(m.size_bytes for m in matches)
    seen = set()
    unique = []
    for item in matches:
        if sizes[item.size_bytes] > 1:
            try:
                digest = hashlib.sha256(Path(item.path).read_bytes()).digest()
            except OSError:
                continue
            if digest in seen:
                continue
            seen.add(digest)
        unique.append(item)
    return unique


def _mix_local_choices(pool, excluded, agent_pick, memory_pick, feedback, seed):
    """Choose a lane locally, after mood filtering and before the final draw."""
    candidates = [m for m in pool if m.path not in excluded]
    if not candidates:
        return pool
    votes = feedback or {}
    candidates = [m for m in candidates if votes.get(m.path) != "dislike"] or candidates

    def matches(item, hint):
        if not hint or not hint.strip():
            return False
        # Match complete words: "cat" should not match "application".
        return bool(re.search(r"(?<!\w)" + re.escape(hint.strip()) + r"(?!\w)",
                              (item.alt + " " + item.name).replace("_", " "), re.I))

    agent = [m for m in candidates if matches(m, agent_pick)]
    memory = [m for m in candidates if matches(m, memory_pick) or votes.get(m.path) == "like"]
    if not agent and not memory:
        return candidates
    rng = random.Random(seed) if seed is not None else random
    return rng.choices([candidates, agent, memory],
                       weights=[60, 25 if agent else 0, 15 if memory else 0], k=1)[0]


def _resolve_meme(
    *,
    agent_pick: str | None = None,
    memory_pick: str | None = None,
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
    use_catalog: bool = True,
    catalog_file: Path | str | None = None,
    preload_download: bool = False,
) -> tuple[MemeFile | None, str | None, str | None, dict[str, Any] | None, int]:
    src = source.strip().lower()
    local_memes: list[MemeFile] = []
    cached_memes: list[MemeFile] = []
    catalog_entries: list[CatalogEntry] = []
    effective_excludes = list(exclude_paths)

    catalog_allowed = use_catalog and (
        catalog_file is not None or (http_get is None and (allow_online or src == "auto"))
    )

    if src in ("local", "auto"):
        local_memes = apply_tags(scan_meme_dirs(meme_dirs), meme_dirs, schedule=meme_dirs is None)
        cache_scan_dirs: list[Path | str] = []
        if cache_dir is not None:
            cache_scan_dirs = [Path(cache_dir).expanduser()]
        elif meme_dirs is None:
            cache_scan_dirs = [DEFAULT_CACHE_DIR]
        if cache_scan_dirs:
            cached_memes = scan_meme_dirs(cache_scan_dirs)
        if catalog_allowed:
            catalog_entries = load_preloaded_catalog(catalog_file)

        tags_catalog = catalog_entries
        if use_catalog and cached_memes and not catalog_allowed:
            tags_catalog = load_preloaded_catalog(catalog_file)
        pool = _local_rotation_pool(local_memes, cached_memes, norm_mood, tags_catalog)
        local_paths = {m.path for m in local_memes}
        combined_pool = [m.path for m in pool] + [
            e.url for e in catalog_entries if norm_mood in e.moods
        ]
        if use_history and combined_pool:
            effective_excludes.extend(
                get_rotation_excludes(norm_mood, combined_pool, history_file=history_file)
            )
        excluded_set = set(effective_excludes)
        remaining_unused = sum(1 for p in combined_pool if p not in excluded_set)

        # With history enabled, shuffle downloaded and bundled images together.
        # Preserve explicit local priority for custom directories and API callers.
        pool = _mix_local_choices(pool, excluded_set, agent_pick, memory_pick, feedback_map, seed)
        groups = [pool]
        if not use_history or meme_dirs is not None or os.environ.get("MEMEFY_MEME_DIR"):
            groups = [[m for m in pool if m.path in local_paths],
                      [m for m in pool if m.path not in local_paths]]
        for group in groups:
            picked = pick_meme(
                group, norm_mood, exclude_paths=effective_excludes, seed=seed,
                prefer_landscape=prefer_landscape, feedback_map=feedback_map,
            )
            if picked is not None:
                provider = "local" if picked.path in local_paths else "cache"
                return picked, provider, None, None, max(0, remaining_unused - 1)

        if catalog_entries:
            entry = pick_catalog_entry(
                catalog_entries,
                norm_mood,
                exclude_urls=effective_excludes,
                seed=seed,
                feedback_map=feedback_map,
            )
            if entry is not None:
                target_cache = (
                    Path(cache_dir).expanduser() if cache_dir is not None else DEFAULT_CACHE_DIR
                )
                cached_cat = find_cached_for_catalog_entry(entry, target_cache)
                if cached_cat is not None:
                    return (
                        cached_cat,
                        "catalog-cache",
                        None,
                        entry.to_attribution_dict(),
                        max(0, remaining_unused - 1),
                    )
                if preload_download and allow_online:
                    dl_outcome: dict[str, MemeFile | None] = {}
                    budget_sec = max(0.05, (latency_budget_ms or DEFAULT_LATENCY_BUDGET_MS) / 1000.0)

                    def _dl_worker() -> None:
                        dl_outcome["saved"] = download_catalog_entry(
                            entry, norm_mood, target_cache, http_get=http_get, timeout=budget_sec
                        )

                    dl_thread = threading.Thread(target=_dl_worker, daemon=True)
                    dl_thread.start()
                    dl_thread.join(timeout=budget_sec)
                    if not dl_thread.is_alive() and dl_outcome.get("saved") is not None:
                        return (
                            dl_outcome["saved"],
                            "catalog-cache",
                            None,
                            entry.to_attribution_dict(),
                            max(0, remaining_unused - 1),
                        )
                return (
                    catalog_entry_to_meme_file(entry, norm_mood),
                    "catalog-url",
                    None,
                    entry.to_attribution_dict(),
                    max(0, remaining_unused - 1),
                )
    else:
        remaining_unused = 0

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
            return fetched, used, None, None, remaining_unused

    if src in ("local", "auto"):
        # Never fall back to the old, unfiltered folder tags.
        repeat = pick_meme(pool, norm_mood, exclude_paths=exclude_paths, seed=seed,
                           allow_repeat=True, prefer_landscape=prefer_landscape)
        if repeat:
            provider = "local" if repeat.path in local_paths else "cache"
            return repeat, provider, None, None, 0
        if catalog_entries:
            repeat_entry = pick_catalog_entry(
                catalog_entries,
                norm_mood,
                exclude_urls=exclude_paths,
                seed=seed,
                allow_repeat=True,
                feedback_map=feedback_map,
            )
            if repeat_entry is not None:
                return (
                    catalog_entry_to_meme_file(repeat_entry, norm_mood),
                    "catalog-url",
                    None,
                    repeat_entry.to_attribution_dict(),
                    0,
                )

    return None, None, miss_reason or "no_matching_meme", None, 0


def render_meme_ender(
    *,
    agent_pick: str | None = None,
    memory_pick: str | None = None,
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
    use_catalog: bool | None = None,
    catalog_file: Path | str | None = None,
    preload_download: bool | None = None,
    show_attribution: bool | None = None,
    auto_refresh: bool | None = None,
    refresh_runner: Callable[[str, int, Path, float], None] | None = None,
) -> MemeEndResult:
    """Pick a fitting local or remote real meme and emit host-appropriate ending directive."""
    cfg = load_user_config(config_file)
    eff_size = size if size is not None else cfg.size
    eff_freq = (
        frequency
        if frequency is not None
        else (cfg.frequency if config_file is not None else None)
    )
    eff_use_catalog = cfg.preload_catalog if use_catalog is None else use_catalog
    eff_preload_download = cfg.preload_download if preload_download is None else preload_download
    eff_show_attribution = cfg.show_attribution if show_attribution is None else show_attribution
    eff_auto_refresh = cfg.auto_refresh if auto_refresh is None else auto_refresh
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

    # Auto host gate: stay completely silent in plain terminals that lack native image
    # support and have not explicitly opted into memefy-wrap / MEMEFY_HOST / --host.
    if host.strip().lower() == "auto" and scratch_dir is None:
        supported_env, env_reason = is_supported_image_host_env()
        if not supported_env:
            return MemeEndResult(
                emitted=False,
                host="terminal",
                mood=norm_mood,
                meme_path=None,
                alt=None,
                directive=None,
                html_file=None,
                copied_image=None,
                reason=env_reason,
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
    meme, provider_used, miss_reason, catalog_attr, remaining_unused = _resolve_meme(
        agent_pick=agent_pick, memory_pick=memory_pick,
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
        use_catalog=eff_use_catalog,
        catalog_file=catalog_file,
        preload_download=eff_preload_download,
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
    is_remote_url = original_path.startswith("https://")
    attribution = catalog_attr if catalog_attr is not None else (
        None if is_remote_url else read_meme_metadata(original_path)
    )
    attr_md = format_attribution_markdown(attribution) if eff_show_attribution else None
    attr_plain = format_attribution_plain(attribution) if eff_show_attribution else None
    attr_label, attr_url = _attribution_link(attribution) if eff_show_attribution else (None, None)

    if use_history:
        record_emission(norm_mood, original_path, history_file=history_file)

    bg_triggered = False
    bg_reason: str | None = None
    src_mode = source.strip().lower()
    online_refresh_allowed = (
        eff_auto_refresh
        and (allow_online or src_mode in ("auto", *REMOTE_PROVIDERS))
        and (http_get is None or refresh_runner is not None)
    )
    if online_refresh_allowed:
        should_ref, ref_reason = should_trigger_background_refresh(
            norm_mood,
            remaining_unused=remaining_unused,
            interval_hours=cfg.refresh_interval_hours,
            low_pool_threshold=cfg.refresh_low_pool_threshold,
            history_file=history_file,
        )
        if should_ref:
            target_cache = (
                Path(cache_dir).expanduser() if cache_dir is not None else DEFAULT_CACHE_DIR
            )
            record_refresh_trigger(norm_mood, history_file=history_file)
            if refresh_runner is not None:
                refresh_runner(norm_mood, cfg.refresh_count, target_cache, cfg.max_cache_mb)
                bg_triggered = True
                bg_reason = ref_reason
            else:
                try:
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-m",
                            "memefy_agent.fetch",
                            "sync",
                            "--mood",
                            norm_mood,
                            "--count",
                            str(cfg.refresh_count),
                            "--refresh",
                            "--max-mb",
                            str(cfg.max_cache_mb),
                            "--dest",
                            str(target_cache),
                        ],
                        start_new_session=True,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    bg_triggered = True
                    bg_reason = ref_reason
                except OSError:
                    bg_triggered = False
                    bg_reason = None

    thumbnail_path: str | None = None
    thumbnail_bytes: int | None = None

    if is_remote_url:
        img_width, img_height = None, None
    elif host_prof.mobile_friendly:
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
                html_name = f"memefy-card-{hex_id}.html"
                html_dest = raw_scratch / html_name
                if is_remote_url:
                    img_src = emitted_path
                    copied_img_str: str | None = None
                else:
                    img_name = f"memefy-img-{hex_id}{meme.ext}"
                    img_dest = raw_scratch / img_name
                    shutil.copyfile(emitted_path, img_dest)
                    img_src = img_name
                    copied_img_str = str(img_dest)
                html_text = build_orca_visual_html(
                    img_src,
                    meme.alt,
                    caption=caption,
                    max_width=eff_max_w or 340,
                    max_height=eff_max_h if (size or max_width) else None,
                    attribution_text=attr_label,
                    attribution_url=attr_url,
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
                    copied_image=copied_img_str,
                    reason=None,
                    contains_escape_codes=False,
                    provider=provider_used,
                    width=img_width,
                    height=img_height,
                    original_path=original_path,
                    thumbnail_path=thumbnail_path,
                    thumbnail_bytes=thumbnail_bytes,
                    attribution=attribution,
                    attribution_text=attr_plain,
                    background_refresh_triggered=bg_triggered,
                    background_refresh_reason=bg_reason,
                    **host_meta,
                )
            except (OSError, ValueError):
                pass
        md_prof = get_host_profile("markdown")
        md_directive = f"![{meme.alt}]({emitted_path})"
        if attr_md:
            md_directive = f"{md_directive}\n{attr_md}"
        return MemeEndResult(
            emitted=True,
            host="markdown",
            mood=norm_mood,
            meme_path=emitted_path,
            alt=meme.alt,
            directive=md_directive,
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
            attribution_text=attr_plain,
            background_refresh_triggered=bg_triggered,
            background_refresh_reason=bg_reason,
        )

    if resolved_host == "terminal":
        profile = detect_terminal_profile()
        if (
            emit_protocol
            and not is_remote_url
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
                    attribution_text=attr_plain,
                    background_refresh_triggered=bg_triggered,
                    background_refresh_reason=bg_reason,
                    **host_meta,
                )
        term_directive = f"{meme.alt} — {attr_plain}" if attr_plain else meme.alt
        return MemeEndResult(
            emitted=True,
            host="terminal",
            mood=norm_mood,
            meme_path=emitted_path,
            alt=meme.alt,
            directive=term_directive,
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
            attribution_text=attr_plain,
            background_refresh_triggered=bg_triggered,
            background_refresh_reason=bg_reason,
            **host_meta,
        )

    final_directive = f"![{meme.alt}]({emitted_path})"
    if attr_md:
        final_directive = f"{final_directive}\n{attr_md}"
    return MemeEndResult(
        emitted=True,
        host=resolved_host,
        mood=norm_mood,
        meme_path=emitted_path,
        alt=meme.alt,
        directive=final_directive,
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
        attribution_text=attr_plain,
        background_refresh_triggered=bg_triggered,
        background_refresh_reason=bg_reason,
        **host_meta,
    )


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for memefy-agent reply-ender."""
    parser = argparse.ArgumentParser(
        prog="memefy-agent-ender",
        description="Pick a fitting real meme and print an Orca/Markdown/terminal directive.",
    )
    parser.add_argument("--list-candidates", action="store_true",
                        help="List available local titles for a mood without recording a pick.")
    parser.add_argument("--agent-pick", help="Local template title or keyword chosen for this reply.")
    parser.add_argument("--memory-pick", help="Local template preference only. Never pass raw memory.")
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
    parser.add_argument(
        "--no-catalog",
        action="store_true",
        help="Disable built-in preloaded meme URL catalog.",
    )
    parser.add_argument(
        "--catalog-file",
        default=None,
        help="Optional path to custom preloaded catalog.json.",
    )
    parser.add_argument(
        "--preload-download",
        action="store_true",
        help="Download selected catalog image locally for offline acceleration.",
    )
    parser.add_argument(
        "--no-attribution",
        action="store_true",
        help="Suppress visible source attribution footer.",
    )
    parser.add_argument(
        "--no-auto-refresh",
        action="store_true",
        help="Disable periodic background refresh of new memes.",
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
    if args.list_candidates:
        scenarios = load_scenarios(args.scenarios_file)
        mood = normalize_mood(args.mood, scenarios)
        if args.hard_stop or is_hard_stop_message(args.message) or (
            mood in scenarios and not scenarios[mood].enabled
        ):
            return 0
        cache = [args.cache_dir or DEFAULT_CACHE_DIR] if args.cache_dir or not args.meme_dir else []
        pool = _local_rotation_pool(
            apply_tags(scan_meme_dirs(args.meme_dir), args.meme_dir), scan_meme_dirs(cache), mood,
            [] if args.no_catalog else load_preloaded_catalog(args.catalog_file),
        )
        print(json.dumps([m.alt for m in pool], ensure_ascii=False))
        return 0
    res = render_meme_ender(
        agent_pick=args.agent_pick, memory_pick=args.memory_pick,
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
        use_catalog=False if args.no_catalog else None,
        catalog_file=args.catalog_file,
        preload_download=True if args.preload_download else None,
        show_attribution=False if args.no_attribution else None,
        auto_refresh=False if args.no_auto_refresh else None,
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
