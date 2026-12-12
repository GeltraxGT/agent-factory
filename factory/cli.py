"""Command line interface for Agent Factory.

    python -m factory build "<description>" [--out DIR] [--name NAME]
        [--archetype ARCHETYPE] [--create] [--owner OWNER]
    python -m factory archetypes

Exit codes: 0 success, 2 honest refusal (description could not be
classified), 1 error (including usage errors).

Dry-run by default: ``build`` only writes the generated project locally.
``--create`` additionally publishes it as a GitHub repo. The token is
read from ``GITHUB_TOKEN``/``GH_TOKEN`` only, and is checked *before*
anything is classified or written, so a missing token fails fast with
no side effects.

Slices A/B (``factory.classify`` / ``factory.generate``) are imported
lazily inside the build path, so ``--help`` and ``archetypes`` work
even before they land. If they are missing when a build needs them,
the CLI says so and exits 1 instead of guessing.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

# The five archetypes from CONTRACT.md. Used for --archetype choices and
# as the fallback listing when factory.classify has not landed yet; when
# it has, its ARCHETYPES is authoritative for the listing.
FALLBACK_ARCHETYPES = ("watcher", "healer", "reporter", "transformer", "crawler")

ARCHETYPE_DESCRIPTIONS = {
    "watcher": "observes state and reports staleness/drift (e.g. stale READMEs)",
    "healer": "detects missing/broken basics and repairs them (dry-run default)",
    "reporter": "summarises activity/data into a report (e.g. changelog)",
    "transformer": "converts input files/data into another form",
    "crawler": "walks links/pages/files and checks what it finds (e.g. links)",
}

DEFAULT_OWNER = "GeltraxGT"

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")


class _Parser(argparse.ArgumentParser):
    """ArgumentParser that exits 1 on usage errors.

    Exit code 2 is reserved for honest classification refusals, so
    argparse's default usage-error code would be ambiguous.
    """

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, "%s: error: %s\n" % (self.prog, message))


def _build_parser():
    parser = _Parser(
        prog="factory",
        description=(
            "Agent Factory: describe an agent in one line; get a complete, "
            "working agent project scaffolded from honest templates."
        ),
    )
    subparsers = parser.add_subparsers(dest="command")

    build = subparsers.add_parser(
        "build",
        help="classify a description and scaffold the agent project",
        description=(
            "Classify DESCRIPTION into an archetype (printing the evidence), "
            "generate the project, and write it locally. Dry-run by default: "
            "no network. With --create, also publish it as a GitHub repo; "
            "the token is read from GITHUB_TOKEN/GH_TOKEN and checked first, "
            "before anything is written, so a missing token fails fast."
        ),
    )
    build.add_argument("description", help="one-line description of the agent")
    build.add_argument(
        "--out",
        metavar="DIR",
        help="output directory (default: ./<name>); must not exist or be empty",
    )
    build.add_argument(
        "--name",
        metavar="NAME",
        help="project/repo name (default: slugified from the description)",
    )
    build.add_argument(
        "--archetype",
        choices=list(FALLBACK_ARCHETYPES),
        help="override classification and build this archetype",
    )
    build.add_argument(
        "--create",
        action="store_true",
        help=(
            "also create a GitHub repo and push the generated files "
            "(token from GITHUB_TOKEN/GH_TOKEN env only; checked before "
            "anything is written)"
        ),
    )
    build.add_argument(
        "--owner",
        default=DEFAULT_OWNER,
        metavar="OWNER",
        help="GitHub owner for --create (default: %(default)s)",
    )

    subparsers.add_parser(
        "archetypes",
        help="list the five archetypes",
        description="List the archetypes the factory can build.",
    )
    return parser


# --- lazy slice loaders (patched by tests to simulate missing slices) ---


def _load_classify():
    """Return (classify, slugify_name, ARCHETYPES) from Slice A."""
    from .classify import ARCHETYPES, classify, slugify_name

    return classify, slugify_name, ARCHETYPES


def _load_generate():
    """Return generate_project from Slice B."""
    from .generate import generate_project

    return generate_project


def _load_publish():
    from .publish import publish_project

    return publish_project


def _known_archetypes():
    try:
        _, _, archetypes = _load_classify()
    except Exception:
        return list(FALLBACK_ARCHETYPES)
    return list(archetypes)


def _cmd_archetypes():
    print("Archetypes the factory can build:")
    for archetype in _known_archetypes():
        description = ARCHETYPE_DESCRIPTIONS.get(archetype, "")
        print("  %-12s %s" % (archetype, description))
    print()
    print('Build one with: python -m factory build "<description>"')
    return 0


def _print_classification(classification):
    archetype = getattr(classification, "archetype", None)
    confidence = getattr(classification, "confidence", None)
    evidence = getattr(classification, "evidence", None) or []
    scores = getattr(classification, "scores", None) or {}
    if archetype:
        line = "Archetype: %s" % archetype
        if isinstance(confidence, (int, float)):
            line += " (confidence %.2f)" % confidence
        print(line)
    if evidence:
        print("Evidence:")
        for item in evidence:
            print("  - %s" % item)
    if scores:
        ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
        print(
            "Scores: "
            + ", ".join("%s=%.2f" % (name, score) for name, score in ranked)
        )


def _valid_name(name):
    return bool(name) and len(name) <= 100 and bool(_NAME_RE.match(name))


def _valid_owner(owner):
    return bool(owner) and len(owner) <= 39 and bool(_OWNER_RE.match(owner))


def _validate_files(files):
    """Return an error string if the generated file map is unsafe."""
    if not isinstance(files, dict) or not files:
        return "generator returned no files"
    for path, content in files.items():
        if not isinstance(path, str) or not path:
            return "generator returned an empty file path"
        parts = path.replace("\\", "/").split("/")
        if path.startswith(("/", "\\")) or ".." in parts or "" in parts:
            return "generator returned an unsafe file path: %r" % (path,)
        if not isinstance(content, str):
            return "generator returned non-text content for %r" % (path,)
    return None


def _cmd_build(args, classify_fn, generate_fn, publish_fn, environ):
    description = args.description.strip()
    if not description:
        print("error: description must not be empty", file=sys.stderr)
        return 1
    if not _valid_owner(args.owner):
        print("error: invalid --owner %r" % (args.owner,), file=sys.stderr)
        return 1
    if args.name is not None and not _valid_name(args.name):
        print(
            "error: invalid --name %r (letters, digits, '.', '_' and '-', "
            "starting with a letter or digit)" % (args.name,),
            file=sys.stderr,
        )
        return 1

    # Fail fast on --create: check the token before classifying or
    # writing anything, so a missing token has no side effects.
    token = None
    if args.create:
        token = environ.get("GITHUB_TOKEN") or environ.get("GH_TOKEN")
        if not token:
            print(
                "error: --create needs a GitHub token in the GITHUB_TOKEN "
                "or GH_TOKEN environment variable; nothing was written",
                file=sys.stderr,
            )
            return 1

    # Resolve Slice A lazily. An explicit --archetype plus --name can
    # proceed without it; anything else needs it and fails honestly.
    slugify_fn = None
    if classify_fn is None:
        try:
            classify_fn, slugify_fn, _ = _load_classify()
        except Exception as exc:
            if not (args.archetype and args.name):
                print(
                    "error: factory.classify is not available yet (%s); "
                    "classification cannot run. Pass both --archetype and "
                    "--name to build without it." % (exc,),
                    file=sys.stderr,
                )
                return 1
            classify_fn = None

    classification = None
    if classify_fn is not None:
        try:
            classification = classify_fn(description)
        except Exception as exc:
            print("error: classification failed: %s" % (exc,), file=sys.stderr)
            return 1

    if args.archetype:
        if classification is None:
            classification = SimpleNamespace(
                archetype=args.archetype,
                confidence=1.0,
                evidence=[
                    "archetype set explicitly via --archetype (user override); "
                    "classification not run"
                ],
                scores={},
                refusal_reason=None,
            )
        else:
            original = getattr(classification, "archetype", None)
            evidence = list(getattr(classification, "evidence", None) or [])
            if original != args.archetype:
                if original:
                    evidence.append(
                        "archetype overridden via --archetype: %s -> %s "
                        "(user override)" % (original, args.archetype)
                    )
                else:
                    evidence.append(
                        "classification refused, but --archetype %s was "
                        "given (user override)" % args.archetype
                    )
            classification = SimpleNamespace(
                archetype=args.archetype,
                confidence=getattr(classification, "confidence", 0.0),
                evidence=evidence,
                scores=getattr(classification, "scores", {}) or {},
                refusal_reason=None,
            )
    elif classification is None or not getattr(classification, "archetype", None):
        # Honest refusal: say why, name the closest match via scores,
        # write nothing, exit 2.
        print("Refused: this description could not be classified honestly.")
        reason = getattr(classification, "refusal_reason", None)
        if reason:
            print("Reason: %s" % reason)
        if classification is not None:
            _print_classification(classification)
        print(
            "Try naming what the agent does (watch, repair, report, "
            "convert, crawl), or force one with --archetype."
        )
        return 2

    _print_classification(classification)

    name = args.name
    if name is None:
        if slugify_fn is None:
            # classify_fn was injected without slugify; try the module.
            try:
                _, slugify_fn, _ = _load_classify()
            except Exception as exc:
                print(
                    "error: factory.classify.slugify_name is not available "
                    "(%s); pass --name explicitly" % (exc,),
                    file=sys.stderr,
                )
                return 1
        name = slugify_fn(description)
        if not _valid_name(name):
            print(
                "error: slugified name %r is not a valid project name; "
                "pass --name explicitly" % (name,),
                file=sys.stderr,
            )
            return 1
    print("Name: %s" % name)

    out_dir = Path(args.out) if args.out else Path.cwd() / name
    if out_dir.exists():
        if not out_dir.is_dir():
            print(
                "error: output path %s exists and is not a directory" % out_dir,
                file=sys.stderr,
            )
            return 1
        if any(out_dir.iterdir()):
            print(
                "error: output directory %s already exists and is not "
                "empty; refusing to overwrite it" % out_dir,
                file=sys.stderr,
            )
            return 1

    if generate_fn is None:
        try:
            generate_fn = _load_generate()
        except Exception as exc:
            print(
                "error: factory.generate is not available yet (%s); "
                "nothing was written" % (exc,),
                file=sys.stderr,
            )
            return 1

    try:
        files = generate_fn(description, classification, name)
    except Exception as exc:
        print(
            "error: generation failed: %s; nothing was written" % (exc,),
            file=sys.stderr,
        )
        return 1
    problem = _validate_files(files)
    if problem:
        print("error: %s; nothing was written" % problem, file=sys.stderr)
        return 1

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        for path in sorted(files):
            target = out_dir / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(files[path], encoding="utf-8", newline="\n")
    except OSError as exc:
        print(
            "error: could not write to %s: %s (some files may already "
            "have been written)" % (out_dir, exc),
            file=sys.stderr,
        )
        return 1

    print("Wrote %d files to %s:" % (len(files), out_dir))
    for path in sorted(files):
        print("  %s" % path)

    if args.create:
        try:
            if publish_fn is None:
                publish_fn = _load_publish()
            url = publish_fn(files, name, args.owner, token, description)
        except Exception as exc:
            message = str(exc)
            if token and token in message:
                message = message.replace(token, "[redacted]")
            print(
                "error: publish failed: %s\n"
                "The generated project is still on disk at %s."
                % (message, out_dir),
                file=sys.stderr,
            )
            return 1
        print("Published: %s" % url)

    print("Next steps:")
    print("  cd %s" % out_dir)
    print("  python agent.py --help")
    print("  python -m unittest discover -s tests -v")
    if not args.create:
        print(
            "  To publish it as a GitHub repo, re-run this command with "
            "--create and a fresh --out directory (this one is now "
            "non-empty and will not be overwritten), with GITHUB_TOKEN "
            "or GH_TOKEN set."
        )
    return 0


def main(argv=None, classify_fn=None, generate_fn=None, publish_fn=None, environ=None):
    """Run the CLI and return an exit code (0 success, 2 refusal, 1 error).

    ``classify_fn``/``generate_fn``/``publish_fn`` are dependency
    injection points for tests; when None, the real slice modules are
    imported lazily. ``environ`` defaults to ``os.environ``.
    """
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # --help exits 0; usage errors exit 1 (see _Parser.error).
        return int(exc.code or 0)

    if args.command == "archetypes":
        return _cmd_archetypes()
    if args.command == "build":
        return _cmd_build(
            args,
            classify_fn=classify_fn,
            generate_fn=generate_fn,
            publish_fn=publish_fn,
            environ=os.environ if environ is None else environ,
        )
    parser.print_help(sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
