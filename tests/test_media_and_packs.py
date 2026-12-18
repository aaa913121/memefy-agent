"""Automated tests for v0.3 original assets, terminal fallback, and BYO local packs."""

from __future__ import annotations

import base64
from datetime import date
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

from memefy_agent import (
    detect_terminal_profile,
    load_asset_manifest,
    load_local_pack,
    render_media_preview,
)
from memefy_agent.media import (
    PNG_MAGIC,
    detect_terminal_image_tools,
    render_ansi_halfblock,
    render_external_tool,
    render_unicode_blocks,
    render_unicode_braille,
)


class OriginalAssetsAndMediaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest_path = ROOT / "assets" / "manifest.json"
        self.assets = load_asset_manifest(self.manifest_path)

    def test_manifest_assets_exist_and_have_valid_metadata(self) -> None:
        self.assertEqual(len(self.assets), 5)
        for asset in self.assets:
            png_path = Path(asset.resolved_path)
            self.assertTrue(png_path.exists(), msg=f"Missing PNG: {png_path}")
            data = png_path.read_bytes()
            self.assertTrue(data.startswith(PNG_MAGIC))
            self.assertEqual(asset.width, 128)
            self.assertEqual(asset.height, 128)
            self.assertTrue(asset.source)
            self.assertTrue(asset.license)
            self.assertTrue(asset.alt)
            self.assertTrue(asset.kaomoji_fallback)
            self.assertTrue(asset.approved)

    def test_images_disabled_by_default_zero_escape_codes(self) -> None:
        for env_name in ("iterm2", "kitty", "plain_cli", "conclave_board"):
            profile = detect_terminal_profile(env_override=env_name)
            res = render_media_preview(
                scenario="fix_passed",
                raw_message="回歸測試 8/8 通過。",
                profile=profile,
                assets=self.assets,
                commentary="央行可以鬆口氣了。",
                enabled=True,
                images_enabled=False,
                emit_protocol=True,
            )
            self.assertEqual(res.render_mode, "text_only")
            self.assertEqual(res.fallback_reason, "images_disabled")
            self.assertIsNone(res.protocol_payload)
            self.assertFalse(res.contains_escape_codes)
            self.assertNotIn("\x1b", res.display_text)

    def test_narrow_screen_preserves_copyable_command(self) -> None:
        profile = detect_terminal_profile(env_override="narrow_cli", columns_override=40)
        cmd = "pytest -q tests/test_save.py --maxfail=1"
        res = render_media_preview(
            scenario="fix_passed",
            raw_message=cmd,
            profile=profile,
            assets=self.assets,
            commentary="過了。",
            enabled=True,
            images_enabled=True,
            emit_protocol=True,
        )
        self.assertEqual(res.render_mode, "short_text")
        self.assertEqual(res.fallback_reason, "narrow_screen_short_text")
        self.assertIn(cmd, res.display_text)
        self.assertFalse(res.contains_escape_codes)
        self.assertNotIn("\x1b", res.display_text)

    def test_ssh_and_tmux_force_plain_text_even_with_iterm_or_kitty_env(self) -> None:
        ssh_prof = detect_terminal_profile(
            environ={
                "SSH_CONNECTION": "10.0.0.1 50000 10.0.0.2 22",
                "TERM_PROGRAM": "iTerm.app",
                "COLUMNS": "120",
            }
        )
        tmux_prof = detect_terminal_profile(
            environ={
                "TMUX": "/tmp/tmux-501/default,123,0",
                "KITTY_WINDOW_ID": "1",
                "COLUMNS": "120",
            }
        )
        for prof in (ssh_prof, tmux_prof):
            self.assertFalse(prof.supports_iterm2)
            self.assertFalse(prof.supports_kitty)
            res = render_media_preview(
                scenario="fix_passed",
                raw_message="部署檢查通過。",
                profile=prof,
                assets=self.assets,
                enabled=True,
                images_enabled=True,
                emit_protocol=True,
            )
            self.assertEqual(res.render_mode, "text_only")
            self.assertEqual(res.fallback_reason, "ssh_or_tmux_default_plain_text")
            self.assertIsNone(res.protocol_payload)
            self.assertFalse(res.contains_escape_codes)

    def test_plain_unsupported_terminal_degrades_to_kaomoji(self) -> None:
        profile = detect_terminal_profile(env_override="plain_cli", columns_override=100)
        res = render_media_preview(
            scenario="fix_passed",
            raw_message="單元測試 12/12 通過。",
            profile=profile,
            assets=self.assets,
            enabled=True,
            images_enabled=True,
            emit_protocol=True,
        )
        self.assertEqual(res.render_mode, "kaomoji")
        self.assertEqual(res.fallback_reason, "unsupported_terminal_kaomoji")
        self.assertIn("(￣^￣)ゞ", res.display_text)
        self.assertFalse(res.contains_escape_codes)

    def test_local_iterm2_and_kitty_protocol_modes(self) -> None:
        iterm_prof = detect_terminal_profile(env_override="iterm2", columns_override=120)
        ready_res = render_media_preview(
            scenario="fix_passed",
            raw_message="回歸測試通過。",
            profile=iterm_prof,
            assets=self.assets,
            enabled=True,
            images_enabled=True,
            emit_protocol=False,
        )
        self.assertEqual(ready_res.render_mode, "protocol_ready")
        self.assertFalse(ready_res.contains_escape_codes)
        self.assertIsNone(ready_res.protocol_payload)

        iterm_proto = render_media_preview(
            scenario="fix_passed",
            raw_message="回歸測試通過。",
            profile=iterm_prof,
            assets=self.assets,
            enabled=True,
            images_enabled=True,
            emit_protocol=True,
        )
        self.assertEqual(iterm_proto.render_mode, "iterm2_preview")
        self.assertTrue(iterm_proto.contains_escape_codes)
        assert iterm_proto.protocol_payload is not None
        self.assertTrue(iterm_proto.protocol_payload.startswith("\x1b]1337;File="))
        self.assertTrue(iterm_proto.protocol_payload.endswith("\x07"))
        b64_payload = iterm_proto.protocol_payload.split(":", 1)[1][:-1]
        self.assertTrue(base64.b64decode(b64_payload).startswith(PNG_MAGIC))

        kitty_prof = detect_terminal_profile(env_override="kitty", columns_override=120)
        kitty_proto = render_media_preview(
            scenario="test_failed",
            raw_message="重現失敗。",
            profile=kitty_prof,
            assets=self.assets,
            enabled=True,
            images_enabled=True,
            emit_protocol=True,
        )
        self.assertEqual(kitty_proto.render_mode, "kitty_preview")
        self.assertTrue(kitty_proto.contains_escape_codes)
        assert kitty_proto.protocol_payload is not None
        self.assertTrue(kitty_proto.protocol_payload.startswith("\x1b_Ga=T,f=100,t=d,"))
        self.assertTrue(kitty_proto.protocol_payload.endswith("\x1b\\"))

    def test_missing_asset_file_degrades_without_download_or_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            manifest = tmp_dir / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "assets": [
                            {
                                "id": "missing_sticker",
                                "file": "stickers/not_there.png",
                                "source": "original:test",
                                "license": "MIT",
                                "alt": "[圖片：缺失測試替代文字]",
                                "kaomoji_fallback": "(・_・)",
                                "scenarios": ["fix_passed"],
                                "approved": True,
                                "width": 128,
                                "height": 128,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            assets = load_asset_manifest(manifest)
            profile = detect_terminal_profile(env_override="iterm2", columns_override=120)
            res = render_media_preview(
                scenario="fix_passed",
                raw_message="編譯完成。",
                profile=profile,
                assets=assets,
                enabled=True,
                images_enabled=True,
                emit_protocol=True,
            )
            self.assertEqual(res.fallback_reason, "asset_missing")
            self.assertEqual(res.render_mode, "kaomoji")
            self.assertIn("(・_・)", res.display_text)
            self.assertFalse(res.contains_escape_codes)
            self.assertIsNone(res.protocol_payload)

    def test_conclave_board_preserves_protocol_and_alt_text(self) -> None:
        profile = detect_terminal_profile(env_override="conclave_board", columns_override=100)
        msg = "@backend-lead [blocked] 第三方沙盒 API 回傳 503。"
        res = render_media_preview(
            scenario="blocked",
            raw_message=msg,
            profile=profile,
            assets=self.assets,
            commentary="外部服務恢復前先記錄阻塞點。",
            enabled=True,
            images_enabled=True,
            emit_protocol=True,
        )
        self.assertEqual(res.render_mode, "alt_text")
        self.assertEqual(res.fallback_reason, "conclave_alt_text")
        self.assertTrue(res.display_text.startswith(msg))
        self.assertIsNotNone(res.alt_text)
        self.assertIsNotNone(res.markdown_snippet)
        self.assertFalse(res.contains_escape_codes)

    def test_hard_stop_suppresses_media_and_commentary(self) -> None:
        profile = detect_terminal_profile(env_override="iterm2", columns_override=120)
        res = render_media_preview(
            scenario="fix_passed",
            raw_message="偵測到外洩憑證 API_KEY，尚未取得發布權限。",
            profile=profile,
            assets=self.assets,
            commentary="這句不該出現",
            enabled=True,
            images_enabled=True,
            emit_protocol=True,
        )
        self.assertEqual(res.render_mode, "text_only")
        self.assertEqual(res.fallback_reason, "hard_stop")
        self.assertIsNone(res.commentary)
        self.assertIsNone(res.protocol_payload)
        self.assertFalse(res.contains_escape_codes)


class LocalPackLoaderTests(unittest.TestCase):
    def test_local_pack_filters_unapproved_expired_unsafe_and_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pack_path = tmp_dir / "trending-memes.json"
            pack_path.write_text(
                json.dumps(
                    {
                        "pack_id": "byo-test",
                        "curated_by": "local-user",
                        "updated_at": "2026-12-18",
                        "max_bytes": 1048576,
                        "entries": [
                            {
                                "id": "ok-1",
                                "scenario": "fix_passed",
                                "text": "終於把這顆 bug 送去退休了。",
                                "source": "byo:grok-bot",
                                "collected_at": "2026-12-10",
                                "ttl_days": 30,
                                "approved": True,
                            },
                            {
                                "id": "unapproved-2",
                                "scenario": "fix_passed",
                                "text": "尚未人工核准的項目。",
                                "source": "byo:meta-muse",
                                "collected_at": "2026-12-10",
                                "ttl_days": 30,
                                "approved": False,
                            },
                            {
                                "id": "expired-3",
                                "scenario": "fix_passed",
                                "text": "已過期三十天前的舊梗。",
                                "source": "byo:grok-bot",
                                "collected_at": "2026-10-01",
                                "ttl_days": 30,
                                "approved": True,
                            },
                            {
                                "id": "mention-4",
                                "scenario": "blocked",
                                "text": "快叫 @pm 來救火",
                                "source": "byo:grok-bot",
                                "collected_at": "2026-12-10",
                                "ttl_days": 30,
                                "approved": True,
                            },
                            {
                                "id": "remote-url-5",
                                "scenario": "fix_passed",
                                "text": "遠端圖片路徑應被拒絕。",
                                "source": "byo:meta-muse",
                                "collected_at": "2026-12-10",
                                "ttl_days": 30,
                                "approved": True,
                                "asset_path": "https://example.com/meme.png",
                            },
                            {
                                "id": "traversal-6",
                                "scenario": "fix_passed",
                                "text": "目錄穿越應被拒絕。",
                                "source": "byo:meta-muse",
                                "collected_at": "2026-12-10",
                                "ttl_days": 30,
                                "approved": True,
                                "asset_path": "../secret.png",
                            },
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            res = load_local_pack(pack_path, today=date(2026, 12, 18))
            self.assertIsNone(res.warning)
            self.assertEqual(len(res.entries), 1)
            self.assertEqual(res.entries[0].id, "ok-1")
            self.assertEqual(res.skipped_count, 5)

            oversized = load_local_pack(pack_path, max_bytes=100)
            self.assertEqual(len(oversized.entries), 0)
            self.assertIsNotNone(oversized.warning)

            missing = load_local_pack(tmp_dir / "missing.json")
            self.assertEqual(len(missing.entries), 0)
            self.assertIsNotNone(missing.warning)


class PreviewCliTests(unittest.TestCase):
    def _run_preview(self, args: list[str]) -> subprocess.CompletedProcess:
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        return subprocess.run(
            [sys.executable, "-m", "memefy_agent.preview", *args],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )

    def test_preview_cli_formats_and_fallback_envs(self) -> None:
        ssh_text = self._run_preview(
            ["--scenario", "fix_passed", "--env", "ssh", "--images", "--format", "text"]
        )
        self.assertIn("8/8", ssh_text.stdout)
        self.assertNotIn("\x1b", ssh_text.stdout)

        md_out = self._run_preview(
            [
                "--scenario",
                "blocked",
                "--env",
                "conclave_board",
                "--images",
                "--format",
                "markdown",
            ]
        )
        self.assertIn("@backend-lead", md_out.stdout)
        self.assertIn("[blocked]", md_out.stdout)
        self.assertIn("![[圖片：", md_out.stdout)
        self.assertNotIn("\x1b", md_out.stdout)

        iterm_json = self._run_preview(
            [
                "--scenario",
                "fix_passed",
                "--env",
                "iterm2",
                "--images",
                "--emit-protocol",
                "--format",
                "json",
            ]
        )
        parsed = json.loads(iterm_json.stdout)
        self.assertEqual(parsed["render_mode"], "iterm2_preview")
        self.assertTrue(parsed["contains_escape_codes"])
        self.assertTrue(parsed["protocol_payload"].startswith("\x1b]1337;File="))


class TerminalImageRenderersTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sample_png = ROOT / "assets" / "stickers" / "fix_passed.png"

    def test_detect_terminal_image_tools_keys(self) -> None:
        tools = detect_terminal_image_tools()
        self.assertEqual(
            set(tools.keys()),
            {"chafa", "viu", "timg", "imgcat", "catimg"},
        )

    def test_unicode_blocks_and_braille_and_ansi_halfblock(self) -> None:
        blocks = render_unicode_blocks(self.sample_png, width=24)
        self.assertIsNotNone(blocks)
        assert blocks is not None
        self.assertIn("\n", blocks)
        self.assertNotIn("\x1b", blocks)

        braille = render_unicode_braille(self.sample_png, width=24)
        self.assertIsNotNone(braille)
        assert braille is not None
        self.assertIn("\n", braille)
        self.assertNotIn("\x1b", braille)
        self.assertTrue(any("\u2800" <= ch <= "\u28ff" for ch in braille))

        ansi = render_ansi_halfblock(self.sample_png, width=16)
        self.assertIsNotNone(ansi)
        assert ansi is not None
        self.assertIn("\x1b[38;2;", ansi)
        self.assertIn("▀", ansi)

    def test_missing_image_and_missing_external_tool_return_none(self) -> None:
        missing = ROOT / "assets" / "stickers" / "does_not_exist.png"
        self.assertIsNone(render_unicode_blocks(missing))
        self.assertIsNone(render_unicode_braille(missing))
        self.assertIsNone(render_ansi_halfblock(missing))
        self.assertIsNone(render_external_tool(self.sample_png, "nonexistent_tool"))
        self.assertIsNone(render_external_tool(missing, "viu"))


if __name__ == "__main__":
    unittest.main()
