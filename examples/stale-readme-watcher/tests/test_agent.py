"""Tests for the generated agent. Run: python -m unittest discover -s tests -v"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agent  # noqa: E402

import os
import tempfile
import time


def _write(path, age_days, now):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# readme\n", encoding="utf-8")
    stamp = now - age_days * 86400
    os.utime(path, (stamp, stamp))


class FindStaleTests(unittest.TestCase):
    def test_reports_only_files_older_than_threshold(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "README.md", age_days=120, now=now)
            _write(root / "docs" / "README.md", age_days=10, now=now)
            _write(root / "old" / "README.md", age_days=91, now=now)
            _write(root / "notes.md", age_days=500, now=now)
            stale = agent.find_stale(root, pattern="README.md", days=90, now=now)
            self.assertEqual(
                [item["path"] for item in stale],
                ["README.md", "old/README.md"],
            )
            self.assertGreater(stale[0]["age_days"], 90)

    def test_nothing_stale_returns_empty(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "README.md", age_days=1, now=now)
            self.assertEqual(agent.find_stale(root, now=now), [])

    def test_cli_exit_codes(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "README.md", age_days=1, now=now)
            self.assertEqual(agent.main([str(root)]), 0)
            _write(root / "README.md", age_days=200, now=now)
            self.assertEqual(agent.main([str(root), "--days", "90"]), 1)


if __name__ == "__main__":
    unittest.main()
