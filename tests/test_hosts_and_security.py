"""Tests for Issue 1 (host profiles + image dimensions) and Issue 11 (download security)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memefy_agent import (
    ALLOWED_HOSTS,
    HOST_PROFILES,
    MAX_IMAGE_DIMENSION,
    RemoteMeme,
    download_and_save_meme,
    get_host_profile,
    parse_image_dimensions,
    read_image_dimensions,
    render_meme_ender,
    validate_image_dimensions,
)
from memefy_agent.sources import MAX_REDIRECTS, _SafeHTTPSRedirectHandler


def _make_png_header(width: int, height: int) -> bytes:
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr_data + b"\x00\x00\x00\x00"


def _make_gif_header(width: int, height: int) -> bytes:
    return b"GIF89a" + struct.pack("<HH", width, height) + b"\x00\x00\x00;"


def _make_jpeg_header(width: int, height: int) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof0 = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof0 + b"\xff\xd9"


def _make_webp_vp8(width: int, height: int) -> bytes:
    body = b"WEBP" + b"VP8 " + struct.pack("<I", 14) + b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", width, height) + b"\x00\x00\x00\x00"
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _make_webp_vp8l(width: int, height: int) -> bytes:
    bits = ((width - 1) & 0x3FFF) | (((height - 1) & 0x3FFF) << 14)
    body = b"WEBP" + b"VP8L" + struct.pack("<I", 5) + b"\x2f" + struct.pack("<I", bits)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _make_webp_vp8x(width: int, height: int) -> bytes:
    chunk = (
        b"\x00\x00\x00\x00"
        + (width - 1).to_bytes(3, "little")
        + (height - 1).to_bytes(3, "little")
    )
    body = b"WEBP" + b"VP8X" + struct.pack("<I", len(chunk)) + chunk
    return b"RIFF" + struct.pack("<I", len(body)) + body


class ImageInfoTests(unittest.TestCase):
    def test_parse_png_gif_jpeg_webp_headers(self) -> None:
        self.assertEqual(parse_image_dimensions(_make_png_header(640, 480)), (640, 480))
        self.assertEqual(parse_image_dimensions(_make_gif_header(320, 240)), (320, 240))
        self.assertEqual(parse_image_dimensions(_make_jpeg_header(800, 600)), (800, 600))
        self.assertEqual(parse_image_dimensions(_make_webp_vp8(512, 384)), (512, 384))
        self.assertEqual(parse_image_dimensions(_make_webp_vp8l(256, 192)), (256, 192))
        self.assertEqual(parse_image_dimensions(_make_webp_vp8x(1024, 768)), (1024, 768))

    def test_parse_real_repo_asset_and_corrupt_headers(self) -> None:
        sample_png = ROOT / "assets" / "stickers" / "fix_passed.png"
        dims = read_image_dimensions(sample_png)
        self.assertIsNotNone(dims)
        assert dims is not None
        self.assertGreater(dims[0], 0)
        self.assertGreater(dims[1], 0)

        for bad in (
            b"",
            b"short",
            b"<html>not an image</html>",
            b"\x89PNG\r\n\x1a\n" + b"\x00" * 8,
            _make_png_header(0, 100),
            b"GIF89a\x00\x00\x00\x00",
            b"\xff\xd8\xff\xe0\x00\x01",
            b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 10,
        ):
            self.assertIsNone(parse_image_dimensions(bad))

        self.assertIsNone(read_image_dimensions("/tmp/definitely_missing_memefy_img.png"))

    def test_validate_image_dimensions_limits(self) -> None:
        ok, dims, reason = validate_image_dimensions(_make_png_header(600, 400))
        self.assertTrue(ok)
        self.assertEqual(dims, (600, 400))
        self.assertIsNone(reason)

        ok_big, dims_big, reason_big = validate_image_dimensions(
            _make_png_header(MAX_IMAGE_DIMENSION + 1, 100)
        )
        self.assertFalse(ok_big)
        self.assertEqual(dims_big, (MAX_IMAGE_DIMENSION + 1, 100))
        self.assertEqual(reason_big, "dimension_exceeds_limit")

        ok_px, _dims_px, reason_px = validate_image_dimensions(
            _make_png_header(3000, 3000), max_dimension=4096, max_pixels=4_000_000
        )
        self.assertFalse(ok_px)
        self.assertEqual(reason_px, "pixels_exceed_limit")

        ok_corrupt, _d, reason_corrupt = validate_image_dimensions(
            b"\x89PNG\r\n\x1a\nbad", require_dimensions=True
        )
        self.assertFalse(ok_corrupt)
        self.assertEqual(reason_corrupt, "corrupt_image_header")


class HostProfilesAndEnderTests(unittest.TestCase):
    def test_host_profiles_registry_and_ender_muse_grok_json(self) -> None:
        self.assertIn("muse", ALLOWED_HOSTS)
        self.assertIn("grok", ALLOWED_HOSTS)
        self.assertEqual(get_host_profile("muse").display_max_width, 240)
        self.assertEqual(get_host_profile("muse").display_max_height, 180)
        self.assertTrue(get_host_profile("muse").supports_card)
        self.assertEqual(get_host_profile("unknown_host"), HOST_PROFILES["markdown"])

        with tempfile.TemporaryDirectory() as tmp:
            meme_dir = Path(tmp) / "memes"
            (meme_dir / "greeting").mkdir(parents=True)
            img_path = meme_dir / "greeting" / "hi.png"
            img_path.write_bytes(_make_png_header(600, 450))

            res_muse = render_meme_ender(
                mood="greeting",
                host="muse",
                meme_dirs=[meme_dir],
                seed=1,
            )
            self.assertTrue(res_muse.emitted)
            self.assertEqual(res_muse.host, "muse")
            self.assertEqual(res_muse.width, 600)
            self.assertEqual(res_muse.height, 450)
            self.assertEqual(res_muse.display_max_width, 240)
            self.assertEqual(res_muse.display_max_height, 180)
            self.assertIsNotNone(res_muse.host_profile)
            payload = res_muse.to_dict()
            self.assertEqual(payload["width"], 600)
            self.assertEqual(payload["height"], 450)
            self.assertEqual(payload["display_max_width"], 240)
            self.assertEqual(payload["display_max_height"], 180)
            self.assertEqual(payload["host_profile"]["attachment_syntax"], "muse-attachment")

            # Verify MEMEFY_HOST env auto-detection
            with patch.dict(os.environ, {"MEMEFY_HOST": "grok"}, clear=False):
                res_grok = render_meme_ender(
                    mood="greeting",
                    host="auto",
                    meme_dirs=[meme_dir],
                    seed=1,
                )
            self.assertEqual(res_grok.host, "grok")
            self.assertEqual(res_grok.display_max_width, 280)

            # CLI subprocess check for --host muse --format json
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
                    str(meme_dir),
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
            data = json.loads(proc.stdout)
            self.assertEqual(data["host"], "muse")
            self.assertEqual(data["width"], 600)
            self.assertEqual(data["height"], 450)
            self.assertEqual(data["display_max_width"], 240)
            self.assertEqual(data["display_max_height"], 180)


class DownloadSecurityTests(unittest.TestCase):
    def test_redirect_handler_blocks_http_and_private_ips_and_loops(self) -> None:
        handler = _SafeHTTPSRedirectHandler(max_redirects=MAX_REDIRECTS)
        req = urllib.request.Request("https://cdn.example.com/start.png")

        # Valid HTTPS public redirect is allowed
        ok_req = handler.redirect_request(
            req, None, 302, "Found", {}, "https://images.example.org/final.png"
        )
        self.assertIsNotNone(ok_req)
        assert ok_req is not None
        self.assertEqual(ok_req.full_url, "https://images.example.org/final.png")

        # Unsafe targets must raise URLError
        for unsafe in (
            "http://cdn.example.com/downgrade.png",
            "https://localhost/secret.png",
            "https://127.0.0.1/secret.png",
            "https://169.254.169.254/latest/meta-data/",
            "https://10.0.0.1/internal.png",
            "https://192.168.1.1/router.png",
            "https://[::1]/loopback.png",
        ):
            with self.assertRaises(urllib.error.URLError, msg=f"Should reject {unsafe}"):
                handler.redirect_request(req, None, 302, "Found", {}, unsafe)

        # Redirect loop / exceeding MAX_REDIRECTS must raise URLError
        cur = req
        for i in range(MAX_REDIRECTS):
            nxt = handler.redirect_request(
                cur, None, 302, "Found", {}, f"https://cdn.example.com/hop{i}.png"
            )
            assert nxt is not None
            cur = nxt
        with self.assertRaises(urllib.error.URLError):
            handler.redirect_request(
                cur, None, 302, "Found", {}, "https://cdn.example.com/too-many.png"
            )

    def test_download_and_save_meme_rejects_oversized_dimensions(self) -> None:
        oversized_png = _make_png_header(8000, 8000)
        normal_png = _make_png_header(400, 300)

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "cache"
            bad_remote = RemoteMeme(
                provider="curated",
                url="https://cdn.example.com/bomb.png",
                title="Bomb",
                mood="fixed",
            )
            saved_bad = download_and_save_meme(
                bad_remote,
                dest,
                http_get=lambda _u, _m, _t: oversized_png,
            )
            self.assertIsNone(saved_bad)

            good_remote = RemoteMeme(
                provider="curated",
                url="https://cdn.example.com/ok.png",
                title="OK",
                mood="fixed",
            )
            saved_good = download_and_save_meme(
                good_remote,
                dest,
                http_get=lambda _u, _m, _t: normal_png,
            )
            self.assertIsNotNone(saved_good)


class ExplicitHostPrecedenceTests(unittest.TestCase):
    def test_memefy_host_wins_over_orca_env(self) -> None:
        from memefy_agent.ender import is_supported_image_host_env

        env = {"ORCA_CHAT_SCRATCH_DIR": "/tmp/orca-scratch", "MEMEFY_HOST": "grok"}
        self.assertEqual(is_supported_image_host_env(env), (True, "grok"))
        self.assertEqual(
            is_supported_image_host_env({"ORCA_CHAT_SCRATCH_DIR": "/tmp/orca-scratch"}),
            (True, "orca"),
        )
        self.assertEqual(
            is_supported_image_host_env(
                {"ORCA_CHAT_SCRATCH_DIR": "/tmp/orca-scratch", "MEMEFY_HOST": "bogus"}
            ),
            (True, "orca"),
        )


if __name__ == "__main__":
    unittest.main()
