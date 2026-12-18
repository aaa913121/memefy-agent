"""Tests for memefy-wrap transparent PTY proxy and image injection."""

from __future__ import annotations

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

from memefy_agent.wrap import (
    InlineImageStreamFilter,
    build_image_injection,
    build_parser,
    extract_image_path_from_text,
)


class WrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sample_png = ROOT / "assets" / "stickers" / "fix_passed.png"

    def test_extract_image_path_from_text_handles_ansi_and_missing(self) -> None:
        plain = f"Done!\n🖼 Image: fix_passed → {self.sample_png}\n"
        self.assertEqual(extract_image_path_from_text(plain), str(self.sample_png))

        colored = f"\x1b[36m🖼 Image:\x1b[0m fix_passed → \x1b[4m{self.sample_png}\x1b[0m\n"
        self.assertEqual(extract_image_path_from_text(colored), str(self.sample_png))

        wrapped = f"🖼 Image: ok\n    → {self.sample_png}\n"
        self.assertEqual(extract_image_path_from_text(wrapped), str(self.sample_png))

        full_path = str(self.sample_png)
        mid = len(full_path) // 2
        multiline_soft_wrapped = (
            f"  🖼 Image: [迷因圖：sample (fixed)] →\n"
            f"  {full_path[:mid]}\n"
            f"  {full_path[mid:]}\n"
        )
        self.assertEqual(
            extract_image_path_from_text(multiline_soft_wrapped), full_path
        )

        missing = "🖼 Image: nope → /tmp/definitely_missing_memefy_12345.png\n"
        self.assertIsNone(extract_image_path_from_text(missing))

    def test_extract_image_path_handles_variation_selector_and_wrapped_name(self) -> None:
        full_path = str(self.sample_png)
        mid = len(full_path) // 2
        text = (
            f"\x1b[38;2;255;255;0m🖼️Image:\x1b[0m [迷因圖：sample (greeting)] →\r\n"
            f"  {full_path[:mid]}\r\n"
            f"  {full_path[mid:]}\x1b[0m\r\n"
        )
        self.assertEqual(extract_image_path_from_text(text), full_path)

    def test_inline_stream_filter_replaces_in_place_and_preserves_ansi(self) -> None:
        full_path = str(self.sample_png)
        mid = len(full_path) // 2
        ansi_after = "\x1b[38;2;154;165;206;22mRemote control on for this session.\x1b[0m\r\n"
        payload = (
            "你好！有什麼我可以幫忙的嗎？\r\n\r\n"
            f"\x1b[36m🖼️Image:\x1b[0m [迷因圖：classic-greeting (greeting)] →\r\n"
            f"\x1b[4m{full_path[:mid]}\r\n"
            f"{full_path[mid:]}\x1b[0m\r\n"
            f"{ansi_after}"
        ).encode("utf-8")

        filt = InlineImageStreamFilter(renderer="iterm2", width_cells=18, height_cells=8)
        out = bytearray()
        # Feed in small 5-byte chunks to split across UTF-8 emoji bytes and ANSI codes.
        for i in range(0, len(payload), 5):
            out.extend(filt.feed(payload[i : i + 5], now=100.0))
        out.extend(filt.flush())

        rendered = out.decode("utf-8")
        self.assertIn("你好！有什麼我可以幫忙的嗎？", rendered)
        self.assertIn("\x1b]1337;File=", rendered)
        self.assertNotIn("Image:", rendered)
        self.assertNotIn(full_path, rendered)
        self.assertIn(ansi_after, rendered)
        self.assertLess(
            rendered.index("你好！有什麼我可以幫忙的嗎？"),
            rendered.index("\x1b]1337;File="),
        )
        self.assertLess(
            rendered.index("\x1b]1337;File="),
            rendered.index(ansi_after),
        )

    def test_inline_stream_filter_flushes_non_matching_emoji_text(self) -> None:
        filt = InlineImageStreamFilter(renderer="iterm2")
        msg = "🖼️ hello world, this is just regular text!\n".encode("utf-8")
        out = filt.feed(msg, now=10.0) + filt.flush()
        self.assertEqual(out, msg)

    def test_build_image_injection_overlay_and_inline(self) -> None:
        overlay = build_image_injection(
            self.sample_png,
            renderer="iterm2",
            mode="overlay",
            cols=80,
            width_cells=18,
            height_cells=8,
            row=2,
        )
        self.assertIsNotNone(overlay)
        assert overlay is not None
        text = overlay.decode("utf-8")
        self.assertTrue(text.startswith("\x1b7\x1b[2;61H\x1b]1337;File="))
        self.assertTrue(text.endswith("\x07\x1b8"))

        inline = build_image_injection(
            self.sample_png,
            renderer="iterm2",
            mode="inline",
            width_cells=18,
            height_cells=8,
        )
        self.assertIsNotNone(inline)
        assert inline is not None
        self.assertIn(b"\x1b]1337;File=", inline)
        self.assertNotIn(b"\x1b7", inline)

        ansi_overlay = build_image_injection(
            self.sample_png,
            renderer="ansi",
            mode="overlay",
            cols=60,
            width_cells=12,
            row=3,
        )
        self.assertIsNotNone(ansi_overlay)
        assert ansi_overlay is not None
        self.assertIn(b"\x1b7\x1b[3;47H", ansi_overlay)
        self.assertIn(b"\x1b8", ansi_overlay)

    def test_pty_proxy_passthrough_and_stream_injection(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "latest.json"

            basic = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.wrap",
                    "--renderer",
                    "iterm2",
                    "--state-file",
                    str(state_file),
                    "--",
                    sys.executable,
                    "-c",
                    "import sys; print('pty-ok'); sys.exit(0)",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("pty-ok", basic.stdout)

            injected = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.wrap",
                    "--renderer",
                    "iterm2",
                    "--mode",
                    "overlay",
                    "--state-file",
                    str(state_file),
                    "--",
                    sys.executable,
                    "-c",
                    f"print('🖼 Image: fix_passed → {self.sample_png}')",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("fix_passed", injected.stdout)
            self.assertIn("\x1b]1337;File=", injected.stdout)

            inline_clean = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.wrap",
                    "--renderer",
                    "iterm2",
                    "--mode",
                    "inline",
                    "--state-file",
                    str(state_file),
                    "--",
                    sys.executable,
                    "-c",
                    (
                        "import json, time; "
                        f"open({str(state_file)!r}, 'w').write(json.dumps({{'path': {str(self.sample_png)!r}, 'timestamp': time.time()}})); "
                        "time.sleep(0.05); "
                        "print('Reply done.'); "
                        f"print('🖼️Image: [迷因圖：fix_passed] → {self.sample_png}'); "
                        "print('\\x1b[38;2;154;165;206;22mRemote control on\\x1b[0m')"
                    ),
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("Reply done.", inline_clean.stdout)
            self.assertEqual(inline_clean.stdout.count("\x1b]1337;File="), 1)
            self.assertNotIn("Image:", inline_clean.stdout)
            self.assertNotIn(str(self.sample_png), inline_clean.stdout)
            self.assertIn("\x1b[38;2;154;165;206;22mRemote control on\x1b[0m", inline_clean.stdout)
            self.assertLess(
                inline_clean.stdout.index("Reply done."),
                inline_clean.stdout.index("\x1b]1337;File="),
            )
            self.assertLess(
                inline_clean.stdout.index("\x1b]1337;File="),
                inline_clean.stdout.index("Remote control on"),
            )

    def test_default_mode_is_inline_and_install_uninstall_idempotent(self) -> None:
        args = build_parser().parse_args(["agy"])
        self.assertEqual(args.mode, "inline")

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            zshrc = fake_home / ".zshrc"
            zshrc.write_text("export PATH=\"$HOME/.local/bin:$PATH\"\n", encoding="utf-8")
            env = {
                **os.environ,
                "HOME": str(fake_home),
                "ZDOTDIR": str(fake_home),
                "SHELL": "/bin/zsh",
            }
            install_sh = ROOT / "scripts" / "install.sh"
            uninstall_sh = ROOT / "scripts" / "uninstall.sh"

            # Default install leaves shell rc untouched (Issue 8 opt-in)
            subprocess.run(["bash", str(install_sh)], env=env, check=True, capture_output=True)
            self.assertNotIn("# >>> memefy-agent cli wrap >>>", zshrc.read_text(encoding="utf-8"))

            # Explicit --wrap-cli is idempotent
            subprocess.run(["bash", str(install_sh), "--wrap-cli"], env=env, check=True, capture_output=True)
            subprocess.run(["bash", str(install_sh), "--wrap-cli"], env=env, check=True, capture_output=True)

            for name in (
                "memefy-ender",
                "memefy-fetch",
                "memefy-watch",
                "memefy-hud",
                "memefy-wrap",
            ):
                self.assertTrue((fake_home / ".local" / "bin" / name).is_symlink())
            self.assertTrue((fake_home / ".agents" / "skills" / "memefy-agent").is_symlink())

            rc_text = zshrc.read_text(encoding="utf-8")
            self.assertEqual(rc_text.count("# >>> memefy-agent cli wrap >>>"), 1)
            self.assertIn("MEMEFY_WRAPPED=1 memefy-wrap -- agy", rc_text)

            subprocess.run(["bash", str(uninstall_sh)], env=env, check=True, capture_output=True)
            for name in (
                "memefy-ender",
                "memefy-fetch",
                "memefy-watch",
                "memefy-hud",
                "memefy-wrap",
            ):
                self.assertFalse((fake_home / ".local" / "bin" / name).exists())
            self.assertFalse((fake_home / ".agents" / "skills" / "memefy-agent").exists())

            cleaned_rc = zshrc.read_text(encoding="utf-8")
            self.assertNotIn("# >>> memefy-agent cli wrap >>>", cleaned_rc)
            self.assertIn('export PATH="$HOME/.local/bin:$PATH"', cleaned_rc)


if __name__ == "__main__":
    unittest.main()
