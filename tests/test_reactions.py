"""Semantic selection, cache upgrades and local-only agent preferences."""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from memefy_agent.catalog import (
    _infer_moods_for_template, default_builtin_catalog_path, load_preloaded_catalog,
)
from memefy_agent.ender import _mix_local_choices, render_meme_ender
from memefy_agent.library import MemeFile
from memefy_agent.scenarios import BUILTIN_SCENARIOS


class ReactionTests(unittest.TestCase):
    def test_keywords_and_reviewed_tags(self):
        def infer(title, explicit=None):
            return _infer_moods_for_template(item_id="x", title=title,
                                             keywords=[], explicit_map=explicit or {})
        self.assertNotIn("greeting", infer("This Is Fine"))
        self.assertNotIn("claimed", infer("Facepalm Cat"))
        self.assertIn("greeting", infer("Hi!"))
        self.assertEqual(infer("Success", {"x": ["awkward"]}), ("awkward",))
        self.assertEqual(infer("Unclassified"), ("wildcard",))

    def test_catalog_has_matching_provider_ids(self):
        entries = load_preloaded_catalog(default_builtin_catalog_path())
        for entry in entries:
            # Curated GIF links are tagged by hand, not by template ID.
            if entry.provider == "reddit" or entry.moods == ("wildcard",):
                continue
            for mood in entry.moods:
                spec = BUILTIN_SCENARIOS[mood]
                ids = spec.imgflip_ids if entry.provider == "imgflip" else spec.memegen_ids
                self.assertIn(entry.id.split("-", 1)[1], ids)
        tags = {e.id: e.moods for e in entries}
        self.assertNotIn("greeting", tags["imgflip-55311130"])
        self.assertNotIn("claimed", tags["memegen-facepalm"])
        self.assertIn("facepalm", tags["memegen-facepalm"])

    def test_old_folder_cannot_reintroduce_incorrect_result(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "catalog" / "greeting"
            folder.mkdir(parents=True)
            for n in ["one", "two"]:
                image = folder / (n + ".jpg")
                image.write_bytes(n.encode())
                Path(str(image) + ".meta.json").write_text(json.dumps({"catalog_id": "imgflip-55311130"}))
            args = dict(host="markdown", source="local", cache_dir=root, meme_dirs=[],
                        history_file=root / "history.json",
                        use_history=True, memory_pick="Fine", agent_pick="Fine")
            self.assertFalse(render_meme_ender(mood="greeting", **args).emitted)
            self.assertTrue(render_meme_ender(mood="broken", **args).emitted)
            self.assertNotIn("Fine", (root / "history.json").read_text())

    def test_random_lanes_and_exclusions(self):
        pool = [MemeFile(t, t, ("thinking",), ".jpg", 1, t) for t in ("Fry", "Cat", "Math")]
        counts = Counter()
        for seed in range(2000):
            group = _mix_local_choices(pool, set(), "Fry", "cat", {}, seed)
            counts["rotation" if len(group) == 3 else group[0].name] += 1
        for name, weight in [("rotation", .60), ("Fry", .25), ("Cat", .15)]:
            self.assertAlmostEqual(counts[name] / 2000, weight, delta=.04)
        self.assertEqual(_mix_local_choices(pool, {"Fry"}, "Fry", "cat",
                                            {"Cat": "dislike"}, 0), [pool[2]])
        self.assertEqual(_mix_local_choices(pool, set(), "no-match", None, {}, 1), pool)
