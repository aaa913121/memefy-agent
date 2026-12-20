"""CLI to add, batch-import (Muse/Grok), sync, and prune real community memes."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from memefy_agent.catalog import (
    build_catalog_from_apis,
    default_builtin_catalog_path,
    default_user_catalog_path,
    download_catalog_entries,
    find_cached_for_catalog_entry,
    load_preloaded_catalog,
)
from memefy_agent.config import write_default_config
from memefy_agent.history import record_feedback
from memefy_agent.library import normalize_mood, scan_meme_dirs
from memefy_agent.scenarios import (
    default_scenarios_file,
    init_scenarios_file,
    load_scenarios,
    remove_scenario_override,
    set_scenario_enabled,
    upsert_scenario,
)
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

    classify = sub.add_parser("classify", help="List untagged images for agent review or save assigned moods.")
    classify.add_argument("--dir", action="append", help="Folder to scan (repeatable).")
    classify.add_argument("--force", action="store_true", help="Reclassify previously indexed images.")

    classify.add_argument("--set", dest="labels", action="append", default=[],
                          help="Save ID=mood[,mood...] or ID=review. Repeat for a batch.")
    classify.add_argument("--limit", type=int, default=12, help="Maximum images to list.")
    classify.add_argument("--offset", type=int, default=0, help="Next page offset for --force listings.")
    classify.add_argument("--local", action="store_true", help="Explicitly use the optional CLIP environment.")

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
    p_sync.add_argument("--mood", default=None, help="Mood tag to sync.")
    p_sync.add_argument(
        "--all",
        action="store_true",
        help="Sync all enabled scenarios up to --count memes each.",
    )
    p_sync.add_argument(
        "--background",
        action="store_true",
        help="Run sync in a detached background process and exit immediately.",
    )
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
    p_sync.add_argument(
        "--refresh",
        action="store_true",
        help="Fetch --count additional new memes beyond existing local/cached files and prune cache.",
    )
    p_sync.add_argument(
        "--max-mb",
        type=float,
        default=100.0,
        help="Max cache size in MB when pruning after --refresh (default: 100.0).",
    )

    p_preload = sub.add_parser(
        "preload",
        help="Inspect, refresh, or optionally pre-download the built-in 300+ meme URL catalog.",
    )
    preload_mode = p_preload.add_mutually_exclusive_group(required=True)
    preload_mode.add_argument(
        "--status",
        action="store_true",
        help="Show preloaded catalog stats and local download coverage.",
    )
    preload_mode.add_argument(
        "--download",
        action="store_true",
        help="Optionally pre-download catalog images locally for offline acceleration.",
    )
    preload_mode.add_argument(
        "--refresh-catalog",
        action="store_true",
        help="Rebuild user catalog JSON from Imgflip & Memegen APIs.",
    )
    p_preload.add_argument("--mood", default=None, help="Target mood to pre-download.")
    p_preload.add_argument("--all", action="store_true", help="Pre-download across all scenarios.")
    p_preload.add_argument("--count", type=int, default=3, help="Entries per mood to pre-download.")
    p_preload.add_argument("--dest", default=None, help="Destination cache root directory.")
    p_preload.add_argument("--catalog-file", default=None, help="Custom catalog.json path.")
    p_preload.add_argument("--output", default=None, help="Output path for --refresh-catalog.")
    p_preload.add_argument(
        "--background",
        action="store_true",
        help="Run preload download in a detached background process.",
    )

    p_prune = sub.add_parser("prune", help="Prune expired or oversized cache files.")
    p_prune.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR))
    p_prune.add_argument("--ttl-days", type=int, default=30)
    p_prune.add_argument("--max-mb", type=float, default=100.0)

    p_scen = sub.add_parser(
        "scenarios",
        help="List, initialize, or customize preset and custom meme scenarios.",
    )
    scen_sub = p_scen.add_subparsers(dest="scenarios_command", required=True)

    p_scen_list = scen_sub.add_parser("list", help="List all effective scenarios.")
    p_scen_list.add_argument("--config", default=None, help="Path to scenarios.json.")

    p_scen_init = scen_sub.add_parser("init", help="Write a starter scenarios.json.")
    p_scen_init.add_argument("--config", default=None, help="Path to scenarios.json.")
    p_scen_init.add_argument(
        "--force", action="store_true", help="Overwrite existing scenarios.json."
    )

    p_scen_set = scen_sub.add_parser(
        "set", help="Create or update a scenario in scenarios.json."
    )
    p_scen_set.add_argument("name", help="Scenario key (e.g. greeting, coffee_break).")
    p_scen_set.add_argument("--label", default=None, help="Human-readable description.")
    p_scen_set.add_argument(
        "--aliases", default=None, help="Comma-separated aliases (e.g. hi,hello,妳好)."
    )
    p_scen_set.add_argument("--query", default=None, help="Search query for KLIPY/GIPHY.")
    p_scen_set.add_argument("--subreddit", default=None, help="Subreddit for meme-api.")
    p_scen_set.add_argument("--category", default=None, help="Category (chat/work/custom).")
    state_grp = p_scen_set.add_mutually_exclusive_group()
    state_grp.add_argument("--enabled", action="store_true", help="Enable this scenario.")
    state_grp.add_argument("--disabled", action="store_true", help="Disable this scenario.")
    p_scen_set.add_argument("--config", default=None, help="Path to scenarios.json.")

    p_scen_en = scen_sub.add_parser("enable", help="Enable a scenario.")
    p_scen_en.add_argument("name", help="Scenario key to enable.")
    p_scen_en.add_argument("--config", default=None, help="Path to scenarios.json.")

    p_scen_dis = scen_sub.add_parser("disable", help="Disable a scenario.")
    p_scen_dis.add_argument("name", help="Scenario key to disable.")
    p_scen_dis.add_argument("--config", default=None, help="Path to scenarios.json.")

    p_scen_rm = scen_sub.add_parser(
        "remove", help="Remove a custom scenario or reset a preset override."
    )
    p_scen_rm.add_argument("name", help="Scenario key to remove/reset.")
    p_scen_rm.add_argument("--config", default=None, help="Path to scenarios.json.")

    p_cfg = sub.add_parser("config", help="Manage ~/.memefy/config.toml.")
    cfg_sub = p_cfg.add_subparsers(dest="config_command", required=True)
    p_cfg_init = cfg_sub.add_parser("init", help="Write starter config.toml.")
    p_cfg_init.add_argument("--config", default=None, help="Path to config.toml.")
    p_cfg_init.add_argument("--force", action="store_true", help="Overwrite existing config.")

    p_fb = sub.add_parser("feedback", help="Record like/dislike/clear feedback for a meme.")
    p_fb.add_argument("vote", choices=("like", "dislike", "clear"), help="Feedback vote.")
    p_fb.add_argument("path", help="Local meme file path.")
    p_fb.add_argument("--history-file", default=None, help="Path to history.json.")

    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute the real meme fetch & import CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "classify":
        from .vision import agent_batch, personal_dirs, run_worker
        folders = args.dir or personal_dirs()
        if any(not Path(d).expanduser().is_dir() for d in folders):
            parser.error("Each --dir must be an existing directory")
        if args.local:
            if args.labels or args.offset:
                parser.error("--local cannot be combined with --set or --offset")
            return run_worker(folders, force=args.force)
        if args.limit < 1:
            parser.error("--limit must be positive")
        try:
            result = agent_batch(folders, labels=args.labels, force=args.force, limit=args.limit, offset=args.offset)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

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
        if not args.all and not args.mood:
            parser.error("--mood or --all is required for sync")
        dest = Path(args.dest).expanduser() if args.dest else _default_dest()
        if args.background:
            raw_argv = list(argv) if argv is not None else sys.argv[1:]
            bg_argv = [a for a in raw_argv if a != "--background"]
            proc = subprocess.Popen(
                [sys.executable, "-m", "memefy_agent.fetch", *bg_argv],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            sys.stdout.write(
                json.dumps(
                    {
                        "ok": True,
                        "background": True,
                        "pid": proc.pid,
                        "all": bool(args.all),
                        "mood": normalize_mood(args.mood) if args.mood else None,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            return 0

        if args.all:
            scenarios = load_scenarios()
            target_moods = [
                spec.name for spec in scenarios.values() if spec.enabled
            ]
        else:
            target_moods = [normalize_mood(args.mood)]

        existing = scan_meme_dirs([dest])
        saved_paths: list[str] = []
        used_providers: list[str] = []
        seen_paths: set[str] = {m.path for m in existing}
        for target_mood in target_moods:
            existing_count = sum(1 for m in existing if target_mood in m.tags)
            needed = max(1, args.count) if args.refresh else max(0, args.count - existing_count)
            for _ in range(needed):
                meme, prov = fetch_remote_meme(
                    target_mood,
                    provider=args.provider,
                    cache_dir=dest,
                    exclude_paths=seen_paths,
                    query=args.query if not args.all else None,
                    subreddit=args.subreddit if not args.all else None,
                )
                if meme is None:
                    break
                if meme.path not in seen_paths:
                    seen_paths.add(meme.path)
                    saved_paths.append(meme.path)
                    if prov:
                        used_providers.append(prov)
        prune_res = prune_cache(dest, max_mb=args.max_mb) if args.refresh else None
        sys.stdout.write(
            json.dumps(
                {
                    "mood": target_moods[0] if len(target_moods) == 1 else "all",
                    "moods": target_moods,
                    "saved_count": len(saved_paths),
                    "saved": saved_paths,
                    "providers": used_providers,
                    "pruned": prune_res,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
        return 0

    if args.command == "preload":
        dest = Path(args.dest).expanduser() if args.dest else DEFAULT_CACHE_DIR
        if args.background:
            raw_argv = list(argv) if argv is not None else sys.argv[1:]
            bg_argv = [a for a in raw_argv if a != "--background"]
            proc = subprocess.Popen(
                [sys.executable, "-m", "memefy_agent.fetch", *bg_argv],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            sys.stdout.write(
                json.dumps(
                    {"ok": True, "background": True, "pid": proc.pid},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            return 0

        if args.refresh_catalog:
            catalog_data = build_catalog_from_apis()
            out_path = (
                Path(args.output).expanduser()
                if args.output
                else default_user_catalog_path()
            )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(
                json.dumps(catalog_data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            sys.stdout.write(
                json.dumps(
                    {
                        "ok": True,
                        "path": str(out_path),
                        "total_entries": catalog_data.get("total_entries", 0),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            return 0

        entries = load_preloaded_catalog(args.catalog_file)
        if args.status:
            per_mood: dict[str, int] = {}
            downloaded_count = 0
            for entry in entries:
                for m in entry.moods:
                    per_mood[m] = per_mood.get(m, 0) + 1
                if find_cached_for_catalog_entry(entry, dest) is not None:
                    downloaded_count += 1
            active_path = (
                Path(args.catalog_file).expanduser()
                if args.catalog_file
                else (
                    default_user_catalog_path()
                    if default_user_catalog_path().is_file()
                    else default_builtin_catalog_path()
                )
            )
            sys.stdout.write(
                json.dumps(
                    {
                        "catalog_path": str(active_path),
                        "total_entries": len(entries),
                        "downloaded_count": downloaded_count,
                        "cache_dir": str(dest),
                        "per_mood": per_mood,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            return 0

        if args.download:
            if not args.all and not args.mood:
                parser.error("--mood or --all is required for preload --download")
            moods = None if args.all else [normalize_mood(args.mood)]
            summary = download_catalog_entries(
                entries,
                dest,
                moods=moods,
                count_per_mood=args.count,
            )
            sys.stdout.write(json.dumps({"ok": True, **summary}, ensure_ascii=False, indent=2) + "\n")
            return 0

    if args.command == "prune":
        res = prune_cache(
            Path(args.cache_dir).expanduser(),
            ttl_days=args.ttl_days,
            max_mb=args.max_mb,
        )
        sys.stdout.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
        return 0

    if args.command == "scenarios":
        cfg_path = (
            Path(args.config).expanduser()
            if getattr(args, "config", None)
            else default_scenarios_file()
        )
        sc_cmd = args.scenarios_command
        if sc_cmd == "list":
            loaded = load_scenarios(args.config)
            out = {
                "config": str(cfg_path),
                "scenarios": [spec.to_dict() for spec in loaded.values()],
            }
            sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
            return 0
        if sc_cmd == "init":
            written = init_scenarios_file(cfg_path, overwrite=args.force)
            sys.stdout.write(
                json.dumps({"ok": True, "config": str(written)}, ensure_ascii=False, indent=2)
                + "\n"
            )
            return 0
        if sc_cmd == "set":
            enabled_val: bool | None = None
            if args.enabled:
                enabled_val = True
            elif args.disabled:
                enabled_val = False
            aliases_list = (
                [a.strip() for a in args.aliases.split(",") if a.strip()]
                if args.aliases is not None
                else None
            )
            spec = upsert_scenario(
                cfg_path,
                args.name,
                label=args.label,
                aliases=aliases_list,
                query=args.query,
                subreddit=args.subreddit,
                enabled=enabled_val,
                category=args.category,
            )
            sys.stdout.write(
                json.dumps(
                    {"ok": True, "config": str(cfg_path), "scenario": spec.to_dict()},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            return 0
        if sc_cmd in ("enable", "disable"):
            spec = set_scenario_enabled(cfg_path, args.name, sc_cmd == "enable")
            sys.stdout.write(
                json.dumps(
                    {"ok": True, "config": str(cfg_path), "scenario": spec.to_dict()},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            return 0
        if sc_cmd == "remove":
            removed = remove_scenario_override(cfg_path, args.name)
            sys.stdout.write(
                json.dumps(
                    {"ok": True, "removed": removed, "name": args.name.strip().lower()},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            return 0

    if args.command == "config" and args.config_command == "init":
        written = write_default_config(args.config, force=args.force)
        sys.stdout.write(
            json.dumps({"ok": True, "config": str(written)}, ensure_ascii=False, indent=2) + "\n"
        )
        return 0

    if args.command == "feedback":
        res = record_feedback(args.path, args.vote, history_file=args.history_file)
        sys.stdout.write(json.dumps({"ok": True, **res}, ensure_ascii=False, indent=2) + "\n")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
