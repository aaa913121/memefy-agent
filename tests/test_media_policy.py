"""Third-party media may only enter the repository as URLs (see AGENTS.md)."""

from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from memefy_agent.catalog import curated_gifs_path, load_preloaded_catalog

MEDIA_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".mp4", ".webm", ".mov"}


class MediaPolicyTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git") and (ROOT / ".git").exists(), "needs a git checkout")
    def test_no_media_files_tracked_outside_assets(self) -> None:
        listed = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
        ).stdout.decode()
        offending = [
            name for name in listed.split("\0")
            if Path(name).suffix.lower() in MEDIA_SUFFIXES and not name.startswith("assets/")
        ]
        self.assertEqual(offending, [])

    def test_curated_gifs_are_https_links_included_in_the_catalog(self) -> None:
        curated = load_preloaded_catalog(curated_gifs_path())
        builtin = {entry.url for entry in load_preloaded_catalog(curated_gifs_path().with_name("preloaded_catalog.json"))}
        self.assertTrue(curated)
        for entry in curated:
            self.assertTrue(entry.url.startswith("https://"), entry.url)
            self.assertIn(entry.url, builtin)


if __name__ == "__main__":
    unittest.main()
