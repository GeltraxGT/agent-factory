"""Generated agent. See README.md for provenance and limits."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

AGENT_NAME = 'changelog-reporter'
DESCRIPTION = 'generate a weekly changelog report from commits'
ARCHETYPE = 'reporter'

# (conventional-commit prefix, section heading) in display order.
GROUPS = (
    ("feat", "Features"),
    ("fix", "Fixes"),
    ("docs", "Documentation"),
    ("other", "Other"),
)

_HASH_RE = re.compile(r"^([0-9a-fA-F]{7,40})\s+(.+)$")
_PREFIX_RE = re.compile(
    r"^(feat|fix|docs|chore|refactor|test|style|perf|build|ci|revert)"
    r"(?:\(([^)]*)\))?!?:\s*(.+)$"
)


def parse_line(line):
    """Parse one activity line into (group, entry_text).

    Accepts ``hash subject`` lines (as from ``git log --oneline``) and
    plain lines. Returns None for blank lines.
    """
    text = line.strip()
    if not text:
        return None
    commit_hash = None
    match = _HASH_RE.match(text)
    if match:
        commit_hash, text = match.group(1), match.group(2).strip()
    group = "other"
    prefix = _PREFIX_RE.match(text)
    if prefix:
        kind, scope, rest = prefix.group(1), prefix.group(2), prefix.group(3)
        if kind in ("feat", "fix", "docs"):
            group = kind
            text = (scope + ": " + rest) if scope else rest
        # Other conventional prefixes keep their full subject under Other.
    if commit_hash:
        text = "{} (`{}`)".format(text, commit_hash)
    return group, text


def group_lines(lines):
    """Group activity lines by conventional-commit prefix.

    Returns a dict mapping each of ``feat``/``fix``/``docs``/``other``
    to a list of entry strings, preserving input order.
    """
    grouped = {key: [] for key, _heading in GROUPS}
    for line in lines:
        parsed = parse_line(line)
        if parsed is not None:
            group, text = parsed
            grouped[group].append(text)
    return grouped


def build_changelog(lines, title="Changelog"):
    """Build a Markdown changelog from activity *lines*."""
    grouped = group_lines(lines)
    parts = ["# " + title, ""]
    if not any(grouped.values()):
        parts.append("No entries.")
        return "\n".join(parts) + "\n"
    for key, heading in GROUPS:
        entries = grouped[key]
        if not entries:
            continue
        parts.append("## " + heading)
        parts.append("")
        parts.extend("- " + entry for entry in entries)
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog=AGENT_NAME,
        description=(
            "Turn a commits/activity file into a Markdown changelog "
            "grouped by conventional-commit prefix. "
            "Original request: " + DESCRIPTION
        ),
    )
    parser.add_argument("input", nargs="?", default=None,
                        help="activity text file to read")
    parser.add_argument("--stdin", action="store_true",
                        help="read activity lines from standard input")
    parser.add_argument("--title", default="Changelog",
                        help="changelog title (default: Changelog)")
    parser.add_argument("--out", default=None,
                        help="write the changelog to this file instead "
                             "of printing it")
    args = parser.parse_args(argv)

    if args.stdin:
        lines = sys.stdin.read().splitlines()
    elif args.input:
        try:
            lines = Path(args.input).read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            print("error: cannot read {}: {}".format(args.input, exc),
                  file=sys.stderr)
            return 1
    else:
        parser.error("give an input file or --stdin")

    changelog = build_changelog(lines, title=args.title)
    if args.out:
        Path(args.out).write_text(changelog, encoding="utf-8")
        print("Wrote " + args.out)
    else:
        sys.stdout.write(changelog)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
