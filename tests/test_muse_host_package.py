"""Tests for Issue 3: built-in hosts/muse package and fresh workspace install flow."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
MUSE_DIR = ROOT / "hosts" / "muse"


class MuseHostPackageTests(unittest.TestCase):
    def test_muse_package_files_and_readme_prompt_exist(self) -> None:
        skill_yaml = (MUSE_DIR / "skill.yaml").read_text(encoding="utf-8")
        skill_md = (MUSE_DIR / "SKILL.md").read_text(encoding="utf-8")
        install_md = (MUSE_DIR / "INSTALL.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("host: muse", skill_yaml)
        self.assertIn("display_max_width: 240", skill_yaml)
        self.assertIn("display_max_height: 180", skill_yaml)
        self.assertIn("./.memefy/memes", skill_yaml)
        self.assertIn("./.memefy/thumbs", skill_yaml)

        # Behavioral parity with skills/memefy-agent/SKILL.md
        self.assertIn("mode: on", skill_md)
        self.assertIn("images: on", skill_md)
        self.assertIn("text_persona: off", skill_md)
        self.assertIn("硬性靜默閘門", skill_md)
        self.assertIn("先關掉", skill_md)
        self.assertIn("這次只給指令", skill_md)
        self.assertIn("--host muse", skill_md)
        # Full-coverage default: every reply gets a meme unless a hard gate
        # applies; uncertainty falls back instead of skipping. Both the Muse
        # host skill and the canonical skill must say so (parity).
        self.assertIn("預設每則回覆都貼圖", skill_md)
        self.assertIn("送出前檢查", skill_md)
        canonical = (ROOT / "skills" / "memefy-agent" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("預設每則回覆都貼圖", canonical)
        self.assertIn("送出前檢查", canonical)
        self.assertNotIn("不確定是否適合就略過", canonical)

        expected_prompt = "把 https://github.com/aaa913121/memefy-agent 交給你的 Muse，說：「安裝這個 skill」"
        self.assertIn(expected_prompt, install_md)
        self.assertIn(expected_prompt, readme)
        self.assertIn("hosts/muse/INSTALL.md", readme)

    def test_fresh_muse_workspace_emits_compact_mobile_thumbnail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            meme_dir = ws / ".memefy" / "memes" / "greeting"
            cache_dir = ws / ".memefy" / "cache"
            thumb_dir = ws / ".memefy" / "thumbs"
            meme_dir.mkdir(parents=True)
            cache_dir.mkdir(parents=True)
            thumb_dir.mkdir(parents=True)

            # Use a committed original sticker: memes/ is gitignored, so a
            # fresh clone has no classic sample images to copy from.
            sample = ROOT / "assets" / "stickers"
            real_imgs = sorted(sample.glob("fix_passed.png"))
            self.assertGreater(len(real_imgs), 0)
            shutil.copy2(real_imgs[0], meme_dir / real_imgs[0].name)

            env = {**os.environ, "PYTHONPATH": str(SRC)}
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.ender",
                    "--mood",
                    "greeting",
                    "--host",
                    "muse",
                    "--meme-dir",
                    str(ws / ".memefy" / "memes"),
                    "--cache-dir",
                    str(cache_dir),
                    "--thumb-dir",
                    str(thumb_dir),
                    "--no-state",
                    "--format",
                    "json",
                ],
                cwd=str(ws),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["emitted"])
            self.assertEqual(payload["host"], "muse")
            self.assertLessEqual(payload["display_max_width"], 240)
            self.assertLessEqual(payload["display_max_height"], 180)
            thumb_path = payload["thumbnail_path"] or payload["meme_path"]
            self.assertIsNotNone(thumb_path)
            assert thumb_path is not None
            self.assertTrue(Path(thumb_path).is_file())
            if payload["thumbnail_bytes"] is not None:
                self.assertLessEqual(payload["thumbnail_bytes"], 150 * 1024)
            self.assertTrue(str(Path(thumb_path).resolve()).startswith(str(ws.resolve())))


if __name__ == "__main__":
    unittest.main()
