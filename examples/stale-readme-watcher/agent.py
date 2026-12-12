"""Generated agent. See README.md for provenance and limits."""

from __future__ import annotations

import argparse
import fnmatch
import os
import time
from datetime import datetime
from pathlib import Path

AGENT_NAME = 'stale-readme-watcher'
DESCRIPTION = 'watch my repos for stale READMEs'
ARCHETYPE = 'watcher'

_SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}


def _to_timestamp(now):
    if now is None:
        return time.time()
    if isinstance(now, datetime):
        return now.timestamp()
    return float(now)


def find_stale(root, pattern="README.md", days=90, now=None):
    """Return files under *root* matching *pattern* older than *days*.

    *pattern* is a filename glob (for example ``README.md`` or ``*.md``);
    if it contains a ``/`` it is matched against the path relative to
    *root* instead. *now* may be a Unix timestamp or a datetime, which
    makes the function easy to test. Returns a list of dicts with
    ``path`` (relative to *root*), ``age_days``, and ``modified``
    (Unix timestamp), sorted by path.
    """
    root = Path(root)
    now_ts = _to_timestamp(now)
    stale = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            relative = path.relative_to(root)
            if "/" in pattern:
                matched = fnmatch.fnmatch(relative.as_posix(), pattern)
            else:
                matched = fnmatch.fnmatch(filename, pattern)
            if not matched:
                continue
            modified = path.stat().st_mtime
            age_days = (now_ts - modified) / 86400.0
            if age_days > days:
                stale.append(
                    {
                        "path": relative.as_posix(),
                        "age_days": age_days,
                        "modified": modified,
                    }
                )
    return sorted(stale, key=lambda item: item["path"])


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog=AGENT_NAME,
        description=(
            "Report files matching a pattern that have not been "
            "modified in more than --days days. Original request: "
            + DESCRIPTION
        ),
    )
    parser.add_argument("root", nargs="?", default=".",
                        help="directory tree to scan (default: .)")
    parser.add_argument("--pattern", default="README.md",
                        help="filename glob to match (default: README.md)")
    parser.add_argument("--days", type=float, default=90,
                        help="staleness threshold in days (default: 90)")
    args = parser.parse_args(argv)

    if not Path(args.root).is_dir():
        parser.error("not a directory: " + args.root)

    stale = find_stale(args.root, pattern=args.pattern, days=args.days)
    if not stale:
        print(
            "No stale {pattern} files older than {days:g} days under {root}.".format(
                pattern=args.pattern, days=args.days, root=args.root
            )
        )
        return 0
    print(
        "{count} stale {pattern} file(s) older than {days:g} days:".format(
            count=len(stale), pattern=args.pattern, days=args.days
        )
    )
    for item in stale:
        print("  {path}  ({age:.0f} days old)".format(
            path=item["path"], age=item["age_days"]))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
