"""Tests for factory.classify (Slice A, issue #1).

Covers: the exact archetype set, the contract's must-pass examples,
every archetype, evidence, stemming, phrase cues, honest refusal
(empty / no cues / below threshold / ambiguous), determinism, and
slugify_name edge cases.
"""

import re
import unittest

from factory.classify import (
    ARCHETYPES,
    ARCHETYPE_DESCRIPTIONS,
    Classification,
    classify,
    slugify_name,
)

MUST_PASS = [
    ("watch my repos for stale READMEs", "watcher"),
    ("check all links in my docs and report broken ones", "crawler"),
    ("generate a weekly changelog report from commits", "reporter"),
    ("convert CSV files to JSON", "transformer"),
    ("fix missing licence and README files in my repos", "healer"),
    ("monitor a folder and alert when files get old", "watcher"),
    ("crawl my site and check every page", "crawler"),
]


class ArchetypeTableTests(unittest.TestCase):
    def test_exactly_the_five_archetypes_in_contract_order(self):
        self.assertEqual(
            ARCHETYPES,
            ("watcher", "healer", "reporter", "transformer", "crawler"),
        )

    def test_descriptions_cover_every_archetype(self):
        self.assertEqual(set(ARCHETYPE_DESCRIPTIONS), set(ARCHETYPES))
        for archetype in ARCHETYPES:
            self.assertTrue(ARCHETYPE_DESCRIPTIONS[archetype].strip())


class MustPassTests(unittest.TestCase):
    def test_contract_examples_classify_correctly(self):
        for description, expected in MUST_PASS:
            with self.subTest(description=description):
                result = classify(description)
                self.assertEqual(result.archetype, expected)
                self.assertIsNone(result.refusal_reason)
                self.assertGreater(result.confidence, 0.5)
                self.assertTrue(result.evidence)
                # Winner really is the top raw score.
                self.assertEqual(
                    max(result.scores, key=result.scores.get), expected
                )

    def test_every_archetype_is_reachable(self):
        examples = {
            "watcher": "watch for stale dependencies and alert me",
            "healer": "repair repos with missing licence files",
            "reporter": "summarise commit activity into a digest",
            "transformer": "transform JSON into CSV",
            "crawler": "scan the documentation and check every link",
        }
        self.assertEqual(set(examples), set(ARCHETYPES))
        for expected, description in examples.items():
            with self.subTest(archetype=expected):
                self.assertEqual(classify(description).archetype, expected)


class EvidenceAndScoresTests(unittest.TestCase):
    def test_evidence_names_matched_surface_forms(self):
        result = classify("watch my repos for stale READMEs")
        self.assertEqual(
            result.evidence, ["watcher: matched 'watch', 'stale'"]
        )

    def test_evidence_shows_competing_matches_best_first(self):
        result = classify(
            "check all links in my docs and report broken ones"
        )
        self.assertTrue(result.evidence[0].startswith("crawler: matched"))
        self.assertIn("'links'", result.evidence[0])
        joined = " ".join(result.evidence)
        self.assertIn("reporter: matched 'report'", joined)
        self.assertIn("healer: matched 'broken'", joined)

    def test_scores_always_cover_all_archetypes_as_floats(self):
        for description, _ in MUST_PASS + [("", None), ("cool", None)]:
            result = classify(description)
            self.assertEqual(set(result.scores), set(ARCHETYPES))
            for score in result.scores.values():
                self.assertIsInstance(score, float)
                self.assertGreaterEqual(score, 0.0)

    def test_repeated_cue_counts_once(self):
        once = classify("watch repos")
        thrice = classify("watch watch watch repos")
        self.assertEqual(once.scores, thrice.scores)

    def test_confidence_bounds_and_ordering(self):
        strong = classify("monitor a folder and alert when files get old")
        contested = classify("fix broken links")
        refused = classify("watch and convert files")
        empty = classify("")
        for result in (strong, contested, refused, empty):
            self.assertGreaterEqual(result.confidence, 0.0)
            self.assertLessEqual(result.confidence, 1.0)
        self.assertGreater(strong.confidence, contested.confidence)
        self.assertGreater(contested.confidence, refused.confidence)
        self.assertEqual(empty.confidence, 0.0)

    def test_deterministic(self):
        description = "check all links in my docs and report broken ones"
        self.assertEqual(classify(description), classify(description))

    def test_case_insensitive(self):
        self.assertEqual(
            classify("WATCH MY REPOS FOR STALE READMES").archetype,
            "watcher",
        )
        self.assertEqual(
            classify("Convert Csv Files To Json").archetype, "transformer"
        )

    def test_result_is_classification_dataclass(self):
        result = classify("convert CSV files to JSON")
        self.assertIsInstance(result, Classification)
        self.assertIsInstance(result.evidence, list)
        self.assertIsInstance(result.scores, dict)


class StemmingAndPhraseTests(unittest.TestCase):
    def test_inflected_forms_match_stems(self):
        cases = [
            ("watching for staleness in my repos", "watcher"),
            ("healing missing licences", "healer"),
            ("summarising commits for the weekly digest", "reporter"),
            ("converting CSVs to JSON", "transformer"),
            ("crawling websites and checking links", "crawler"),
            ("notify me about outdated dependencies", "watcher"),
            ("conversion of spreadsheets to CSV", "transformer"),
        ]
        for description, expected in cases:
            with self.subTest(description=description):
                self.assertEqual(classify(description).archetype, expected)

    def test_prefix_lookalikes_do_not_match(self):
        # Suffix-restricted stemming: these share a prefix with a cue
        # stem but are different words, so nothing may match.
        for description in ("stalemate", "health", "pageant", "linkage",
                            "weekend", "converse with users"):
            with self.subTest(description=description):
                result = classify(description)
                self.assertIsNone(result.archetype)
                self.assertTrue(
                    all(score == 0.0 for score in result.scores.values())
                )

    def test_phrase_cues(self):
        cases = [
            ("keep an eye on my repos", "watcher"),
            ("find docs that are out of date", "watcher"),
            ("repos not updated in months", "watcher"),
            ("release notes from commits", "reporter"),
            ("tell me what changed this week", "reporter"),
        ]
        for description, expected in cases:
            with self.subTest(description=description):
                result = classify(description)
                self.assertEqual(result.archetype, expected)
                self.assertTrue(result.evidence)

    def test_phrase_evidence_quotes_the_phrase(self):
        result = classify("keep an eye on my repos")
        self.assertIn("'keep an eye'", result.evidence[0])


class RefusalTests(unittest.TestCase):
    def assertRefused(self, description):
        result = classify(description)
        self.assertIsNone(result.archetype, description)
        self.assertIsNotNone(result.refusal_reason, description)
        return result

    def test_empty_and_whitespace_refuse(self):
        for description in ("", "   ", "\n\t"):
            result = self.assertRefused(description)
            self.assertIn("empty", result.refusal_reason)
            self.assertIn("closest match: none", result.refusal_reason)
            self.assertEqual(result.evidence, [])
            self.assertEqual(result.confidence, 0.0)

    def test_vague_descriptions_refuse_with_no_closest_match(self):
        for description in ("do something cool", "make me rich",
                            "please help me", "something amazing"):
            with self.subTest(description=description):
                result = self.assertRefused(description)
                self.assertIn("closest match: none", result.refusal_reason)
                self.assertEqual(result.evidence, [])

    def test_below_threshold_refuses_and_names_closest(self):
        result = self.assertRefused("check my files")
        self.assertIn("'crawler'", result.refusal_reason)
        self.assertIn("below the threshold", result.refusal_reason)
        # Evidence still explains what little did match.
        self.assertEqual(result.evidence, ["crawler: matched 'check'"])

        result = self.assertRefused("old files")
        self.assertIn("'watcher'", result.refusal_reason)

    def test_ambiguous_descriptions_refuse_and_name_both(self):
        result = self.assertRefused("watch and convert files")
        self.assertIn("ambiguous", result.refusal_reason)
        self.assertIn("'watcher'", result.refusal_reason)
        self.assertIn("'transformer'", result.refusal_reason)
        self.assertIn("closest match is 'watcher'", result.refusal_reason)
        self.assertTrue(result.evidence)

        for description in ("monitor and report on things",
                            "crawl my site and generate a report"):
            with self.subTest(description=description):
                result = self.assertRefused(description)
                self.assertIn("ambiguous", result.refusal_reason)

    def test_clear_winner_is_not_refused_for_a_weak_runner_up(self):
        # A shared weak cue for another archetype must not trigger the
        # ambiguity refusal when the winner is clear.
        result = classify("generate a weekly changelog report from commits")
        self.assertEqual(result.archetype, "reporter")
        self.assertGreater(result.scores["transformer"], 0.0)

    def test_non_string_input_raises(self):
        with self.assertRaises(TypeError):
            classify(None)
        with self.assertRaises(TypeError):
            classify(42)


class SlugifyTests(unittest.TestCase):
    def test_contract_example(self):
        slug = slugify_name("watch my repos for stale READMEs")
        self.assertEqual(slug, "watch-repo-stale-readme")
        parts = slug.split("-")
        for word in ("watch", "stale", "readme"):
            self.assertIn(word, parts)

    def test_stopwords_removed(self):
        self.assertEqual(
            slugify_name("please make an agent to check the links"),
            "check-link",
        )
        self.assertEqual(
            slugify_name("monitor a folder and alert when files get old"),
            "monitor-folder-alert-file-old",
        )

    def test_never_empty(self):
        for description in ("", "   ", "!!!", "my agent", "please",
                            "the and of"):
            with self.subTest(description=description):
                self.assertEqual(slugify_name(description), "my-agent")

    def test_never_starts_with_digit(self):
        slug = slugify_name("123 repos to watch")
        self.assertEqual(slug, "agent-123-repo-watch")
        self.assertFalse(slug[0].isdigit())
        self.assertEqual(slugify_name("42"), "agent-42")

    def test_max_length_and_no_trailing_hyphen(self):
        slug = slugify_name(
            "watch every single repository in the whole organisation "
            "for stale readme files and outdated documentation"
        )
        self.assertLessEqual(len(slug), 40)
        self.assertFalse(slug.endswith("-"))
        self.assertFalse(slug.startswith("-"))

    def test_single_very_long_word_is_hard_cut(self):
        slug = slugify_name("x" * 80)
        self.assertEqual(slug, "x" * 40)

    def test_kebab_case_shape(self):
        for description, _ in MUST_PASS:
            slug = slugify_name(description)
            self.assertRegex(slug, r"^[a-z0-9]+(-[a-z0-9]+)*$")
            self.assertLessEqual(len(slug), 40)

    def test_punctuation_underscores_and_case(self):
        self.assertEqual(
            slugify_name("Stale_Readme WATCHER!"), "stale-readme-watcher"
        )

    def test_duplicates_dropped_order_preserved(self):
        self.assertEqual(
            slugify_name("watch watch stale watch repos"),
            "watch-stale-repo",
        )

    def test_light_singularization(self):
        self.assertEqual(slugify_name("check links"), "check-link")
        self.assertEqual(
            slugify_name("weekly summaries"), "weekly-summary"
        )
        self.assertEqual(slugify_name("fix watches"), "fix-watch")
        # Conservative: these keep their final s.
        self.assertEqual(slugify_name("status analysis"), "status-analysis")

    def test_unicode_is_ascii_folded(self):
        self.assertEqual(
            slugify_name("café menu watcher"), "cafe-menu-watcher"
        )

    def test_non_string_input_raises(self):
        with self.assertRaises(TypeError):
            slugify_name(None)


if __name__ == "__main__":
    unittest.main()
