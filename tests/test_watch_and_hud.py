"""Tests for memefy-watch, latest.json state bridge, and memefy-hud."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memefy_agent.media import TerminalProfile
from memefy_agent.watch import read_latest_meme, render_watch_frame, write_latest_meme


class WatchAndHudTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sample_png = ROOT / "assets" / "stickers" / "fix_passed.png"
        self.hud_bin = ROOT / "tools" / "memefy-hud" / "memefy-hud"

    def test_write_and_read_latest_meme_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "latest.json"
            self.assertIsNone(read_latest_meme(state_file))

            written = write_latest_meme(
                self.sample_png,
                mood="fixed",
                alt="fix passed",
                state_file=state_file,
            )
            self.assertEqual(written, state_file)
            record = read_latest_meme(state_file)
            self.assertIsNotNone(record)
            assert record is not None
            self.assertEqual(Path(record["path"]), self.sample_png.resolve())
            self.assertEqual(record["mood"], "fixed")
            self.assertEqual(record["alt"], "fix passed")

            missing_file = Path(tmp) / "gone.png"
            state_file.write_text(
                json.dumps({"path": str(missing_file), "timestamp": 1.0}),
                encoding="utf-8",
            )
            self.assertIsNone(read_latest_meme(state_file))

    def test_render_watch_frame_backends(self) -> None:
        ansi_out, ansi_mode = render_watch_frame(
            self.sample_png, renderer="ansi", width=16
        )
        self.assertEqual(ansi_mode, "ansi")
        self.assertIn("\x1b[38;2;", ansi_out)
        self.assertIn("▀", ansi_out)

        blk_out, blk_mode = render_watch_frame(
            self.sample_png, renderer="blocks", width=16
        )
        self.assertEqual(blk_mode, "blocks")
        self.assertNotIn("\x1b", blk_out)

        iterm_profile = TerminalProfile("iterm2", 80, False, False, True, False)
        iterm_out, iterm_mode = render_watch_frame(
            self.sample_png, renderer="auto", profile=iterm_profile
        )
        self.assertEqual(iterm_mode, "iterm2")
        self.assertTrue(iterm_out.startswith("\x1b]1337;File="))

        kitty_profile = TerminalProfile("kitty", 80, False, False, False, True)
        kitty_out, kitty_mode = render_watch_frame(
            self.sample_png, renderer="auto", profile=kitty_profile
        )
        self.assertEqual(kitty_mode, "kitty")
        self.assertTrue(kitty_out.startswith("\x1b_Ga=T,f=100,t=d,"))

    def test_ender_publishes_state_and_watch_once_reads_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "latest.json"
            env = {**os.environ, "PYTHONPATH": str(SRC)}
            ender_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.ender",
                    "--mood",
                    "fixed",
                    # Explicit host keeps this test independent of the runner's terminal
                    # (plain CI terminals are silenced by the unsupported-terminal guard).
                    "--host",
                    "markdown",
                    "--meme-dir",
                    str(ROOT / "assets" / "stickers"),
                    "--state-file",
                    str(state_file),
                    "--format",
                    "json",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            ender_data = json.loads(ender_proc.stdout)
            self.assertTrue(ender_data["emitted"])
            self.assertTrue(state_file.is_file())

            watch_once = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.watch",
                    "--state-file",
                    str(state_file),
                    "--renderer",
                    "blocks",
                    "--width",
                    "16",
                    "--once",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(watch_once.stdout.strip())
            self.assertNotIn("\x1b", watch_once.stdout)

            watch_img = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.watch",
                    "--image",
                    str(self.sample_png),
                    "--renderer",
                    "ansi",
                    "--width",
                    "12",
                    "--once",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("\x1b[38;2;", watch_img.stdout)

    def test_memefy_hud_binary_help(self) -> None:
        if not self.hud_bin.is_file():
            self.skipTest("memefy-hud binary not built")
        proc = subprocess.run(
            [str(self.hud_bin), "--help"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("--watch", proc.stdout)
        self.assertIn("--duration", proc.stdout)


if __name__ == "__main__":
    unittest.main()
