"""Templates for the five Agent Factory archetypes.

Everything here is pure string rendering: no I/O, no network, stdlib only.
The generated ``agent.py`` for each archetype is also stdlib only, runs
offline, and exposes its core logic as importable functions so the
generated tests can exercise it directly.

Name and description are interpolated into generated Python exclusively
through ``repr()``, so quotes, newlines, and unicode in a description can
never break (or inject into) the generated code.
"""

from __future__ import annotations

import json
import re

ARCHETYPES = ("watcher", "healer", "reporter", "transformer", "crawler")

# Human-facing summary, example invocation, and archetype-specific limit
# for each template. Used in the generated README.
ARCHETYPE_INFO = {
    "watcher": {
        "summary": (
            "Scans a directory tree and reports files matching a pattern "
            "whose modification time is older than a threshold "
            "(default: `README.md` files older than 90 days). "
            "Exits 1 when stale files are found, 0 otherwise, so it can "
            "gate a CI job."
        ),
        "usage": "python agent.py . --pattern README.md --days 90",
        "limit": (
            "Staleness is judged by file modification time only; it does "
            "not read file contents or git history."
        ),
    },
    "healer": {
        "summary": (
            "Checks a repository directory for `README.md`, `LICENSE`, "
            "and `.gitignore`, and reports which are missing. Dry-run by "
            "default: nothing is written unless `--apply` is passed, and "
            "existing files are never overwritten."
        ),
        "usage": "python agent.py .            # dry-run report\n"
                 "python agent.py . --apply    # create the missing files",
        "limit": (
            "It only checks for the presence of those three files, not "
            "their quality, and the defaults it creates are starting "
            "points to edit, not finished documents."
        ),
    },
    "reporter": {
        "summary": (
            "Reads a commits/activity text file (lines of the form "
            "`hash subject`, or plain lines) or standard input, and "
            "produces a Markdown changelog grouped by conventional-commit "
            "prefix: feat, fix, docs, and everything else."
        ),
        "usage": "python agent.py commits.txt\n"
                 "git log --oneline | python agent.py --stdin",
        "limit": (
            "Grouping is lexical: only `feat:`, `fix:`, and `docs:` "
            "prefixes get their own sections; every other line lands "
            "under Other."
        ),
    },
    "transformer": {
        "summary": (
            "Converts between CSV and JSON files, detecting the direction "
            "from the input file extension (`.csv` becomes `.json` and "
            "vice versa). `--out` chooses the output path; otherwise the "
            "input name is reused with the other extension."
        ),
        "usage": "python agent.py data.csv\n"
                 "python agent.py data.json --out data.csv",
        "limit": (
            "CSV values are strings, so numbers and booleans come back "
            "from a round trip as strings; JSON input must be a list of "
            "objects (or a single object)."
        ),
    },
    "crawler": {
        "summary": (
            "Extracts links from Markdown files under a directory and "
            "checks that local relative links point at files that exist. "
            "Reports broken links and exits 1 if any are found. "
            "`--http` additionally sends HEAD requests to http(s) links; "
            "without it, nothing touches the network."
        ),
        "usage": "python agent.py .\n"
                 "python agent.py . --http    # also check http(s) links",
        "limit": (
            "It understands inline Markdown links and autolinks, not "
            "reference-style link definitions or raw HTML anchors."
        ),
    },
}


def _fill(template: str, name: str, description: str, archetype: str) -> str:
    """Interpolate name/description/archetype into a Python template.

    Values go in as ``repr()`` literals. The description is substituted
    last so a description that happens to contain a placeholder token is
    never re-processed.
    """
    out = template.replace("__ARCHETYPE_REPR__", repr(archetype))
    out = out.replace("__NAME_REPR__", repr(name))
    out = out.replace("__DESCRIPTION_REPR__", repr(description))
    return out


def render_agent(archetype: str, name: str, description: str) -> str:
    """Return the generated ``agent.py`` source for an archetype."""
    return _fill(_AGENT_TEMPLATES[archetype], name, description, archetype)


def render_tests(archetype: str) -> str:
    """Return the generated ``tests/test_agent.py`` source."""
    return _TEST_TEMPLATES[archetype]


def _project_slug(name: str) -> str:
    """A PEP 508-safe project name derived from the display name."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip().lower()).strip("-._")
    if not slug:
        slug = "my-agent"
    if slug[0].isdigit():
        slug = "agent-" + slug
    return slug


def render_readme(
    name: str, description: str, archetype: str, evidence: list[str]
) -> str:
    """The generated README: honest about provenance and limits."""
    info = ARCHETYPE_INFO[archetype]
    # Blockquote the original description line by line so arbitrary
    # Markdown/newlines in it stay quoted rather than restructuring
    # this document.
    quoted = "\n".join(
        "> " + line if line.strip() else ">"
        for line in description.strip().splitlines()
    ) or "> (no description provided)"
    if evidence:
        evidence_lines = "\n".join(f"- {item}" for item in evidence)
    else:
        evidence_lines = "- No classification evidence was provided."
    return f"""# {name}

Generated by Agent Factory from a one-line description, using the
**{archetype}** archetype template.

## Original description

{quoted}

## Why this archetype

Agent Factory classified the description as a `{archetype}` based on
these cues:

{evidence_lines}

## What it does

{info["summary"]}

## Run it

```bash
python agent.py --help
{info["usage"]}
```

## Test it

```bash
python -m unittest discover -s tests -v
```

## Honest limits

- This project is **template-bounded**: it was scaffolded from the
  `{archetype}` template, not written from scratch for the description
  above. It does the template's job well; it may not capture every
  nuance of the original request. Read `agent.py` and adapt it.
- {info["limit"]}
- Classification was lexical (keyword cues, listed above); no LLM was
  required or called to generate this project.
- Standard library only, Python 3.10+. It runs offline; the only
  network use anywhere is the crawler's opt-in `--http` check.
- Where the agent would write files, it is dry-run by default or only
  writes to a path you explicitly name.

## Licence

MIT. See `LICENSE`.
"""


def render_license() -> str:
    return """MIT License

Copyright (c) 2026 GeltraxGT

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def render_gitignore() -> str:
    return """__pycache__/
*.py[cod]
.pytest_cache/
.venv/
venv/
dist/
build/
*.egg-info/
.DS_Store
"""


def render_ci() -> str:
    return """name: CI

on:
  push:
  pull_request:

jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.10", "3.12"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      - name: Run tests
        run: python -m unittest discover -s tests -v
"""


def render_pyproject(name: str, description: str) -> str:
    # One-line, length-capped description; json.dumps produces a string
    # literal that is also valid TOML basic-string syntax.
    one_line = " ".join(description.split())[:200] or "Generated agent."
    return f"""[build-system]
requires = ["setuptools>=61"]
build-backend = "setuptools.build_meta"

[project]
name = {json.dumps(_project_slug(name))}
version = "0.1.0"
description = {json.dumps(one_line, ensure_ascii=False)}
readme = "README.md"
requires-python = ">=3.10"
license = {{ text = "MIT" }}
dependencies = []

[tool.setuptools]
py-modules = ["agent"]
"""


# ---------------------------------------------------------------------------
# Generated agent.py templates. Placeholders __NAME_REPR__,
# __DESCRIPTION_REPR__, and __ARCHETYPE_REPR__ are replaced with repr()
# literals by _fill(). Each template is stdlib only and runnable offline.
# ---------------------------------------------------------------------------

_WATCHER_AGENT = r'''"""Generated agent. See README.md for provenance and limits."""

from __future__ import annotations

import argparse
import fnmatch
import os
import time
from datetime import datetime
from pathlib import Path

AGENT_NAME = __NAME_REPR__
DESCRIPTION = __DESCRIPTION_REPR__
ARCHETYPE = __ARCHETYPE_REPR__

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
'''

_HEALER_AGENT = r'''"""Generated agent. See README.md for provenance and limits."""

from __future__ import annotations

import argparse
from pathlib import Path

AGENT_NAME = __NAME_REPR__
DESCRIPTION = __DESCRIPTION_REPR__
ARCHETYPE = __ARCHETYPE_REPR__

REQUIRED_FILES = ("README.md", "LICENSE", ".gitignore")


def _defaults(root):
    name = Path(root).resolve().name or "my-project"
    return {
        "README.md": (
            "# " + name + "\n\n"
            "TODO: describe what this project does, how to run it, "
            "and how to test it.\n"
        ),
        "LICENSE": (
            "MIT License\n\n"
            "Copyright (c) the project authors\n\n"
            "Permission is hereby granted, free of charge, to any person "
            "obtaining a copy of this software and associated documentation "
            "files (the \"Software\"), to deal in the Software without "
            "restriction, including without limitation the rights to use, "
            "copy, modify, merge, publish, distribute, sublicense, and/or "
            "sell copies of the Software, and to permit persons to whom "
            "the Software is furnished to do so, subject to the following "
            "conditions:\n\n"
            "The above copyright notice and this permission notice shall "
            "be included in all copies or substantial portions of the "
            "Software.\n\n"
            "THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY "
            "KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE "
            "WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR "
            "PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS "
            "OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR "
            "OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR "
            "OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE "
            "SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.\n"
        ),
        ".gitignore": (
            "__pycache__/\n*.py[cod]\n.pytest_cache/\n.venv/\nvenv/\n"
            "dist/\nbuild/\n*.egg-info/\n.DS_Store\n"
        ),
    }


def check_repo(root):
    """Return the required files missing from *root*, in a fixed order."""
    root = Path(root)
    return [name for name in REQUIRED_FILES if not (root / name).is_file()]


# Alias with the other natural name for the same check.
find_missing = check_repo


def heal(root, apply=False):
    """Report (and with *apply*, create) the missing required files.

    Dry-run by default: with ``apply=False`` nothing is written.
    Existing files are never overwritten. Returns a dict with
    ``missing``, ``created``, and ``would_create`` lists of filenames.
    """
    root = Path(root)
    missing = check_repo(root)
    created = []
    if apply:
        defaults = _defaults(root)
        for name in missing:
            target = root / name
            if target.exists():
                continue
            target.write_text(defaults[name], encoding="utf-8")
            created.append(name)
    return {
        "missing": missing,
        "created": created,
        "would_create": [] if apply else list(missing),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog=AGENT_NAME,
        description=(
            "Check a repository for README.md, LICENSE, and .gitignore; "
            "report what is missing. Dry-run unless --apply is given. "
            "Original request: " + DESCRIPTION
        ),
    )
    parser.add_argument("root", nargs="?", default=".",
                        help="repository directory to check (default: .)")
    parser.add_argument("--apply", action="store_true",
                        help="create the missing files with sensible defaults")
    args = parser.parse_args(argv)

    if not Path(args.root).is_dir():
        parser.error("not a directory: " + args.root)

    result = heal(args.root, apply=args.apply)
    if not result["missing"]:
        print("All required files present: " + ", ".join(REQUIRED_FILES))
        return 0
    if args.apply:
        for name in result["created"]:
            print("Created " + name)
        return 0
    print("Missing required file(s):")
    for name in result["missing"]:
        print("  " + name)
    print("Dry-run: nothing written. Re-run with --apply to create them.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
'''

_REPORTER_AGENT = r'''"""Generated agent. See README.md for provenance and limits."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

AGENT_NAME = __NAME_REPR__
DESCRIPTION = __DESCRIPTION_REPR__
ARCHETYPE = __ARCHETYPE_REPR__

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
'''

_TRANSFORMER_AGENT = r'''"""Generated agent. See README.md for provenance and limits."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from io import StringIO
from pathlib import Path

AGENT_NAME = __NAME_REPR__
DESCRIPTION = __DESCRIPTION_REPR__
ARCHETYPE = __ARCHETYPE_REPR__


def csv_to_records(text):
    """Parse CSV text into a list of dicts (all values are strings)."""
    reader = csv.DictReader(text.splitlines())
    return [dict(row) for row in reader]


def records_to_csv(records):
    """Render a list of dicts as CSV text.

    Columns are the union of keys, in first-seen order. Nested values
    are JSON-encoded; None becomes an empty cell.
    """
    if isinstance(records, dict):
        records = [records]
    if not isinstance(records, list) or not all(
        isinstance(record, dict) for record in records
    ):
        raise ValueError("JSON input must be a list of objects or one object")
    fieldnames = []
    for record in records:
        for key in record:
            if key not in fieldnames:
                fieldnames.append(key)
    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for record in records:
        row = {}
        for key in fieldnames:
            value = record.get(key, "")
            if value is None:
                value = ""
            elif isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            row[key] = value
        writer.writerow(row)
    return buffer.getvalue()


def convert(input_path, output_path=None):
    """Convert a CSV file to JSON or a JSON file to CSV.

    Direction is detected from the input extension. When *output_path*
    is omitted, the input name is reused with the other extension.
    Returns the output path as a string.
    """
    source = Path(input_path)
    suffix = source.suffix.lower()
    if suffix not in (".csv", ".json"):
        raise ValueError(
            "cannot tell how to convert {!r}: extension must be "
            ".csv or .json".format(source.name)
        )
    target = (
        Path(output_path)
        if output_path
        else source.with_suffix(".json" if suffix == ".csv" else ".csv")
    )
    text = source.read_text(encoding="utf-8")
    if suffix == ".csv":
        records = csv_to_records(text)
        target.write_text(
            json.dumps(records, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    else:
        records = json.loads(text)
        target.write_text(records_to_csv(records), encoding="utf-8", newline="")
    return str(target)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog=AGENT_NAME,
        description=(
            "Convert CSV to JSON or JSON to CSV, detected by file "
            "extension. Original request: " + DESCRIPTION
        ),
    )
    parser.add_argument("input", help="input .csv or .json file")
    parser.add_argument("--out", default=None,
                        help="output path (default: input name with the "
                             "other extension)")
    args = parser.parse_args(argv)

    try:
        written = convert(args.input, args.out)
    except (OSError, ValueError) as exc:
        print("error: {}".format(exc), file=sys.stderr)
        return 1
    print("Wrote " + written)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

_CRAWLER_AGENT = r'''"""Generated agent. See README.md for provenance and limits."""

from __future__ import annotations

import argparse
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

AGENT_NAME = __NAME_REPR__
DESCRIPTION = __DESCRIPTION_REPR__
ARCHETYPE = __ARCHETYPE_REPR__

_SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
_INLINE_LINK_RE = re.compile(r"!?\[[^\]]*\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)")
_AUTOLINK_RE = re.compile(r"<((?:https?://)[^>\s]+)>")


def extract_links(text):
    """Extract link targets from Markdown *text*, in order.

    Handles inline links, images, and http(s) autolinks. Angle-bracket
    targets (``[text](<url>)``) are unwrapped.
    """
    links = []
    for match in _INLINE_LINK_RE.finditer(text):
        target = match.group(1).strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1]
        links.append(target)
    for match in _AUTOLINK_RE.finditer(text):
        if match.group(1) not in links:
            links.append(match.group(1))
    return links


def _check_http(url, timeout):
    request = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return None if response.status < 400 else "HTTP %s" % response.status
    except urllib.error.HTTPError as exc:
        return "HTTP %s" % exc.code
    except (urllib.error.URLError, OSError) as exc:
        return str(exc)


def check_links(root, check_http=False, timeout=5):
    """Check links in Markdown files under *root*.

    Local relative links must point at an existing file (fragments and
    query strings are ignored; in-page ``#anchor`` links are skipped).
    http(s) links are only requested when *check_http* is true.
    Returns a dict with ``checked`` (local links examined),
    ``external_skipped``, and ``broken``: a list of dicts with
    ``source`` (relative to *root*), ``link``, and ``reason``.
    """
    root = Path(root)
    broken = []
    checked = 0
    external_skipped = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for filename in sorted(filenames):
            if not filename.lower().endswith((".md", ".markdown")):
                continue
            source = Path(dirpath) / filename
            text = source.read_text(encoding="utf-8", errors="replace")
            for link in extract_links(text):
                if link.startswith(("#", "mailto:", "tel:")):
                    continue
                if link.startswith(("http://", "https://")):
                    if not check_http:
                        external_skipped += 1
                        continue
                    checked += 1
                    reason = _check_http(link, timeout)
                    if reason:
                        broken.append({
                            "source": source.relative_to(root).as_posix(),
                            "link": link,
                            "reason": reason,
                        })
                    continue
                target = urllib.parse.unquote(
                    link.split("#", 1)[0].split("?", 1)[0]
                )
                if not target:
                    continue
                checked += 1
                resolved = (source.parent / target).resolve()
                if not resolved.exists():
                    broken.append({
                        "source": source.relative_to(root).as_posix(),
                        "link": link,
                        "reason": "target does not exist",
                    })
    return {
        "checked": checked,
        "external_skipped": external_skipped,
        "broken": sorted(broken, key=lambda item: (item["source"], item["link"])),
    }


def find_broken_links(root, check_http=False, timeout=5):
    """Return just the broken-link list from check_links()."""
    return check_links(root, check_http=check_http, timeout=timeout)["broken"]


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog=AGENT_NAME,
        description=(
            "Check that local links in Markdown files exist. "
            "Original request: " + DESCRIPTION
        ),
    )
    parser.add_argument("root", nargs="?", default=".",
                        help="directory to scan for Markdown (default: .)")
    parser.add_argument("--http", action="store_true",
                        help="also send HEAD requests to http(s) links "
                             "(off by default; the only network use)")
    args = parser.parse_args(argv)

    if not Path(args.root).is_dir():
        parser.error("not a directory: " + args.root)

    result = check_links(args.root, check_http=args.http)
    broken = result["broken"]
    if broken:
        print("{} broken link(s):".format(len(broken)))
        for item in broken:
            print("  {source}: {link} ({reason})".format(**item))
        return 1
    print(
        "No broken links. Checked {checked} link(s); "
        "{skipped} external link(s) skipped (use --http to check them).".format(
            checked=result["checked"], skipped=result["external_skipped"]
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


# ---------------------------------------------------------------------------
# Generated tests/test_agent.py templates. They import the generated
# agent.py (inserting the project root on sys.path so discovery works
# from anywhere) and exercise its core logic in temp directories.
# No test touches the network.
# ---------------------------------------------------------------------------

_TEST_HEADER = '''"""Tests for the generated agent. Run: python -m unittest discover -s tests -v"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agent  # noqa: E402

'''

_WATCHER_TESTS = _TEST_HEADER + '''import os
import tempfile
import time


def _write(path, age_days, now):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# readme\\n", encoding="utf-8")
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
'''

_HEALER_TESTS = _TEST_HEADER + '''import tempfile


class HealerTests(unittest.TestCase):
    def test_reports_all_missing_in_empty_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                agent.check_repo(tmp),
                ["README.md", "LICENSE", ".gitignore"],
            )

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = agent.heal(tmp)
            self.assertEqual(result["created"], [])
            self.assertEqual(len(result["would_create"]), 3)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_apply_creates_missing_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Mine\\n", encoding="utf-8")
            result = agent.heal(root, apply=True)
            self.assertEqual(result["created"], ["LICENSE", ".gitignore"])
            self.assertEqual(
                (root / "README.md").read_text(encoding="utf-8"), "# Mine\\n"
            )
            self.assertIn("MIT", (root / "LICENSE").read_text(encoding="utf-8"))
            self.assertEqual(agent.check_repo(root), [])

    def test_cli_dry_run_then_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(agent.main([tmp]), 1)
            self.assertEqual(list(Path(tmp).iterdir()), [])
            self.assertEqual(agent.main([tmp, "--apply"]), 0)
            self.assertEqual(agent.main([tmp]), 0)


if __name__ == "__main__":
    unittest.main()
'''

_REPORTER_TESTS = _TEST_HEADER + '''SAMPLE = [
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
'''

_TRANSFORMER_TESTS = _TEST_HEADER + '''import csv
import io
import json
import tempfile


class TransformerTests(unittest.TestCase):
    def test_csv_to_json_and_back_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "data.csv"
            source.write_text("name,city\\nAda,Paris\\nGrace,NYC\\n",
                              encoding="utf-8")
            json_path = agent.convert(source)
            self.assertEqual(Path(json_path).name, "data.json")
            records = json.loads(Path(json_path).read_text(encoding="utf-8"))
            self.assertEqual(records, [
                {"name": "Ada", "city": "Paris"},
                {"name": "Grace", "city": "NYC"},
            ])
            back = root / "back.csv"
            agent.convert(json_path, back)
            rows = list(csv.DictReader(io.StringIO(
                back.read_text(encoding="utf-8"))))
            self.assertEqual(rows, records)

    def test_json_to_csv_union_of_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "in.json"
            source.write_text(
                json.dumps([{"a": 1}, {"a": 2, "b": "x"}]), encoding="utf-8")
            out = Path(tmp) / "out.csv"
            agent.convert(source, out)
            rows = list(csv.DictReader(io.StringIO(
                out.read_text(encoding="utf-8"))))
            self.assertEqual(rows, [{"a": "1", "b": ""}, {"a": "2", "b": "x"}])

    def test_unknown_extension_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "data.txt"
            source.write_text("hello", encoding="utf-8")
            with self.assertRaises(ValueError):
                agent.convert(source)
            self.assertEqual(agent.main([str(source)]), 1)


if __name__ == "__main__":
    unittest.main()
'''

_CRAWLER_TESTS = _TEST_HEADER + '''import tempfile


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
            _write(root, "docs/guide.md", "# Guide\\n")
            _write(root, "README.md",
                   "[guide](docs/guide.md) [missing](docs/nope.md) "
                   "[anchor](#top) [web](https://example.com)\\n")
            result = agent.check_links(root)
            self.assertEqual(result["checked"], 2)
            self.assertEqual(result["external_skipped"], 1)
            self.assertEqual(len(result["broken"]), 1)
            self.assertEqual(result["broken"][0]["source"], "README.md")
            self.assertEqual(result["broken"][0]["link"], "docs/nope.md")

    def test_all_links_ok_and_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "a.md", "[b](b.md)\\n")
            _write(root, "b.md", "# B\\n")
            self.assertEqual(agent.find_broken_links(root), [])
            self.assertEqual(agent.main([str(root)]), 0)
            _write(root, "a.md", "[gone](gone.md)\\n")
            self.assertEqual(agent.main([str(root)]), 1)


if __name__ == "__main__":
    unittest.main()
'''

_AGENT_TEMPLATES = {
    "watcher": _WATCHER_AGENT,
    "healer": _HEALER_AGENT,
    "reporter": _REPORTER_AGENT,
    "transformer": _TRANSFORMER_AGENT,
    "crawler": _CRAWLER_AGENT,
}

_TEST_TEMPLATES = {
    "watcher": _WATCHER_TESTS,
    "healer": _HEALER_TESTS,
    "reporter": _REPORTER_TESTS,
    "transformer": _TRANSFORMER_TESTS,
    "crawler": _CRAWLER_TESTS,
}
