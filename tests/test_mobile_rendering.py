"""Tests for Issue 2: mobile compact rendering, landscape preference, size overrides, and thumbnails."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memefy_agent import (
    DEFAULT_THUMB_TARGET_BYTES,
    HOST_PROFILES,
    create_thumbnail_derivative,
    get_host_profile,
    pick_meme,
    render_meme_ender,
    resolve_display_bounds,
    scan_meme_dirs,
)


def _write_png(path: Path, width: int, height: int, color: tuple[int, int, int]) -> None:
    img = Image.new("RGB", (width, height), color)
    img.save(path, format="PNG")


def _write_animated_gif(path: Path, width: int, height: int) -> None:
    frames = [
        Image.new("RGB", (width, height), (220, 60, 60)),
        Image.new("RGB", (width, height), (60, 120, 220)),
    ]
    frames[0].save(
        path,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=120,
        loop=0,
    )


class MobileRenderingTests(unittest.TestCase):
    def test_resolve_display_bounds_with_size_and_max_width(self) -> None:
        muse = get_host_profile("muse")
        self.assertEqual(resolve_display_bounds(muse), (240, 180))
        self.assertEqual(resolve_display_bounds(muse, size="small"), (200, 150))
        self.assertEqual(resolve_display_bounds(muse, size="large"), (360, 280))
        self.assertEqual(resolve_display_bounds(muse, max_width=220), (220, 165))

        md = HOST_PROFILES["markdown"]
        self.assertEqual(resolve_display_bounds(md), (360, 280))

    def test_pick_meme_prefers_landscape_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cat = Path(tmp) / "greeting"
            cat.mkdir()
            square = cat / "square.png"
            landscape = cat / "wide.png"
            _write_png(square, 600, 600, (100, 150, 200))
            _write_png(landscape, 800, 450, (200, 150, 100))

            memes = scan_meme_dirs([tmp])
            picked = pick_meme(memes, "greeting", seed=0, prefer_landscape=True)
            self.assertIsNotNone(picked)
            assert picked is not None
            self.assertEqual(picked.name, "wide.png")

    def test_create_thumbnail_derivative_crops_4_3_and_downsizes_gif(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            thumb_dir = tmp_path / "thumbs"
            src_png = tmp_path / "tall.png"
            _write_png(src_png, 900, 900, (80, 160, 240))
            orig_bytes = src_png.read_bytes()

            res1 = create_thumbnail_derivative(
                src_png,
                thumb_dir=thumb_dir,
                max_width=480,
                target_max_bytes=DEFAULT_THUMB_TARGET_BYTES,
                crop_to_4_3=True,
            )
            self.assertTrue(res1.is_thumbnail)
            self.assertIsNotNone(res1.width)
            self.assertIsNotNone(res1.height)
            assert res1.width is not None and res1.height is not None
            self.assertLessEqual(res1.width, 480)
            self.assertAlmostEqual(res1.height / res1.width, 0.75, delta=0.05)
            self.assertLessEqual(res1.size_bytes, DEFAULT_THUMB_TARGET_BYTES)
            self.assertEqual(src_png.read_bytes(), orig_bytes)

            # Second call reuses the cached file
            res2 = create_thumbnail_derivative(
                src_png,
                thumb_dir=thumb_dir,
                max_width=480,
                target_max_bytes=DEFAULT_THUMB_TARGET_BYTES,
                crop_to_4_3=True,
            )
            self.assertEqual(res2.path, res1.path)

            # Animated GIF downscaling
            src_gif = tmp_path / "anim.gif"
            _write_animated_gif(src_gif, 640, 640)
            gif_res = create_thumbnail_derivative(
                src_gif,
                thumb_dir=thumb_dir,
                max_width=480,
                target_max_bytes=DEFAULT_THUMB_TARGET_BYTES,
                crop_to_4_3=True,
            )
            self.assertTrue(gif_res.is_thumbnail)
            self.assertTrue(gif_res.path.endswith(".gif"))
            assert gif_res.width is not None
            self.assertLessEqual(gif_res.width, 480)
            self.assertLessEqual(gif_res.size_bytes, DEFAULT_THUMB_TARGET_BYTES)

    def test_ender_muse_and_desktop_behavior(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meme_dir = tmp_path / "memes"
            thumb_dir = tmp_path / "thumbs"
            scratch_dir = tmp_path / "scratch"
            (meme_dir / "fixed").mkdir(parents=True)
            big_square = meme_dir / "fixed" / "square.png"
            _write_png(big_square, 900, 900, (120, 200, 90))

            muse_res = render_meme_ender(
                mood="fixed",
                host="muse",
                meme_dirs=[meme_dir],
                thumb_dir=thumb_dir,
                size="small",
                seed=1,
            )
            self.assertTrue(muse_res.emitted)
            self.assertEqual(muse_res.display_max_width, 200)
            self.assertEqual(muse_res.display_max_height, 150)
            self.assertIsNotNone(muse_res.thumbnail_path)
            self.assertIsNotNone(muse_res.thumbnail_bytes)
            assert muse_res.thumbnail_bytes is not None
            self.assertLessEqual(muse_res.thumbnail_bytes, DEFAULT_THUMB_TARGET_BYTES)
            self.assertEqual(muse_res.original_path, str(big_square.resolve()))
            self.assertNotEqual(muse_res.meme_path, muse_res.original_path)

            # Desktop markdown host keeps original without thumbnailing
            md_res = render_meme_ender(
                mood="fixed",
                host="markdown",
                meme_dirs=[meme_dir],
                thumb_dir=thumb_dir,
                seed=1,
            )
            self.assertEqual(md_res.display_max_width, 360)
            self.assertIsNone(md_res.thumbnail_path)
            self.assertEqual(md_res.meme_path, str(big_square.resolve()))

            # Orca desktop host respects default 340px card without thumbnailing
            orca_res = render_meme_ender(
                mood="fixed",
                host="orca",
                meme_dirs=[meme_dir],
                scratch_dir=scratch_dir,
                seed=1,
            )
            self.assertEqual(orca_res.host, "orca")
            self.assertIsNone(orca_res.thumbnail_path)
            assert orca_res.html_file is not None
            self.assertIn("max-width: 340px", Path(orca_res.html_file).read_text(encoding="utf-8"))

            # CLI subprocess check with --size small --max-width 220
            env = {**os.environ, "PYTHONPATH": str(SRC)}
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.ender",
                    "--mood",
                    "fixed",
                    "--host",
                    "muse",
                    "--meme-dir",
                    str(meme_dir),
                    "--thumb-dir",
                    str(thumb_dir),
                    "--max-width",
                    "220",
                    "--no-state",
                    "--format",
                    "json",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["display_max_width"], 220)
            self.assertEqual(payload["display_max_height"], 165)
            self.assertIsNotNone(payload["thumbnail_path"])
            self.assertLessEqual(payload["thumbnail_bytes"], DEFAULT_THUMB_TARGET_BYTES)


if __name__ == "__main__":
    unittest.main()
