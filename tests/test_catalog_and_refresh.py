"""Tests for preloaded URL catalog, copyright attribution, optional pre-download, and background refresh."""

from __future__ import annotations

import io
import json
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
    BUILTIN_SCENARIOS,
    CatalogEntry,
    download_catalog_entries,
    find_cached_for_catalog_entry,
    load_preloaded_catalog,
    load_user_config,
    prune_cache,
    record_refresh_trigger,
    render_meme_ender,
    should_trigger_background_refresh,
    write_default_config,
)
from memefy_agent.fetch import main as fetch_main


def _make_png(width: int = 320, height: int = 240) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + ihdr
        + b"\x00\x00\x00\x00"
    )


class CatalogAndRefreshTests(unittest.TestCase):
    def test_builtin_catalog_has_200_plus_verified_entries_across_all_scenarios(self) -> None:
        entries = load_preloaded_catalog()
        self.assertGreaterEqual(len(entries), 200)
        covered_moods = {m for e in entries for m in e.moods}
        for scenario_name in BUILTIN_SCENARIOS:
            self.assertIn(scenario_name, covered_moods)
        for entry in entries[:25]:
            self.assertTrue(entry.url.startswith("https://"))
            self.assertTrue(bool(entry.title))
            self.assertTrue(bool(entry.source_name))
            self.assertTrue(bool(entry.attribution))
            self.assertTrue(bool(entry.license_note))

    def test_ender_emits_catalog_url_with_visible_attribution_on_markdown_and_orca(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            empty_memes = tmp_path / "memes"
            empty_memes.mkdir()
            cache_dir = tmp_path / "cache"
            scratch_dir = tmp_path / "scratch"
            scratch_dir.mkdir()
            history_file = tmp_path / "history.json"

            # Markdown host: emits remote catalog URL + visible source attribution footer
            md_res = render_meme_ender(
                mood="fixed",
                host="markdown",
                source="auto",
                allow_online=False,
                meme_dirs=[empty_memes],
                cache_dir=cache_dir,
                history_file=history_file,
                use_history=True,
                auto_refresh=False,
                seed=42,
            )
            self.assertTrue(md_res.emitted)
            self.assertEqual(md_res.provider, "catalog-url")
            assert md_res.meme_path is not None and md_res.directive is not None
            self.assertTrue(md_res.meme_path.startswith("https://"))
            self.assertIn("![", md_res.directive)
            self.assertIn("<sub>", md_res.directive)
            self.assertIn("Source:", md_res.directive)
            self.assertIsNotNone(md_res.attribution)
            self.assertIsNotNone(md_res.attribution_text)

            # Orca host: embeds HTTPS URL directly in HTML card + attribution footer, no copyfile
            orca_res = render_meme_ender(
                mood="broken",
                host="orca",
                source="auto",
                allow_online=False,
                meme_dirs=[empty_memes],
                cache_dir=cache_dir,
                scratch_dir=scratch_dir,
                history_file=history_file,
                use_history=True,
                auto_refresh=False,
                seed=7,
            )
            self.assertTrue(orca_res.emitted)
            self.assertEqual(orca_res.provider, "catalog-url")
            self.assertIsNone(orca_res.copied_image)
            assert orca_res.html_file is not None
            html_content = Path(orca_res.html_file).read_text(encoding="utf-8")
            self.assertIn("https://", html_content)
            self.assertIn('class="memefy-attr"', html_content)
            self.assertIn("Source:", html_content)

    def test_optional_preload_download_serves_local_catalog_cache_with_attribution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            empty_memes = tmp_path / "memes"
            empty_memes.mkdir()
            cache_dir = tmp_path / "cache"
            catalog_file = tmp_path / "catalog.json"

            entry = CatalogEntry(
                id="imgflip-55311130",
                title="This Is Fine",
                url="https://i.imgflip.com/wxica.jpg",
                moods=("broken",),
                provider="imgflip",
                source_name="Imgflip",
                source_url="https://imgflip.com/memetemplate/55311130",
                attribution="Source: Imgflip — This Is Fine",
                license_note="Public meme template via Imgflip API.",
                popularity_rank=1,
            )
            catalog_file.write_text(
                json.dumps({"schema_version": 1, "entries": [entry.to_dict()]}),
                encoding="utf-8",
            )

            png_bytes = _make_png(400, 300)

            def _mock_http(url: str, _max_bytes: int, _timeout: float) -> bytes:
                self.assertEqual(url, entry.url)
                return png_bytes

            summary = download_catalog_entries(
                [entry],
                cache_dir,
                moods=["broken"],
                count_per_mood=1,
                http_get=_mock_http,
            )
            self.assertEqual(summary["saved_count"], 1)
            cached = find_cached_for_catalog_entry(entry, cache_dir)
            self.assertIsNotNone(cached)

            res = render_meme_ender(
                mood="broken",
                host="markdown",
                source="auto",
                allow_online=False,
                meme_dirs=[empty_memes],
                cache_dir=cache_dir,
                catalog_file=catalog_file,
                auto_refresh=False,
            )
            self.assertTrue(res.emitted)
            self.assertEqual(res.provider, "cache")
            assert res.directive is not None
            self.assertIn("Source: Imgflip", res.directive)
            self.assertIn("https://imgflip.com/memetemplate/55311130", res.directive)

    def test_background_refresh_policy_and_ender_trigger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            history_file = tmp_path / "history.json"
            empty_memes = tmp_path / "memes"
            empty_memes.mkdir()
            cache_dir = tmp_path / "cache"

            # 1. Never refreshed -> triggers interval_elapsed
            t0 = 1_700_000_000.0
            should, reason = should_trigger_background_refresh(
                "fixed",
                remaining_unused=10,
                interval_hours=24.0,
                low_pool_threshold=2,
                history_file=history_file,
                now=t0,
            )
            self.assertTrue(should)
            self.assertEqual(reason, "interval_elapsed")
            record_refresh_trigger("fixed", history_file=history_file, now=t0)

            # 2. Immediately after -> debounced
            should_debounced, reason_debounced = should_trigger_background_refresh(
                "fixed",
                remaining_unused=0,
                interval_hours=24.0,
                low_pool_threshold=2,
                history_file=history_file,
                now=t0 + 10.0,
            )
            self.assertFalse(should_debounced)
            self.assertEqual(reason_debounced, "debounced")

            # 3. 2 hours later with low pool -> triggers pool_low
            should_low, reason_low = should_trigger_background_refresh(
                "fixed",
                remaining_unused=1,
                interval_hours=24.0,
                low_pool_threshold=2,
                history_file=history_file,
                now=t0 + 7200.0,
            )
            self.assertTrue(should_low)
            self.assertEqual(reason_low, "pool_low")

            # 4. render_meme_ender with pure offline mode (source="local", allow_online=False)
            # must NOT trigger background refresh
            calls: list[tuple[str, int, Path, float]] = []

            def _runner(mood: str, count: int, dest: Path, max_mb: float) -> None:
                calls.append((mood, count, dest, max_mb))

            (empty_memes / "fixed").mkdir()
            (empty_memes / "fixed" / "local.png").write_bytes(_make_png(320, 240))

            offline_res = render_meme_ender(
                mood="fixed",
                host="markdown",
                source="local",
                allow_online=False,
                meme_dirs=[empty_memes],
                cache_dir=cache_dir,
                history_file=history_file,
                refresh_runner=_runner,
            )
            self.assertTrue(offline_res.emitted)
            self.assertFalse(offline_res.background_refresh_triggered)
            self.assertEqual(calls, [])

            # 5. Hard-stop must NOT trigger background refresh even when allow_online=True
            hard_res = render_meme_ender(
                mood="fixed",
                host="markdown",
                source="auto",
                allow_online=True,
                meme_dirs=[empty_memes],
                cache_dir=cache_dir,
                history_file=history_file,
                hard_stop=True,
                refresh_runner=_runner,
            )
            self.assertFalse(hard_res.emitted)
            self.assertFalse(hard_res.background_refresh_triggered)
            self.assertEqual(calls, [])

            # 6. Online-capable auto mode triggers background refresh once
            online_res = render_meme_ender(
                mood="chat",
                host="markdown",
                source="auto",
                allow_online=True,
                meme_dirs=[empty_memes],
                cache_dir=cache_dir,
                history_file=history_file,
                refresh_runner=_runner,
            )
            self.assertTrue(online_res.emitted)
            self.assertTrue(online_res.background_refresh_triggered)
            self.assertEqual(online_res.background_refresh_reason, "interval_elapsed")
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][0], "chat")

    def test_config_roundtrip_and_prune_removes_meta_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "config.toml"
            write_default_config(cfg_path)
            cfg = load_user_config(cfg_path)
            self.assertTrue(cfg.preload_catalog)
            self.assertFalse(cfg.preload_download)
            self.assertTrue(cfg.show_attribution)
            self.assertTrue(cfg.auto_refresh)
            self.assertEqual(cfg.refresh_interval_hours, 24.0)
            self.assertEqual(cfg.refresh_count, 2)

            cache_dir = tmp_path / "cache"
            (cache_dir / "classic" / "fixed").mkdir(parents=True)
            old_img = cache_dir / "classic" / "fixed" / "old.png"
            old_meta = Path(f"{old_img}.meta.json")
            old_img.write_bytes(_make_png(100, 100))
            old_meta.write_text("{}", encoding="utf-8")

            # Set mtime far in the past
            res = prune_cache(cache_dir, ttl_days=1, now_ts=time.time() + 10 * 86400)
            self.assertEqual(res["removed_files"], 1)
            self.assertFalse(old_img.exists())
            self.assertFalse(old_meta.exists())

    def test_fetch_preload_status_and_sync_refresh_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cache_dir = tmp_path / "cache"

            buf = io.StringIO()
            with patch("sys.stdout", buf):
                rc = fetch_main(["preload", "--status", "--dest", str(cache_dir)])
            self.assertEqual(rc, 0)
            status_payload = json.loads(buf.getvalue())
            self.assertGreaterEqual(status_payload["total_entries"], 200)
            self.assertEqual(status_payload["downloaded_count"], 0)

            # Test sync --refresh fetches additional memes beyond existing count
            (cache_dir / "classic" / "fixed").mkdir(parents=True)
            existing_img = cache_dir / "classic" / "fixed" / "existing.png"
            existing_img.write_bytes(_make_png(200, 200))

            new_png = _make_png(300, 200)
            new_meme = type(
                "FakeMeme",
                (),
                {"path": str(cache_dir / "classic" / "fixed" / "new_one.png")},
            )()

            with patch("memefy_agent.fetch.fetch_remote_meme", return_value=(new_meme, "classic")) as mock_fetch:
                buf2 = io.StringIO()
                with patch("sys.stdout", buf2):
                    rc2 = fetch_main(
                        ["sync", "--mood", "fixed", "--count", "1", "--refresh", "--dest", str(cache_dir)]
                    )
                self.assertEqual(rc2, 0)
                mock_fetch.assert_called_once()
                sync_payload = json.loads(buf2.getvalue())
                self.assertEqual(sync_payload["saved_count"], 1)
                self.assertIsNotNone(sync_payload["pruned"])


if __name__ == "__main__":
    unittest.main()
