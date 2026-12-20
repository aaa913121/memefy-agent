"""Tests for memefy-wrap transparent PTY proxy and image injection."""

from __future__ import annotations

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

from memefy_agent.wrap import (
    InlineImageStreamFilter,
    TerminalScreen,
    _compensate_cuu_chunk,
    _effective_overlay_width,
    _write_all,
    build_image_injection,
    build_parser,
    build_screen_inline_replacement,
    extract_image_path_from_text,
)


class WrapTests(unittest.TestCase):
    def setUp(self) -> None:
        # Copy stickers to a short temp path: marker lines embed the full
        # path, so a long checkout path wraps them at the test terminal
        # widths and shifts rows / splits the extension, making results
        # depend on where the repo lives.
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.sample_png = tmp / "fix_passed.png"
        self.sample_png.write_bytes(
            (ROOT / "assets" / "stickers" / "fix_passed.png").read_bytes()
        )
        self.second_png = tmp / "test_failed.png"
        self.second_png.write_bytes(
            (ROOT / "assets" / "stickers" / "test_failed.png").read_bytes()
        )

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

    def test_inline_stream_filter_waits_for_slow_multiline_streaming(self) -> None:
        full_path = str(self.sample_png)
        mid = len(full_path) // 2
        filt = InlineImageStreamFilter(renderer="iterm2", width_cells=18, height_cells=8)
        chunk1 = "  🖼 Image: [迷因圖：classic-greeting (greeting)] →\r\n".encode("utf-8")
        chunk2 = f"  {full_path[:mid]}\r\n".encode("utf-8")
        chunk3 = f"  {full_path[mid:]}\r\n".encode("utf-8")

        out = bytearray()
        out.extend(filt.feed(chunk1, now=100.0))
        out.extend(filt.poll_flush(now=100.3))
        self.assertEqual(bytes(out), b"  ")
        self.assertTrue(filt.is_buffering)

        out.extend(filt.feed(chunk2, now=100.5))
        out.extend(filt.poll_flush(now=100.8))
        self.assertTrue(filt.is_buffering)

        out.extend(filt.feed(chunk3, now=101.0))
        self.assertFalse(filt.is_buffering)
        out.extend(filt.flush())

        rendered = out.decode("utf-8")
        self.assertIn("\x1b]1337;File=", rendered)
        self.assertNotIn("Image:", rendered)
        self.assertNotIn(full_path, rendered)

    def test_inline_stream_filter_flushes_non_image_emoji_after_prefix_timeout(self) -> None:
        filt = InlineImageStreamFilter(renderer="iterm2")
        msg = "🖼 hello".encode("utf-8")
        out = bytearray(filt.feed(msg, now=10.0))
        self.assertEqual(bytes(out), b"")
        self.assertTrue(filt.is_buffering)

        out.extend(filt.poll_flush(now=10.3))
        self.assertFalse(filt.is_buffering)
        self.assertEqual(bytes(out), msg)

    def test_inline_stream_filter_handles_csi_cursor_soft_wrap_and_large_ansi(self) -> None:
        full_path = str(self.sample_png)
        mid = len(full_path) // 2
        ansi_padding = "\x1b[38;2;120;130;140m" * 110
        payload = (
            f"  {ansi_padding}🖼 Image: [迷因圖：sample (fixed)] →"
            f"\x1b[1B\x1b[3G  {full_path[:mid]}"
            f"\x1b[1B\x1b[3G  {full_path[mid:]}\x1b[0m\r\n"
        ).encode("utf-8")
        self.assertGreater(len(payload), 1536)

        filt = InlineImageStreamFilter(renderer="iterm2", width_cells=18, height_cells=8)
        out = filt.feed(payload, now=50.0) + filt.flush()
        rendered = out.decode("utf-8")
        self.assertIn("\x1b]1337;File=", rendered)
        self.assertNotIn("Image:", rendered)
        self.assertNotIn(full_path, rendered)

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

            # Default install leaves shell rc untouched (opt-in --wrap-cli)
            subprocess.run(["bash", str(install_sh), "--offline"], env=env, check=True, capture_output=True)
            self.assertNotIn("# >>> memefy-agent cli wrap >>>", zshrc.read_text(encoding="utf-8"))

            # Explicit --wrap-cli writes wrapper idempotently with terminal-protocol guard
            subprocess.run(["bash", str(install_sh), "--offline", "--wrap-cli"], env=env, check=True, capture_output=True)
            subprocess.run(["bash", str(install_sh), "--offline", "--wrap-cli"], env=env, check=True, capture_output=True)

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

    def test_terminal_screen_replaces_ink_redraw_and_restores_prompt(self) -> None:
        full_path = str(self.sample_png)
        mid = len(full_path) // 2
        screen = TerminalScreen(rows=24, cols=80)

        # Simulate Ink streaming reply + wrapped image marker + prompt, followed by
        # cursor-up redraw updating "Thought for 4s" -> "Thought for 4s, 212 tokens".
        frame1 = (
            "• Thought for 4s\r\n"
            "  你好！有什麼需要我幫忙的嗎？\r\n"
            "\r\n"
            f"  \x1b[36m🖼️Image:\x1b[0m [迷因圖：sample (greeting)] →\r\n"
            f"  {full_path[:mid]}\r\n"
            f"  {full_path[mid:]}\r\n"
            "\r\n"
            "> \r\n"
            "\x1b[90m  ? for shortcuts\x1b[0m"
        ).encode("utf-8")
        frame2 = (
            "\x1b[?2026h"
            "\x1b[8A\r\x1b[2K• Thought for 4s, 212 tokens"
            "\x1b[7B\r\x1b[2C"
            "\x1b[?2026l"
        ).encode("utf-8")

        screen.feed(frame1)
        screen.feed(frame2)
        self.assertFalse(screen.in_sync_update)
        self.assertEqual(screen.cur_row, 7)
        self.assertEqual(screen.cur_col, 2)

        patch = build_screen_inline_replacement(
            screen, renderer="iterm2", width_cells=18, height_cells=8
        )
        self.assertIsNotNone(patch)
        assert patch is not None
        decoded = patch.decode("utf-8")
        self.assertTrue(decoded.startswith("\x1b[?2026h\x1b[4A\r\x1b[J"))
        self.assertIn("\x1b]1337;File=", decoded)
        self.assertIn(">\r\n", decoded)
        self.assertIn("? for shortcuts", decoded)
        self.assertTrue(decoded.endswith("\x1b[1A\r\x1b[2C\x1b[?2026l"))

        # Subsequent idle tick must not match or inject again.
        self.assertIsNone(
            build_screen_inline_replacement(
                screen, renderer="iterm2", width_cells=18, height_cells=8
            )
        )

    def test_terminal_screen_deduplicates_ink_redraw_and_allows_new_image(self) -> None:
        first_path = str(self.sample_png)
        second_path = str(self.second_png)
        screen = TerminalScreen(rows=24, cols=80)
        replaced: set[str] = set()

        frame1 = (
            "Reply 1\r\n"
            f"🖼 Image: [迷因圖：first (fixed)] → {first_path}\r\n"
            "> \r\n"
        ).encode("utf-8")
        screen.feed(frame1)
        self.assertEqual(screen.visible_image_paths(), {first_path})

        patch1 = build_screen_inline_replacement(
            screen, renderer="iterm2", exclude_paths=replaced
        )
        self.assertIsNotNone(patch1)
        replaced.add(first_path)

        # Ink redraws the same marker in its virtual DOM on spinner/prompt update.
        redraw = (
            "\x1b[2J\x1b[H"
            "Reply 1\r\n"
            f"🖼 Image: [迷因圖：first (fixed)] → {first_path}\r\n"
            "• Working...\r\n"
            "> \r\n"
        ).encode("utf-8")
        screen.feed(redraw)
        self.assertEqual(screen.visible_image_paths(), {first_path})
        self.assertIsNone(
            build_screen_inline_replacement(
                screen, renderer="iterm2", exclude_paths=replaced
            )
        )

        # A new image below must still be replaced while first_path stays excluded.
        frame2 = (
            "Reply 2\r\n"
            f"🖼 Image: [迷因圖：second (broken)] → {second_path}\r\n"
            "> \r\n"
        ).encode("utf-8")
        screen.feed(frame2)
        self.assertEqual(screen.visible_image_paths(), {first_path, second_path})
        patch2 = build_screen_inline_replacement(
            screen, renderer="iterm2", exclude_paths=replaced
        )
        self.assertIsNotNone(patch2)
        assert patch2 is not None
        self.assertIn("\x1b]1337;File=", patch2.decode("utf-8"))

    def test_write_all_handles_partial_writes(self) -> None:
        payload = b"abcdefghijklmnopqrstuvwxyz"
        chunks: list[bytes] = []

        def fake_write(_fd: int, data: memoryview | bytes) -> int:
            raw = bytes(data)
            piece = raw[:5]
            chunks.append(piece)
            return len(piece)

        with patch("memefy_agent.wrap.os.write", side_effect=fake_write):
            _write_all(99, payload)

        self.assertEqual(b"".join(chunks), payload)
        self.assertEqual(len(chunks), 6)

    def test_effective_overlay_width_clamps_narrow_panes(self) -> None:
        self.assertEqual(_effective_overlay_width(18, 120), 18)
        self.assertEqual(_effective_overlay_width(18, 80), 18)
        self.assertEqual(_effective_overlay_width(18, 40), 13)
        self.assertEqual(_effective_overlay_width(18, 24), 8)

    def test_terminal_screen_apply_inline_replacement_syncs_rows_and_scroll(self) -> None:
        first_path = str(self.sample_png)
        second_path = str(self.second_png)
        screen = TerminalScreen(rows=24, cols=140)
        screen.feed(
            (
                "Reply 1\r\n"
                f"🖼 Image: [迷因圖：first (fixed)] → {first_path}\r\n"
                "> "
            ).encode("utf-8")
        )
        self.assertEqual(screen.cur_row, 2)
        self.assertEqual(screen.cur_col, 2)
        patch = build_screen_inline_replacement(
            screen, renderer="iterm2", width_cells=18, height_cells=8, lock_height=False
        )
        self.assertIsNotNone(patch)
        self.assertEqual(screen.cur_row, 9)
        self.assertEqual(screen.cur_col, 2)
        self.assertEqual(screen.visible_image_paths(), set())

        # Appending a second reply + image below must track the shifted row accurately.
        screen.feed(
            (
                "\r\nReply 2\r\n"
                f"🖼 Image: [迷因圖：second (broken)] → {second_path}\r\n"
                "> "
            ).encode("utf-8")
        )
        self.assertEqual(screen.find_image_block(), (11, 11, second_path))

        # Bottom-of-screen replacement scrolls the virtual screen and keeps prompt aligned.
        small = TerminalScreen(rows=12, cols=140)
        small.feed(
            (
                "0\r\n1\r\n2\r\n3\r\n4\r\n5\r\n6\r\n"
                f"🖼 Image: [迷因圖：first (fixed)] → {first_path}\r\n"
                "> \r\n"
                "status\x1b[1A\r\x1b[2C"
            ).encode("utf-8")
        )
        self.assertEqual(small.cur_row, 8)
        self.assertEqual(small.cur_col, 2)
        patch_small = build_screen_inline_replacement(
            small, renderer="iterm2", width_cells=18, height_cells=8, lock_height=False
        )
        self.assertIsNotNone(patch_small)
        self.assertEqual(small.cur_row, 10)
        self.assertEqual(small.cur_col, 2)
        self.assertEqual(small.render_rows(10, 11), [">", "status"])

    def test_terminal_screen_handles_scroll_vpa_hpa_ech_charset_and_dcs(self) -> None:
        screen = TerminalScreen(rows=6, cols=40)
        payload = (
            "\x1b(B"
            "line0\r\nline1\r\nline2\r\n"
            "\x1b[1S"  # scroll up 1 -> line1 at row 0, line2 at row 1
            "\x1b[1T"  # scroll down 1 -> blank at row 0, line1 at row 1, line2 at row 2
            "\x1b[2d"  # VPA row 2 (1-based) -> cur_row = 1
            "\x1b[3`"  # HPA col 3 (1-based) -> cur_col = 2
            "\x1b[2X"  # ECH 2 chars at col 2..3 ("ne" -> "  ")
            "\x1bPq#0;2;0;0;0\x1b\\"  # DCS sequence must be ignored cleanly
            "\x1b_Gi=1\x1b\\"  # APC sequence must be ignored cleanly
        ).encode("utf-8")
        screen.feed(payload)
        self.assertEqual(screen.cur_row, 1)
        self.assertEqual(screen.cur_col, 2)
        rows = screen.render_rows(0, 2)
        self.assertEqual(rows[0], "")
        self.assertEqual(rows[1], "li  1")
        self.assertEqual(rows[2], "line2")

    def test_terminal_screen_clamps_image_height_in_short_pane(self) -> None:
        screen = TerminalScreen(rows=12, cols=100)
        screen.feed(
            (
                "Header\r\n"
                f"🖼 Image: [迷因圖：short (fixed)] → {self.sample_png}\r\n"
                "p1\r\np2\r\np3\r\np4\r\np5\r\np6"
            ).encode("utf-8")
        )
        patch = build_screen_inline_replacement(
            screen, renderer="iterm2", width_cells=18, height_cells=8, lock_height=False
        )
        self.assertIsNotNone(patch)
        assert patch is not None
        decoded = patch.decode("utf-8")
        self.assertIn("height=5;preserveAspectRatio=1:", decoded)
        self.assertNotIn("height=8;preserveAspectRatio=1:", decoded)

    def test_terminal_screen_uses_full_height_by_default_and_supports_lock_height(self) -> None:
        full_path = str(self.sample_png)
        mid = len(full_path) // 2

        # Default (lock_height=False): 1-row marker on wide terminal expands to full height=8
        # and preserves leading spaces indent.
        screen_default = TerminalScreen(rows=24, cols=140)
        screen_default.feed(
            (
                "  Reply\r\n"
                f"  🖼 Image: [迷因圖：sample (chat)] → {full_path}\r\n"
                "> "
            ).encode("utf-8")
        )
        self.assertEqual(screen_default.cur_row, 2)
        patch_default = build_screen_inline_replacement(
            screen_default, renderer="iterm2", width_cells=18, height_cells=8
        )
        self.assertIsNotNone(patch_default)
        assert patch_default is not None
        decoded_default = patch_default.decode("utf-8")
        self.assertIn("height=8;preserveAspectRatio=1:", decoded_default)
        self.assertIn("\x1b[0m  \x1b]1337;File=", decoded_default)
        self.assertEqual(screen_default.cur_row, 9)
        self.assertEqual(screen_default.cur_col, 2)

        # Explicit lock_height=True: 3-row wrapped marker -> locked to height=3, zero cur_row drift.
        screen3 = TerminalScreen(rows=24, cols=80)
        screen3.feed(
            (
                "Reply\r\n"
                "🖼 Image: [迷因圖：sample (chat)] →\r\n"
                f"{full_path[:mid]}\r\n"
                f"{full_path[mid:]}\r\n"
                "> "
            ).encode("utf-8")
        )
        self.assertEqual(screen3.cur_row, 4)
        patch3 = build_screen_inline_replacement(
            screen3, renderer="iterm2", width_cells=18, height_cells=8, lock_height=True
        )
        self.assertIsNotNone(patch3)
        assert patch3 is not None
        self.assertIn("height=3;preserveAspectRatio=1:", patch3.decode("utf-8"))
        self.assertEqual(screen3.cur_row, 4)
        self.assertEqual(screen3.cur_col, 2)

        # Explicit lock_height=True: 1-row marker on wide terminal -> locked to height=1.
        screen1 = TerminalScreen(rows=24, cols=140)
        screen1.feed(
            (
                "Reply\r\n"
                f"🖼 Image: [迷因圖：sample (chat)] → {full_path}\r\n"
                "> "
            ).encode("utf-8")
        )
        self.assertEqual(screen1.cur_row, 2)
        patch1 = build_screen_inline_replacement(
            screen1, renderer="iterm2", width_cells=18, height_cells=8, lock_height=True
        )
        self.assertIsNotNone(patch1)
        assert patch1 is not None
        self.assertIn("height=1;preserveAspectRatio=1:", patch1.decode("utf-8"))
        self.assertEqual(screen1.cur_row, 2)
        self.assertEqual(screen1.cur_col, 2)

        # CLI parser accepts --lock-height and defaults to False.
        args_default = build_parser().parse_args(["agy"])
        self.assertFalse(args_default.lock_height)
        args_locked = build_parser().parse_args(["--lock-height", "agy"])
        self.assertTrue(args_locked.lock_height)

    def test_terminal_screen_repaints_marker_after_ink_newline_redraw(self) -> None:
        full_path = str(self.sample_png)
        mid = len(full_path) // 2
        screen = TerminalScreen(rows=24, cols=80)

        frame1 = (
            "Reply\r\n"
            "🖼 Image: meme →\r\n"
            f"  {full_path[:mid]}\r\n"
            f"  {full_path[mid:]}\r\n"
            "> "
        ).encode("utf-8")
        screen.feed(frame1)
        self.assertEqual(screen.cur_row, 4)

        patch1 = build_screen_inline_replacement(
            screen, renderer="iterm2", width_cells=18, height_cells=8, lock_height=True
        )
        self.assertIsNotNone(patch1)
        assert patch1 is not None
        self.assertIn("height=3;preserveAspectRatio=1:", patch1.decode("utf-8"))
        self.assertEqual(screen.cur_row, 4)

        # Simulate Ink redrawing the marker when user adds a newline in input box.
        redraw = (
            "\x1b[2J\x1b[H"
            "Reply\r\n"
            "🖼 Image: meme →\r\n"
            f"  {full_path[:mid]}\r\n"
            f"  {full_path[mid:]}\r\n"
            "> line1\r\n"
            "  "
        ).encode("utf-8")
        screen.feed(redraw)
        self.assertEqual(screen.cur_row, 5)
        self.assertEqual(screen.cur_col, 2)

        patch2 = build_screen_inline_replacement(
            screen, renderer="iterm2", width_cells=18, height_cells=8, lock_height=True
        )
        self.assertIsNotNone(patch2)
        assert patch2 is not None
        self.assertIn("\x1b]1337;File=", patch2.decode("utf-8"))
        self.assertEqual(screen.cur_row, 5)
        self.assertEqual(screen.cur_col, 2)

    def test_pty_proxy_tty_replaces_without_starving_on_periodic_tui_ticks(self) -> None:
        import fcntl as fcntl_mod
        import pty as pty_mod
        import select as select_mod
        import struct as struct_mod
        import termios as termios_mod
        import time as time_mod

        env = {**os.environ, "PYTHONPATH": str(SRC)}
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "latest.json"
            master_fd, slave_fd = pty_mod.openpty()
            fcntl_mod.ioctl(
                slave_fd, termios_mod.TIOCSWINSZ, struct_mod.pack("HHHH", 24, 120, 0, 0)
            )
            child_code = (
                "import sys, time\n"
                f"sys.stdout.write('  Reply\\r\\n  🖼 Image: [demo] → {self.sample_png}\\r\\n> ')\n"
                "sys.stdout.flush()\n"
                "end = time.monotonic() + 0.7\n"
                "while time.monotonic() < end:\n"
                "    time.sleep(0.05)\n"
                "    sys.stdout.write('\\x1b[?25h')\n"
                "    sys.stdout.flush()\n"
            )
            proc = subprocess.Popen(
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
                    child_code,
                ],
                cwd=str(ROOT),
                env=env,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
            )
            os.close(slave_fd)
            buf = bytearray()
            replaced_before_exit = False
            try:
                deadline = time_mod.monotonic() + 4.0
                while time_mod.monotonic() < deadline:
                    r, _, _ = select_mod.select([master_fd], [], [], 0.05)
                    if r:
                        try:
                            chunk = os.read(master_fd, 8192)
                        except OSError:
                            break
                        if not chunk:
                            break
                        buf.extend(chunk)
                        if b"\x1b]1337;File=" in buf and proc.poll() is None:
                            replaced_before_exit = True
                    elif proc.poll() is not None:
                        break
                proc.wait(timeout=3)
            finally:
                os.close(master_fd)

            rendered = buf.decode("utf-8", errors="ignore")
            self.assertEqual(proc.returncode, 0)
            self.assertTrue(replaced_before_exit)
            self.assertIn("height=8;preserveAspectRatio=1:", rendered)
            self.assertIn("\x1b[0m  \x1b]1337;File=", rendered)

    def test_terminal_screen_respects_decawm_nowrap_mode(self) -> None:
        full_path = str(self.sample_png)
        mid = len(full_path) // 2
        screen = TerminalScreen(rows=24, cols=100)
        # With ?7l active, writing past column 100 must clamp on the same row instead of
        # wrapping and drifting cur_row by +1.
        screen.feed(
            (
                "\x1b[?7l"
                + ("x" * 105)
                + "\x1b[?7h\r\n"
                + f"  🖼 Image: demo → {full_path[:mid]}\r\n"
                + f"  {full_path[mid:]}\r\n"
                + "> "
            ).encode("utf-8")
        )
        self.assertEqual(screen.cur_row, 3)
        self.assertEqual(screen.find_image_block(), (1, 2, full_path))

    def test_terminal_screen_frame_emoji_width_survives_ink_col_diff(self) -> None:
        full_path = str(self.sample_png)
        screen = TerminalScreen(rows=32, cols=143)
        # Initial full line emitted by agy uses U+1F5BC (without \ufe0f) which has width 1.
        initial = (
            f"  \U0001f5bc Image: [迷因圖：demo (laugh)] → {full_path}\r\n"
            "  Source: Imgflip\r\n"
            "\r\n"
            "───\r\n"
            "> "
        ).encode("utf-8")
        screen.feed(initial)
        self.assertEqual(screen.cur_row, 4)
        self.assertEqual(screen.cur_col, 2)
        self.assertEqual(screen.find_image_block(), (0, 0, full_path))

        # Incremental Ink diff moves up 4 rows and right 9 cols (2 + 9 = 11, right at '[').
        diff_update = (
            f"\x1b[?25l\x1b[?7l\x1b[4A\x1b[9C"
            f"[迷因圖：demo (laugh)] → {full_path}"
            f"\x1b[?7h\r\n\n\n\n\x1b[?25h"
        ).encode("utf-8")
        screen.feed(diff_update)
        # Must not shift left by 1 cell and leave a duplicated trailing extension char (.pngg).
        self.assertEqual(screen.find_image_block(), (0, 0, full_path))

    def test_terminal_screen_tracks_in_escape_sequence_across_chunks(self) -> None:
        screen = TerminalScreen(rows=24, cols=80)
        self.assertFalse(screen.in_escape_sequence)
        self.assertFalse(screen.has_pending_utf8)
        self.assertFalse(screen.is_mid_sequence)
        screen.feed(b"hello \x1b[38;2;158")
        self.assertTrue(screen.in_escape_sequence)
        self.assertTrue(screen.is_mid_sequence)
        screen.feed(b";175;104;1mworld\x1b[0m")
        self.assertFalse(screen.in_escape_sequence)
        self.assertFalse(screen.is_mid_sequence)
        # Split 3-byte UTF-8 box-drawing character '─' (\xe2\x94\x80) across chunks.
        screen.feed(b"\xe2")
        self.assertTrue(screen.has_pending_utf8)
        self.assertTrue(screen.is_mid_sequence)
        screen.feed(b"\x94\x80")
        self.assertFalse(screen.has_pending_utf8)
        self.assertFalse(screen.is_mid_sequence)

    def test_terminal_screen_find_image_block_prefer_top_preserves_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            other_png = Path(tmp) / "sample2.png"
            other_png.write_bytes(self.sample_png.read_bytes())
            screen = TerminalScreen(rows=32, cols=120)
            screen.feed(
                (
                    f"  \U0001f5bc Image: [first] → {self.sample_png}\r\n"
                    "  between\r\n"
                    f"  \U0001f5bc Image: [second] → {other_png}\r\n"
                    "> "
                ).encode("utf-8")
            )
            self.assertEqual(
                screen.find_image_block(prefer_top=True), (0, 0, str(self.sample_png))
            )
            self.assertEqual(
                screen.find_image_block(prefer_top=False), (2, 2, str(other_png))
            )

    def test_compensate_cuu_chunk_rewrites_crossing_redraws(self) -> None:
        # Small cursor-up below image (2 < min_up=4) is untouched.
        small, consumed = _compensate_cuu_chunk(b"\x1b[2A\x1b[K> ", delta=7, min_up=4)
        self.assertEqual(small, b"\x1b[2A\x1b[K> ")
        self.assertFalse(consumed)

        # Full-frame cursor-up crossing expanded image (21 >= 4) is expanded by +7 -> 28A.
        full, consumed = _compensate_cuu_chunk(
            b"\x1b[?25l\r\x1b[21A\x1b[K\r\nhello", delta=7, min_up=4
        )
        self.assertEqual(full, b"\x1b[?25l\r\x1b[28A\x1b[K\r\nhello")
        self.assertTrue(consumed)

        # Full-screen clear consumes pending delta without rewriting.
        reset, consumed = _compensate_cuu_chunk(b"\x1b[2J\x1b[Hhello", delta=7, min_up=4)
        self.assertEqual(reset, b"\x1b[2J\x1b[Hhello")
        self.assertTrue(consumed)

    def test_terminal_screen_resolves_standalone_mood_tag_only(self) -> None:
        screen = TerminalScreen(rows=24, cols=100)
        # Prose mentioning [memefy:laugh] inline must NOT match.
        screen.feed("Use [memefy:laugh] at the end.\r\n> ".encode("utf-8"))
        self.assertIsNone(
            screen.find_image_block(tag_resolver=lambda mood: str(self.sample_png))
        )

        # Standalone [memefy:laugh] line MUST match and replace in-place.
        screen2 = TerminalScreen(rows=24, cols=100)
        screen2.feed("All tests passed!\r\n\r\n  [memefy:fixed]\r\n> ".encode("utf-8"))
        seen_moods: list[str] = []

        def _resolver(mood: str) -> str:
            seen_moods.append(mood)
            return str(self.sample_png)

        self.assertEqual(
            screen2.find_image_block(tag_resolver=_resolver),
            (2, 2, str(self.sample_png)),
        )
        self.assertEqual(seen_moods, ["fixed"])
        patch = build_screen_inline_replacement(
            screen2, renderer="iterm2", tag_resolver=_resolver
        )
        self.assertIsNotNone(patch)
        assert patch is not None
        self.assertIn(b"\x1b]1337;File=", patch)

    def test_inline_replacement_keeps_readable_min_height_near_bottom(
        self,
    ) -> None:
        # 20-row screen, marker at row 13, 3 prompt rows below (rows 14..16):
        # available_rows = 4, but readable floor keeps height at 5 instead of 1-row postage stamp.
        # Use a short temp path so the marker fits in 100 cols regardless of
        # where the repo is checked out (a long ROOT path wraps the marker
        # onto an extra row and shifts cur_row).
        with tempfile.TemporaryDirectory() as tmp:
            short_png = Path(tmp) / "a.png"
            short_png.write_bytes(self.sample_png.read_bytes())
            screen = TerminalScreen(rows=20, cols=100)
            lines = ["TOP-HEADER"] + [f"line {i}" for i in range(1, 13)]
            lines.append(f"  \U0001f5bc Image: [demo] → {short_png}")
            lines.extend(["───", "> ", "───"])
            screen.feed("\r\n".join(lines).encode("utf-8"))
            self.assertEqual(screen.cur_row, 16)
            patch = build_screen_inline_replacement(
                screen, renderer="iterm2", width_cells=18, height_cells=8, lock_height=False
            )
            self.assertIsNotNone(patch)
            assert patch is not None
            self.assertIn(b"height=5;preserveAspectRatio=1:", patch)

    def test_image_path_extension_split_by_soft_wrap(self) -> None:
        # Terminal-edge wrap can split the extension itself ("fix_passed.pn\ng").
        full_path = str(self.sample_png)
        split = full_path[:-1] + "\n" + full_path[-1]
        text = f"🖼 Image: [demo] → {split}\n"
        self.assertEqual(extract_image_path_from_text(text), full_path)

        screen = TerminalScreen(rows=24, cols=80)
        screen.feed(
            (
                "Reply 1\r\n"
                f"🖼 Image: [迷因圖：first (fixed)] → {full_path}\r\n"
                "> \r\n"
            ).encode("utf-8")
        )
        self.assertEqual(screen.visible_image_paths(), {full_path})

    def test_terminal_screen_mood_tag_passes_distinct_anchor_per_message(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "m1.png"
            p2 = Path(tmp) / "m2.png"
            p1.write_bytes(self.sample_png.read_bytes())
            p2.write_bytes(self.sample_png.read_bytes())
            screen = TerminalScreen(rows=24, cols=100)
            screen.feed(
                (
                    "拿去！\r\n"
                    "[memefy:laugh]\r\n"
                    "\r\n"
                    "再來一張！\r\n"
                    "[memefy:laugh]\r\n"
                    "> "
                ).encode("utf-8")
            )
            mapping = {
                ("laugh", "拿去！"): str(p1),
                ("laugh", "再來一張！"): str(p2),
            }
            self.assertEqual(
                screen.find_image_block(
                    prefer_top=True,
                    tag_resolver=lambda mood, anchor: mapping.get((mood, anchor)),
                ),
                (1, 1, str(p1)),
            )
            self.assertEqual(
                screen.find_image_block(
                    prefer_top=False,
                    tag_resolver=lambda mood, anchor: mapping.get((mood, anchor)),
                ),
                (4, 4, str(p2)),
            )

    def test_terminal_screen_mood_tag_absorbs_braille_spacers_for_zero_delta(
        self,
    ) -> None:
        screen = TerminalScreen(rows=24, cols=100)
        screen.feed(
            (
                "來了：\r\n"
                "[memefy:laugh]\r\n"
                "\r\n"
                "\u2800\r\n"
                "\r\n"
                "\u2800\r\n"
                "\r\n"
                "\u2800\r\n"
                "\r\n"
                "───\r\n"
                "> "
            ).encode("utf-8")
        )
        self.assertEqual(screen.cur_row, 10)
        self.assertEqual(
            screen.find_image_block(tag_resolver=lambda mood, anchor="": str(self.sample_png)),
            (1, 7, str(self.sample_png)),
        )
        patch = build_screen_inline_replacement(
            screen,
            renderer="iterm2",
            width_cells=18,
            height_cells=8,
            lock_height=False,
            tag_resolver=lambda mood, anchor="": str(self.sample_png),
        )
        self.assertIsNotNone(patch)
        assert patch is not None
        # 7 reserved rows -> height=7, exact zero cursor shift (cur_row stays 10).
        self.assertIn(b"height=7;preserveAspectRatio=1:", patch)
        self.assertEqual(screen.cur_row, 10)
        self.assertEqual(screen.cur_col, 2)


if __name__ == "__main__":
    unittest.main()
