"""Generated agent. See README.md for provenance and limits."""

from __future__ import annotations

import argparse
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

AGENT_NAME = 'link-checker'
DESCRIPTION = 'check all links in my docs and report broken ones'
ARCHETYPE = 'crawler'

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
