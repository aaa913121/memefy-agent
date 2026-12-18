"""CLI to add, batch-import (Muse/Grok), sync, and prune real community memes."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from memefy_agent.library import normalize_mood
from memefy_agent.sources import (
    DEFAULT_CACHE_DIR,
    DEFAULT_USER_MEME_DIR,
    add_local_or_url_meme,
    fetch_remote_meme,
    import_memes,
    parse_import_payload,
    prune_cache,
)


def _default_dest() -> Path:
    env_dir = os.environ.get("MEMEFY_MEME_DIR", "").strip()
    return Path(env_dir).expanduser() if env_dir else DEFAULT_USER_MEME_DIR


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for managing real local & remote meme sources."""
    parser = argparse.ArgumentParser(
        prog="memefy-agent-fetch",
        description="Manage ~/.memefy/memes and offline cache from Muse/Grok/KLIPY/GIPHY/meme-api.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Add one meme from a local path or HTTPS URL.")
    p_add.add_argument("source", help="Local image path or HTTPS image URL.")
    p_add.add_argument("--mood", required=True, help="Target mood folder (e.g. fixed).")
    p_add.add_argument("--dest", default=None, help="Destination meme root directory.")

    p_imp = sub.add_parser(
        "import",
        help="Batch import a Muse/Grok JSON array or newline-separated URLs.",
    )
    p_imp.add_argument("input", help="File path or '-' to read from stdin.")
    p_imp.add_argument("--mood", default="fixed", help="Fallback mood if omitted.")
    p_imp.add_argument("--dest", default=None, help="Destination meme root directory.")

    p_sync = sub.add_parser(
        "sync",
        help="Fetch trending memes/GIFs offline into your local meme directory.",
    )
    p_sync.add_argument("--mood", required=True, help="Mood tag to sync.")
    p_sync.add_argument(
        "--provider",
        choices=("auto", "classic", "klipy", "giphy", "meme-api"),
        default="auto",
        help="Remote provider (default: auto).",
    )
    p_sync.add_argument("--count", type=int, default=3, help="Number of memes to sync.")
    p_sync.add_argument("--query", default=None, help="Optional KLIPY/GIPHY search query.")
    p_sync.add_argument("--subreddit", default=None, help="Optional subreddit for meme-api.")
    p_sync.add_argument("--dest", default=None, help="Destination meme root directory.")

    p_prune = sub.add_parser("prune", help="Prune expired or oversized cache files.")
    p_prune.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR))
    p_prune.add_argument("--ttl-days", type=int, default=30)
    p_prune.add_argument("--max-mb", type=float, default=100.0)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute the real meme fetch & import CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "add":
        dest = Path(args.dest).expanduser() if args.dest else _default_dest()
        saved = add_local_or_url_meme(args.source, args.mood, dest)
        out = {
            "ok": saved is not None,
            "saved_path": saved.path if saved else None,
            "mood": normalize_mood(args.mood),
        }
        sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
        return 0 if saved is not None else 1

    if args.command == "import":
        dest = Path(args.dest).expanduser() if args.dest else _default_dest()
        raw = (
            sys.stdin.read()
            if args.input == "-"
            else Path(args.input).read_text(encoding="utf-8")
        )
        items = parse_import_payload(raw, default_mood=args.mood)
        summary = import_memes(items, dest)
        sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
        return 0

    if args.command == "sync":
        dest = Path(args.dest).expanduser() if args.dest else _default_dest()
        saved_paths: list[str] = []
        used_providers: list[str] = []
        seen_paths: set[str] = set()
        for _ in range(max(1, args.count)):
            meme, prov = fetch_remote_meme(
                args.mood,
                provider=args.provider,
                cache_dir=dest,
                exclude_paths=seen_paths,
                query=args.query,
                subreddit=args.subreddit,
            )
            if meme is None:
                break
            if meme.path not in seen_paths:
                seen_paths.add(meme.path)
                saved_paths.append(meme.path)
                if prov:
                    used_providers.append(prov)
        sys.stdout.write(
            json.dumps(
                {
                    "mood": normalize_mood(args.mood),
                    "saved_count": len(saved_paths),
                    "saved": saved_paths,
                    "providers": used_providers,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
        return 0

    if args.command == "prune":
        res = prune_cache(
            Path(args.cache_dir).expanduser(),
            ttl_days=args.ttl_days,
            max_mb=args.max_mb,
        )
        sys.stdout.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
