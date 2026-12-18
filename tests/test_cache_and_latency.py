"""Tests for Issue 6: cache-first rotation, catalog TTL caching, latency budget, and sync --all."""

from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memefy_agent import (
    DEFAULT_CATALOG_TTL_SECONDS,
    MemeFile,
    render_meme_ender,
    search_classic,
)
from memefy_agent.fetch import build_parser, main as fetch_main


def _make_png(width: int = 320, height: int = 240) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + ihdr
        + b"\x00\x00\x00\x00"
    )


class CacheFirstAndLatencyTests(unittest.TestCase):
    def test_cache_first_rotation_zero_network_and_under_200ms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            empty_meme_dir = tmp_path / "memes"
            empty_meme_dir.mkdir()
            cache_dir = tmp_path / "cache"
            cached_greeting = cache_dir / "classic" / "greeting"
            cached_greeting.mkdir(parents=True)
            img = cached_greeting / "cached_hi.png"
            img.write_bytes(_make_png(320, 240))

            network_calls = 0

            def _should_not_call(_url: str, _max_bytes: int, _timeout: float) -> bytes:
                nonlocal network_calls
                network_calls += 1
                raise AssertionError("Network should not be called when cache has a meme")

            t0 = time.monotonic()
            res = render_meme_ender(
                mood="greeting",
                host="markdown",
                source="auto",
                allow_online=True,
                meme_dirs=[empty_meme_dir],
                cache_dir=cache_dir,
                http_get=_should_not_call,
            )
            elapsed_ms = (time.monotonic() - t0) * 1000.0

            self.assertTrue(res.emitted)
            self.assertEqual(res.provider, "cache")
            self.assertEqual(network_calls, 0)
            self.assertLess(elapsed_ms, 200.0)

    def test_latency_budget_exceeded_skips_or_falls_back_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            empty_meme_dir = tmp_path / "memes"
            empty_meme_dir.mkdir()
            cache_dir = tmp_path / "cache"

            def _slow_http_get(_url: str, _max_bytes: int, _timeout: float) -> bytes:
                time.sleep(0.5)
                return b"{}"

            t0 = time.monotonic()
            res = render_meme_ender(
                mood="greeting",
                host="markdown",
                source="classic",
                allow_online=True,
                meme_dirs=[empty_meme_dir],
                cache_dir=cache_dir,
                http_get=_slow_http_get,
                latency_budget_ms=100,
            )
            elapsed = time.monotonic() - t0

            self.assertFalse(res.emitted)
            self.assertEqual(res.reason, "latency_budget_exceeded")
            self.assertLess(elapsed, 0.35)

            # With a local meme that is excluded (only 1 meme in pool) + rate-limited/slow online,
            # auto mode degrades gracefully to local repeat without error.
            (empty_meme_dir / "greeting").mkdir()
            only_img = empty_meme_dir / "greeting" / "only.png"
            only_img.write_bytes(_make_png(320, 240))

            def _rate_limited(_url: str, _max_bytes: int, _timeout: float) -> bytes:
                raise OSError("HTTP 429 Too Many Requests")

            res_fallback = render_meme_ender(
                mood="greeting",
                host="markdown",
                source="auto",
                allow_online=True,
                meme_dirs=[empty_meme_dir],
                cache_dir=cache_dir,
                exclude_paths=[str(only_img)],
                http_get=_rate_limited,
                latency_budget_ms=200,
            )
            self.assertTrue(res_fallback.emitted)
            self.assertEqual(res_fallback.provider, "local")

    def test_classic_catalog_ttl_cache_avoids_repeat_fetches(self) -> None:
        imgflip_payload = json.dumps(
            {
                "success": True,
                "data": {
                    "memes": [
                        {"id": "101470", "name": "Ancient Aliens", "url": "https://i.imgflip.com/26am.jpg"},
                    ]
                },
            }
        ).encode("utf-8")
        memegen_payload = json.dumps(
            [
                {"id": "fine", "name": "This Is Fine", "blank": "https://api.memegen.link/images/fine.png"},
            ]
        ).encode("utf-8")

        calls = 0

        def _fake_get(url: str, _max_bytes: int, _timeout: float) -> bytes:
            nonlocal calls
            calls += 1
            if "imgflip" in url:
                return imgflip_payload
            return memegen_payload

        with tempfile.TemporaryDirectory() as tmp:
            cat_dir = Path(tmp) / "_catalog"
            first = search_classic(
                "broken",
                http_get=_fake_get,
                catalog_cache_dir=cat_dir,
                catalog_ttl_seconds=DEFAULT_CATALOG_TTL_SECONDS,
                gif_ratio=0.0,
            )
            self.assertGreaterEqual(len(first), 1)
            self.assertEqual(calls, 2)
            self.assertTrue((cat_dir / "imgflip_memes.json").is_file())
            self.assertTrue((cat_dir / "memegen_templates.json").is_file())

            # Second call within TTL hits disk cache with 0 network requests
            second = search_classic(
                "broken",
                http_get=_fake_get,
                catalog_cache_dir=cat_dir,
                catalog_ttl_seconds=DEFAULT_CATALOG_TTL_SECONDS,
                gif_ratio=0.0,
            )
            self.assertGreaterEqual(len(second), 1)
            self.assertEqual(calls, 2)

            # Even if TTL is expired and network fails, stale cache is used as fallback
            def _offline(_url: str, _max_bytes: int, _timeout: float) -> bytes:
                raise OSError("offline")

            stale_ok = search_classic(
                "broken",
                http_get=_offline,
                catalog_cache_dir=cat_dir,
                catalog_ttl_seconds=0,
            )
            self.assertGreaterEqual(len(stale_ok), 1)

    def test_fetch_sync_all_and_background_flags(self) -> None:
        args = build_parser().parse_args(["sync", "--all", "--count", "2", "--background"])
        self.assertTrue(args.all)
        self.assertTrue(args.background)
        self.assertEqual(args.count, 2)

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "memes"
            fake_img = dest / "greeting" / "a.png"
            fake_img.parent.mkdir(parents=True)
            fake_img.write_bytes(_make_png())

            called_moods: list[str] = []

            def _mock_fetch(mood: str, **_kwargs: object) -> tuple[MemeFile | None, str | None]:
                called_moods.append(mood)
                return None, "no_valid_image_from_classic"

            with patch("memefy_agent.fetch.fetch_remote_meme", side_effect=_mock_fetch):
                rc = fetch_main(["sync", "--all", "--count", "1", "--dest", str(dest)])
            self.assertEqual(rc, 0)
            self.assertNotIn("greeting", called_moods)
            self.assertIn("fixed", called_moods)


if __name__ == "__main__":
    unittest.main()
