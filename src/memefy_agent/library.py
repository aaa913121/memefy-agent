"""Zero-config local meme library scanner and mood-based picker."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import random
import re
from typing import Collection, Mapping, Sequence

from memefy_agent.image_info import read_image_dimensions
from memefy_agent.scenarios import (
    BUILTIN_SCENARIOS,
    ScenarioSpec,
    resolve_scenario_name,
)

IMAGE_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".svg"}
)
DEFAULT_MAX_IMAGE_BYTES = 8 * 1024 * 1024

TAG_ALIASES: dict[str, tuple[str, ...]] = {
    name: spec.aliases for name, spec in BUILTIN_SCENARIOS.items()
}

_ALIAS_TO_CANONICAL: dict[str, str] = {
    alias: canonical
    for canonical, aliases in TAG_ALIASES.items()
    for alias in aliases
}
_TOKEN_SPLIT_RE = re.compile(r"[-_\s]+")


@dataclass(frozen=True)
class MemeFile:
    """A locally discovered image or GIF reaction meme."""

    path: str
    name: str
    tags: tuple[str, ...]
    ext: str
    size_bytes: int
    alt: str


def normalize_mood(
    mood: str,
    scenarios: Mapping[str, ScenarioSpec] | None = None,
) -> str:
    """Map mood aliases (e.g. 'fix_passed', 'done') to canonical tags or custom names."""
    return resolve_scenario_name(mood, scenarios)


def default_meme_dirs(repo_root: Path | None = None) -> list[Path]:
    """Return existing meme library directories ordered by user override priority."""
    candidates: list[Path] = []
    env_dir = os.environ.get("MEMEFY_MEME_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    candidates.append(Path.home() / ".memefy" / "memes")
    root = repo_root if repo_root is not None else Path(__file__).resolve().parents[2]
    candidates.append(root / "memes")

    result: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        try:
            if not candidate.exists() or not candidate.is_dir():
                continue
            key = str(candidate.resolve())
        except OSError:
            continue
        if key not in seen:
            seen.add(key)
            result.append(candidate)
    return result


def _infer_tags(file_path: Path, category: str | None) -> tuple[str, ...]:
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(raw_token: str) -> None:
        tok = raw_token.strip().lower()
        if not tok:
            return
        for item in (tok, normalize_mood(tok)):
            if item and item not in seen:
                seen.add(item)
                ordered.append(item)

    if category:
        _add(category)
    # Preserve multi-word preset names such as root_cause-01.jpg.
    stem = file_path.stem.lower()
    for name in BUILTIN_SCENARIOS:
        if "_" in name and re.search(r"(?:^|[-_\s])" + re.escape(name) + r"(?:$|[-_\s])", stem):
            _add(name)
    for part in _TOKEN_SPLIT_RE.split(file_path.stem):
        _add(part)
    return tuple(ordered)


def _scan_single_file(
    entry: Path,
    root_resolved: Path,
    category: str | None,
    max_file_bytes: int,
) -> MemeFile | None:
    if entry.name.startswith("."):
        return None
    ext = entry.suffix.lower()
    if ext not in IMAGE_EXTENSIONS:
        return None
    try:
        resolved = entry.resolve()
        resolved.relative_to(root_resolved)
        if not resolved.is_file():
            return None
        size = resolved.stat().st_size
    except (OSError, ValueError):
        return None
    if size <= 0 or size > max_file_bytes:
        return None
    tags = _infer_tags(entry, category)
    tag_hint = tags[0] if tags else "meme"
    alt = f"[迷因圖：{entry.stem} ({tag_hint})]"
    return MemeFile(
        path=str(resolved),
        name=entry.name,
        tags=tags,
        ext=ext,
        size_bytes=size,
        alt=alt,
    )


def scan_meme_dirs(
    dirs: Sequence[Path | str] | None = None,
    *,
    max_file_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
) -> list[MemeFile]:
    """Scan local meme directories up to 3 levels deep without external config."""
    roots = (
        [Path(d).expanduser() for d in dirs]
        if dirs is not None
        else default_meme_dirs()
    )
    results: list[MemeFile] = []
    seen_paths: set[str] = set()

    for root in roots:
        try:
            if not root.exists() or not root.is_dir():
                continue
            root_resolved = root.resolve()
            children = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue

        for child in children:
            if child.name.startswith("."):
                continue
            if child.is_file():
                meme = _scan_single_file(child, root_resolved, None, max_file_bytes)
                if meme and meme.path not in seen_paths:
                    seen_paths.add(meme.path)
                    results.append(meme)
            elif child.is_dir():
                try:
                    cat_resolved = child.resolve()
                    cat_resolved.relative_to(root_resolved)
                    sub_entries = sorted(child.iterdir(), key=lambda p: p.name.lower())
                except (OSError, ValueError):
                    continue
                for sub in sub_entries:
                    if sub.name.startswith("."):
                        continue
                    if sub.is_file():
                        meme = _scan_single_file(
                            sub, root_resolved, child.name, max_file_bytes
                        )
                        if meme and meme.path not in seen_paths:
                            seen_paths.add(meme.path)
                            results.append(meme)
                    elif sub.is_dir():
                        try:
                            nested_resolved = sub.resolve()
                            nested_resolved.relative_to(root_resolved)
                            nested_entries = sorted(
                                sub.iterdir(), key=lambda p: p.name.lower()
                            )
                        except (OSError, ValueError):
                            continue
                        for nested in nested_entries:
                            if nested.name.startswith(".") or not nested.is_file():
                                continue
                            meme = _scan_single_file(
                                nested, root_resolved, sub.name, max_file_bytes
                            )
                            if meme and meme.path not in seen_paths:
                                seen_paths.add(meme.path)
                                results.append(meme)
    return results


def pick_meme(
    memes: Sequence[MemeFile],
    mood: str,
    *,
    exclude_paths: Collection[str] = (),
    seed: int | None = None,
    allow_repeat: bool = False,
    prefer_landscape: bool = False,
    feedback_map: Mapping[str, str] | None = None,
) -> MemeFile | None:
    """Pick a meme matching the mood/tag while avoiding recently excluded files."""
    raw = mood.strip().lower()
    if not raw:
        return None
    canonical = normalize_mood(raw)
    matches = [m for m in memes if canonical in m.tags or raw in m.tags]
    if not matches:
        return None

    excluded: set[str] = set()
    for p in exclude_paths:
        if isinstance(p, str) and p.strip():
            excluded.add(p.strip())
            try:
                excluded.add(str(Path(p).expanduser().resolve()))
            except OSError:
                pass

    unexcluded = [m for m in matches if m.path not in excluded]
    candidates = unexcluded if unexcluded else (matches if allow_repeat else [])
    if not candidates:
        return None

    if feedback_map:
        non_disliked = [m for m in candidates if feedback_map.get(m.path) != "dislike"]
        if non_disliked:
            candidates = non_disliked

    if prefer_landscape and len(candidates) > 1:
        landscape: list[MemeFile] = []
        for item in candidates:
            dims = read_image_dimensions(item.path)
            if dims is not None and dims[0] > dims[1]:
                landscape.append(item)
        if landscape:
            candidates = landscape

    if feedback_map and len(candidates) > 1:
        weighted: list[MemeFile] = []
        for item in candidates:
            weighted.append(item)
            if feedback_map.get(item.path) == "like":
                weighted.append(item)
        candidates = weighted

    if seed is not None:
        return random.Random(seed).choice(candidates)
    return random.choice(candidates)
