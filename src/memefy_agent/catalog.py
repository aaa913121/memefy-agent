"""Preloaded high-popularity meme URL catalog with copyright attribution and optional local download."""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
from pathlib import Path
import random
import re
import secrets
import time
from typing import Any, Collection, Mapping, Sequence
import urllib.parse

from memefy_agent.library import IMAGE_EXTENSIONS, MemeFile, normalize_mood
from memefy_agent.scenarios import BUILTIN_SCENARIOS
from memefy_agent.sources import (
    DEFAULT_CACHE_DIR,
    HttpGetFn,
    RemoteMeme,
    _fetch_json,
    _is_safe_https_url,
    download_and_save_meme,
    read_meme_metadata,
)

CATALOG_SCHEMA_VERSION = 1

DEFAULT_LICENSE_NOTICE = (
    "Preloaded URLs point to public reaction meme templates from Imgflip and Memegen.link. "
    "Original copyrights belong to their respective creators; source attribution is always "
    "preserved and displayed on emission. Curated reaction GIFs are Reddit links only; "
    "no media files are redistributed."
)

_MOOD_KEYWORD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("greeting", ("hello", "hi", "wave", "welcome", "morning", "cheers", "doge", "handshake")),
    ("farewell", ("bye", "goodbye", "leaving", "sleep", "night", "exit", "walk", "pablo", "tired")),
    ("thanks", ("thank", "nice", "good", "great", "wholesome", "respect", "clap", "cheers", "bro", "love", "hug")),
    ("thinking", ("think", "hmm", "brain", "question", "why", "confused", "math", "alien", "fry", "wonder", "theory", "philosoraptor", "roll")),
    ("fixed", ("success", "win", "victory", "stonks", "yes", "done", "fixed", "celebrate", "happy", "cinema", "genius", "smart", "chad")),
    ("broken", ("fine", "fire", "error", "fail", "bug", "crash", "panic", "cry", "pain", "harold", "pikachu", "scream", "disaster", "burn", "sad")),
    ("waiting", ("wait", "skeleton", "loading", "slow", "bored", "patient", "watching", "window", "squidward", "pablo")),
    ("claimed", ("captain", "start", "ready", "work", "focus", "typing", "bongo", "let's go", "mission", "deal")),
    ("merge_conflict", ("button", "choice", "two", "spiderman", "pointing", "distracted", "conflict", "versus", "drake", "trolley", "sweat")),
    ("flaky_test", ("suspicious", "again", "doubt", "luck", "clown", "roll", "dice", "bet", "skeptical", "really", "lie", "trust")),
    ("shipped", ("launch", "rocket", "ship", "moon", "party", "fireworks", "celebrat", "proud", "trophy", "champagne")),
    ("docs_done", ("book", "read", "write", "paper", "notes", "scroll", "truth", "fact", "sign", "board", "explain", "presentation")),
    ("refactor_done", ("clean", "upgrade", "better", "smooth", "polish", "glow", "evolve", "pooh", "tuxedo", "perfection")),
    ("laugh", ("laugh", "funny", "lol", "haha", "joke", "comedy", "rick", "spongebob", "tom", "jerry", "shrek", "pepe", "chad", "meme")),
    ("chat", ("chill", "vibe", "kermit", "tea", "sip", "nod", "talk", "casual", "cat", "dog")),
)


@dataclass(frozen=True)
class CatalogEntry:
    """A preloaded high-popularity meme URL entry with mandatory copyright/source metadata."""

    id: str
    title: str
    url: str
    moods: tuple[str, ...]
    provider: str
    source_name: str
    source_url: str | None
    attribution: str
    license_note: str
    popularity_rank: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize entry to JSON-compatible dict."""
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "moods": list(self.moods),
            "provider": self.provider,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "attribution": self.attribution,
            "license_note": self.license_note,
            "popularity_rank": self.popularity_rank,
        }

    def to_attribution_dict(self) -> dict[str, Any]:
        """Return metadata dict compatible with read_meme_metadata() and ender attribution."""
        return {
            "catalog_id": self.id,
            "source_url": self.source_url or self.url,
            "post_url": self.source_url,
            "image_url": self.url,
            "provider": self.provider,
            "source_label": self.source_name,
            "title": self.title,
            "attribution": self.attribution,
            "license_note": self.license_note,
        }


def default_builtin_catalog_path() -> Path:
    """Return path to the package's built-in preloaded_catalog.json."""
    return Path(__file__).resolve().parent / "data" / "preloaded_catalog.json"


def curated_gifs_path() -> Path:
    """Hand-picked GIF links that survive catalog rebuilds and refreshes."""
    return default_builtin_catalog_path().with_name("curated_gifs.json")


def append_curated_entries(entries: list[CatalogEntry]) -> None:
    """Append curated GIF links after the API entries, skipping duplicate URLs."""
    seen = {entry.url for entry in entries}
    for entry in load_preloaded_catalog(curated_gifs_path()):
        if entry.url not in seen:
            seen.add(entry.url)
            entries.append(replace(entry, popularity_rank=len(entries) + 1))


def default_user_catalog_path() -> Path:
    """Return path to optional user-refreshed ~/.memefy/catalog.json."""
    return Path.home() / ".memefy" / "catalog.json"


def _ext_from_url(url: str) -> str:
    path = urllib.parse.urlparse(url).path.lower()
    for ext in IMAGE_EXTENSIONS:
        if path.endswith(ext):
            return ext
    return ".jpg"


def _parse_entry(raw: Any) -> CatalogEntry | None:
    if not isinstance(raw, dict):
        return None
    url = str(raw.get("url") or "").strip()
    if not _is_safe_https_url(url):
        return None
    entry_id = str(raw.get("id") or "").strip()
    title = str(raw.get("title") or "").strip()
    if not entry_id or not title:
        return None
    raw_moods = raw.get("moods")
    if not isinstance(raw_moods, list) or not raw_moods:
        return None
    moods: list[str] = []
    seen: set[str] = set()
    for m in raw_moods:
        norm = normalize_mood(str(m))
        if norm and norm not in seen:
            seen.add(norm)
            moods.append(norm)
    if not moods:
        return None
    provider = str(raw.get("provider") or "classic").strip().lower()
    source_name = str(raw.get("source_name") or provider).strip()
    raw_src_url = raw.get("source_url")
    source_url = (
        str(raw_src_url).strip()
        if isinstance(raw_src_url, str) and _is_safe_https_url(raw_src_url)
        else None
    )
    attribution = str(raw.get("attribution") or f"Source: {source_name} — {title}").strip()
    license_note = str(
        raw.get("license_note")
        or "Public meme template; original copyright belongs to respective creators."
    ).strip()
    try:
        rank = max(0, int(raw.get("popularity_rank", 0)))
    except (TypeError, ValueError):
        rank = 0
    return CatalogEntry(
        id=entry_id,
        title=title,
        url=url,
        moods=tuple(moods),
        provider=provider,
        source_name=source_name,
        source_url=source_url,
        attribution=attribution,
        license_note=license_note,
        popularity_rank=rank,
    )


def load_preloaded_catalog(path: Path | str | None = None) -> list[CatalogEntry]:
    """Load preloaded meme URL catalog from explicit path, ~/.memefy/catalog.json, or built-in data."""
    candidates: list[Path] = []
    if path is not None:
        candidates.append(Path(path).expanduser())
    else:
        user_path = default_user_catalog_path()
        if user_path.is_file():
            candidates.append(user_path)
        candidates.append(default_builtin_catalog_path())

    for target in candidates:
        if not target.is_file():
            continue
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        raw_entries = payload.get("entries") if isinstance(payload, dict) else payload
        if not isinstance(raw_entries, list):
            continue
        parsed: list[CatalogEntry] = []
        seen_urls: set[str] = set()
        for item in raw_entries:
            entry = _parse_entry(item)
            if entry is not None and entry.url not in seen_urls:
                seen_urls.add(entry.url)
                parsed.append(entry)
        if parsed:
            return parsed
    return []


def pick_catalog_entry(
    entries: Sequence[CatalogEntry],
    mood: str,
    *,
    exclude_urls: Collection[str] = (),
    seed: int | None = None,
    allow_repeat: bool = False,
    feedback_map: Mapping[str, str] | None = None,
) -> CatalogEntry | None:
    """Pick a preloaded catalog entry matching mood while respecting rotation & feedback."""
    raw = mood.strip().lower()
    if not raw:
        return None
    canonical = normalize_mood(raw)
    matches = [e for e in entries if canonical in e.moods or raw in e.moods]
    if not matches:
        return None

    excluded = {u.strip() for u in exclude_urls if isinstance(u, str) and u.strip()}
    unexcluded = [e for e in matches if e.url not in excluded]
    candidates = unexcluded if unexcluded else (matches if allow_repeat else [])
    if not candidates:
        return None

    if feedback_map:
        non_disliked = [e for e in candidates if feedback_map.get(e.url) != "dislike"]
        if non_disliked:
            candidates = non_disliked

    if feedback_map and len(candidates) > 1:
        weighted: list[CatalogEntry] = []
        for item in candidates:
            weighted.append(item)
            if feedback_map.get(item.url) == "like":
                weighted.append(item)
        candidates = weighted

    if seed is not None:
        return random.Random(seed).choice(candidates)
    return random.choice(candidates)


def catalog_entry_to_meme_file(entry: CatalogEntry, mood: str) -> MemeFile:
    """Convert a CatalogEntry to a MemeFile pointing directly to its verified HTTPS URL."""
    norm = normalize_mood(mood) or (entry.moods[0] if entry.moods else "meme")
    tags = entry.moods if norm in entry.moods else (norm, *entry.moods)
    return MemeFile(
        path=entry.url,
        name=entry.id,
        tags=tags,
        ext=_ext_from_url(entry.url),
        size_bytes=0,
        alt=f"[迷因圖：{entry.title} ({entry.source_name})]",
    )


def find_cached_for_catalog_entry(
    entry: CatalogEntry,
    cache_dir: Path | str | None = None,
) -> MemeFile | None:
    """Return a local MemeFile if this catalog entry was already pre-downloaded into cache_dir."""
    root = Path(cache_dir).expanduser() if cache_dir is not None else DEFAULT_CACHE_DIR
    catalog_cache = root / "catalog"
    try:
        if not catalog_cache.is_dir():
            return None
        meta_files = list(catalog_cache.rglob("*.meta.json"))
    except OSError:
        return None
    for meta_path in meta_files:
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(meta, dict):
            continue
        if meta.get("catalog_id") != entry.id and meta.get("image_url") != entry.url:
            continue
        img_path = Path(str(meta_path)[: -len(".meta.json")])
        if not img_path.is_file():
            continue
        try:
            size = img_path.stat().st_size
        except OSError:
            continue
        if size <= 0:
            continue
        return MemeFile(
            path=str(img_path.resolve()),
            name=img_path.name,
            tags=entry.moods,
            ext=img_path.suffix.lower(),
            size_bytes=size,
            alt=f"[迷因圖：{entry.title} ({entry.source_name})]",
        )
    return None


def download_catalog_entry(
    entry: CatalogEntry,
    mood: str,
    dest_dir: Path | str,
    *,
    http_get: HttpGetFn | None = None,
    timeout: float = 10.0,
) -> MemeFile | None:
    """Download one catalog entry into dest_dir/catalog/<mood>/ and enrich its .meta.json."""
    existing = find_cached_for_catalog_entry(entry, dest_dir)
    if existing is not None:
        return existing

    norm = normalize_mood(mood) or (entry.moods[0] if entry.moods else "chat")
    remote = RemoteMeme(
        provider=entry.provider,
        url=entry.url,
        title=entry.title,
        mood=norm,
        post_url=entry.source_url,
        source_label=entry.source_name,
    )
    target_dir = Path(dest_dir).expanduser() / "catalog"
    saved = download_and_save_meme(remote, target_dir, http_get=http_get, timeout=timeout)
    if saved is None:
        return None

    meta_path = Path(f"{saved.path}.meta.json")
    meta = read_meme_metadata(saved.path) or {}
    meta.update(entry.to_attribution_dict())
    meta["mood"] = norm
    meta.setdefault("fetched_at", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    try:
        tmp = meta_path.parent / f".tmp-{secrets.token_hex(4)}.meta.json"
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(meta_path)
    except OSError:
        pass
    return saved


def download_catalog_entries(
    entries: Sequence[CatalogEntry],
    dest_dir: Path | str,
    *,
    moods: Sequence[str] | None = None,
    count_per_mood: int = 3,
    http_get: HttpGetFn | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Optionally pre-download top catalog entries per mood into local cache for offline speed."""
    root = Path(dest_dir).expanduser()
    target_moods = (
        [normalize_mood(m) for m in moods if normalize_mood(m)]
        if moods is not None
        else list(BUILTIN_SCENARIOS.keys())
    )
    saved: list[str] = []
    skipped_existing = 0
    failed_count = 0
    seen_ids: set[str] = set()

    for mood in target_moods:
        matches = [e for e in entries if mood in e.moods]
        taken = 0
        for entry in matches:
            if taken >= max(1, count_per_mood):
                break
            if entry.id in seen_ids:
                continue
            existing = find_cached_for_catalog_entry(entry, root)
            if existing is not None:
                seen_ids.add(entry.id)
                skipped_existing += 1
                taken += 1
                continue
            res = download_catalog_entry(entry, mood, root, http_get=http_get, timeout=timeout)
            if res is not None:
                seen_ids.add(entry.id)
                saved.append(res.path)
                taken += 1
            else:
                failed_count += 1

    return {
        "saved_count": len(saved),
        "skipped_existing": skipped_existing,
        "failed_count": failed_count,
        "saved": saved,
    }


def _infer_moods_for_template(
    *,
    item_id: str,
    title: str,
    keywords: Sequence[str],
    explicit_map: Mapping[str, list[str]],
) -> tuple[str, ...]:
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(m: str) -> None:
        if m and m not in seen:
            seen.add(m)
            ordered.append(m)

    # Reviewed IDs take precedence over incidental title keywords.
    if item_id in explicit_map:
        return tuple(explicit_map[item_id])
    haystack = " ".join([title, *keywords]).casefold()
    for mood_name, needles in _MOOD_KEYWORD_RULES:
        if any(re.search(r"\b" + re.escape(needle) + r"\b", haystack) for needle in needles):
            _add(mood_name)
    if not ordered:
        _add("wildcard")
    return tuple(ordered[:3])


# Curated internet-culture templates that neither API lists (Giga Chad, Faker, wojak...).
# (imgflip template id, title, blank-image file on i.imgflip.com, moods)
EXTRA_IMGFLIP_TEMPLATES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("190327839", "Giga Chad", "35bdwf.jpg", ("fixed", "shipped", "applause")),
    ("206938699", "Gigachad", "3f7ex7.jpg", ("refactor_done", "relief", "applause")),
    ("293516660", "Giga Chad (Side Profile)", "4ur2wk.png", ("shipped", "insight")),
    ("307215814", "Giga Chad Laptop", "52wp8m.png", ("fixed", "docs_done", "explain")),
    ("139370401", "Virgin vs Chad", "2az6w1.jpg", ("choice", "refactor_done")),
    ("239659130", "Yes Chad", "3yoq62.png", ("fixed", "thanks")),
    ("118898153", "Faker Cry", "1yseeh.jpg", ("broken", "exhausted")),
    ("119156987", "Faker Crying", "1yxy4b.jpg", ("regression", "exhausted")),
    ("203559909", "Faker, The Demon King", "3d6ztx.jpg", ("shipped", "applause", "root_cause")),
    ("218727635", "Faker, A True Player", "3m83bn.jpg", ("retry", "fixed", "insight")),
    ("242174121", "Faker Holding Card", "406mqx.jpg", ("insight", "surprised")),
    ("165673254", "Wojak", "2qmyau.jpg", ("exhausted", "awkward")),
    ("194187074", "Crying Inside Wojak", "37m3pe.jpg", ("broken", "flaky_test")),
    ("322540291", "Soyjak Pointing", "5c15oj.png", ("confused", "skeptical")),
)


def _extra_imgflip_entry(
    item_id: str, title: str, url: str, moods: tuple[str, ...], rank: int
) -> CatalogEntry:
    return CatalogEntry(
        id=f"imgflip-{item_id}",
        title=title,
        url=url,
        moods=moods,
        provider="imgflip",
        source_name="Imgflip",
        source_url=f"https://imgflip.com/memetemplate/{item_id}",
        attribution=f"Source: Imgflip — {title}",
        license_note=(
            "Public meme template via Imgflip; original copyright belongs to "
            "respective creators. Attribution required."
        ),
        popularity_rank=rank,
    )


def build_catalog_from_apis(
    *,
    http_get: HttpGetFn | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Fetch popular meme templates from Imgflip & Memegen APIs and build a verified catalog."""
    from memefy_agent.sources import default_http_get

    getter = http_get or default_http_get
    imgflip_explicit: dict[str, list[str]] = {}
    memegen_explicit: dict[str, list[str]] = {}
    for name, spec in BUILTIN_SCENARIOS.items():
        for iid in spec.imgflip_ids:
            imgflip_explicit.setdefault(iid, []).append(name)
        for mid in spec.memegen_ids:
            memegen_explicit.setdefault(mid, []).append(name)

    entries: list[CatalogEntry] = []
    seen_urls: set[str] = set()
    rank = 1

    # 1. Imgflip top 100 popular templates
    try:
        imgflip_payload = _fetch_json("https://api.imgflip.com/get_memes", getter, timeout=timeout)
    except Exception:
        imgflip_payload = {}
    imgflip_memes = (
        imgflip_payload.get("data", {}).get("memes", [])
        if isinstance(imgflip_payload, dict) and isinstance(imgflip_payload.get("data"), dict)
        else []
    )
    for item in imgflip_memes:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or "").strip()
        title = str(item.get("name") or "").strip()
        url = str(item.get("url") or "").strip()
        if not item_id or not title or not _is_safe_https_url(url) or url in seen_urls:
            continue
        seen_urls.add(url)
        moods = _infer_moods_for_template(
            item_id=item_id,
            title=title,
            keywords=(),
            explicit_map=imgflip_explicit,
        )
        entries.append(
            CatalogEntry(
                id=f"imgflip-{item_id}",
                title=title,
                url=url,
                moods=moods,
                provider="imgflip",
                source_name="Imgflip",
                source_url=f"https://imgflip.com/memetemplate/{item_id}",
                attribution=f"Source: Imgflip — {title}",
                license_note=(
                    "Public meme template via Imgflip API; original copyright belongs to "
                    "respective creators. Attribution required."
                ),
                popularity_rank=rank,
            )
        )
        rank += 1

    # 2. Memegen.link templates (~190+ classic templates with source links)
    try:
        memegen_payload = _fetch_json("https://api.memegen.link/templates", getter, timeout=timeout)
    except Exception:
        memegen_payload = []
    if isinstance(memegen_payload, list):
        for item in memegen_payload:
            if not isinstance(item, dict):
                continue
            tpl_id = str(item.get("id") or "").strip().lower()
            title = str(item.get("name") or tpl_id).strip()
            url = str(item.get("blank") or "").strip()
            if not tpl_id or not title or not _is_safe_https_url(url) or url in seen_urls:
                continue
            seen_urls.add(url)
            raw_kw = item.get("keywords")
            keywords = [str(k) for k in raw_kw] if isinstance(raw_kw, list) else []
            raw_source = item.get("source")
            source_url = (
                str(raw_source).strip()
                if isinstance(raw_source, str) and _is_safe_https_url(raw_source)
                else f"https://api.memegen.link/templates/{tpl_id}"
            )
            moods = _infer_moods_for_template(
                item_id=tpl_id,
                title=title,
                keywords=keywords,
                explicit_map=memegen_explicit,
            )
            entries.append(
                CatalogEntry(
                    id=f"memegen-{tpl_id}",
                    title=title,
                    url=url,
                    moods=moods,
                    provider="memegen",
                    source_name="Memegen.link",
                    source_url=source_url,
                    attribution=f"Source: Memegen.link — {title}",
                    license_note=(
                        "Public meme template via Memegen.link; original copyright belongs to "
                        "respective creators. Attribution required."
                    ),
                    popularity_rank=rank,
                )
            )
            rank += 1

    for item_id, title, filename, moods in EXTRA_IMGFLIP_TEMPLATES:
        url = f"https://i.imgflip.com/{filename}"
        if url in seen_urls:
            continue
        seen_urls.add(url)
        entries.append(_extra_imgflip_entry(item_id, title, url, moods, rank))
        rank += 1

    append_curated_entries(entries)

    return {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "license_notice": DEFAULT_LICENSE_NOTICE,
        "total_entries": len(entries),
        "entries": [e.to_dict() for e in entries],
    }
