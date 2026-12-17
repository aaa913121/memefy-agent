"""Offline, read-only loader for user-owned BYO local meme packs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import json
from pathlib import Path
from typing import Any

from memefy_agent.display import sanitize_commentary

DEFAULT_MAX_PACK_BYTES = 5 * 1024 * 1024


@dataclass(frozen=True)
class PackEntry:
    """A single validated, non-expired, human-approved local pack item."""

    id: str
    scenario: str
    text: str
    source: str
    collected_at: str
    ttl_days: int
    approved: bool
    asset_path: str | None = None
    alt: str | None = None


@dataclass(frozen=True)
class PackLoadResult:
    """Result of loading a local BYO pack without raising or hitting the network."""

    entries: tuple[PackEntry, ...]
    skipped_count: int
    warning: str | None = None


def _parse_iso_date(raw: Any) -> date | None:
    if not isinstance(raw, str) or len(raw) != 10:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _safe_local_asset(raw: Any, pack_dir: Path) -> tuple[bool, str | None]:
    if raw is None:
        return True, None
    if not isinstance(raw, str) or not raw.strip():
        return False, None
    candidate = raw.strip()
    if "://" in candidate or Path(candidate).is_absolute():
        return False, None
    try:
        resolved = (pack_dir / candidate).resolve()
        resolved.relative_to(pack_dir.resolve())
    except (OSError, ValueError):
        return False, None
    return True, candidate


def load_local_pack(
    path: Path | str,
    *,
    today: date | None = None,
    max_bytes: int = DEFAULT_MAX_PACK_BYTES,
) -> PackLoadResult:
    """Load an offline BYO pack JSON, filtering unapproved, expired, or unsafe entries."""
    pack_path = Path(path)
    if not pack_path.exists() or not pack_path.is_file():
        return PackLoadResult(entries=(), skipped_count=0, warning="local pack not found")

    try:
        file_size = pack_path.stat().st_size
    except OSError:
        return PackLoadResult(
            entries=(), skipped_count=0, warning="unable to stat local pack"
        )

    if file_size > max_bytes:
        return PackLoadResult(
            entries=(),
            skipped_count=0,
            warning=f"local pack exceeds max_bytes ({file_size} > {max_bytes})",
        )

    try:
        raw_data = json.loads(pack_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return PackLoadResult(
            entries=(), skipped_count=0, warning="invalid local pack JSON"
        )

    if not isinstance(raw_data, dict):
        return PackLoadResult(
            entries=(), skipped_count=0, warning="local pack root must be an object"
        )

    declared_limit = raw_data.get("max_bytes")
    if (
        isinstance(declared_limit, int)
        and not isinstance(declared_limit, bool)
        and declared_limit > 0
        and file_size > declared_limit
    ):
        return PackLoadResult(
            entries=(),
            skipped_count=0,
            warning=f"local pack exceeds declared max_bytes ({file_size} > {declared_limit})",
        )

    raw_entries = raw_data.get("entries")
    if not isinstance(raw_entries, list):
        return PackLoadResult(
            entries=(), skipped_count=0, warning="local pack missing entries array"
        )

    ref_date = today or date.today()
    pack_dir = pack_path.parent
    valid_entries: list[PackEntry] = []
    skipped = 0

    for item in raw_entries:
        if not isinstance(item, dict) or item.get("approved") is not True:
            skipped += 1
            continue

        entry_id = item.get("id")
        scenario = item.get("scenario")
        raw_text = item.get("text")
        source = item.get("source")
        collected_raw = item.get("collected_at")
        ttl_days = item.get("ttl_days")

        if not all(
            isinstance(v, str) and v.strip()
            for v in (entry_id, scenario, raw_text, source)
        ):
            skipped += 1
            continue

        clean_text = sanitize_commentary(raw_text)
        if clean_text is None:
            skipped += 1
            continue

        collected_date = _parse_iso_date(collected_raw)
        if (
            collected_date is None
            or not isinstance(ttl_days, int)
            or isinstance(ttl_days, bool)
            or ttl_days <= 0
        ):
            skipped += 1
            continue

        if ref_date > collected_date + timedelta(days=ttl_days):
            skipped += 1
            continue

        asset_ok, safe_asset = _safe_local_asset(item.get("asset_path"), pack_dir)
        if not asset_ok:
            skipped += 1
            continue

        raw_alt = item.get("alt")
        alt = raw_alt.strip() if isinstance(raw_alt, str) and raw_alt.strip() else None

        valid_entries.append(
            PackEntry(
                id=entry_id.strip(),
                scenario=scenario.strip(),
                text=clean_text,
                source=source.strip(),
                collected_at=collected_raw,
                ttl_days=ttl_days,
                approved=True,
                asset_path=safe_asset,
                alt=alt,
            )
        )

    return PackLoadResult(entries=tuple(valid_entries), skipped_count=skipped, warning=None)
