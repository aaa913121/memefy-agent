"""CPU-only CLIP inference. Imported only in the optional vision environment."""
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps
from tokenizers import Tokenizer

PROMPTS = {
    "greeting": "waving hello and smiling in welcome",
    "chat": "relaxing and sipping tea in casual conversation",
    "thinking": "thinking deeply with hand on chin",
    "thanks": "expressing sincere gratitude and heartfelt thanks",
    "laugh": "laughing hysterically with tears of laughter",
    "farewell": "waving goodbye and walking away",
    "fixed": "celebrating success with a fist pump or thumbs up",
    "broken": "a disaster, panic, chaos, everything on fire",
    "waiting": "waiting forever, bored, looking at a clock",
    "claimed": "taking charge and getting to work",
    "merge_conflict": "two people fighting and pointing at each other",
    "flaky_test": "unpredictable luck and rolling dice",
    "shipped": "a rocket launching in celebration",
    "docs_done": "writing and holding up a document",
    "refactor_done": "a polished upgrade, clean and perfectly organized",
    "choice": "difficult decision between two options or two buttons",
    "skeptical": "skeptical squinting eyes, suspicion and doubt",
    "confused": "totally confused with question marks",
    "surprised": "shocked with mouth open and eyes wide",
    "awkward": "awkward embarrassed side eye looking away",
    "facepalm": "facepalm, forehead buried in hand",
    "insight": "a sudden brilliant idea, a light bulb going on",
    "applause": "clapping hands in admiration, bravo",
    "exhausted": "sleepy and completely exhausted at work",
    "investigating": "a detective looking for clues with a magnifying glass",
    "root_cause": "unmasking the culprit and revealing the truth",
    "retry": "trying again and again, one more time",
    "regression": "oh no here we go again, the problem is back",
    "relief": "wiping sweat off forehead in relief",
    "workaround": "fixing a leak with duct tape",
    "explain": "teaching with a diagram on a whiteboard",
}
OTHER = ["a landscape photo", "a screenshot of software or a document",
         "plain solid color background", "an unrelated object or product photo"]


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-8)


class Classifier:
    def __init__(self, root: Path):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2

        def model(kind):
            return ort.InferenceSession(str(root / f"{kind}_model_quantized.onnx"),
                                        opts, providers=["CPUExecutionProvider"])

        tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        tokenizer.enable_padding(pad_id=49407, pad_token="<|endoftext|>")
        tokens = tokenizer.encode_batch(["a reaction meme of " + x for x in PROMPTS.values()] + OTHER)
        ids = np.array([t.ids for t in tokens], dtype=np.int64)
        text = model("text")
        self.text = unit(text.run(None, {"input_ids": ids})[0])
        # Template names also work when only the small starter set is installed.
        from .catalog import default_builtin_catalog_path, load_preloaded_catalog
        self.entries = [e for e in load_preloaded_catalog(default_builtin_catalog_path())
                        if "wildcard" not in e.moods]
        tokens = tokenizer.encode_batch([e.title + " meme" for e in self.entries])
        ids = np.array([t.ids for t in tokens], dtype=np.int64)
        self.titles = unit(np.concatenate([
            text.run(None, {"input_ids": ids[i:i+32]})[0] for i in range(0, len(ids), 32)
        ]))
        self.vision = model("vision")

    def embed(self, path):
        with Image.open(path) as image:
            if image.width * image.height > 24_000_000:
                raise ValueError("oversized")
            frames = []
            for i in (0, 4, 10):
                try:
                    image.seek(i)
                except EOFError:
                    break
                frame = ImageOps.exif_transpose(image).convert("RGB")
                frame = ImageOps.pad(frame, (224, 224), Image.Resampling.BICUBIC,
                                     color=(123, 117, 104))
                frames.append(np.asarray(frame, dtype=np.float32) / 255)
        x = (np.stack(frames) - [0.48145466, 0.4578275, 0.40821073]) / [0.26862954, 0.26130258, 0.27577711]
        batch = np.ascontiguousarray(x.transpose(0, 3, 1, 2), dtype=np.float32)
        emb = self.vision.run(None, {"pixel_values": batch})[0]
        return unit(unit(emb).mean(axis=0))

    def predict(self, path, references, tags):
        emb = self.embed(path)
        if len(references):
            similarities = references @ emb
            best = int(similarities.argmax())
            if similarities[best] >= .88:
                return tags[best], "template"
        scores = self.text @ emb
        first, second = scores.argsort()[-2:][::-1]
        titles = self.titles @ emb
        best = int(titles.argmax())
        if titles[best] >= max(.285, scores[first] + .008):
            return list(self.entries[best].moods), "clip-title"
        if first >= len(PROMPTS) or scores[first] < .245 or scores[first] - scores[second] < .020:
            return [], "review"
        return [list(PROMPTS)[first]], "clip"


def load_references(model, root):
    """Embed previously downloaded, curated templates once, without network access."""
    import hashlib
    from .catalog import load_preloaded_catalog, default_builtin_catalog_path
    from .sources import DEFAULT_CACHE_DIR, read_meme_metadata

    catalog = {e.id: e.moods for e in load_preloaded_catalog(default_builtin_catalog_path())}
    vectors, tags = [], []
    directory = root / "vectors-v1"
    directory.mkdir(exist_ok=True)
    cache = DEFAULT_CACHE_DIR / "catalog"
    for path in sorted(cache.glob("*/*")):
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
            continue
        try:
            if path.is_symlink() or not path.resolve().is_relative_to(cache.resolve()):
                continue
            key = (read_meme_metadata(path) or {}).get("catalog_id")
            if key not in catalog or "wildcard" in catalog[key]:
                continue
            stamp = f"{key}:{path.stat().st_mtime_ns}:{path.stat().st_size}"
            target = directory / (hashlib.sha256(stamp.encode()).hexdigest() + ".npy")
            if target.is_file():
                vector = np.load(target, allow_pickle=False)
            else:
                vector = model.embed(path)
                np.save(target, vector)
            if vector.shape == (512,):
                vectors.append(vector)
                tags.append(list(catalog[key]))
        except (OSError, ValueError, TypeError, Image.DecompressionBombError):
            continue
    return np.asarray(vectors), tags
