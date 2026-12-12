"""Archetype classification for Agent Factory (Slice A, issue #1).

Classification is deliberately lexical, deterministic, and stdlib-only:
no LLM is required or called.  Each archetype owns a table of weighted
cues (single-word stems and a few multi-word phrases).  A description is
tokenised, every cue that matches contributes its weight once to that
archetype's raw score, and the evidence strings name the exact surface
forms that matched so the CLI can show *why* an archetype was chosen.

Honest refusal is a feature, not a failure.  ``classify`` refuses
(``archetype is None``) when:

* the description is empty or matches no cue at all,
* the best score is below :data:`MIN_SCORE` (only weak/generic hints), or
* the top two scores are too close to call (see :data:`AMBIGUITY_MARGIN`
  and :data:`AMBIGUITY_RATIO`): the description genuinely mixes two
  archetypes, so guessing would be dishonest.  The caller can rephrase
  or pass ``--archetype`` explicitly.

Stemming is prefix matching restricted to a known suffix list, so
``watching``/``watcher`` match the ``watch`` stem and ``staleness``
matches ``stale``, while ``stalemate``, ``health`` (vs ``heal``), and
``pageant`` (vs ``page``) do not match.  Matching is case-insensitive
and word-boundary aware because it operates on whole tokens.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

__all__ = [
    "ARCHETYPES",
    "ARCHETYPE_DESCRIPTIONS",
    "AMBIGUITY_MARGIN",
    "AMBIGUITY_RATIO",
    "Classification",
    "MIN_SCORE",
    "classify",
    "slugify_name",
]

#: The five archetypes, exactly as named in CONTRACT.md (order matters:
#: it is the deterministic tie-break order for equal scores).
ARCHETYPES: tuple[str, ...] = (
    "watcher",
    "healer",
    "reporter",
    "transformer",
    "crawler",
)

ARCHETYPE_DESCRIPTIONS: dict[str, str] = {
    "watcher": "Observes state and reports staleness or drift "
    "(e.g. stale READMEs, files that have not been updated).",
    "healer": "Detects missing or broken basics and repairs them "
    "(e.g. missing licence and README files); dry-run by default.",
    "reporter": "Summarises activity or data into a report "
    "(e.g. a weekly changelog from commits).",
    "transformer": "Converts input files or data into another form "
    "(e.g. CSV files to JSON).",
    "crawler": "Walks links, pages, or files and checks what it finds "
    "(e.g. broken links across a site).",
}

#: A description must reach this raw score before any archetype is
#: assigned.  Distinctive verbs weigh 3.5-4 and strong nouns 3-3.5, so
#: one clear cue passes; a lone generic hint ("check", "old", "json")
#: does not.
MIN_SCORE = 3.0

#: The top two archetypes are "too close to call" when the runner-up is
#: within this absolute margin of the winner ...
AMBIGUITY_MARGIN = 1.5

#: ... or within this fraction of the winner's score, whichever is
#: larger.  The ratio term keeps two strong-but-mixed signals (say
#: 12 vs 10) from being called on a technically-clear absolute margin.
AMBIGUITY_RATIO = 0.25

# A cue is either a single stem (str) or a phrase of stems (tuple).
# Weights: distinctive verbs 3.5-4, strong nouns 3-3.5, supporting
# cues 2-2.5, weak/generic hints 1-1.5.  A few cues are intentionally
# shared between archetypes at different weights ("broken" leans
# healer, "check" leans crawler, "generate" is neutral) so context
# words decide, and the evidence shows the competing matches.
_Cue = str | tuple[str, ...]

_CUES: dict[str, tuple[tuple[_Cue, float], ...]] = {
    "watcher": (
        ("watch", 4.0),
        ("monitor", 4.0),
        ("observ", 3.0),  # observe / observing / observation
        ("stale", 3.0),
        ("alert", 3.0),
        ("drift", 3.0),
        ("outdated", 3.0),
        ("neglect", 2.5),
        ("untouched", 2.5),
        ("track", 2.5),
        ("expir", 2.5),  # expire / expired / expiry
        ("notif", 2.0),  # notify / notifies / notification
        ("remind", 2.0),
        ("aging", 2.0),
        ("ageing", 2.0),
        ("rotting", 2.0),
        ("old", 2.0),
        ("email", 1.0),  # shared with reporter (1.5)
        (("keep", "an", "eye"), 3.5),
        (("out", "of", "date"), 3.0),
        (("not", "updat"), 3.0),  # not updated / not updating
    ),
    "healer": (
        ("fix", 4.0),
        ("repair", 4.0),
        ("heal", 3.5),
        ("missing", 3.0),
        ("restor", 3.0),  # restore / restoration
        ("mend", 3.0),
        ("patch", 3.0),
        ("backfill", 3.0),
        ("correct", 2.5),
        ("maint", 2.5),  # maintain / maintenance
        ("regenerat", 2.0),
        ("clean", 2.0),  # also cleanup via the "up" suffix
        ("tidy", 2.0),
        ("fill", 2.0),
        ("ensur", 2.0),  # ensure / ensuring
        ("broken", 2.0),  # shared with crawler (1.0)
        ("damag", 2.0),  # damage / damaged
        ("corrupt", 2.0),
        ("fail", 2.0),  # failing / failure
        ("incomplete", 2.0),
        ("placeholder", 2.0),
        ("empt", 2.0),  # empty / empties
        ("invalid", 1.5),  # shared with crawler (1.5)
        ("licen", 1.5),  # licence / license
        ("audit", 1.0),  # shared with crawler (2.0)
        ("verif", 1.0),  # verify / verification; crawler 1.5
        ("validat", 1.0),  # validate / validation; crawler 1.5
    ),
    "reporter": (
        ("report", 3.5),
        ("summar", 3.5),  # summarise / summarize / summary
        ("changelog", 3.0),
        ("digest", 3.0),
        ("recap", 3.0),
        ("newsletter", 2.5),
        ("briefing", 2.5),
        ("commit", 2.0),
        ("activit", 2.0),  # activity / activities
        ("statistic", 2.0),
        ("stats", 2.0),
        ("metric", 2.0),
        ("dashboard", 2.0),
        ("overview", 2.0),
        ("trend", 2.0),
        ("insight", 2.0),
        ("week", 1.5),  # week / weekly (not weekend)
        ("month", 1.5),  # month / monthly
        ("announc", 1.5),  # announce / announcement
        ("email", 1.5),  # shared with watcher (1.0)
        ("history", 1.5),
        ("daily", 1.0),
        ("day", 1.0),  # day / days (not daylight)
        ("generat", 1.0),  # generate; shared with transformer
        (("releas", "note"), 3.0),  # release notes
        (("what", "chang"), 3.0),  # what changed / what changes
    ),
    "transformer": (
        ("convert", 4.0),
        ("transform", 4.0),
        ("conversion", 3.5),  # not "converse": stem is the full noun
        ("reformat", 3.5),
        ("translat", 3.0),  # translate / translation
        ("migrat", 3.0),  # migrate / migration
        ("transcrib", 3.0),  # transcribe / transcribing
        ("transcrip", 3.0),  # transcription
        ("transcript", 2.5),
        ("ocr", 2.5),
        ("resiz", 2.5),  # resize / resizing
        ("compress", 2.5),
        ("encod", 2.5),  # encode / encoder
        ("decod", 2.5),  # decode / decoder
        ("renam", 2.5),  # rename / renaming
        ("normali", 2.5),  # normalise / normalize / normalised
        ("reshap", 2.5),  # reshape / reshaping
        ("export", 2.5),
        ("spreadsheet", 2.0),
        ("extract", 2.0),  # shared with crawler (1.5)
        ("format", 2.0),
        ("import", 2.0),
        ("merg", 2.0),  # merge / merging
        ("split", 2.0),
        ("flatten", 2.0),
        ("pivot", 2.0),
        ("pars", 1.5),  # parse / parser; shared with crawler
        ("csv", 1.5),
        ("json", 1.5),
        ("xml", 1.5),
        ("yaml", 1.5),
        ("pdf", 1.5),
        ("markdown", 1.0),
        ("html", 1.0),
        ("image", 1.0),
        ("generat", 1.0),  # generate; shared with reporter
        ("turn", 1.5),  # "turn CSV files into JSON" (non-adjacent)
    ),
    "crawler": (
        ("crawl", 4.0),
        ("link", 3.5),
        ("scan", 3.0),
        ("scrape", 3.0),
        ("scraping", 3.0),
        ("scraper", 3.0),
        ("spider", 3.0),
        ("travers", 3.0),  # traverse / traversal
        ("url", 2.5),
        ("sitemap", 2.5),
        ("visit", 2.5),
        ("walk", 2.5),
        ("follow", 2.0),
        ("index", 2.0),
        ("discover", 2.0),
        ("audit", 2.0),  # shared with healer (1.0)
        ("inspect", 2.0),
        ("page", 2.0),
        ("webpage", 2.0),
        ("dead", 2.0),
        ("http", 2.0),  # also https via the "s" suffix
        ("reachab", 2.0),  # reachable / reachability
        ("website", 1.5),
        ("check", 1.5),
        ("verif", 1.5),  # shared with healer (1.0)
        ("validat", 1.5),  # shared with healer (1.0)
        ("invalid", 1.5),  # shared with healer (1.5)
        ("extract", 1.5),  # shared with transformer (2.0)
        ("fetch", 1.5),
        ("site", 1.0),
        ("web", 1.0),
        ("docs", 1.0),
        ("documentation", 1.0),
        ("broken", 1.0),  # shared with healer (2.0)
        ("pars", 1.0),  # shared with transformer (1.5)
    ),
}

# Suffixes allowed after a stem.  This is the whole stemming rule:
# token == stem + suffix.  Keeping the list closed is what stops
# "stalemate" matching "stale" or "health" matching "heal".
_SUFFIXES: frozenset[str] = frozenset(
    {
        "",
        "s",
        "es",
        "d",
        "ed",
        "ing",
        "er",
        "ers",
        "est",
        "ly",
        "ness",
        "y",
        "ies",
        "ied",
        "ying",
        "e",
        "ce",
        "se",
        "ze",
        "ces",
        "ses",
        "sed",
        "zed",
        "sing",
        "zing",
        "sation",
        "zation",
        "ise",
        "ize",
        "ised",
        "ized",
        "ising",
        "izing",
        "isation",
        "ization",
        "ain",
        "ained",
        "aining",
        "enance",
        "up",
        "ion",
        "ions",
        "ation",
        "ations",
        "ication",
        "ications",
        "tion",
        "tions",
        "or",
        "ors",
        "ement",
        "ements",
        "ment",
        "ments",
        "al",
        "ity",
        "le",
        "ility",
        "ure",
        "ures",
        "ful",
        "able",
        "ible",
        # Doubled-final-consonant inflections: scanning, formatting,
        # recapping, formatter.
        "ning",
        "ned",
        "ner",
        "ners",
        "ting",
        "ted",
        "ping",
        "ped",
        "ter",
        "ters",
    }
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass
class Classification:
    """Result of :func:`classify`.

    ``archetype`` is ``None`` exactly when the factory honestly refuses
    to guess; ``refusal_reason`` then explains why and names the closest
    match (or states that there was none).  ``evidence`` holds one
    human-readable string per archetype that matched any cue, best
    first, e.g. ``"watcher: matched 'watch', 'stale'"`` -- the surface
    forms as they appeared in the description.  ``scores`` always
    contains all five archetypes with their raw weighted scores.
    ``confidence`` is in ``0..1`` (0 when nothing matched).
    """

    archetype: str | None
    confidence: float
    evidence: list[str] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)
    refusal_reason: str | None = None


def _tokens(text: str) -> list[str]:
    """Lowercase, ASCII-fold, and split into word/number tokens."""
    folded = (
        unicodedata.normalize("NFKD", text)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    return _TOKEN_RE.findall(folded)


def _stem_matches(token: str, stem: str) -> bool:
    return token.startswith(stem) and token[len(stem) :] in _SUFFIXES


def _match_cue(tokens: list[str], cue: _Cue) -> tuple[int, str] | None:
    """First match of ``cue`` in ``tokens`` as (position, surface form)."""
    if isinstance(cue, str):
        for position, token in enumerate(tokens):
            if _stem_matches(token, cue):
                return position, token
        return None
    width = len(cue)
    for start in range(len(tokens) - width + 1):
        window = tokens[start : start + width]
        if all(_stem_matches(token, stem) for token, stem in zip(window, cue)):
            return start, " ".join(window)
    return None


def _confidence(top: float, runner_up: float) -> float:
    """Map raw scores to 0..1.

    ``top / (top + runner_up + 1)`` rewards a clear winner over a
    contested one; the extra factor caps confidence when the top score
    itself is below the acceptance threshold, so a lone weak hint never
    reports high confidence.  Rounded to 4 places for stable output.
    """
    if top <= 0:
        return 0.0
    share = top / (top + runner_up + 1.0)
    strength = min(1.0, top / MIN_SCORE)
    return round(share * strength, 4)


def classify(description: str) -> Classification:
    """Classify a one-line agent description into an archetype.

    Returns a :class:`Classification`; see the module docstring for the
    scoring and refusal rules.  Deterministic: the same description
    always yields an equal result.
    """
    if not isinstance(description, str):
        raise TypeError(
            f"description must be str, got {type(description).__name__}"
        )

    tokens = _tokens(description)
    scores: dict[str, float] = {archetype: 0.0 for archetype in ARCHETYPES}
    matched: dict[str, list[tuple[int, str]]] = {
        archetype: [] for archetype in ARCHETYPES
    }

    for archetype in ARCHETYPES:
        for cue, weight in _CUES[archetype]:
            hit = _match_cue(tokens, cue)
            if hit is not None:
                # Each cue counts once per archetype, however often it
                # appears: repetition is not extra evidence.
                scores[archetype] += weight
                matched[archetype].append(hit)

    # Rank by score descending; ARCHETYPES order breaks ties so the
    # "closest match" named in a refusal is deterministic.
    ranked = sorted(
        ARCHETYPES, key=lambda a: (-scores[a], ARCHETYPES.index(a))
    )
    top, runner_up = ranked[0], ranked[1]
    top_score, runner_up_score = scores[top], scores[runner_up]

    evidence: list[str] = []
    for archetype in ranked:
        if scores[archetype] > 0:
            surfaces = [
                surface
                for _, surface in sorted(matched[archetype])
            ]
            quoted = ", ".join(f"'{surface}'" for surface in surfaces)
            evidence.append(f"{archetype}: matched {quoted}")

    confidence = _confidence(top_score, runner_up_score)

    if not tokens:
        return Classification(
            archetype=None,
            confidence=0.0,
            evidence=[],
            scores=scores,
            refusal_reason=(
                "description is empty; closest match: none. "
                "Describe what the agent should do, e.g. "
                "'watch my repos for stale READMEs'."
            ),
        )

    if top_score <= 0:
        return Classification(
            archetype=None,
            confidence=0.0,
            evidence=evidence,
            scores=scores,
            refusal_reason=(
                "no archetype cues matched; closest match: none. "
                "Try naming the job directly: watch, fix, report, "
                "convert, or crawl."
            ),
        )

    if top_score < MIN_SCORE:
        return Classification(
            archetype=None,
            confidence=confidence,
            evidence=evidence,
            scores=scores,
            refusal_reason=(
                f"closest match is '{top}' (score {top_score:g}) but "
                f"that is below the threshold of {MIN_SCORE:g}; the "
                "description is too vague to classify honestly. "
                "Add detail, or pass --archetype explicitly."
            ),
        )

    margin = top_score - runner_up_score
    required_margin = max(AMBIGUITY_MARGIN, AMBIGUITY_RATIO * top_score)
    if runner_up_score > 0 and margin < required_margin:
        return Classification(
            archetype=None,
            confidence=confidence,
            evidence=evidence,
            scores=scores,
            refusal_reason=(
                f"ambiguous: '{top}' (score {top_score:g}) and "
                f"'{runner_up}' (score {runner_up_score:g}) are too "
                f"close to call honestly; closest match is '{top}'. "
                "Rephrase around one job, or pass --archetype "
                "explicitly."
            ),
        )

    return Classification(
        archetype=top,
        confidence=confidence,
        evidence=evidence,
        scores=scores,
        refusal_reason=None,
    )


# Words that carry no naming signal.  Includes the contract examples
# (a, an, the, my, for, to, and, of, in, on, when, that, it, me,
# please, agent) plus pronouns, auxiliaries, quantifiers, and the
# generic scaffolding verbs/nouns ("make", "build", "tool", "bot")
# that would otherwise prefix every generated repo name alike.
_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "the",
        "my",
        "your",
        "our",
        "his",
        "her",
        "their",
        "its",
        "i",
        "me",
        "you",
        "we",
        "it",
        "that",
        "this",
        "these",
        "those",
        "for",
        "to",
        "and",
        "or",
        "of",
        "in",
        "on",
        "at",
        "by",
        "with",
        "from",
        "into",
        "over",
        "under",
        "when",
        "whenever",
        "if",
        "then",
        "than",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "will",
        "would",
        "can",
        "could",
        "should",
        "do",
        "does",
        "did",
        "done",
        "have",
        "has",
        "had",
        "get",
        "gets",
        "got",
        "all",
        "every",
        "each",
        "any",
        "some",
        "one",
        "ones",
        "please",
        "just",
        "make",
        "makes",
        "build",
        "builds",
        "create",
        "creates",
        "agent",
        "agents",
        "bot",
        "tool",
        "app",
        "thing",
        "something",
        "anything",
        "stuff",
    }
)

_MAX_SLUG_LENGTH = 40
_FALLBACK_SLUG = "my-agent"


def _singularize(word: str) -> str:
    """Light plural stripping for repo names: links->link, READMEs->readme.

    Deliberately conservative: ``status``, ``analysis``, and ``class``
    keep their final ``s``.
    """
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"  # summaries -> summary
    if len(word) > 4 and word.endswith(("ches", "shes", "sses", "xes", "zes")):
        return word[:-2]  # watches -> watch, fixes -> fix
    if (
        len(word) > 3
        and word.endswith("s")
        and not word.endswith(("ss", "us", "is"))
    ):
        return word[:-1]  # repos -> repo, readmes -> readme
    return word


def slugify_name(description: str) -> str:
    """Derive a kebab-case repo name from a description.

    Content words only (stopwords removed, light singularization,
    duplicates dropped, order preserved), at most 40 characters,
    never empty (fallback ``"my-agent"``), and never starting with a
    digit (an ``agent-`` prefix is added when needed).  Truncation
    happens at a word boundary where possible, so the slug never ends
    with a hyphen; a single word longer than the limit is hard-cut.

    >>> slugify_name("watch my repos for stale READMEs")
    'watch-repo-stale-readme'
    """
    if not isinstance(description, str):
        raise TypeError(
            f"description must be str, got {type(description).__name__}"
        )

    words: list[str] = []
    seen: set[str] = set()
    for token in _tokens(description):
        if token in _STOPWORDS:
            continue
        word = _singularize(token)
        if word in _STOPWORDS or word in seen:
            continue
        seen.add(word)
        words.append(word)

    if not words:
        return _FALLBACK_SLUG
    if words[0][0].isdigit():
        words.insert(0, "agent")

    slug = ""
    for word in words:
        candidate = word if not slug else f"{slug}-{word}"
        if len(candidate) <= _MAX_SLUG_LENGTH:
            slug = candidate
        elif not slug:
            slug = word[:_MAX_SLUG_LENGTH].rstrip("-")
            break
        else:
            break
    return slug or _FALLBACK_SLUG
