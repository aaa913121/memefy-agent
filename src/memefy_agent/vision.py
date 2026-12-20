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


def apply_tags(items, folders=None, *, schedule=False):
    if os.environ.get("MEMEFY_VISION") == "0" or not ROOT.is_dir():
        return items
    roots = [Path(d).expanduser().resolve() for d in (personal_dirs() if folders is None else folders)]
    scenarios = load_scenarios()
    data = read_index()
    pending = False
    output = []
    for item in items:
        if eligible(item, scenarios):
            try:
                record = data.get(fingerprint(item.path))
            except OSError:
                record = {}
            if record is None:
                pending |= any(root in Path(item.path).parents for root in roots)
            elif isinstance(record, dict):
                tags = [t for t in record.get("tags", []) if t in scenarios and scenarios[t].enabled]
                if tags:
                    item = replace(item, tags=(*item.tags, *tags),
                                   alt=f"[迷因圖：{Path(item.path).stem} ({', '.join(tags)})]")
        output.append(item)
    if schedule and pending and (ROOT / "tokenizer.json").is_file():
        try:
            run_worker([str(r) for r in roots], background=True)
        except OSError:
            pass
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
