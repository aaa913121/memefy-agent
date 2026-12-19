"""Tests for preset & custom meme scenarios, PermissionError resilience, and CLI."""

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
    BUILTIN_SCENARIOS,
    default_meme_dirs,
    load_scenarios,
    normalize_mood,
    render_meme_ender,
    scan_meme_dirs,
)
from memefy_agent.sources import (
    CLASSIC_IMGFLIP_BY_MOOD,
    CLASSIC_MEMEGEN_BY_MOOD,
    MOOD_QUERIES,
)

PNG_SAMPLE = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class ScenarioPresetAndConfigTests(unittest.TestCase):
    def test_builtin_chat_and_work_presets_and_aliases(self) -> None:
        expected = {
            "greeting",
            "chat",
            "thinking",
            "thanks",
            "laugh",
            "farewell",
            "fixed",
            "broken",
            "waiting",
            "claimed",
            "merge_conflict",
            "flaky_test",
            "shipped",
            "docs_done",
            "refactor_done",
            "choice",
            "skeptical",
            "confused",
            "surprised",
            "awkward",
            "facepalm",
            "insight",
            "applause",
            "exhausted",
            "investigating",
            "root_cause",
            "retry",
            "regression",
            "relief",
            "workaround",
            "explain",
            "wildcard",
        }
        self.assertEqual(set(BUILTIN_SCENARIOS.keys()), expected)

        for name in expected:
            self.assertIn(name, MOOD_QUERIES)
            self.assertIn(name, CLASSIC_IMGFLIP_BY_MOOD)
            self.assertIn(name, CLASSIC_MEMEGEN_BY_MOOD)

        self.assertEqual(normalize_mood("妳好"), "greeting")
        self.assertEqual(normalize_mood("hi"), "greeting")
        self.assertEqual(normalize_mood("閒聊"), "chat")
        self.assertEqual(normalize_mood("思考"), "thinking")
        self.assertEqual(normalize_mood("謝謝"), "thanks")
        self.assertEqual(normalize_mood("好笑"), "laugh")
        self.assertEqual(normalize_mood("下班"), "farewell")
        self.assertEqual(normalize_mood("fix_passed"), "fixed")
        self.assertEqual(normalize_mood("blocked"), "waiting")

    def test_permission_error_is_gracefully_skipped_in_dir_scanning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ok_dir = Path(tmp) / "ok_memes" / "greeting"
            ok_dir.mkdir(parents=True)
            (ok_dir / "wave.png").write_bytes(PNG_SAMPLE)

            orig_exists = Path.exists

            def fake_exists(path_self: Path) -> bool:
                if ".memefy" in str(path_self):
                    raise PermissionError(1, "Operation not permitted", str(path_self))
                return orig_exists(path_self)

            with patch.object(Path, "exists", fake_exists):
                with patch.dict(
                    os.environ,
                    {"MEMEFY_MEME_DIR": str(Path(tmp) / "ok_memes")},
                    clear=False,
                ):
                    dirs = default_meme_dirs(repo_root=ROOT)
                    self.assertTrue(any(d.name == "ok_memes" for d in dirs))

                memes = scan_meme_dirs([Path.home() / ".memefy" / "memes", Path(tmp) / "ok_memes"])
                self.assertEqual(len(memes), 1)
                self.assertEqual(memes[0].name, "wave.png")

    def test_custom_scenarios_override_disable_and_corrupt_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = tmp_path / "scenarios.json"
            cfg.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "scenarios": {
                            "greeting": {"enabled": False},
                            "coffee_break": {
                                "label": "喝咖啡摸魚",
                                "category": "custom",
                                "aliases": ["coffee", "摸魚"],
                                "query": "coffee chill",
                                "subreddit": "memes",
                                "enabled": True,
                            },
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            loaded = load_scenarios(cfg)
            self.assertFalse(loaded["greeting"].enabled)
            self.assertIn("coffee_break", loaded)
            self.assertEqual(normalize_mood("摸魚", scenarios=loaded), "coffee_break")

            meme_root = tmp_path / "memes"
            (meme_root / "greeting").mkdir(parents=True)
            (meme_root / "greeting" / "hi.png").write_bytes(PNG_SAMPLE)
            (meme_root / "coffee_break").mkdir(parents=True)
            (meme_root / "coffee_break" / "latte.png").write_bytes(PNG_SAMPLE)

            disabled_res = render_meme_ender(
                mood="妳好",
                host="markdown",
                meme_dirs=[meme_root],
                scenarios_file=cfg,
            )
            self.assertFalse(disabled_res.emitted)
            self.assertEqual(disabled_res.reason, "scenario_disabled")
            self.assertEqual(disabled_res.mood, "greeting")

            custom_res = render_meme_ender(
                mood="摸魚",
                host="markdown",
                meme_dirs=[meme_root],
                scenarios_file=cfg,
            )
            self.assertTrue(custom_res.emitted)
            self.assertEqual(custom_res.mood, "coffee_break")
            self.assertEqual(custom_res.provider, "local")

            corrupt_cfg = tmp_path / "broken.json"
            corrupt_cfg.write_text("{not-valid-json", encoding="utf-8")
            fallback = load_scenarios(corrupt_cfg)
            self.assertTrue(fallback["greeting"].enabled)
            self.assertEqual(set(fallback.keys()), set(BUILTIN_SCENARIOS.keys()))

    def test_cli_list_scenarios_and_fetch_scenarios_crud(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "scenarios.json"
            env = {**os.environ, "PYTHONPATH": str(SRC)}

            init_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.fetch",
                    "scenarios",
                    "init",
                    "--config",
                    str(cfg),
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(json.loads(init_proc.stdout)["ok"])
            self.assertTrue(cfg.is_file())

            set_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.fetch",
                    "scenarios",
                    "set",
                    "coffee_break",
                    "--label",
                    "喝咖啡",
                    "--aliases",
                    "coffee,摸魚",
                    "--query",
                    "coffee chill",
                    "--config",
                    str(cfg),
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            set_data = json.loads(set_proc.stdout)
            self.assertTrue(set_data["ok"])
            self.assertEqual(set_data["scenario"]["name"], "coffee_break")
            self.assertIn("摸魚", set_data["scenario"]["aliases"])

            dis_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.fetch",
                    "scenarios",
                    "disable",
                    "greeting",
                    "--config",
                    str(cfg),
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertFalse(json.loads(dis_proc.stdout)["scenario"]["enabled"])

            list_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.ender",
                    "--list-scenarios",
                    "--scenarios-file",
                    str(cfg),
                    "--format",
                    "json",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            listed = json.loads(list_proc.stdout)
            by_name = {item["name"]: item for item in listed}
            self.assertFalse(by_name["greeting"]["enabled"])
            self.assertIn("coffee_break", by_name)

            en_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.fetch",
                    "scenarios",
                    "enable",
                    "greeting",
                    "--config",
                    str(cfg),
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(json.loads(en_proc.stdout)["scenario"]["enabled"])

            rm_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memefy_agent.fetch",
                    "scenarios",
                    "remove",
                    "coffee_break",
                    "--config",
                    str(cfg),
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(json.loads(rm_proc.stdout)["removed"])

    def test_memefy_wrapped_forces_markdown_host_over_ssh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            meme_root = Path(tmp) / "memes"
            (meme_root / "greeting").mkdir(parents=True)
            (meme_root / "greeting" / "hi.png").write_bytes(PNG_SAMPLE)
            with patch.dict(
                os.environ,
                {
                    "SSH_CONNECTION": "10.0.0.1 22 10.0.0.2 50000",
                    "ORCA_CHAT_SCRATCH_DIR": "",
                    "MEMEFY_WRAPPED": "1",
                },
                clear=False,
            ):
                res = render_meme_ender(
                    mood="greeting",
                    host="auto",
                    meme_dirs=[meme_root],
                )
                self.assertTrue(res.emitted)
                self.assertEqual(res.host, "markdown")
                assert res.directive is not None
                self.assertTrue(res.directive.startswith("!["))

    def test_scan_meme_dirs_discovers_three_level_synced_memes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            meme_root = Path(tmp) / "memes"
            nested_dir = meme_root / "classic" / "greeting"
            nested_dir.mkdir(parents=True)
            (nested_dir / "classic-greeting-sample.png").write_bytes(PNG_SAMPLE)
            memes = scan_meme_dirs([meme_root])
            self.assertEqual(len(memes), 1)
            self.assertIn("greeting", memes[0].tags)


if __name__ == "__main__":
    unittest.main()
