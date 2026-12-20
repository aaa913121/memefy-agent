#!/usr/bin/env bash
set -euo pipefail
root="$HOME/.memefy/vision"
mkdir -p "$root"
if [ ! -x "$root/venv/bin/python" ]; then
  python="${PYTHON:-python3}"
  "$python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Set PYTHON to Python 3.10+ (for example PYTHON=python3.12).")'
  "$python" -m venv "$root/venv"
fi
"$root/venv/bin/python" -m pip install --quiet --disable-pip-version-check pillow numpy onnxruntime tokenizers==0.21.4
"$root/venv/bin/python" - "$root" <<'PY'
import hashlib, pathlib, sys, tempfile, urllib.request, shutil
root = pathlib.Path(sys.argv[1])
base = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6b7c523703ae26e39be4b03774966f8571c7f523/"
for name, expected in [
    ("onnx/vision_model_quantized.onnx", "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299"),
    ("onnx/text_model_quantized.onnx", "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a"),
    ("tokenizer.json", "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd"),
]:
    target = root / pathlib.Path(name).name
    def valid(path):
        data = path.read_bytes()
        return hashlib.sha256(data).hexdigest() == expected
    if target.exists() and valid(target):
        continue
    print("Downloading", name, flush=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        path = pathlib.Path(tmp) / "download"
        with urllib.request.urlopen(base + name, timeout=90) as response, path.open("wb") as f:
            shutil.copyfileobj(response, f)
        if not valid(path):
            sys.exit(f"Unexpected file contents for {name}")
        path.replace(target)
PY
echo "Local image classification enabled. Run ~/.local/bin/memefy-fetch classify to index existing files."
