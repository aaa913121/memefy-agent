"""Real community meme & GIF providers, offline cache, and Muse/Grok importer."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import random
import secrets
import time
from typing import Any, Callable, Collection, Sequence
import urllib.error
import urllib.parse
import urllib.request

from memefy_agent.library import IMAGE_EXTENSIONS, MemeFile, normalize_mood

DEFAULT_CACHE_DIR = Path.home() / ".memefy" / "cache"
DEFAULT_USER_MEME_DIR = Path.home() / ".memefy" / "memes"
MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024

MOOD_QUERIES: dict[str, str] = {
    "fixed": "celebration victory",
    "broken": "this is fine panic",
    "waiting": "waiting skeleton",
    "claimed": "thumbs up lets go",
}

MOOD_SUBREDDITS: dict[str, str] = {
    "fixed": "ProgrammerHumor",
    "broken": "ProgrammerHumor",
    "waiting": "ProgrammerHumor",
    "claimed": "ProgrammerHumor",
}

CLASSIC_IMGFLIP_BY_MOOD: dict[str, tuple[str, ...]] = {
    "fixed": (
        "505705955",  # Absolute Cinema
        "5496396",    # Leonardo Dicaprio Cheers
        "259237855",  # Laughing Leo
        "166969924",  # Flex Tape
        "133946291",  # You know, I'm something of a scientist myself
        "135256802",  # Epic Handshake
    ),
    "broken": (
        "55311130",   # This Is Fine
        "27813981",   # Hide the Pain Harold
        "155067746",  # Surprised Pikachu
        "148909805",  # Monkey Puppet
        "97984",      # Disaster Girl
        "61520",      # Futurama Fry
    ),
    "waiting": (
        "4087833",    # Waiting Skeleton
        "80707627",   # Sad Pablo Escobar
        "67452763",   # Squidward window
        "316466202",  # where monkey
        "99683372",   # Sleeping Shaq
    ),
    "claimed": (
        "29562797",   # I'm The Captain Now
        "135256802",  # Epic Handshake
        "505705955",  # Absolute Cinema
        "342785297",  # Gus Fring we are not the same
        "89370399",   # Roll Safe Think About It
    ),
}

CLASSIC_MEMEGEN_BY_MOOD: dict[str, tuple[str, ...]] = {
    "fixed": ("stonks", "success", "cheers", "saltbae", "feelsgood"),
    "broken": ("fine", "harold", "pikachu", "cryingfloor", "grumpycat"),
    "waiting": ("pablo", "squidward", "cat-inside"),
    "claimed": ("captain", "bongo", "stonks"),
}

HttpGetFn = Callable[[str, int, float], bytes]


@dataclass(frozen=True)
class RemoteMeme:
    """Candidate remote meme or GIF fetched from a provider or curator list."""

    provider: str
    url: str
    title: str
    mood: str
    post_url: str | None = None
    source_label: str | None = None


def detect_image_ext(data: bytes) -> str | None:
    """Identify supported image formats strictly via magic bytes."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 12:
        return None
    raw = bytes(data)
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if raw.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return None


def _is_safe_https_url(url: str) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    candidate = url.strip()
    if any(ch.isspace() for ch in candidate):
        return False
    parsed = urllib.parse.urlparse(candidate)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain"):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
        ):
            return False
    except ValueError:
        if "." not in host:
            return False
    return True


def default_http_get(
    url: str, max_bytes: int = MAX_DOWNLOAD_BYTES, timeout: float = 10.0
) -> bytes:
    """Fetch bounded bytes from an HTTPS URL using stdlib urllib."""
    if not _is_safe_https_url(url):
        raise ValueError(f"Unsafe or non-HTTPS URL rejected: {url!r}")
    req = urllib.request.Request(
        url.strip(),
        headers={
            "User-Agent": "memefy-agent/0.4",
            "Accept": "application/json, image/*;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"Response exceeded max_bytes ({max_bytes})")
    return data


def _valid_size(raw: Any, max_bytes: int = MAX_DOWNLOAD_BYTES) -> bool:
    if raw is None:
        return True
    if isinstance(raw, int) and not isinstance(raw, bool):
        return 0 < raw <= max_bytes
    if isinstance(raw, str) and raw.isdigit():
        return 0 < int(raw) <= max_bytes
    return False


def parse_klipy_response(payload: Any, mood: str) -> list[RemoteMeme]:
    """Parse both KLIPY v1 and Tenor-compatible v2 GIF search responses."""
    if not isinstance(payload, dict):
        return []
    norm = normalize_mood(mood)
    results: list[RemoteMeme] = []

    # KLIPY v1 shape: {"result": true, "data": {"data": [{"title": ..., "file": {"md": {"gif": ...}}}]}}
    v1_container = payload.get("data")
    if isinstance(v1_container, dict) and isinstance(v1_container.get("data"), list):
        for item in v1_container["data"]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or item.get("slug") or norm).strip()
            file_obj = item.get("file")
            if not isinstance(file_obj, dict):
                continue
            chosen_url: str | None = None
            for tier in ("md", "sm", "hd"):
                tier_obj = file_obj.get(tier)
                if not isinstance(tier_obj, dict):
                    continue
                for fmt in ("gif", "webp", "jpg"):
                    fmt_obj = tier_obj.get(fmt)
                    if not isinstance(fmt_obj, dict):
                        continue
                    candidate = fmt_obj.get("url")
                    if (
                        isinstance(candidate, str)
                        and _is_safe_https_url(candidate)
                        and _valid_size(fmt_obj.get("size"))
                    ):
                        chosen_url = candidate.strip()
                        break
                if chosen_url:
                    break
            if chosen_url:
                results.append(
                    RemoteMeme(
                        provider="klipy",
                        url=chosen_url,
                        title=title,
                        mood=norm,
                        source_label="klipy",
                    )
                )

    # KLIPY v2 (Tenor-compatible) shape: {"results": [{"title": ..., "media_formats": {"gif": ...}}]}
    if isinstance(payload.get("results"), list):
        for item in payload["results"]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or item.get("content_description") or norm).strip()
            formats = item.get("media_formats")
            if not isinstance(formats, dict):
                continue
            chosen_url = None
            for fmt in ("gif", "tinygif", "webp"):
                fmt_obj = formats.get(fmt)
                if not isinstance(fmt_obj, dict):
                    continue
                candidate = fmt_obj.get("url")
                if (
                    isinstance(candidate, str)
                    and _is_safe_https_url(candidate)
                    and _valid_size(fmt_obj.get("size"))
                ):
                    chosen_url = candidate.strip()
                    break
            if chosen_url:
                results.append(
                    RemoteMeme(
                        provider="klipy",
                        url=chosen_url,
                        title=title,
                        mood=norm,
                        source_label="klipy",
                    )
                )

    return results


def parse_giphy_response(payload: Any, mood: str) -> list[RemoteMeme]:
    """Parse GIPHY v1 search responses while skipping sponsored/oversized items."""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return []
    norm = normalize_mood(mood)
    results: list[RemoteMeme] = []
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        if item.get("is_ad") is True or item.get("type") == "ad":
            continue
        title = str(item.get("title") or norm).strip()
        images = item.get("images")
        if not isinstance(images, dict):
            continue
        chosen_url: str | None = None
        for tier in ("downsized_medium", "fixed_height", "original"):
            tier_obj = images.get(tier)
            if not isinstance(tier_obj, dict):
                continue
            candidate = tier_obj.get("url")
            if (
                isinstance(candidate, str)
                and _is_safe_https_url(candidate)
                and _valid_size(tier_obj.get("size"))
            ):
                chosen_url = candidate.strip()
                break
        if chosen_url:
            results.append(
                RemoteMeme(
                    provider="giphy",
                    url=chosen_url,
                    title=title,
                    mood=norm,
                    post_url=(
                        item.get("url")
                        if isinstance(item.get("url"), str)
                        and _is_safe_https_url(item["url"])
                        else None
                    ),
                    source_label="giphy",
                )
            )
    return results


def parse_meme_api_response(payload: Any, mood: str) -> list[RemoteMeme]:
    """Parse meme-api.com JSON payloads, strictly filtering out NSFW and spoilers."""
    if not isinstance(payload, dict):
        return []
    norm = normalize_mood(mood)
    raw_items = payload.get("memes") if isinstance(payload.get("memes"), list) else [payload]
    results: list[RemoteMeme] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        if item.get("nsfw") is True or item.get("spoiler") is True:
            continue
        url = item.get("url")
        if not isinstance(url, str) or not _is_safe_https_url(url):
            continue
        title = str(item.get("title") or norm).strip()
        sub = str(item.get("subreddit") or "reddit").strip()
        post_link = item.get("postLink")
        results.append(
            RemoteMeme(
                provider="meme-api",
                url=url.strip(),
                title=title,
                mood=norm,
                post_url=(
                    post_link.strip()
                    if isinstance(post_link, str) and _is_safe_https_url(post_link)
                    else None
                ),
                source_label=f"r/{sub}",
            )
        )
    return results


def parse_imgflip_response(
    payload: Any, mood: str, *, query: str | None = None
) -> list[RemoteMeme]:
    """Parse Imgflip get_memes catalog, matching curated mood IDs or custom query."""
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("memes"), list):
        return []
    norm = normalize_mood(mood)
    needle = query.strip().lower() if isinstance(query, str) and query.strip() else None
    curated_ids = set(CLASSIC_IMGFLIP_BY_MOOD.get(norm, ()))
    results: list[RemoteMeme] = []
    for item in data["memes"]:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        url = item.get("url")
        if not item_id or not isinstance(url, str) or not _is_safe_https_url(url):
            continue
        if needle is not None:
            if needle not in name.lower():
                continue
        elif curated_ids:
            if item_id not in curated_ids:
                continue
        elif norm not in name.lower():
            continue
        results.append(
            RemoteMeme(
                provider="classic",
                url=url.strip(),
                title=name or item_id,
                mood=norm,
                source_label="imgflip",
            )
        )
    return results


def parse_memegen_response(
    payload: Any, mood: str, *, query: str | None = None
) -> list[RemoteMeme]:
    """Parse Memegen templates catalog, matching curated mood IDs or custom query."""
    if not isinstance(payload, list):
        return []
    norm = normalize_mood(mood)
    needle = query.strip().lower() if isinstance(query, str) and query.strip() else None
    curated_ids = set(CLASSIC_MEMEGEN_BY_MOOD.get(norm, ()))
    results: list[RemoteMeme] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        tpl_id = str(item.get("id") or "").strip().lower()
        name = str(item.get("name") or tpl_id).strip()
        url = item.get("blank")
        if not tpl_id or not isinstance(url, str) or not _is_safe_https_url(url):
            continue
        if needle is not None:
            if needle not in tpl_id and needle not in name.lower():
                continue
        elif curated_ids:
            if tpl_id not in curated_ids:
                continue
        elif norm not in tpl_id and norm not in name.lower():
            continue
        results.append(
            RemoteMeme(
                provider="classic",
                url=url.strip(),
                title=name or tpl_id,
                mood=norm,
                source_label="memegen",
            )
        )
    return results


def _fetch_json(url: str, http_get: HttpGetFn) -> Any:
    raw = http_get(url, MAX_DOWNLOAD_BYTES, 10.0)
    return json.loads(raw.decode("utf-8"))


def search_classic(
    mood: str,
    *,
    query: str | None = None,
    seed: int | None = None,
    http_get: HttpGetFn | None = None,
) -> list[RemoteMeme]:
    """Fetch classic reaction memes from keyless Imgflip + Memegen endpoints."""
    getter = http_get or default_http_get
    norm = normalize_mood(mood)
    combined: list[RemoteMeme] = []

    for endpoint, parser in (
        ("https://api.imgflip.com/get_memes", parse_imgflip_response),
        ("https://api.memegen.link/templates", parse_memegen_response),
    ):
        try:
            payload = _fetch_json(endpoint, getter)
            combined.extend(parser(payload, norm, query=query))
        except (
            OSError,
            ValueError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            urllib.error.URLError,
        ):
            continue

    deduped: list[RemoteMeme] = []
    seen_urls: set[str] = set()
    for item in combined:
        if item.url not in seen_urls:
            seen_urls.add(item.url)
            deduped.append(item)

    if len(deduped) > 1:
        if seed is not None:
            random.Random(seed).shuffle(deduped)
        else:
            random.shuffle(deduped)
    return deduped


def search_klipy(
    mood: str,
    api_key: str,
    *,
    limit: int = 8,
    query: str | None = None,
    http_get: HttpGetFn | None = None,
) -> list[RemoteMeme]:
    """Query KLIPY API using an abstract mood query."""
    if not isinstance(api_key, str) or not api_key.strip():
        return []
    getter = http_get or default_http_get
    norm = normalize_mood(mood)
    q = (query or MOOD_QUERIES.get(norm) or norm).strip()
    safe_key = urllib.parse.quote(api_key.strip(), safe="")
    qs = urllib.parse.urlencode({"q": q, "per_page": max(1, min(limit, 24))})
    url = f"https://api.klipy.com/api/v1/{safe_key}/gifs/search?{qs}"
    try:
        payload = _fetch_json(url, getter)
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError, urllib.error.URLError):
        return []
    return parse_klipy_response(payload, norm)


def search_giphy(
    mood: str,
    api_key: str,
    *,
    limit: int = 8,
    query: str | None = None,
    http_get: HttpGetFn | None = None,
) -> list[RemoteMeme]:
    """Query GIPHY API using an abstract mood query."""
    if not isinstance(api_key, str) or not api_key.strip():
        return []
    getter = http_get or default_http_get
    norm = normalize_mood(mood)
    q = (query or MOOD_QUERIES.get(norm) or norm).strip()
    qs = urllib.parse.urlencode(
        {
            "api_key": api_key.strip(),
            "q": q,
            "limit": max(1, min(limit, 24)),
            "rating": "pg-13",
        }
    )
    url = f"https://api.giphy.com/v1/gifs/search?{qs}"
    try:
        payload = _fetch_json(url, getter)
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError, urllib.error.URLError):
        return []
    return parse_giphy_response(payload, norm)


def search_meme_api(
    mood: str,
    *,
    subreddit: str | None = None,
    count: int = 5,
    http_get: HttpGetFn | None = None,
) -> list[RemoteMeme]:
    """Query keyless meme-api.com (Reddit memes) safely."""
    getter = http_get or default_http_get
    norm = normalize_mood(mood)
    sub = urllib.parse.quote(
        (subreddit or MOOD_SUBREDDITS.get(norm) or "ProgrammerHumor").strip(),
        safe="",
    )
    clamped = max(1, min(count, 20))
    url = f"https://meme-api.com/gimme/{sub}/{clamped}"
    try:
        payload = _fetch_json(url, getter)
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError, urllib.error.URLError):
        return []
    return parse_meme_api_response(payload, norm)


def _save_image_bytes(
    data: bytes,
    *,
    dest_dir: Path,
    mood: str,
    prefix: str,
    title: str,
    source_label: str | None = None,
) -> MemeFile | None:
    ext = detect_image_ext(data)
    if ext is None or len(data) > MAX_DOWNLOAD_BYTES:
        return None
    norm = normalize_mood(mood) or "meme"
    safe_mood = "".join(ch for ch in norm if ch.isalnum() or ch in ("-", "_")) or "meme"
    digest12 = hashlib.sha256(data).hexdigest()[:12]
    safe_prefix = "".join(ch for ch in prefix.lower() if ch.isalnum() or ch in ("-", "_")) or "meme"
    category_dir = dest_dir / safe_mood
    category_dir.mkdir(parents=True, exist_ok=True)
    target = category_dir / f"{safe_prefix}-{safe_mood}-{digest12}{ext}"
    if not target.exists():
        tmp_path = category_dir / f".tmp-{secrets.token_hex(4)}{ext}"
        try:
            tmp_path.write_bytes(data)
            tmp_path.replace(target)
        except OSError:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            return None
    resolved = target.resolve()
    clean_title = " ".join(title.split())[:80] if title else target.stem
    label = f" ({source_label})" if source_label else ""
    alt = f"[迷因圖：{clean_title}{label}]"
    return MemeFile(
        path=str(resolved),
        name=target.name,
        tags=(safe_mood,),
        ext=ext,
        size_bytes=len(data),
        alt=alt,
    )


def download_and_save_meme(
    remote: RemoteMeme,
    dest_dir: Path,
    *,
    http_get: HttpGetFn | None = None,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
) -> MemeFile | None:
    """Download a remote image URL, validate magic bytes, and save deduplicated locally."""
    if not _is_safe_https_url(remote.url):
        return None
    getter = http_get or default_http_get
    try:
        data = getter(remote.url, max_bytes, 10.0)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    return _save_image_bytes(
        data,
        dest_dir=dest_dir,
        mood=remote.mood,
        prefix=remote.provider,
        title=remote.title,
        source_label=remote.source_label,
    )


def fetch_remote_meme(
    mood: str,
    *,
    provider: str = "auto",
    cache_dir: Path | None = None,
    exclude_urls: Collection[str] = (),
    exclude_paths: Collection[str] = (),
    query: str | None = None,
    subreddit: str | None = None,
    seed: int | None = None,
    http_get: HttpGetFn | None = None,
) -> tuple[MemeFile | None, str | None]:
    """Fetch and locally cache one verified real meme from KLIPY, GIPHY, classic, or meme-api."""
    norm = normalize_mood(mood)
    mode = provider.strip().lower()
    klipy_key = os.environ.get("KLIPY_API_KEY", "").strip()
    giphy_key = os.environ.get("GIPHY_API_KEY", "").strip()

    if mode == "auto":
        if klipy_key:
            chosen = "klipy"
        elif giphy_key:
            chosen = "giphy"
        else:
            chosen = "classic"
    else:
        chosen = mode

    if chosen == "klipy":
        if not klipy_key:
            return None, "missing_klipy_api_key"
        candidates = search_klipy(norm, klipy_key, query=query, http_get=http_get)
    elif chosen == "giphy":
        if not giphy_key:
            return None, "missing_giphy_api_key"
        candidates = search_giphy(norm, giphy_key, query=query, http_get=http_get)
    elif chosen == "classic":
        candidates = search_classic(norm, query=query, seed=seed, http_get=http_get)
    elif chosen == "meme-api":
        candidates = search_meme_api(norm, subreddit=subreddit, http_get=http_get)
    else:
        return None, f"unknown_provider:{chosen}"

    excluded_urls = set(exclude_urls)
    excluded_files: set[str] = set()
    for p in exclude_paths:
        if isinstance(p, str) and p.strip():
            excluded_files.add(p.strip())
            try:
                excluded_files.add(str(Path(p).expanduser().resolve()))
            except OSError:
                pass

    target_cache = (cache_dir or DEFAULT_CACHE_DIR) / chosen
    for candidate in candidates:
        if candidate.url in excluded_urls:
            continue
        saved = download_and_save_meme(candidate, target_cache, http_get=http_get)
        if saved is None or saved.path in excluded_files:
            continue
        return saved, chosen

    return None, f"no_valid_image_from_{chosen}"


def parse_import_payload(
    raw_text: str, default_mood: str = "fixed"
) -> list[RemoteMeme]:
    """Parse Muse/Grok JSON arrays or plain newline-separated HTTPS URLs."""
    stripped = raw_text.strip()
    if not stripped:
        return []
    norm_default = normalize_mood(default_mood) or "fixed"

    if stripped.startswith(("{", "[")):
        data = json.loads(stripped)
        if isinstance(data, dict):
            raw_list = data.get("entries") or data.get("memes") or []
        elif isinstance(data, list):
            raw_list = data
        else:
            raw_list = []
        items: list[RemoteMeme] = []
        for obj in raw_list:
            if not isinstance(obj, dict):
                continue
            url = obj.get("url")
            if not isinstance(url, str) or not url.strip():
                continue
            mood = normalize_mood(str(obj.get("mood") or norm_default))
            title = str(obj.get("title") or mood).strip()
            src = str(obj.get("source") or "curated").strip()
            items.append(
                RemoteMeme(
                    provider=src,
                    url=url.strip(),
                    title=title,
                    mood=mood,
                    source_label=src,
                )
            )
        return items

    url_items: list[RemoteMeme] = []
    for line in stripped.splitlines():
        candidate = line.strip()
        if not candidate or candidate.startswith("#"):
            continue
        url_items.append(
            RemoteMeme(
                provider="curated",
                url=candidate,
                title=norm_default,
                mood=norm_default,
                source_label="curated",
            )
        )
    return url_items


def import_memes(
    items: Sequence[RemoteMeme],
    target_root: Path,
    *,
    http_get: HttpGetFn | None = None,
) -> dict[str, Any]:
    """Download and verify a batch of curated meme URLs into target_root/<mood>/."""
    saved: list[str] = []
    errors: list[str] = []
    skipped = 0
    for item in items:
        res = download_and_save_meme(item, target_root, http_get=http_get)
        if res is not None:
            saved.append(res.path)
        else:
            skipped += 1
            errors.append(f"rejected:{item.url}")
    return {"saved": saved, "saved_count": len(saved), "skipped": skipped, "errors": errors}


def add_local_or_url_meme(
    source: str,
    mood: str,
    target_root: Path,
    *,
    http_get: HttpGetFn | None = None,
) -> MemeFile | None:
    """Import one meme from either an HTTPS URL or an existing local image file."""
    cleaned = source.strip()
    if cleaned.lower().startswith(("http://", "https://")):
        remote = RemoteMeme(
            provider="curated",
            url=cleaned,
            title=Path(urllib.parse.urlparse(cleaned).path).stem or mood,
            mood=normalize_mood(mood),
            source_label="curated",
        )
        return download_and_save_meme(remote, target_root, http_get=http_get)

    local_path = Path(cleaned).expanduser()
    if not local_path.exists() or not local_path.is_file():
        return None
    try:
        data = local_path.read_bytes()
    except OSError:
        return None
    return _save_image_bytes(
        data,
        dest_dir=target_root,
        mood=mood,
        prefix="local",
        title=local_path.stem,
        source_label="local",
    )


def prune_cache(
    cache_dir: Path,
    *,
    ttl_days: int = 30,
    max_mb: float = 100.0,
    now_ts: float | None = None,
) -> dict[str, int]:
    """Remove expired cached images and trim oldest files if exceeding max_mb."""
    if not cache_dir.exists() or not cache_dir.is_dir():
        return {"removed_files": 0, "freed_bytes": 0}

    now = time.time() if now_ts is None else now_ts
    cutoff = now - max(0, ttl_days) * 86400
    max_bytes = max(0, int(max_mb * 1024 * 1024))

    removed_files = 0
    freed_bytes = 0
    survivors: list[tuple[float, int, Path]] = []

    for path in sorted(cache_dir.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        if ttl_days >= 0 and st.st_mtime < cutoff:
            try:
                path.unlink()
                removed_files += 1
                freed_bytes += st.st_size
            except OSError:
                pass
        else:
            survivors.append((st.st_mtime, st.st_size, path))

    total_bytes = sum(item[1] for item in survivors)
    if total_bytes > max_bytes:
        # Oldest modified files removed first
        for _, size, path in sorted(survivors, key=lambda item: item[0]):
            if total_bytes <= max_bytes:
                break
            try:
                path.unlink()
                total_bytes -= size
                removed_files += 1
                freed_bytes += size
            except OSError:
                pass

    return {"removed_files": removed_files, "freed_bytes": freed_bytes}
