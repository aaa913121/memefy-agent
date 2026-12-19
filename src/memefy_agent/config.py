"""User configuration (~/.memefy/config.toml) and frequency gating."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import random
import secrets
import time
from typing import Any

try:  # Python 3.11+
    import tomllib  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

ALLOWED_FREQUENCIES: tuple[str, ...] = ("notable", "always", "rare")
NOTABLE_MOODS: frozenset[str] = frozenset(
    {
        "fixed",
        "broken",
        "waiting",
        "shipped",
        "merge_conflict",
        "flaky_test",
        "refactor_done",
        "docs_done",
        "root_cause",
        "workaround",
        "regression",
        "relief",
    }
)


@dataclass(frozen=True)
class UserConfig:
    """Unified user preferences loaded from ~/.memefy/config.toml."""

    frequency: str = "notable"
    size: str | None = None
    source: str = "auto"
    text_persona: str = "off"
    language: str = "zh-Hant"
    rare_cooldown_sec: int = 300
    rare_probability: float = 0.25
    preload_catalog: bool = True
    preload_download: bool = False
    show_attribution: bool = True
    auto_refresh: bool = True
    refresh_interval_hours: float = 24.0
    refresh_count: int = 2
    refresh_low_pool_threshold: int = 2
    max_cache_mb: float = 100.0


def default_config_file() -> Path:
    """Return default ~/.memefy/config.toml path."""
    return Path.home() / ".memefy" / "config.toml"


def _fallback_parse_toml(raw: str) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for line in raw.splitlines():
        clean = line.split("#", 1)[0].strip()
        if not clean or clean.startswith("[") or "=" not in clean:
            continue
        key, val = [part.strip() for part in clean.split("=", 1)]
        if (val.startswith('"') and val.endswith('"')) or (
            val.startswith("'") and val.endswith("'")
        ):
            data[key] = val[1:-1]
        elif val.lower() in ("true", "false"):
            data[key] = val.lower() == "true"
        else:
            try:
                data[key] = float(val) if "." in val else int(val)
            except ValueError:
                data[key] = val
    return data


def load_user_config(path: Path | str | None = None) -> UserConfig:
    """Load user config from TOML, falling back to safe defaults if missing/corrupt."""
    target = Path(path).expanduser() if path is not None else default_config_file()
    try:
        if not target.is_file():
            return UserConfig()
        raw_bytes = target.read_bytes()
        if tomllib is not None:
            parsed = tomllib.loads(raw_bytes.decode("utf-8"))
        else:  # pragma: no cover
            parsed = _fallback_parse_toml(raw_bytes.decode("utf-8"))
    except Exception:
        return UserConfig()

    if not isinstance(parsed, dict):
        return UserConfig()
    freq = str(parsed.get("frequency", "notable")).strip().lower()
    if freq not in ALLOWED_FREQUENCIES:
        freq = "notable"
    raw_size = parsed.get("size")
    size = (
        str(raw_size).strip().lower()
        if isinstance(raw_size, str) and raw_size.strip().lower() in ("small", "medium", "large")
        else None
    )
    source = str(parsed.get("source", "auto")).strip().lower() or "auto"
    persona = str(parsed.get("text_persona", "off")).strip() or "off"
    language = str(parsed.get("language", "zh-Hant")).strip() or "zh-Hant"
    try:
        cooldown = max(0, int(parsed.get("rare_cooldown_sec", 300)))
    except (TypeError, ValueError):
        cooldown = 300
    try:
        prob = min(1.0, max(0.0, float(parsed.get("rare_probability", 0.25))))
    except (TypeError, ValueError):
        prob = 0.25

    def _bool_val(key: str, default: bool) -> bool:
        val = parsed.get(key, default)
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            low = val.strip().lower()
            if low in ("true", "1", "yes", "on"):
                return True
            if low in ("false", "0", "no", "off"):
                return False
        return default

    try:
        refresh_interval = max(0.5, float(parsed.get("refresh_interval_hours", 24.0)))
    except (TypeError, ValueError):
        refresh_interval = 24.0
    try:
        refresh_count = min(10, max(1, int(parsed.get("refresh_count", 2))))
    except (TypeError, ValueError):
        refresh_count = 2
    try:
        low_thresh = max(0, int(parsed.get("refresh_low_pool_threshold", 2)))
    except (TypeError, ValueError):
        low_thresh = 2
    try:
        max_cache_mb = max(5.0, float(parsed.get("max_cache_mb", 100.0)))
    except (TypeError, ValueError):
        max_cache_mb = 100.0

    return UserConfig(
        frequency=freq,
        size=size,
        source=source,
        text_persona=persona,
        language=language,
        rare_cooldown_sec=cooldown,
        rare_probability=prob,
        preload_catalog=_bool_val("preload_catalog", True),
        preload_download=_bool_val("preload_download", False),
        show_attribution=_bool_val("show_attribution", True),
        auto_refresh=_bool_val("auto_refresh", True),
        refresh_interval_hours=refresh_interval,
        refresh_count=refresh_count,
        refresh_low_pool_threshold=low_thresh,
        max_cache_mb=max_cache_mb,
    )


def write_default_config(
    path: Path | str | None = None, *, force: bool = False
) -> Path:
    """Write a starter ~/.memefy/config.toml file."""
    target = Path(path).expanduser() if path is not None else default_config_file()
    if target.exists() and not force:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "# memefy-agent user configuration\n"
        'frequency = "notable"        # notable | always | rare\n'
        '# size = "medium"            # small | medium | large\n'
        'source = "auto"              # local | auto | classic | klipy | giphy | meme-api\n'
        'text_persona = "off"         # off | 冷面笑匠 | 熱血隊友 | 厭世社畜\n'
        'language = "zh-Hant"         # zh-Hant | en\n'
        "rare_cooldown_sec = 300\n"
        "rare_probability = 0.25\n"
        "preload_catalog = true       # Use built-in 300+ verified high-popularity URLs\n"
        "preload_download = false     # true = optionally pre-download catalog images locally\n"
        "show_attribution = true      # Always display source attribution on emitted memes\n"
        "auto_refresh = true          # Periodically fetch new memes in background\n"
        "refresh_interval_hours = 24.0\n"
        "refresh_count = 2\n"
        "refresh_low_pool_threshold = 2\n"
        "max_cache_mb = 100.0\n"
    )
    tmp = target.parent / f".tmp-{secrets.token_hex(4)}.toml"
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(target)
    return target


def should_emit_for_frequency(
    mood: str,
    frequency: str,
    *,
    last_emitted_ts: float | None = None,
    now: float | None = None,
    cooldown_sec: int = 300,
    probability: float = 0.25,
    seed: int | None = None,
) -> tuple[bool, str | None]:
    """Return (should_emit, skip_reason) according to frequency policy."""
    freq = frequency.strip().lower() if isinstance(frequency, str) else "always"
    if freq == "always":
        return True, None
    norm = mood.strip().lower()
    if freq == "notable":
        if norm in NOTABLE_MOODS:
            return True, None
        return False, "frequency_notable_skipped"
    if freq == "rare":
        current = time.time() if now is None else float(now)
        if last_emitted_ts is not None and last_emitted_ts > 0:
            if (current - float(last_emitted_ts)) < max(0, int(cooldown_sec)):
                return False, "frequency_rare_cooldown"
        rng = random.Random(seed) if seed is not None else random
        if rng.random() > min(1.0, max(0.0, float(probability))):
            return False, "frequency_rare_skipped"
        return True, None
    return True, None
