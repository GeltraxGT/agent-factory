"""Tests for the generated agent. Run: python -m unittest discover -s tests -v"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agent  # noqa: E402

SAMPLE = [
    "a1b2c3d feat: add export button",
    "e4f5a6b fix(parser): handle empty input",
    "c7d8e9f docs: update install guide",
    "0123abc chore: bump version",
    "a plain activity line",
    "",
]


class ReporterTests(unittest.TestCase):
    def test_groups_by_conventional_prefix(self):
        grouped = agent.group_lines(SAMPLE)
        self.assertEqual(grouped["feat"], ["add export button (`a1b2c3d`)"])
        self.assertEqual(grouped["fix"], ["parser: handle empty input (`e4f5a6b`)"])
        self.assertEqual(grouped["docs"], ["update install guide (`c7d8e9f`)"])
        self.assertEqual(len(grouped["other"]), 2)

    def test_changelog_markdown_sections(self):
        changelog = agent.build_changelog(SAMPLE)
        for heading in ("# Changelog", "## Features", "## Fixes",
                        "## Documentation", "## Other"):
            self.assertIn(heading, changelog)
        self.assertIn("- add export button", changelog)

    def test_empty_input_is_honest(self):
        self.assertIn("No entries.", agent.build_changelog(["", "  "]))

    def test_plain_lines_without_hash(self):
        grouped = agent.group_lines(["feat: shiny thing", "random note"])
        self.assertEqual(grouped["feat"], ["shiny thing"])
        self.assertEqual(grouped["other"], ["random note"])


if __name__ == "__main__":
    unittest.main()
