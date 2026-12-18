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
    return {"used_by_mood": {}, "feedback": {}, "last_emitted_at": 0.0}


def load_history(path: Path | str | None = None) -> dict[str, Any]:
    """Load rotation history & feedback JSON, degrading safely if missing/corrupt."""
    target = Path(path).expanduser() if path is not None else default_history_file()
    if not target.is_file():
        return _empty_history()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return _empty_history()
    if not isinstance(data, dict):
        return _empty_history()
    used = data.get("used_by_mood")
    fb = data.get("feedback")
    last_ts = data.get("last_emitted_at", 0.0)
    return {
        "used_by_mood": used if isinstance(used, dict) else {},
        "feedback": fb if isinstance(fb, dict) else {},
        "last_emitted_at": float(last_ts) if isinstance(last_ts, (int, float)) else 0.0,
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
        return []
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
