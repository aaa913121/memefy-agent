"""Populate an empty library using only the bundled public catalog."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from memefy_agent.catalog import (
    default_builtin_catalog_path, download_catalog_entry, load_preloaded_catalog,
)
from memefy_agent.library import scan_meme_dirs
from memefy_agent.scenarios import BUILTIN_SCENARIOS
from memefy_agent.sources import DEFAULT_CACHE_DIR


def seed(entries, dest):
    # Pick distinct URLs across moods. Avoid repeated requests when offline.
    chosen = {}
    for mood in BUILTIN_SCENARIOS:
        if mood == "wildcard":
            continue
        matches = [e for e in entries if mood in e.moods and e.url not in chosen]
        for entry in matches[:2]:
            chosen[entry.url] = (entry, mood)

    def fetch(pair):
        entry, mood = pair
        try:
            return download_catalog_entry(entry, mood, dest, timeout=4)
        except OSError:
            return None

    with ThreadPoolExecutor(max_workers=5) as workers:
        return sum(bool(result) for result in workers.map(fetch, chosen.values()))


if __name__ == "__main__":
    if not (scan_meme_dirs() or scan_meme_dirs([DEFAULT_CACHE_DIR])):
        print("Empty library: downloading starter images from Imgflip and Memegen (--offline skips this).", flush=True)
        count = seed(load_preloaded_catalog(default_builtin_catalog_path()), DEFAULT_CACHE_DIR)
        print(f"Starter downloads completed: {count}")
        if not count:
            print("No images available. Retry installation online or add images to ~/.memefy/memes/<mood>/.", file=sys.stderr)
