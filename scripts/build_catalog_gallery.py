#!/usr/bin/env python3
"""Generate docs/CATALOG.md: a browsable image wall of the built-in preloaded catalog.

The images are not stored in this repository. Each thumbnail hot-links the public
URL in src/memefy_agent/data/preloaded_catalog.json, so GitHub shows them directly and the
attribution stays next to every image. Re-run after the catalog changes:

    python3 scripts/build_catalog_gallery.py
"""

from __future__ import annotations

from collections import defaultdict
import html
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "src/memefy_agent/data/preloaded_catalog.json"
OUT = ROOT / "docs/CATALOG.md"
COLUMNS = 5
THUMB_WIDTH = 150


def cell(entry: dict) -> str:
    title = html.escape(entry["title"], quote=True)
    url = html.escape(entry["url"], quote=True)
    source = html.escape(entry["source_url"], quote=True)
    provider = html.escape(entry["source_name"])
    other = [m for m in entry["moods"][1:] if m != "wildcard"]
    tags = f"<br><sub>{html.escape(' · '.join(other))}</sub>" if other else ""
    return (
        f'<td align="center" valign="top"><a href="{source}">'
        f'<img src="{url}" width="{THUMB_WIDTH}" alt="{title}" loading="lazy"></a><br>'
        f"<sub><b>{title}</b><br>{provider}</sub>{tags}</td>"
    )


def table(entries: list[dict]) -> str:
    rows = []
    for i in range(0, len(entries), COLUMNS):
        chunk = entries[i : i + COLUMNS]
        cells = "".join(cell(e) for e in chunk) + "<td></td>" * (COLUMNS - len(chunk))
        rows.append(f"<tr>{cells}</tr>")
    return "<table>\n" + "\n".join(rows) + "\n</table>"


def build(catalog: dict) -> str:
    entries = catalog["entries"]
    groups: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        groups[(e.get("moods") or ["wildcard"])[0]].append(e)
    # Named moods first, largest first; the catch-all "wildcard" goes last.
    order = sorted(groups, key=lambda m: (m == "wildcard", -len(groups[m]), m))
    providers = sorted({e["source_name"] for e in entries})
    lines = [
        "# 內建圖片目錄",
        "",
        "[English summary at the end](#english) ｜ 這份清單由 `scripts/build_catalog_gallery.py` 依 "
        "[`preloaded_catalog.json`](../src/memefy_agent/data/preloaded_catalog.json) 自動產生，請勿手動編輯。",
        "",
        f"共 **{len(entries)}** 筆，來源：{'、'.join(providers)}。圖片**不在這個倉庫裡**：下面的縮圖直接連到原站，"
        "點圖會開啟來源頁。網址可能失效而顯示破圖，也可能有不同網址指向同一張圖。要下載到本機請執行 "
        "`memefy-fetch preload --download --all`。",
        "",
        f"> {catalog.get('license_notice', '')}",
        "",
        "## 目錄",
        "",
        *[f"- [{m}](#{m})（{len(groups[m])}）" for m in order],
        "",
    ]
    for m in order:
        items = sorted(groups[m], key=lambda e: (e.get("popularity_rank") or 10**9, e["title"]))
        lines += [f"## {m}", "", f"{len(items)} 筆，依人氣排序。", "", table(items), ""]
    lines += [
        "## English",
        "",
        f"This page is generated from the built-in catalog ({len(entries)} entries from {', '.join(providers)}). "
        "No image is stored in this repository: each thumbnail hot-links the public template URL and links "
        "to its source page. URLs can go stale, and two entries may show the same picture. "
        "Original copyrights belong to their respective creators. Regenerate with "
        "`python3 scripts/build_catalog_gallery.py`.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    if not catalog.get("entries"):
        sys.stderr.write("Error: catalog has no entries\n")
        return 1
    OUT.write_text(build(catalog), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(catalog['entries'])} entries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
