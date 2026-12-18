"""Offline unit tests for real meme providers, Muse/Grok importer, cache, and CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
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
    RemoteMeme,
    add_local_or_url_meme,
    detect_image_ext,
    import_memes,
    parse_giphy_response,
    parse_imgflip_response,
    parse_import_payload,
    parse_klipy_response,
    parse_meme_api_response,
    parse_memegen_response,
    prune_cache,
    render_meme_ender,
    search_classic,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"pngdata" * 4
JPG_BYTES = b"\xff\xd8\xff\xe0" + b"jpgdata" * 4
GIF_BYTES = b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"
WEBP_BYTES = b"RIFF\x18\x00\x00\x00WEBPVP8 " + b"\x00" * 16


class RealMemeSourcesTests(unittest.TestCase):
    def test_detect_image_ext_magic_bytes_and_rejects_html(self) -> None:
        self.assertEqual(detect_image_ext(PNG_BYTES), ".png")
        self.assertEqual(detect_image_ext(JPG_BYTES), ".jpg")
        self.assertEqual(detect_image_ext(GIF_BYTES), ".gif")
        self.assertEqual(detect_image_ext(WEBP_BYTES), ".webp")
        self.assertIsNone(detect_image_ext(b"<html><body>Blocked</body></html>"))
        self.assertIsNone(detect_image_ext(b"too short"))

    def test_parse_klipy_v1_and_v2_responses(self) -> None:
        v1_payload = {
            "result": True,
            "data": {
                "data": [
                    {
                        "title": "Success Celebration",
                        "file": {
                            "md": {
                                "gif": {
                                    "url": "https://static.klipy.com/ii/abc/celebrate.gif",
                                    "size": 120000,
                                }
                            }
                        },
                    }
                ]
            },
        }
        v2_payload = {
            "results": [
                {
                    "title": "Tenor Style Victory",
                    "media_formats": {
                        "gif": {
                            "url": "https://static.klipy.com/ii/def/victory.gif",
                            "size": 250000,
                        }
                    },
                }
            ]
        }
        r1 = parse_klipy_response(v1_payload, "fix_passed")
        r2 = parse_klipy_response(v2_payload, "fixed")
        self.assertEqual(len(r1), 1)
        self.assertEqual(r1[0].provider, "klipy")
        self.assertEqual(r1[0].mood, "fixed")
        self.assertEqual(len(r2), 1)
        self.assertEqual(r2[0].url, "https://static.klipy.com/ii/def/victory.gif")

    def test_parse_giphy_response_skips_ads_and_oversized(self) -> None:
        payload = {
            "data": [
                {
                    "type": "ad",
                    "is_ad": True,
                    "title": "Sponsored",
                    "images": {
                        "downsized_medium": {"url": "https://media.giphy.com/ad.gif", "size": "1000"}
                    },
                },
                {
                    "type": "gif",
                    "title": "Too Huge",
                    "images": {
                        "original": {"url": "https://media.giphy.com/huge.gif", "size": "99999999"}
                    },
                },
                {
                    "type": "gif",
                    "title": "This Is Fine",
                    "url": "https://giphy.com/gifs/this-is-fine",
                    "images": {
                        "downsized_medium": {
                            "url": "https://media.giphy.com/fine.gif",
                            "size": "450000",
                        }
                    },
                },
            ]
        }
        items = parse_giphy_response(payload, "broken")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "This Is Fine")
        self.assertEqual(items[0].url, "https://media.giphy.com/fine.gif")

    def test_parse_meme_api_filters_nsfw_and_spoiler(self) -> None:
        payload = {
            "memes": [
                {
                    "subreddit": "ProgrammerHumor",
                    "title": "NSFW item",
                    "url": "https://i.redd.it/nsfw.png",
                    "nsfw": True,
                    "spoiler": False,
                },
                {
                    "subreddit": "ProgrammerHumor",
                    "title": "Spoiler item",
                    "url": "https://i.redd.it/spoiler.png",
                    "nsfw": False,
                    "spoiler": True,
                },
                {
                    "subreddit": "ProgrammerHumor",
                    "title": "Works on my machine",
                    "url": "https://i.redd.it/clean.png",
                    "postLink": "https://redd.it/xyz123",
                    "nsfw": False,
                    "spoiler": False,
                },
            ]
        }
        items = parse_meme_api_response(payload, "fix_passed")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "Works on my machine")
        self.assertEqual(items[0].source_label, "r/ProgrammerHumor")

    def test_parse_import_payload_json_and_urls(self) -> None:
        muse_json = json.dumps(
            [
                {
                    "mood": "broken",
                    "url": "https://cdn.example.com/fine.gif",
                    "title": "This is fine",
                    "source": "meta-muse",
                },
                {
                    "mood": "fix_passed",
                    "url": "https://cdn.example.com/win.png",
                    "source": "grok-bot",
                },
            ]
        )
        json_items = parse_import_payload(muse_json)
        self.assertEqual(len(json_items), 2)
        self.assertEqual(json_items[0].source_label, "meta-muse")
        self.assertEqual(json_items[1].mood, "fixed")

        url_list = "# Muse picks\n\nhttps://cdn.example.com/one.gif\nhttps://cdn.example.com/two.jpg\n"
        txt_items = parse_import_payload(url_list, default_mood="waiting")
        self.assertEqual(len(txt_items), 2)
        self.assertTrue(all(item.mood == "waiting" for item in txt_items))

    def test_import_memes_and_add_local_dedup_and_rejects_bad_urls(self) -> None:
        def fake_get(url: str, max_bytes: int, timeout: float) -> bytes:
            if url == "https://cdn.example.com/a.gif":
                return GIF_BYTES
            if url == "https://cdn.example.com/dup.gif":
                return GIF_BYTES  # identical bytes -> dedups via SHA-256
            if url == "https://cdn.example.com/html.gif":
                return b"<!doctype html><html>captcha</html>"
            raise ValueError("unexpected url")

        items = [
            RemoteMeme(provider="meta-muse", url="https://cdn.example.com/a.gif", title="A", mood="broken"),
            RemoteMeme(provider="meta-muse", url="https://cdn.example.com/dup.gif", title="Dup", mood="broken"),
            RemoteMeme(provider="meta-muse", url="https://cdn.example.com/html.gif", title="Bad", mood="broken"),
            RemoteMeme(provider="meta-muse", url="http://insecure.example.com/x.gif", title="Insecure", mood="broken"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "memes"
            summary = import_memes(items, dest, http_get=fake_get)
            self.assertEqual(summary["saved_count"], 2)
            self.assertEqual(len(set(summary["saved"])), 1)
            self.assertEqual(summary["skipped"], 2)

            local_src = Path(tmp) / "local_win.png"
            local_src.write_bytes(PNG_BYTES)
            saved_local = add_local_or_url_meme(str(local_src), "fixed", dest)
            self.assertIsNotNone(saved_local)
            assert saved_local is not None
            self.assertTrue(Path(saved_local.path).exists())

    def test_prune_cache_ttl_and_max_mb(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            old_file = cache / "meme-api" / "fixed" / "old.png"
            mid_file = cache / "meme-api" / "fixed" / "mid.png"
            new_file = cache / "meme-api" / "fixed" / "new.png"
            old_file.parent.mkdir(parents=True)
            old_file.write_bytes(b"a" * 600_000)
            mid_file.write_bytes(b"b" * 600_000)
            new_file.write_bytes(b"c" * 600_000)

            now = 2_000_000_000.0
            os.utime(old_file, (now - 40 * 86400, now - 40 * 86400))
            os.utime(mid_file, (now - 5 * 86400, now - 5 * 86400))
            os.utime(new_file, (now - 1 * 86400, now - 1 * 86400))

            res = prune_cache(cache, ttl_days=30, max_mb=0.7, now_ts=now)
            self.assertEqual(res["removed_files"], 2)
            self.assertFalse(old_file.exists())
            self.assertFalse(mid_file.exists())
            self.assertTrue(new_file.exists())

    def test_ender_online_fallback_providers_and_hard_stop_zero_network(self) -> None:
        calls: list[str] = []

        def mock_http(url: str, max_bytes: int, timeout: float) -> bytes:
            calls.append(url)
            if "api.klipy.com" in url:
                return json.dumps(
                    {
                        "result": True,
                        "data": {
                            "data": [
                                {
                                    "title": "Shipped GIF",
                                    "file": {
                                        "md": {
                                            "gif": {
                                                "url": "https://static.klipy.com/ii/1/shipped.gif",
                                                "size": len(GIF_BYTES),
                                            }
                                        }
                                    },
                                }
                            ]
                        },
                    }
                ).encode("utf-8")
            if "api.imgflip.com" in url:
                return json.dumps(
                    {
                        "success": True,
                        "data": {
                            "memes": [
                                {
                                    "id": "505705955",
                                    "name": "Absolute Cinema",
                                    "url": "https://i.imgflip.com/8d317n.png",
                                }
                            ]
                        },
                    }
                ).encode("utf-8")
            if "api.memegen.link" in url:
                return json.dumps(
                    [
                        {
                            "id": "stonks",
                            "name": "Stonks",
                            "blank": "https://api.memegen.link/images/stonks.jpg",
                        }
                    ]
                ).encode("utf-8")
            if "meme-api.com" in url:
                return json.dumps(
                    {
                        "memes": [
                            {
                                "subreddit": "ProgrammerHumor",
                                "title": "Fix Meme",
                                "url": "https://i.redd.it/fix.png",
                                "nsfw": False,
                                "spoiler": False,
                            }
                        ]
                    }
                ).encode("utf-8")
            if url.endswith(".gif"):
                return GIF_BYTES
            if url.endswith(".png"):
                return PNG_BYTES
            if url.endswith(".jpg"):
                return JPG_BYTES
            raise ValueError(f"Unexpected URL: {url}")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            empty_local = tmp_path / "empty_local"
            empty_local.mkdir()
            cache = tmp_path / "cache"
            scratch = tmp_path / "scratch"
            scratch.mkdir()

            # 1. Hard-stop MUST make ZERO network calls even with allow_online=True
            hard_res = render_meme_ender(
                mood="fixed",
                host="orca",
                source="auto",
                allow_online=True,
                meme_dirs=[empty_local],
                cache_dir=cache,
                scratch_dir=scratch,
                message="外洩 API_KEY，尚未取得發布權限",
                http_get=mock_http,
            )
            self.assertFalse(hard_res.emitted)
            self.assertEqual(hard_res.reason, "hard_stop")
            self.assertEqual(calls, [])
            self.assertEqual(list(scratch.iterdir()), [])

            # 2. KLIPY key present -> auto provider picks klipy and renders Orca card
            with patch.dict(os.environ, {"KLIPY_API_KEY": "test-klipy-key"}, clear=False):
                klipy_res = render_meme_ender(
                    mood="fixed",
                    host="orca",
                    source="auto",
                    allow_online=True,
                    meme_dirs=[empty_local],
                    cache_dir=cache,
                    scratch_dir=scratch,
                    http_get=mock_http,
                )
            self.assertTrue(klipy_res.emitted)
            self.assertEqual(klipy_res.provider, "klipy")
            assert klipy_res.copied_image is not None and klipy_res.html_file is not None
            self.assertTrue(Path(klipy_res.copied_image).exists())
            self.assertTrue(Path(klipy_res.html_file).exists())

            # 3. No keys -> auto provider falls back to keyless classic
            with patch.dict(
                os.environ, {"KLIPY_API_KEY": "", "GIPHY_API_KEY": ""}, clear=False
            ):
                classic_res = render_meme_ender(
                    mood="fixed",
                    host="orca",
                    source="auto",
                    allow_online=True,
                    meme_dirs=[empty_local],
                    cache_dir=cache,
                    scratch_dir=scratch,
                    exclude_paths=[klipy_res.meme_path] if klipy_res.meme_path else (),
                    seed=1,
                    http_get=mock_http,
                )
            self.assertTrue(classic_res.emitted)
            self.assertEqual(classic_res.provider, "classic")

            # 4. Explicit meme-api still works when requested
            reddit_res = render_meme_ender(
                mood="fixed",
                host="orca",
                source="meme-api",
                meme_dirs=[empty_local],
                cache_dir=cache,
                scratch_dir=scratch,
                http_get=mock_http,
            )
            self.assertTrue(reddit_res.emitted)
            self.assertEqual(reddit_res.provider, "meme-api")

    def test_classic_parsers_query_and_partial_endpoint_resilience(self) -> None:
        imgflip_payload = {
            "data": {
                "memes": [
                    {
                        "id": "505705955",
                        "name": "Absolute Cinema",
                        "url": "https://i.imgflip.com/8d317n.png",
                    },
                    {
                        "id": "999999",
                        "name": "Unrelated Template",
                        "url": "https://i.imgflip.com/other.png",
                    },
                ]
            }
        }
        memegen_payload = [
            {
                "id": "fine",
                "name": "This is Fine",
                "blank": "https://api.memegen.link/images/fine.jpg",
            },
            {
                "id": "stonks",
                "name": "Stonks",
                "blank": "https://api.memegen.link/images/stonks.jpg",
            },
        ]
        self.assertEqual(
            [m.title for m in parse_imgflip_response(imgflip_payload, "fixed")],
            ["Absolute Cinema"],
        )
        self.assertEqual(
            [m.title for m in parse_imgflip_response(imgflip_payload, "broken", query="cinema")],
            ["Absolute Cinema"],
        )
        self.assertEqual(
            [m.title for m in parse_memegen_response(memegen_payload, "broken")],
            ["This is Fine"],
        )
        self.assertEqual(
            [m.title for m in parse_memegen_response(memegen_payload, "waiting", query="stonks")],
            ["Stonks"],
        )

        def flaky_http(url: str, max_bytes: int, timeout: float) -> bytes:
            if "api.imgflip.com" in url:
                raise OSError("imgflip down")
            return json.dumps(memegen_payload).encode("utf-8")

        items = search_classic("broken", seed=3, http_get=flaky_http)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "This is Fine")


class FetchCliTests(unittest.TestCase):
    def test_fetch_cli_add_import_and_prune(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dest = tmp_path / "user_memes"
            img_file = tmp_path / "reaction.png"
            img_file.write_bytes(PNG_BYTES)
            env = {**os.environ, "PYTHONPATH": str(SRC)}

            add_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.fetch",
                    "add",
                    str(img_file),
                    "--mood",
                    "fixed",
                    "--dest",
                    str(dest),
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            add_data = json.loads(add_proc.stdout)
            self.assertTrue(add_data["ok"])
            self.assertTrue(Path(add_data["saved_path"]).exists())

            bad_import = tmp_path / "muse.json"
            bad_import.write_text(
                json.dumps([{"mood": "broken", "url": "http://bad.example.com/a.gif"}]),
                encoding="utf-8",
            )
            imp_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.fetch",
                    "import",
                    str(bad_import),
                    "--dest",
                    str(dest),
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            imp_data = json.loads(imp_proc.stdout)
            self.assertEqual(imp_data["saved_count"], 0)
            self.assertEqual(imp_data["skipped"], 1)

            prune_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.fetch",
                    "prune",
                    "--cache-dir",
                    str(dest),
                    "--ttl-days",
                    "30",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            prune_data = json.loads(prune_proc.stdout)
            self.assertEqual(prune_data["removed_files"], 0)


class ClassicGifTierTests(unittest.TestCase):
    MEMEGEN = [
        {"id": "fine", "name": "This is Fine", "blank": "https://api.memegen.link/images/fine.jpg"},
    ]
    REACTION = {
        "memes": [
            {"url": "https://i.redd.it/aaa.gif", "title": "MRW tests pass", "subreddit": "reactiongifs", "nsfw": False},
            {"url": "https://i.redd.it/bbb.jpg", "title": "static", "subreddit": "reactiongifs", "nsfw": False},
            {"url": "https://i.redd.it/ccc.gif", "title": "nsfw", "subreddit": "reactiongifs", "nsfw": True},
        ]
    }

    def _http(self, calls: list[str]):
        def fake(url: str, max_bytes: int, timeout: float) -> bytes:
            calls.append(url)
            if "api.imgflip.com" in url:
                raise OSError("imgflip down")
            if "meme-api.com" in url:
                return json.dumps(self.REACTION).encode("utf-8")
            return json.dumps(self.MEMEGEN).encode("utf-8")
        return fake

    def test_gif_tier_puts_safe_gifs_first_with_static_fallback(self) -> None:
        calls: list[str] = []
        items = search_classic("broken", seed=1, http_get=self._http(calls), gif_ratio=1.0)
        self.assertTrue(any("meme-api.com/gimme/reactiongifs/" in u for u in calls))
        self.assertEqual([m.url for m in items], [
            "https://i.redd.it/aaa.gif",
            "https://api.memegen.link/images/fine.jpg",
        ])

    def test_gif_tier_disabled_by_ratio_zero_and_by_query(self) -> None:
        calls: list[str] = []
        items = search_classic("broken", seed=1, http_get=self._http(calls), gif_ratio=0.0)
        self.assertFalse(any("meme-api.com" in u for u in calls))
        self.assertEqual([m.title for m in items], ["This is Fine"])

        calls.clear()
        search_classic("broken", query="fine", seed=1, http_get=self._http(calls), gif_ratio=1.0)
        self.assertFalse(any("meme-api.com" in u for u in calls))

    def test_gif_tier_failure_degrades_to_static(self) -> None:
        def broken_gif(url: str, max_bytes: int, timeout: float) -> bytes:
            if "meme-api.com" in url:
                raise KeyError("unexpected")
            if "api.imgflip.com" in url:
                raise OSError("down")
            return json.dumps(self.MEMEGEN).encode("utf-8")

        items = search_classic("broken", seed=1, http_get=broken_gif, gif_ratio=1.0)
        self.assertEqual([m.title for m in items], ["This is Fine"])

    def test_classic_gif_ratio_env_parsing(self) -> None:
        from memefy_agent.sources import DEFAULT_CLASSIC_GIF_RATIO, classic_gif_ratio

        self.assertEqual(classic_gif_ratio({}), DEFAULT_CLASSIC_GIF_RATIO)
        self.assertEqual(classic_gif_ratio({"MEMEFY_CLASSIC_GIF_RATIO": "0"}), 0.0)
        self.assertEqual(classic_gif_ratio({"MEMEFY_CLASSIC_GIF_RATIO": "5"}), 1.0)
        self.assertEqual(classic_gif_ratio({"MEMEFY_CLASSIC_GIF_RATIO": "abc"}), DEFAULT_CLASSIC_GIF_RATIO)
        self.assertEqual(classic_gif_ratio({"MEMEFY_CLASSIC_GIF_RATIO": "nan"}), DEFAULT_CLASSIC_GIF_RATIO)


    def test_foreground_budget_path_skips_gif_tier(self) -> None:
        from memefy_agent import ender as ender_mod

        seen: dict[str, object] = {}

        def fake_fetch(*args, **kwargs):
            seen.update(kwargs)
            return None, "no_valid_image_from_classic"

        with patch.object(ender_mod, "fetch_remote_meme", fake_fetch):
            ender_mod._fetch_remote_within_budget(
                norm_mood="fixed",
                provider="classic",
                cache_dir=Path(tempfile.gettempdir()),
                exclude_paths=(),
                query=None,
                subreddit=None,
                seed=1,
                http_get=None,
                latency_budget_ms=500,
            )
        self.assertEqual(seen.get("gif_ratio"), 0.0)


if __name__ == "__main__":
    unittest.main()
