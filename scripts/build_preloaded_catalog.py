#!/usr/bin/env python3
"""Generate src/memefy_agent/data/preloaded_catalog.json from Imgflip & Memegen APIs."""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memefy_agent.catalog import build_catalog_from_apis, default_builtin_catalog_path
from memefy_agent.scenarios import BUILTIN_SCENARIOS


def main() -> int:
    catalog = build_catalog_from_apis()
    entries = catalog.get("entries", [])
    if len(entries) < 200:
        sys.stderr.write(
            f"Error: expected >= 200 entries from APIs, got {len(entries)}\n"
        )
        return 1

    counts: dict[str, int] = {name: 0 for name in BUILTIN_SCENARIOS}
    for entry in entries:
        for mood in entry.get("moods", []):
            if mood in counts:
                counts[mood] += 1

    missing = [name for name, cnt in counts.items() if cnt == 0]
    if missing:
        sys.stderr.write(f"Warning: moods with 0 entries: {missing}\n")

    out_path = default_builtin_catalog_path()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    sys.stdout.write(
        json.dumps(
            {
                "ok": True,
                "path": str(out_path),
                "total_entries": len(entries),
                "per_mood": counts,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
