"""Automated tests for zero-config meme library scanner and reply-ender CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memefy_agent import (
    default_meme_dirs,
    normalize_mood,
    pick_meme,
    render_meme_ender,
    scan_meme_dirs,
)
from memefy_agent.library import DEFAULT_MAX_IMAGE_BYTES

PNG_SAMPLE = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
GIF_SAMPLE = b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"
JPG_SAMPLE = b"\xff\xd8\xff\xe0" + b"a" * 32


def _make_sample_meme_dir(base: Path) -> Path:
    for folder, name, raw in (
        ("fixed", "victory-shiba.png", PNG_SAMPLE),
        ("broken", "this-is-fine.gif", GIF_SAMPLE),
        ("waiting", "skeleton-desk.jpg", JPG_SAMPLE),
    ):
        sub = base / folder
        sub.mkdir(parents=True, exist_ok=True)
        (sub / name).write_bytes(raw)
    return base


class MemeLibraryTests(unittest.TestCase):
    def test_scan_sample_dir_and_size_limits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            meme_root = _make_sample_meme_dir(Path(tmp))
            memes = scan_meme_dirs([meme_root])
            self.assertEqual(len(memes), 3)
            for meme in memes:
                self.assertGreater(meme.size_bytes, 0)
                self.assertLessEqual(meme.size_bytes, DEFAULT_MAX_IMAGE_BYTES)
            for mood in ("fixed", "broken", "waiting"):
                self.assertIsNotNone(pick_meme(memes, mood))

    def test_aliases_custom_folders_filename_tags_and_priority(self) -> None:
        self.assertEqual(normalize_mood("fix_passed"), "fixed")
        self.assertEqual(normalize_mood("done"), "fixed")
        self.assertEqual(normalize_mood("blocked"), "waiting")
        self.assertEqual(normalize_mood("celebrate"), "celebrate")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            user_dir = tmp_path / "user_memes"
            custom_dir = user_dir / "celebrate"
            custom_dir.mkdir(parents=True)
            (custom_dir / "party-parrot.gif").write_bytes(GIF_SAMPLE)
            (user_dir / "broken-build.png").write_bytes(PNG_SAMPLE)
            fallback_dir = _make_sample_meme_dir(tmp_path / "fallback")

            with patch.dict(os.environ, {"MEMEFY_MEME_DIR": str(user_dir)}, clear=False):
                dirs = default_meme_dirs(repo_root=ROOT)
                self.assertEqual(dirs[0].resolve(), user_dir.resolve())

            memes = scan_meme_dirs([user_dir, fallback_dir])
            celebrate_pick = pick_meme(memes, "celebrate")
            self.assertIsNotNone(celebrate_pick)
            assert celebrate_pick is not None
            self.assertEqual(celebrate_pick.name, "party-parrot.gif")

            broken_pick = pick_meme(memes, "test_failed", seed=1)
            self.assertIsNotNone(broken_pick)
            assert broken_pick is not None
            self.assertIn("broken", broken_pick.tags)

    def test_exclude_paths_prevents_consecutive_repeat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixed_dir = Path(tmp) / "fixed"
            fixed_dir.mkdir()
            (fixed_dir / "meme-a.jpg").write_bytes(JPG_SAMPLE)
            (fixed_dir / "meme-b.jpg").write_bytes(JPG_SAMPLE + b"b")

            memes = scan_meme_dirs([Path(tmp)])
            first = pick_meme(memes, "fixed", seed=1)
            assert first is not None
            second = pick_meme(memes, "fixed", exclude_paths=[first.path], seed=1)
            assert second is not None
            self.assertNotEqual(first.path, second.path)

            none_left = pick_meme(
                memes, "fixed", exclude_paths=[first.path, second.path]
            )
            self.assertIsNone(none_left)


class MemeEnderTests(unittest.TestCase):
    def test_orca_ender_writes_valid_html_and_copies_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meme_root = _make_sample_meme_dir(tmp_path / "memes")
            scratch = tmp_path / "scratch"
            res = render_meme_ender(
                mood="fix_passed",
                host="orca",
                meme_dirs=[meme_root],
                scratch_dir=scratch,
                caption="測試全過",
                seed=7,
            )
            self.assertTrue(res.emitted)
            self.assertEqual(res.host, "orca")
            self.assertEqual(res.mood, "fixed")
            self.assertEqual(res.provider, "local")
            self.assertFalse(res.contains_escape_codes)
            assert res.directive is not None
            self.assertTrue(res.directive.startswith('::orca-visual{file="memefy-card-'))
            self.assertTrue(res.directive.endswith('.html"}'))

            assert res.html_file is not None and res.copied_image is not None
            html_path = Path(res.html_file)
            img_path = Path(res.copied_image)
            self.assertTrue(html_path.exists())
            self.assertTrue(img_path.exists())

            html_content = html_path.read_text(encoding="utf-8")
            self.assertLess(len(html_content.encode("utf-8")), 512 * 1024)
            self.assertIn(f'src="{img_path.name}"', html_content)
            self.assertNotIn("<script", html_content.lower())
            self.assertNotIn("cdn.", html_content.lower())
            self.assertNotIn("base64", html_content.lower())
            self.assertNotIn("100vh", html_content.lower())
            self.assertIn("測試全過", html_content)

    def test_markdown_and_ssh_terminal_and_missing_scratch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            meme_root = _make_sample_meme_dir(Path(tmp) / "memes")
            md_res = render_meme_ender(
                mood="broken",
                host="markdown",
                meme_dirs=[meme_root],
            )
            self.assertTrue(md_res.emitted)
            self.assertEqual(md_res.host, "markdown")
            assert md_res.directive is not None
            self.assertTrue(md_res.directive.startswith("!["))
            self.assertNotIn("file://", md_res.directive)
            assert md_res.meme_path is not None
            self.assertEqual(md_res.directive, f"![{md_res.alt}]({md_res.meme_path})")

            with patch.dict(
                os.environ,
                {"SSH_CONNECTION": "10.0.0.1 22 10.0.0.2 50000", "TERM_PROGRAM": "iTerm.app"},
                clear=False,
            ):
                term_res = render_meme_ender(
                    mood="waiting",
                    host="terminal",
                    meme_dirs=[meme_root],
                    emit_protocol=True,
                )
                self.assertTrue(term_res.emitted)
                self.assertFalse(term_res.contains_escape_codes)
                assert term_res.directive is not None
                self.assertNotIn("\x1b", term_res.directive)

            with patch.dict(os.environ, {"ORCA_CHAT_SCRATCH_DIR": ""}, clear=False):
                fallback_res = render_meme_ender(
                    mood="fixed",
                    host="orca",
                    meme_dirs=[meme_root],
                    scratch_dir=None,
                )
                self.assertTrue(fallback_res.emitted)
                self.assertEqual(fallback_res.host, "markdown")
                self.assertEqual(fallback_res.reason, "orca_scratch_unavailable")

    def test_hard_stop_emits_nothing_and_writes_no_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meme_root = _make_sample_meme_dir(tmp_path / "memes")
            scratch = tmp_path / "scratch"
            scratch.mkdir()
            for kwargs in (
                {"hard_stop": True, "message": "正常完成"},
                {"hard_stop": False, "message": "外洩 API_KEY，尚未取得發布權限"},
            ):
                res = render_meme_ender(
                    mood="fixed",
                    host="orca",
                    meme_dirs=[meme_root],
                    scratch_dir=scratch,
                    **kwargs,
                )
                self.assertFalse(res.emitted)
                self.assertEqual(res.reason, "hard_stop")
                self.assertIsNone(res.directive)
            self.assertEqual(list(scratch.iterdir()), [])

    def test_ender_cli_subprocess_directive_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meme_root = _make_sample_meme_dir(tmp_path / "memes")
            scratch = tmp_path / "scratch"
            scratch.mkdir()
            env = {
                **os.environ,
                "PYTHONPATH": str(SRC),
                "ORCA_CHAT_SCRATCH_DIR": str(scratch),
            }
            dir_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.ender",
                    "--mood",
                    "waiting",
                    "--host",
                    "orca",
                    "--meme-dir",
                    str(meme_root),
                    "--format",
                    "directive",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            line = dir_proc.stdout.strip()
            self.assertTrue(line.startswith('::orca-visual{file="memefy-card-'))

            json_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.ender",
                    "--mood",
                    "broken",
                    "--host",
                    "markdown",
                    "--meme-dir",
                    str(meme_root),
                    "--format",
                    "json",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(json_proc.stdout)
            self.assertTrue(data["emitted"])
            self.assertEqual(data["mood"], "broken")
            self.assertEqual(data["host"], "markdown")
            self.assertEqual(data["provider"], "local")

    def test_cross_directory_symlink_wrappers_without_pythonpath(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bin_dir = tmp_path / "bin"
            work_dir = tmp_path / "other_project"
            meme_root = _make_sample_meme_dir(tmp_path / "memes")
            scratch = tmp_path / "scratch"
            bin_dir.mkdir()
            work_dir.mkdir()
            scratch.mkdir()

            ender_link = bin_dir / "memefy-ender"
            fetch_link = bin_dir / "memefy-fetch"
            ender_link.symlink_to(ROOT / "skills" / "memefy-agent" / "scripts" / "memefy-ender")
            fetch_link.symlink_to(ROOT / "skills" / "memefy-agent" / "scripts" / "memefy-fetch")

            clean_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            clean_env["ORCA_CHAT_SCRATCH_DIR"] = str(scratch)

            ender_proc = subprocess.run(
                [
                    str(ender_link),
                    "--mood",
                    "fixed",
                    "--host",
                    "orca",
                    "--meme-dir",
                    str(meme_root),
                    "--format",
                    "json",
                ],
                cwd=str(work_dir),
                env=clean_env,
                capture_output=True,
                text=True,
                check=True,
            )
            ender_data = json.loads(ender_proc.stdout)
            self.assertTrue(ender_data["emitted"])
            self.assertEqual(ender_data["provider"], "local")

            img_src = tmp_path / "new_reaction.png"
            img_src.write_bytes(PNG_SAMPLE)
            fetch_dest = tmp_path / "user_memes"
            fetch_proc = subprocess.run(
                [
                    str(fetch_link),
                    "add",
                    str(img_src),
                    "--mood",
                    "waiting",
                    "--dest",
                    str(fetch_dest),
                ],
                cwd=str(work_dir),
                env=clean_env,
                capture_output=True,
                text=True,
                check=True,
            )
            fetch_data = json.loads(fetch_proc.stdout)
            self.assertTrue(fetch_data["ok"])
            self.assertTrue(Path(fetch_data["saved_path"]).exists())

    def test_auto_host_silently_disables_in_plain_terminal(self) -> None:
        from unittest.mock import patch
        from memefy_agent.ender import is_supported_image_host_env

        # Plain terminal without Orca / IDE / MEMEFY_WRAPPED / MEMEFY_HOST -> disabled.
        self.assertEqual(
            is_supported_image_host_env({"TERM_PROGRAM": "Apple_Terminal"}),
            (False, "unsupported_terminal"),
        )
        self.assertEqual(
            is_supported_image_host_env({"TERM_PROGRAM": "iTerm.app"}),
            (False, "unsupported_terminal"),
        )
        # Supported environments -> enabled.
        self.assertEqual(
            is_supported_image_host_env({"ORCA_CHAT_SCRATCH_DIR": "/tmp/orca"}),
            (True, "orca"),
        )
        self.assertEqual(
            is_supported_image_host_env({"MEMEFY_WRAPPED": "1"}),
            (True, "markdown"),
        )
        self.assertEqual(
            is_supported_image_host_env({"TERM_PROGRAM": "vscode"}),
            (True, "markdown"),
        )
        self.assertEqual(
            is_supported_image_host_env({"MEMEFY_ALLOW_PLAIN_TERMINAL": "1"}),
            (True, "markdown"),
        )

        with tempfile.TemporaryDirectory() as tmp:
            meme_root = _make_sample_meme_dir(Path(tmp) / "memes")
            with patch.dict(os.environ, {"TERM_PROGRAM": "Apple_Terminal"}, clear=True):
                res = render_meme_ender(
                    mood="fixed",
                    host="auto",
                    meme_dirs=[meme_root],
                    allow_online=False,
                )
                self.assertFalse(res.emitted)
                self.assertEqual(res.reason, "unsupported_terminal")
                self.assertIsNone(res.directive)

            with patch.dict(os.environ, {"MEMEFY_WRAPPED": "1"}, clear=True):
                res_wrapped = render_meme_ender(
                    mood="fixed",
                    host="auto",
                    meme_dirs=[meme_root],
                    allow_online=False,
                )
                self.assertTrue(res_wrapped.emitted)
                self.assertEqual(res_wrapped.host, "markdown")


if __name__ == "__main__":
    unittest.main()
