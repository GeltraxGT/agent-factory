"""Project generation for Agent Factory (Slice B).

``generate_project`` is a pure function: description + classification +
name in, a ``dict[str, str]`` mapping relative path -> text content out.
No I/O, no network, stdlib only. Writing the files (and optionally
publishing them) is the CLI's job.

The classification is duck-typed: anything with ``.archetype`` and
``.evidence`` attributes (Slice A's dataclass) or a dict with those
keys works. This module deliberately does not import
``factory.classify`` so the slices stay independent.
"""

from __future__ import annotations

try:  # Package import (normal path: ``from factory.generate import ...``).
    from .templates import (
        ARCHETYPES,
        render_agent,
        render_ci,
        render_gitignore,
        render_license,
        render_pyproject,
        render_readme,
        render_tests,
    )
except ImportError:  # Direct module import fallback.
    from templates import (  # type: ignore[no-redef]
        ARCHETYPES,
        render_agent,
        render_ci,
        render_gitignore,
        render_license,
        render_pyproject,
        render_readme,
        render_tests,
    )

__all__ = ["ARCHETYPES", "generate_project"]


def _classification_field(classification, field, default=None):
    """Read *field* from a classification object or dict, defensively."""
    if classification is None:
        return default
    if isinstance(classification, dict):
        return classification.get(field, default)
    return getattr(classification, field, default)


def _evidence_list(classification) -> list[str]:
    evidence = _classification_field(classification, "evidence", [])
    if evidence is None:
        return []
    if isinstance(evidence, str):
        return [evidence] if evidence.strip() else []
    return [str(item) for item in evidence]


def generate_project(description, classification, name) -> dict[str, str]:
    """Generate a complete agent project as ``{relative_path: content}``.

    Args:
        description: The original one-line description. It is quoted
            honestly in the generated README and embedded in
            ``agent.py`` as a ``repr()`` literal, so quotes, newlines,
            and unicode are safe.
        classification: Object with ``.archetype``/``.evidence``
            attributes, or a dict with those keys. ``archetype`` must
            be one of the five archetypes; anything else (including a
            refusal's ``None``) raises ``ValueError`` -- the factory
            refuses rather than guessing.
        name: Project display name. Blank names fall back to
            ``my-agent``.

    Returns:
        Mapping with ``agent.py``, ``README.md``, ``LICENSE`` (MIT),
        ``.gitignore``, ``tests/test_agent.py``,
        ``.github/workflows/ci.yml``, and ``pyproject.toml``.
    """
    if not isinstance(description, str) or not description.strip():
        raise ValueError("description must be a non-empty string")

    archetype = _classification_field(classification, "archetype")
    if archetype not in ARCHETYPES:
        raise ValueError(
            "cannot generate: archetype {!r} is not one of {}".format(
                archetype, ", ".join(ARCHETYPES)
            )
        )

    clean_name = str(name).strip() if name is not None else ""
    if not clean_name:
        clean_name = "my-agent"
    # A name is one line; collapse any stray whitespace/newlines so it
    # cannot break the README title or the CLI prog name.
    clean_name = " ".join(clean_name.split())

    evidence = _evidence_list(classification)

    return {
        "agent.py": render_agent(archetype, clean_name, description),
        "README.md": render_readme(clean_name, description, archetype, evidence),
        "LICENSE": render_license(),
        ".gitignore": render_gitignore(),
        "tests/test_agent.py": render_tests(archetype),
        ".github/workflows/ci.yml": render_ci(),
        "pyproject.toml": render_pyproject(clean_name, description),
    }
