"""Test the offline index without downloading models in CI."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from memefy_agent import vision
from memefy_agent.ender import render_meme_ender
from memefy_agent.library import scan_meme_dirs


class VisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.library = self.root / "photos"
        self.library.mkdir()
        self.image = self.library / "123.png"
        self.image.write_bytes(b"sample")
        for ctx in (
            patch.object(vision, "ROOT", self.root),
            patch.object(vision, "INDEX", self.root / "tags.json"),
            patch.dict(os.environ, MEMEFY_MEME_DIR=str(self.library), MEMEFY_VISION="1"),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)
        (self.root / "tokenizer.json").touch()

    def scan(self):
        return vision.apply_tags(scan_meme_dirs([self.library]))

    def index(self, path, tags):
        vision.save_index({vision.fingerprint(path): {"source": "clip", "tags": tags}})

    def test_reuse_changes_and_privacy(self):
        self.index(self.image, ["laugh"])
        self.assertNotIn(str(self.image), vision.INDEX.read_text())
        with patch.object(vision, "run_worker") as launch:
            self.assertIn("laugh", self.scan()[0].tags)
            launch.assert_not_called()
            self.image.write_bytes(b"replacement")
            self.assertNotIn("laugh", self.scan()[0].tags)
            launch.assert_not_called()
        self.assertEqual(self.image.read_bytes(), b"replacement")

    def test_manual_tags_and_opt_out(self):
        dest = self.library / "fixed" / self.image.name
        dest.parent.mkdir()
        self.image.rename(dest)
        self.index(dest, ["broken"])
        self.assertNotIn("broken", self.scan()[0].tags)
        self.assertIn("fixed", self.scan()[0].tags)
        dest.rename(self.image)
        self.index(self.image, ["laugh"])
        with patch.dict(os.environ, MEMEFY_VISION="0"):
            self.assertNotIn("laugh", self.scan()[0].tags)

    def test_compound_filename_wins(self):
        self.image.rename(self.library / "root_cause-123.png")
        with patch.object(vision, "run_worker") as launch:
            self.assertIn("root_cause", self.scan()[0].tags)
            launch.assert_not_called()

    def test_uncertain_and_hard_stop(self):
        self.index(self.image, [])
        with patch.object(vision, "run_worker") as launch:
            self.assertNotIn("fixed", self.scan()[0].tags)
            vision.INDEX.unlink()
            render_meme_ender(mood="fixed", host="markdown", hard_stop=True)
            launch.assert_not_called()

    def test_index_feeds_picker(self):
        self.index(self.image, ["laugh"])
        result = render_meme_ender(mood="laugh", host="markdown",
                                   meme_dirs=[self.library], use_catalog=False)
        self.assertEqual(result.original_path, str(self.image.resolve()))

    def test_agent_queue_and_review(self):
        other = self.library / "456.jpg"
        other.write_bytes(b"another")
        folders = [self.library]
        batch = vision.agent_batch(folders, limit=1)
        self.assertEqual(batch["pending"], 2)
        self.assertEqual(len(batch["images"]), 1)
        key = batch["images"][0]["id"]
        vision.agent_batch(folders, labels=[key + "=fixed,relief"])
        self.assertIn("relief", self.scan()[0].tags)
        self.assertNotIn(str(self.image), vision.INDEX.read_text())
        remaining = vision.agent_batch(folders)
        self.assertEqual(remaining["pending"], 1)
        vision.agent_batch(folders, labels=[remaining["images"][0]["id"] + "=review"])
        self.assertEqual(vision.agent_batch(folders)["pending"], 0)
        self.assertEqual(vision.agent_batch(folders, force=True)["pending"], 2)
        self.image.write_bytes(b"updated")
        self.assertEqual(vision.agent_batch(folders)["pending"], 1)

    def test_stale_or_invalid_batch_writes_nothing(self):
        folders = [self.library]
        key = vision.agent_batch(folders)["images"][0]["id"]
        for labels in ([key + "=unknown_mood"], [key + "=fixed", "stale=review"]):
            with self.assertRaises(ValueError):
                vision.agent_batch(folders, labels=labels)
        self.assertFalse(vision.INDEX.exists())

    def test_forced_review_pages_do_not_repeat(self):
        for i in range(14):
            (self.library / f"image{i}.png").write_bytes(b"example")
        folders = [self.library]
        first = vision.agent_batch(folders, force=True)
        ids = {row["id"] for row in first["images"]}
        self.assertEqual(len(ids), 12)
        vision.agent_batch(folders, force=True, labels=[key + "=fixed" for key in ids])
        last = vision.agent_batch(folders, force=True, offset=first["next_offset"])
        self.assertIsNone(last["next_offset"])
        self.assertEqual(len(last["images"]), 3)
        self.assertTrue(ids.isdisjoint(row["id"] for row in last["images"]))
        self.assertEqual(vision.agent_batch(folders)["pending"], 3)
