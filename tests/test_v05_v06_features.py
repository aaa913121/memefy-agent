"""Tests for Issues 4, 5, 7, 8, 9, 10, and 12 (config, rotation, moods, query import, sidecar, docs/CI)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memefy_agent import (
    BUILTIN_SCENARIOS,
    RemoteMeme,
    download_and_save_meme,
    import_memes,
    load_user_config,
    normalize_mood,
    parse_import_payload,
    pick_meme,
    read_meme_metadata,
    record_feedback,
    render_meme_ender,
    scan_meme_dirs,
    should_emit_for_frequency,
    write_default_config,
)


def _make_png(width: int = 320, height: int = 240, tag: int = 0) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    extra = f"tag-{tag}".encode("ascii")
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + ihdr
        + b"\x00\x00\x00\x00"
        + extra
    )


class V05V06FeaturesTests(unittest.TestCase):
    def test_user_config_and_frequency_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.toml"
            write_default_config(cfg_path)
            cfg = load_user_config(cfg_path)
            self.assertEqual(cfg.frequency, "notable")
            self.assertEqual(cfg.source, "auto")

            self.assertEqual(should_emit_for_frequency("fixed", "notable")[0], True)
            self.assertEqual(should_emit_for_frequency("merge_conflict", "notable")[0], True)
            ok_chat, reason_chat = should_emit_for_frequency("chat", "notable")
            self.assertFalse(ok_chat)
            self.assertEqual(reason_chat, "frequency_notable_skipped")

            self.assertTrue(should_emit_for_frequency("chat", "always")[0])

            ok_cool, reason_cool = should_emit_for_frequency(
                "fixed", "rare", last_emitted_ts=1000.0, now=1050.0, cooldown_sec=300
            )
            self.assertFalse(ok_cool)
            self.assertEqual(reason_cool, "frequency_rare_cooldown")

    def test_persistent_rotation_20_non_repeating_and_feedback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meme_dir = tmp_path / "memes" / "fixed"
            meme_dir.mkdir(parents=True)
            hist_file = tmp_path / "history.json"
            paths = []
            for i in range(20):
                p = meme_dir / f"m{i:02d}.png"
                p.write_bytes(_make_png(320, 240, tag=i))
                paths.append(str(p.resolve()))

            seen: list[str] = []
            for _ in range(20):
                res = render_meme_ender(
                    mood="fixed",
                    host="markdown",
                    meme_dirs=[tmp_path / "memes"],
                    history_file=hist_file,
                    use_history=True,
                )
                self.assertTrue(res.emitted)
                assert res.original_path is not None
                seen.append(res.original_path)

            self.assertEqual(len(set(seen)), 20)

            # Feedback deprioritizes disliked item
            memes = scan_meme_dirs([tmp_path / "memes"])
            target_pair = memes[:2]
            record_feedback(target_pair[0].path, "dislike", history_file=hist_file)
            picked = pick_meme(
                target_pair,
                "fixed",
                feedback_map={target_pair[0].path: "dislike"},
                seed=0,
            )
            self.assertIsNotNone(picked)
            assert picked is not None
            self.assertEqual(picked.path, target_pair[1].path)

    def test_fine_grained_engineering_moods(self) -> None:
        for mood in ("merge_conflict", "flaky_test", "shipped", "docs_done", "refactor_done"):
            self.assertIn(mood, BUILTIN_SCENARIOS)
            self.assertEqual(normalize_mood(mood), mood)
        self.assertEqual(normalize_mood("rebase"), "merge_conflict")
        self.assertEqual(normalize_mood("deploy"), "shipped")

    def test_curator_query_import_and_attribution_sidecar(self) -> None:
        payload = json.dumps(
            [
                {
                    "mood": "fixed",
                    "title": "Leonardo Cheers",
                    "query": "cheers",
                    "post_url": "https://knowyourmeme.com/memes/leonardo-dicaprio-laughing",
                    "source": "meta-muse",
                },
                {
                    "mood": "broken",
                    "url": "http://insecure.example.com/bad.png",
                    "title": "Insecure",
                },
            ]
        )
        items = parse_import_payload(payload)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].query, "cheers")
        self.assertEqual(
            items[0].post_url,
            "https://knowyourmeme.com/memes/leonardo-dicaprio-laughing",
        )

        img_bytes = _make_png(400, 300, tag=99)
        memegen_json = json.dumps(
            [{"id": "cheers", "name": "Cheers", "blank": "https://api.memegen.link/images/cheers.png"}]
        ).encode("utf-8")

        def _fake_http(url: str, _max_bytes: int, _timeout: float) -> bytes:
            if "get_memes" in url:
                return json.dumps({"success": True, "data": {"memes": []}}).encode("utf-8")
            if url.endswith("/templates"):
                return memegen_json
            return img_bytes

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "memes"
            with patch.dict(os.environ, {"KLIPY_API_KEY": "", "GIPHY_API_KEY": ""}, clear=False):
                summary = import_memes(items, dest, http_get=_fake_http)
            self.assertEqual(summary["saved_count"], 1)
            self.assertEqual(summary["skipped"], 1)
            self.assertEqual(summary["error_details"][0]["reason"], "unsafe_or_non_https_url")

            saved_path = Path(summary["saved"][0])
            meta = read_meme_metadata(saved_path)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertEqual(
                meta["post_url"],
                "https://knowyourmeme.com/memes/leonardo-dicaprio-laughing",
            )
            self.assertEqual(meta["provider"], "classic")

            # Verify ender JSON exposes attribution
            res = render_meme_ender(
                mood="fixed",
                host="markdown",
                meme_dirs=[dest],
            )
            self.assertTrue(res.emitted)
            self.assertIsNotNone(res.attribution)

            # Direct download_and_save_meme writes attribution sidecar
            remote = RemoteMeme(
                provider="giphy",
                url="https://media.giphy.com/test.png",
                title="Giphy Test",
                mood="fixed",
                source_label="giphy",
            )
            saved_g = download_and_save_meme(remote, dest, http_get=lambda _u, _m, _t: _make_png(200, 200, tag=7))
            self.assertIsNotNone(saved_g)
            assert saved_g is not None
            meta_g = read_meme_metadata(saved_g.path)
            self.assertIsNotNone(meta_g)
            assert meta_g is not None
            self.assertEqual(meta_g["attribution"], "Powered By GIPHY")

    def test_v05_v06_distribution_and_docs_files_exist(self) -> None:
        for rel in (
            "hosts/grok/PROMPT_ONLY.md",
            "docs/MCP_EVALUATION.md",
            "pyproject.toml",
            "README.en.md",
        ):
            self.assertTrue((ROOT / rel).is_file(), f"Missing {rel}")


if __name__ == "__main__":
    unittest.main()
