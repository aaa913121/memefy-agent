"""Optional local image tags. The reply path never imports the ML runtime."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .library import scan_meme_dirs
from .scenarios import load_scenarios

ROOT = Path.home() / ".memefy" / "vision"
INDEX = ROOT / "tags-v1.json"


def personal_dirs():
    folders = [Path.home() / ".memefy" / "memes"]
    extra = os.environ.get("MEMEFY_MEME_DIR", "").strip()
    if extra:
        folders.append(Path(extra).expanduser())
    return [str(p.resolve()) for p in folders if p.is_dir()]


def fingerprint(path):
    stat = Path(path).stat()
    return hashlib.sha256(os.fsencode(path) + f":{stat.st_size}:{stat.st_mtime_ns}".encode()).hexdigest()


def read_index():
    try:
        data = json.loads(INDEX.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_index(data):
    with tempfile.NamedTemporaryFile(mode="w", dir=ROOT, delete=False) as f:
        json.dump(data, f)
    os.replace(f.name, INDEX)


def eligible(item, scenarios):
    return item.ext in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"} and not any(
        tag in scenarios for tag in item.tags
    )


def run_worker(folders, *, background=False, force=False):
    python = ROOT / "venv/bin/python"
    if not python.is_file() or not (ROOT / "tokenizer.json").is_file():
        if not background:
            print("Run ./scripts/setup-vision.sh first.", file=sys.stderr)
        return 2
    # Pin imports to this checkout even when called from another project.
    cmd = [str(python), "-I", "-c",
           "import sys; sys.path.insert(0,sys.argv[1]); from memefy_agent.vision import worker; "
           "worker(sys.argv[4:], sys.argv[2]=='1', sys.argv[3]=='1')",
           str(Path(__file__).resolve().parents[1]), str(int(force)), str(int(background)), *folders]
    if background:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return 0
    return subprocess.run(cmd).returncode


def apply_tags(items):
    if os.environ.get("MEMEFY_VISION") == "0" or not ROOT.is_dir():
        return items
    scenarios = load_scenarios()
    data = read_index()
    output = []
    for item in items:
        if eligible(item, scenarios):
            try:
                record = data.get(fingerprint(item.path))
            except OSError:
                record = {}
            if isinstance(record, dict):
                tags = [t for t in record.get("tags", []) if t in scenarios and scenarios[t].enabled]
                if tags:
                    item = replace(item, tags=(*item.tags, *tags),
                                   alt=f"[迷因圖：{Path(item.path).stem} ({', '.join(tags)})]")
        output.append(item)
    return output


def worker(folders, force, background):
    import fcntl
    with (ROOT / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if background else 0))
        except BlockingIOError:
            return
        data = read_index()
        scenarios = load_scenarios()
        model = None
        results = []
        changed = 0
        for item in scan_meme_dirs(folders):
            try:
                key = fingerprint(item.path)
            except OSError:
                continue
            if not eligible(item, scenarios):
                record = {"source": "manual" if set(item.tags) & scenarios.keys() else "unsupported",
                          "tags": [t for t in item.tags if t in scenarios]}
            elif not force and key in data:
                record = data[key]
            else:
                if model is None:
                    from .vision_model import Classifier, load_references
                    model = Classifier(ROOT)
                    references, labels = load_references(model, ROOT)
                try:
                    tags, source = model.predict(item.path, references, labels)
                    record = {"tags": tags, "source": source}
                except Exception as exc:
                    record = {"tags": [], "source": "error", "error": type(exc).__name__}
                data[key] = record
                changed += 1
                if changed % 20 == 0:
                    save_index(data)
            if not background:
                results.append({"file": item.path, **record})
        if changed:
            save_index(data)
        if not background:
            print(json.dumps({"processed": changed, "images": results}, ensure_ascii=False, indent=2))


def agent_batch(folders, *, labels=(), force=False, limit=12, offset=0):
    """Return a bounded queue, or atomically save labels for the viewed images."""
    import fcntl
    scenarios = load_scenarios()
    if offset < 0 or (offset and (not force or labels)):
        raise ValueError("Use a nonnegative offset only when listing with --force")
    allowed = {name for name, spec in scenarios.items() if spec.enabled and name != "wildcard"}
    updates = {}
    for label in labels:
        key, sep, value = label.partition("=")
        tags = [] if value == "review" else list(dict.fromkeys(value.split(",")))
        if not sep or key in updates or len(tags) > 3 or not set(tags) <= allowed:
            raise ValueError("Use one ID=mood[,mood...] per image (up to three enabled moods), or ID=review")
        updates[key] = {"tags": tags, "source": "agent" if tags else "review"}

    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = read_index()
        if INDEX.exists() and not data and updates and json.loads(INDEX.read_text()) != {}:
            raise ValueError("Invalid index; no changes saved")
        pending = {}
        for item in scan_meme_dirs(folders):
            if not eligible(item, scenarios):
                continue
            key = fingerprint(item.path)
            if not force and isinstance(data.get(key), dict) and data[key].get("source") != "error":
                continue
            pending[key] = item.path
        if updates:
            if not updates.keys() <= pending.keys():
                raise ValueError("Stale or already classified ID. Rescan the same folder before saving.")
            data.update(updates)
            save_index(data)
            return {"saved": len(updates), "remaining": len(pending) - len(updates)}
        page = list(pending.items())[offset:offset + limit]
        return {
            "pending": max(0, len(pending) - offset),
            "next_offset": offset + limit if force and offset + limit < len(pending) else None,
            "images": [{"id": k, "file": v} for k, v in page],
        }
