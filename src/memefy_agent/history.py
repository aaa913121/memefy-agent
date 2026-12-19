"""Persistent meme rotation history and like/dislike feedback weights."""

from __future__ import annotations

import json
from pathlib import Path
import secrets
import time
from typing import Any, Collection


def default_history_file() -> Path:
    """Return default ~/.memefy/history.json path."""
    return Path.home() / ".memefy" / "history.json"


def _empty_history() -> dict[str, Any]:
    return {
        "used_by_mood": {},
        "feedback": {},
        "last_emitted_at": 0.0,
        "last_refresh_by_mood": {},
        "last_refresh_at": 0.0,
    }


def load_history(path: Path | str | None = None) -> dict[str, Any]:
    """Load rotation history & feedback JSON, degrading safely if missing/corrupt."""
    target = Path(path).expanduser() if path is not None else default_history_file()
    try:
        if not target.is_file():
            return _empty_history()
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return _empty_history()
    if not isinstance(data, dict):
        return _empty_history()
    used = data.get("used_by_mood")
    fb = data.get("feedback")
    last_ts = data.get("last_emitted_at", 0.0)
    last_refresh_by_mood = data.get("last_refresh_by_mood")
    last_refresh_at = data.get("last_refresh_at", 0.0)
    return {
        "recent": data["recent"] if isinstance(data.get("recent"), list) else [],
        "used_by_mood": used if isinstance(used, dict) else {},
        "feedback": fb if isinstance(fb, dict) else {},
        "last_emitted_at": float(last_ts) if isinstance(last_ts, (int, float)) else 0.0,
        "last_refresh_by_mood": (
            last_refresh_by_mood if isinstance(last_refresh_by_mood, dict) else {}
        ),
        "last_refresh_at": (
            float(last_refresh_at) if isinstance(last_refresh_at, (int, float)) else 0.0
        ),
    }


def _save_history(data: dict[str, Any], path: Path | str | None = None) -> None:
    target = Path(path).expanduser() if path is not None else default_history_file()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.parent / f".tmp-{secrets.token_hex(4)}.json"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
    except OSError:
        pass


def get_rotation_excludes(
    mood: str,
    all_paths: Collection[str],
    history_file: Path | str | None = None,
) -> list[str]:
    """Return used paths for mood; resets mood cycle once the entire pool has been used."""
    norm = mood.strip().lower()
    data = load_history(history_file)
    used_list = data["used_by_mood"].get(norm, [])
    if not isinstance(used_list, list):
        used_list = []
    pool_set = {str(p) for p in all_paths if p}
    used_in_pool = [p for p in used_list if isinstance(p, str) and p in pool_set]
    if pool_set and len(set(used_in_pool)) >= len(pool_set):
        # Full cycle completed: reset this mood's rotation list and start fresh.
        data["used_by_mood"][norm] = []
        _save_history(data, history_file)
        used_in_pool = []
    # Avoid recent cross-mood picks and immediate repeats across cycle boundaries.
    available = pool_set.difference(used_in_pool)
    for path in reversed(data.get("recent", [])):
        if len(available) <= 1:
            break
        if isinstance(path, str) and path in available:
            used_in_pool.append(path)
            available.remove(path)
    return used_in_pool


def record_emission(
    mood: str,
    meme_path: str,
    history_file: Path | str | None = None,
    now: float | None = None,
) -> None:
    """Record a meme emission in persistent rotation history."""
    norm = mood.strip().lower()
    data = load_history(history_file)
    used = data["used_by_mood"].get(norm, [])
    if not isinstance(used, list):
        used = []
    if meme_path not in used:
        used.append(meme_path)
    data["used_by_mood"][norm] = used[-500:]
    data["recent"] = (data.get("recent", []) + [meme_path])[-12:]
    data["last_emitted_at"] = time.time() if now is None else float(now)
    _save_history(data, history_file)


def record_feedback(
    meme_path: str,
    vote: str,
    history_file: Path | str | None = None,
) -> dict[str, Any]:
    """Store user like/dislike/clear feedback for a meme file path."""
    action = vote.strip().lower()
    if action not in ("like", "dislike", "clear"):
        raise ValueError(f"Unsupported feedback vote: {vote!r}")
    resolved = str(Path(meme_path).expanduser())
    data = load_history(history_file)
    fb = data["feedback"]
    if action == "clear":
        fb.pop(resolved, None)
    else:
        fb[resolved] = action
    _save_history(data, history_file)
    return {"path": resolved, "vote": action, "total_feedback": len(fb)}


def get_feedback_weights(history_file: Path | str | None = None) -> dict[str, str]:
    """Return path -> 'like'|'dislike' mapping from persistent history."""
    fb = load_history(history_file).get("feedback", {})
    return {
        str(k): str(v)
        for k, v in fb.items()
        if isinstance(k, str) and v in ("like", "dislike")
    }


def should_trigger_background_refresh(
    mood: str,
    *,
    remaining_unused: int,
    interval_hours: float = 24.0,
    low_pool_threshold: int = 2,
    history_file: Path | str | None = None,
    now: float | None = None,
    min_debounce_sec: float = 60.0,
    low_pool_cooldown_sec: float = 3600.0,
) -> tuple[bool, str | None]:
    """Return (should_refresh, reason) when 24h interval elapsed or pool is running low."""
    norm = mood.strip().lower()
    if not norm:
        return False, None
    current = time.time() if now is None else float(now)
    data = load_history(history_file)
    last_global = float(data.get("last_refresh_at", 0.0) or 0.0)
    if last_global > 0 and (current - last_global) < max(0.0, float(min_debounce_sec)):
        return False, "debounced"

    by_mood = data.get("last_refresh_by_mood", {})
    raw_mood_ts = by_mood.get(norm, 0.0) if isinstance(by_mood, dict) else 0.0
    try:
        last_mood_ts = float(raw_mood_ts or 0.0)
    except (TypeError, ValueError):
        last_mood_ts = 0.0

    interval_sec = max(0.0, float(interval_hours) * 3600.0)
    if last_mood_ts <= 0.0 or (current - last_mood_ts) >= interval_sec:
        return True, "interval_elapsed"

    if remaining_unused <= max(0, int(low_pool_threshold)):
        if (current - last_mood_ts) >= max(0.0, float(low_pool_cooldown_sec)):
            return True, "pool_low"

    return False, None


def record_refresh_trigger(
    mood: str,
    *,
    history_file: Path | str | None = None,
    now: float | None = None,
) -> None:
    """Record timestamp of a background refresh trigger for mood and globally."""
    norm = mood.strip().lower()
    if not norm:
        return
    current = time.time() if now is None else float(now)
    data = load_history(history_file)
    by_mood = data.get("last_refresh_by_mood")
    if not isinstance(by_mood, dict):
        by_mood = {}
    by_mood[norm] = current
    data["last_refresh_by_mood"] = by_mood
    data["last_refresh_at"] = current
    _save_history(data, history_file)
