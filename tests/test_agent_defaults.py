import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from memefy_agent.catalog import load_preloaded_catalog
from memefy_agent.ender import _local_rotation_pool
from memefy_agent.history import get_rotation_excludes, record_emission
from memefy_agent.library import scan_meme_dirs



class AgentDefaults(unittest.TestCase):
    def test_install_twice_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            names = [".codex/AGENTS.md", ".claude/CLAUDE.md", ".gemini/GEMINI.md",
                     ".copilot/copilot-instructions.md", ".kiro/steering/memefy-agent.md",
                     ".config/kilo/AGENTS.md", ".config/opencode/AGENTS.md"]
            for name in names:
                (home / name).parent.mkdir(parents=True, exist_ok=True)
            config = home / names[0]
            original = b"existing\r\ntext"
            config.write_bytes(original)

            def run(script, *args):
                subprocess.run(["bash", str(ROOT / "scripts" / script), *args],
                               env=dict(os.environ, HOME=tmp, ZDOTDIR=tmp),
                               check=True, capture_output=True)

            run("install.sh", "--offline", "--no-agent-rules")
            self.assertEqual(config.read_bytes(), original)
            for _ in range(2):
                run("install.sh", "--offline")
                for name in names:
                    self.assertEqual((home / name).read_text().count("memefy-agent:start"), 1)
            run("uninstall.sh")
            self.assertEqual(config.read_bytes(), original)
            for name in names[1:]:
                self.assertFalse((home / name).exists())

    def test_starter_downloads_unique_urls_for_all_moods(self):
        from unittest.mock import patch
        from scripts import starter
        from memefy_agent.catalog import default_builtin_catalog_path
        entries = load_preloaded_catalog(default_builtin_catalog_path())
        with patch.object(starter, "download_catalog_entry", return_value=True) as download:
            count = starter.seed(entries, Path("unused"))
        self.assertEqual(count, len({c.args[0].url for c in download.call_args_list}))
        self.assertEqual(set(starter.BUILTIN_SCENARIOS) - {"wildcard"}, {c.args[1] for c in download.call_args_list})

    def test_multitag_cache_and_identical_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            entry = next(e for e in load_preloaded_catalog() if len(e.moods) > 1)
            folder = Path(tmp) / "catalog" / entry.moods[0]
            folder.mkdir(parents=True)
            for name in ["first.jpg", "copy.jpg"]:
                (folder / name).write_bytes(b"identical")
                (folder / (name + ".meta.json")).write_text(json.dumps({"catalog_id": entry.id}))
            pool = _local_rotation_pool([], scan_meme_dirs([tmp]), entry.moods[1], [entry])
            self.assertEqual(len(pool), 1)
            self.assertIn(entry.moods[1], pool[0].tags)

    def test_recent_across_moods_and_rollover(self):
        with tempfile.TemporaryDirectory() as tmp:
            hist = Path(tmp) / "history.json"
            record_emission("chat", "a", hist)
            self.assertEqual(get_rotation_excludes("laugh", ["a", "b"], hist), ["a"])
            record_emission("chat", "b", hist)
            self.assertEqual(get_rotation_excludes("chat", ["a", "b"], hist), ["b"])
            self.assertEqual(get_rotation_excludes("laugh", ["b"], hist), [])
