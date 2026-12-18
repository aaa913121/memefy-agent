"""memefy-agent display layer, real meme library/sources, and terminal preview."""

from __future__ import annotations

from memefy_agent.display import (
    ALLOWED_MODES,
    ALLOWED_PERSONAS,
    DisplayConfig,
    MultiAgentDisplayLayer,
    sanitize_commentary,
)
from memefy_agent.events import (
    ALLOWED_ENVS,
    ALLOWED_EVENT_TYPES,
    ALLOWED_SEVERITIES,
    RenderResult,
    WorkEvent,
    event_from_dict,
    is_hard_stop_message,
)
from memefy_agent.library import (
    MemeFile,
    default_meme_dirs,
    normalize_mood,
    pick_meme,
    scan_meme_dirs,
)
from memefy_agent.media import (
    AssetRecord,
    MediaPreviewResult,
    TerminalProfile,
    detect_terminal_profile,
    encode_iterm2_image,
    encode_kitty_image,
    find_asset_for_scenario,
    load_asset_manifest,
    render_media_preview,
)
from memefy_agent.packs import PackEntry, PackLoadResult, load_local_pack
from memefy_agent.sources import (
    RemoteMeme,
    add_local_or_url_meme,
    detect_image_ext,
    download_and_save_meme,
    fetch_remote_meme,
    import_memes,
    parse_giphy_response,
    parse_imgflip_response,
    parse_import_payload,
    parse_klipy_response,
    parse_meme_api_response,
    parse_memegen_response,
    prune_cache,
    search_classic,
    search_giphy,
    search_klipy,
    search_meme_api,
)

# Lazy-load CLI modules (like ender) on attribute access to avoid Python runpy warnings.
_LAZY_ENDER = frozenset({"MemeEndResult", "build_orca_visual_html", "render_meme_ender"})


def __getattr__(name: str):
    if name in _LAZY_ENDER:
        from memefy_agent import ender

        return getattr(ender, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ALLOWED_ENVS",
    "ALLOWED_EVENT_TYPES",
    "ALLOWED_MODES",
    "ALLOWED_PERSONAS",
    "ALLOWED_SEVERITIES",
    "AssetRecord",
    "DisplayConfig",
    "MediaPreviewResult",
    "MemeEndResult",
    "MemeFile",
    "MultiAgentDisplayLayer",
    "PackEntry",
    "PackLoadResult",
    "RemoteMeme",
    "RenderResult",
    "TerminalProfile",
    "WorkEvent",
    "add_local_or_url_meme",
    "build_orca_visual_html",
    "default_meme_dirs",
    "detect_image_ext",
    "detect_terminal_profile",
    "download_and_save_meme",
    "encode_iterm2_image",
    "encode_kitty_image",
    "event_from_dict",
    "fetch_remote_meme",
    "find_asset_for_scenario",
    "import_memes",
    "is_hard_stop_message",
    "load_asset_manifest",
    "load_local_pack",
    "normalize_mood",
    "parse_giphy_response",
    "parse_imgflip_response",
    "parse_import_payload",
    "parse_klipy_response",
    "parse_meme_api_response",
    "parse_memegen_response",
    "pick_meme",
    "prune_cache",
    "render_media_preview",
    "render_meme_ender",
    "sanitize_commentary",
    "scan_meme_dirs",
    "search_classic",
    "search_giphy",
    "search_klipy",
    "search_meme_api",
]
