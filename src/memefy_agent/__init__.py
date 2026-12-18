"""memefy-agent display layer, real meme library/sources, and terminal preview."""

from __future__ import annotations

from memefy_agent.config import (
    ALLOWED_FREQUENCIES,
    NOTABLE_MOODS,
    UserConfig,
    load_user_config,
    should_emit_for_frequency,
    write_default_config,
)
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
from memefy_agent.history import (
    get_feedback_weights,
    get_rotation_excludes,
    record_emission,
    record_feedback,
)
from memefy_agent.hosts import (
    ALLOWED_HOSTS,
    ALLOWED_SIZES,
    HOST_PROFILES,
    SIZE_PRESETS,
    HostProfile,
    get_host_profile,
    resolve_display_bounds,
)
from memefy_agent.image_info import (
    MAX_IMAGE_DIMENSION,
    MAX_IMAGE_PIXELS,
    parse_image_dimensions,
    read_image_dimensions,
    validate_image_dimensions,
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
from memefy_agent.scenarios import (
    BUILTIN_SCENARIOS,
    ScenarioSpec,
    init_scenarios_file,
    load_scenarios,
    remove_scenario_override,
    set_scenario_enabled,
    upsert_scenario,
)
from memefy_agent.sources import (
    DEFAULT_CATALOG_TTL_SECONDS,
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
    read_meme_metadata,
    search_classic,
    search_giphy,
    search_klipy,
    search_meme_api,
)

from memefy_agent.thumbnails import (
    DEFAULT_THUMB_DIR,
    DEFAULT_THUMB_MAX_WIDTH,
    DEFAULT_THUMB_TARGET_BYTES,
    ThumbnailResult,
    create_thumbnail_derivative,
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
    "ALLOWED_FREQUENCIES",
    "ALLOWED_HOSTS",
    "ALLOWED_MODES",
    "ALLOWED_PERSONAS",
    "ALLOWED_SEVERITIES",
    "ALLOWED_SIZES",
    "AssetRecord",
    "BUILTIN_SCENARIOS",
    "DEFAULT_CATALOG_TTL_SECONDS",
    "DEFAULT_THUMB_DIR",
    "DEFAULT_THUMB_MAX_WIDTH",
    "DEFAULT_THUMB_TARGET_BYTES",
    "DisplayConfig",
    "HOST_PROFILES",
    "HostProfile",
    "MAX_IMAGE_DIMENSION",
    "MAX_IMAGE_PIXELS",
    "NOTABLE_MOODS",
    "SIZE_PRESETS",
    "ThumbnailResult",
    "UserConfig",
    "MediaPreviewResult",
    "MemeEndResult",
    "MemeFile",
    "MultiAgentDisplayLayer",
    "PackEntry",
    "PackLoadResult",
    "RemoteMeme",
    "RenderResult",
    "ScenarioSpec",
    "TerminalProfile",
    "WorkEvent",
    "add_local_or_url_meme",
    "build_orca_visual_html",
    "create_thumbnail_derivative",
    "default_meme_dirs",
    "detect_image_ext",
    "detect_terminal_profile",
    "download_and_save_meme",
    "encode_iterm2_image",
    "encode_kitty_image",
    "event_from_dict",
    "fetch_remote_meme",
    "find_asset_for_scenario",
    "get_feedback_weights",
    "get_host_profile",
    "get_rotation_excludes",
    "import_memes",
    "init_scenarios_file",
    "is_hard_stop_message",
    "load_asset_manifest",
    "load_local_pack",
    "load_scenarios",
    "load_user_config",
    "normalize_mood",
    "parse_giphy_response",
    "parse_image_dimensions",
    "parse_imgflip_response",
    "parse_import_payload",
    "parse_klipy_response",
    "parse_meme_api_response",
    "parse_memegen_response",
    "pick_meme",
    "prune_cache",
    "read_image_dimensions",
    "read_meme_metadata",
    "record_emission",
    "record_feedback",
    "remove_scenario_override",
    "render_media_preview",
    "render_meme_ender",
    "resolve_display_bounds",
    "sanitize_commentary",
    "scan_meme_dirs",
    "search_classic",
    "search_giphy",
    "search_klipy",
    "search_meme_api",
    "set_scenario_enabled",
    "should_emit_for_frequency",
    "upsert_scenario",
    "validate_image_dimensions",
    "write_default_config",
]
