"""Tests for the generated agent. Run: python -m unittest discover -s tests -v"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agent  # noqa: E402

import tempfile


def _write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class CrawlerTests(unittest.TestCase):
    def test_extract_links(self):
        text = (
            "See [guide](docs/guide.md), ![logo](logo.png), "
            "[site](https://example.com) and <https://example.org>."
        )
        self.assertEqual(
            agent.extract_links(text),
            ["docs/guide.md", "logo.png",
             "https://example.com", "https://example.org"],
        )

    def test_broken_local_link_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "docs/guide.md", "# Guide\n")
            _write(root, "README.md",
                   "[guide](docs/guide.md) [missing](docs/nope.md) "
                   "[anchor](#top) [web](https://example.com)\n")
            result = agent.check_links(root)
            self.assertEqual(result["checked"], 2)
            self.assertEqual(result["external_skipped"], 1)
            self.assertEqual(len(result["broken"]), 1)
            self.assertEqual(result["broken"][0]["source"], "README.md")
            self.assertEqual(result["broken"][0]["link"], "docs/nope.md")

    def test_all_links_ok_and_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "a.md", "[b](b.md)\n")
            _write(root, "b.md", "# B\n")
            self.assertEqual(agent.find_broken_links(root), [])
            self.assertEqual(agent.main([str(root)]), 0)
            _write(root, "a.md", "[gone](gone.md)\n")
            self.assertEqual(agent.main([str(root)]), 1)


if __name__ == "__main__":
    unittest.main()
