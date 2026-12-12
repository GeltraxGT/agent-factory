"""Tests for Slice C: CLI, publish, and the gallery files.

classify/generate/publish are injected fakes (see cli.main), and the
publish HTTP layer is a recording fake request function. No network,
no dependence on Slices A/B having landed.
"""

import base64
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from factory import cli
from factory.publish import PublishError, publish_project

REPO_ROOT = Path(__file__).resolve().parent.parent

FAKE_FILES = {
    "agent.py": "# agent\n",
    "README.md": "# Fake Agent\n",
    "tests/test_agent.py": "# tests\n",
}


def fake_classification(archetype="watcher", refusal_reason=None):
    return SimpleNamespace(
        archetype=archetype,
        confidence=0.82 if archetype else 0.31,
        evidence=["matched cue 'stale' -> watcher"],
        scores={"watcher": 0.82, "reporter": 0.31},
        refusal_reason=refusal_reason,
    )


def run_cli(argv, **kwargs):
    """Run cli.main capturing stdout/stderr; return (code, out, err)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv, **kwargs)
    return code, out.getvalue(), err.getvalue()


class ArchetypesCommandTests(unittest.TestCase):
    def test_archetypes_lists_all_five(self):
        code, out, _ = run_cli(["archetypes"])
        self.assertEqual(code, 0)
        for archetype in ("watcher", "healer", "reporter", "transformer", "crawler"):
            self.assertIn(archetype, out)

    def test_help_exits_zero(self):
        code, out, _ = run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("build", out)
        self.assertIn("archetypes", out)

    def test_build_help_documents_token_check(self):
        code, out, _ = run_cli(["build", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("GITHUB_TOKEN", out)
        self.assertIn("before", out)

    def test_no_command_is_error_exit_1(self):
        code, _, _ = run_cli([])
        self.assertEqual(code, 1)

    def test_usage_error_is_exit_1_not_2(self):
        # Exit 2 is reserved for honest refusals.
        code, _, _ = run_cli(["build"])
        self.assertEqual(code, 1)

    def test_invalid_archetype_is_exit_1(self):
        code, _, _ = run_cli(["build", "do a thing", "--archetype", "wizard"])
        self.assertEqual(code, 1)


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out_dir = Path(self.tmp.name) / "project"
        self.classify = mock.Mock(return_value=fake_classification())
        self.generate = mock.Mock(return_value=dict(FAKE_FILES))

    def build(self, extra=(), **kwargs):
        kwargs.setdefault("classify_fn", self.classify)
        kwargs.setdefault("generate_fn", self.generate)
        kwargs.setdefault("environ", {})
        return run_cli(
            ["build", "watch for stale READMEs", "--out", str(self.out_dir),
             "--name", "stale-readme-watcher", *extra],
            **kwargs,
        )

    def test_build_success_writes_files_and_prints_evidence(self):
        code, out, err = self.build()
        self.assertEqual(code, 0, err)
        for path, content in FAKE_FILES.items():
            self.assertEqual((self.out_dir / path).read_text(encoding="utf-8"), content)
        self.assertIn("watcher", out)
        self.assertIn("0.82", out)  # confidence
        self.assertIn("matched cue 'stale'", out)  # evidence
        self.assertIn("agent.py", out)  # files written
        self.assertIn("Next steps", out)
        # generate received (description, classification, name)
        args = self.generate.call_args[0]
        self.assertEqual(args[0], "watch for stale READMEs")
        self.assertEqual(args[1].archetype, "watcher")
        self.assertEqual(args[2], "stale-readme-watcher")

    def test_build_default_out_is_dot_slash_name(self):
        slugify = mock.Mock(return_value="stale-readme-watcher")
        with mock.patch.object(
            cli,
            "_load_classify",
            return_value=(self.classify, slugify, cli.FALLBACK_ARCHETYPES),
        ):
            cwd = os.getcwd()
            os.chdir(self.tmp.name)
            try:
                code, out, err = run_cli(
                    ["build", "watch for stale READMEs"],
                    generate_fn=self.generate,
                    environ={},
                )
            finally:
                os.chdir(cwd)
        self.assertEqual(code, 0, err)
        self.assertTrue(
            (Path(self.tmp.name) / "stale-readme-watcher" / "agent.py").is_file()
        )
        slugify.assert_called_once_with("watch for stale READMEs")

    def test_refusal_exits_2_and_writes_nothing(self):
        self.classify.return_value = fake_classification(
            archetype=None,
            refusal_reason="no archetype cleared the threshold; closest: watcher",
        )
        code, out, _ = self.build()
        self.assertEqual(code, 2)
        self.assertIn("Refused", out)
        self.assertIn("closest: watcher", out)
        self.assertFalse(self.out_dir.exists())
        self.generate.assert_not_called()

    def test_overwrite_nonempty_dir_refused_and_untouched(self):
        self.out_dir.mkdir()
        existing = self.out_dir / "keep.txt"
        existing.write_text("mine\n", encoding="utf-8")
        code, _, err = self.build()
        self.assertEqual(code, 1)
        self.assertIn("refusing to overwrite", err)
        self.assertEqual(existing.read_text(encoding="utf-8"), "mine\n")
        self.assertFalse((self.out_dir / "agent.py").exists())

    def test_empty_existing_dir_is_ok(self):
        self.out_dir.mkdir()
        code, _, err = self.build()
        self.assertEqual(code, 0, err)
        self.assertTrue((self.out_dir / "agent.py").is_file())

    def test_archetype_override_notes_evidence(self):
        self.classify.return_value = fake_classification(archetype="reporter")
        code, out, err = self.build(extra=["--archetype", "watcher"])
        self.assertEqual(code, 0, err)
        classification = self.generate.call_args[0][1]
        self.assertEqual(classification.archetype, "watcher")
        self.assertTrue(
            any("user override" in item for item in classification.evidence)
        )
        self.assertIn("user override", out)

    def test_archetype_override_beats_refusal(self):
        self.classify.return_value = fake_classification(
            archetype=None, refusal_reason="too close to call"
        )
        code, _, err = self.build(extra=["--archetype", "crawler"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.generate.call_args[0][1].archetype, "crawler")

    def test_missing_classify_slice_is_honest_error(self):
        with mock.patch.object(
            cli, "_load_classify", side_effect=ImportError("No module named 'factory.classify'")
        ):
            code, _, err = run_cli(
                ["build", "watch for stale READMEs", "--out", str(self.out_dir)],
                generate_fn=self.generate,
                environ={},
            )
        self.assertEqual(code, 1)
        self.assertIn("factory.classify is not available", err)
        self.assertFalse(self.out_dir.exists())

    def test_missing_generate_slice_is_honest_error(self):
        with mock.patch.object(
            cli, "_load_generate", side_effect=ImportError("No module named 'factory.generate'")
        ):
            code, _, err = run_cli(
                ["build", "watch for stale READMEs", "--out", str(self.out_dir),
                 "--name", "stale-readme-watcher"],
                classify_fn=self.classify,
                environ={},
            )
        self.assertEqual(code, 1)
        self.assertIn("factory.generate is not available", err)
        self.assertFalse(self.out_dir.exists())

    def test_unsafe_generated_path_writes_nothing(self):
        self.generate.return_value = {"../evil.py": "boom\n", "agent.py": "# ok\n"}
        code, _, err = self.build()
        self.assertEqual(code, 1)
        self.assertIn("unsafe", err)
        self.assertFalse((Path(self.tmp.name) / "evil.py").exists())
        self.assertFalse(self.out_dir.exists())

    def test_generate_failure_is_exit_1_no_traceback(self):
        self.generate.side_effect = RuntimeError("template exploded")
        code, _, err = self.build()
        self.assertEqual(code, 1)
        self.assertIn("generation failed", err)
        self.assertFalse(self.out_dir.exists())

    def test_invalid_name_rejected(self):
        code, _, err = run_cli(
            ["build", "watch things", "--name", "../evil", "--out", str(self.out_dir)],
            classify_fn=self.classify,
            generate_fn=self.generate,
            environ={},
        )
        self.assertEqual(code, 1)
        self.assertIn("invalid --name", err)
        self.assertFalse(self.out_dir.exists())

    def test_empty_description_rejected(self):
        code, _, _ = run_cli(
            ["build", "   "],
            classify_fn=self.classify,
            generate_fn=self.generate,
            environ={},
        )
        self.assertEqual(code, 1)


class CreateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out_dir = Path(self.tmp.name) / "project"
        self.classify = mock.Mock(return_value=fake_classification())
        self.generate = mock.Mock(return_value=dict(FAKE_FILES))
        self.publish = mock.Mock(
            return_value="https://github.com/GeltraxGT/stale-readme-watcher"
        )

    def build_create(self, environ, extra=()):
        return run_cli(
            ["build", "watch for stale READMEs", "--out", str(self.out_dir),
             "--name", "stale-readme-watcher", "--create", *extra],
            classify_fn=self.classify,
            generate_fn=self.generate,
            publish_fn=self.publish,
            environ=environ,
        )

    def test_create_without_token_fails_fast_writes_nothing(self):
        code, _, err = self.build_create(environ={})
        self.assertEqual(code, 1)
        self.assertIn("GITHUB_TOKEN", err)
        self.assertFalse(self.out_dir.exists())
        # Fail fast: not even classification ran.
        self.classify.assert_not_called()
        self.publish.assert_not_called()

    def test_create_with_mocked_publish(self):
        code, out, err = self.build_create(environ={"GITHUB_TOKEN": "secret-token"})
        self.assertEqual(code, 0, err)
        self.assertIn("https://github.com/GeltraxGT/stale-readme-watcher", out)
        self.assertNotIn("secret-token", out + err)
        files, name, owner, token, description = self.publish.call_args[0]
        self.assertEqual(files, FAKE_FILES)
        self.assertEqual(name, "stale-readme-watcher")
        self.assertEqual(owner, "GeltraxGT")  # contract default
        self.assertEqual(token, "secret-token")
        self.assertEqual(description, "watch for stale READMEs")
        self.assertTrue((self.out_dir / "agent.py").is_file())

    def test_create_accepts_gh_token_and_owner_override(self):
        code, _, err = self.build_create(
            environ={"GH_TOKEN": "other-token"}, extra=["--owner", "SomeOrg"]
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(self.publish.call_args[0][2], "SomeOrg")
        self.assertEqual(self.publish.call_args[0][3], "other-token")

    def test_create_publish_failure_keeps_local_files_exit_1(self):
        self.publish.side_effect = PublishError("create repository failed (422)")
        code, out, err = self.build_create(environ={"GITHUB_TOKEN": "secret-token"})
        self.assertEqual(code, 1)
        self.assertIn("publish failed", err)
        self.assertIn("still on disk", err)
        self.assertNotIn("secret-token", out + err)
        self.assertTrue((self.out_dir / "agent.py").is_file())


class FakeGitHub:
    """Recording fake for publish.request_fn; canned success responses."""

    def __init__(self, create_status=201, create_body=None):
        self.calls = []
        self.create_status = create_status
        self.create_body = create_body

    def __call__(self, method, url, token, payload=None):
        self.calls.append((method, url, token, payload))
        if url.endswith("/user/repos"):
            if self.create_body is not None:
                return self.create_status, self.create_body
            return self.create_status, {
                "html_url": "https://github.com/GeltraxGT/stale-readme-watcher",
                "full_name": "GeltraxGT/stale-readme-watcher",
                "default_branch": "main",
            }
        if "/contents/" in url:
            return 201, {"content": {"sha": "seed-blob"}}
        if "/git/ref/heads/" in url and method == "GET":
            return 200, {"object": {"sha": "seed-commit"}}
        if "/git/commits/" in url:
            return 200, {"tree": {"sha": "seed-tree"}}
        if url.endswith("/git/blobs"):
            return 201, {"sha": "blob-" + str(len(self.calls))}
        if url.endswith("/git/trees"):
            return 201, {"sha": "new-tree"}
        if url.endswith("/git/commits"):
            return 201, {"sha": "new-commit"}
        if "/git/refs/heads/" in url and method == "PATCH":
            return 200, {"object": {"sha": "new-commit"}}
        raise AssertionError("unexpected request: %s %s" % (method, url))


class PublishTests(unittest.TestCase):
    def publish(self, fake, files=None):
        return publish_project(
            dict(FAKE_FILES) if files is None else files,
            "stale-readme-watcher",
            "GeltraxGT",
            "secret-token",
            "watch for stale READMEs",
            request_fn=fake,
        )

    def test_publish_request_sequence(self):
        fake = FakeGitHub()
        url = self.publish(fake)
        self.assertEqual(url, "https://github.com/GeltraxGT/stale-readme-watcher")

        sequence = [(method, url) for method, url, _, _ in fake.calls]
        base = "https://api.github.com/repos/GeltraxGT/stale-readme-watcher"
        self.assertEqual(sequence[0], ("POST", "https://api.github.com/user/repos"))
        # Seed first file via Contents API; README.md preferred.
        self.assertEqual(sequence[1], ("PUT", base + "/contents/README.md"))
        self.assertEqual(sequence[2], ("GET", base + "/git/ref/heads/main"))
        self.assertEqual(sequence[3], ("GET", base + "/git/commits/seed-commit"))
        # One blob per file, then tree, commit, ref update.
        blob_calls = [c for c in fake.calls if c[1].endswith("/git/blobs")]
        self.assertEqual(len(blob_calls), len(FAKE_FILES))
        self.assertEqual(sequence[-3], ("POST", base + "/git/trees"))
        self.assertEqual(sequence[-2], ("POST", base + "/git/commits"))
        self.assertEqual(sequence[-1], ("PATCH", base + "/git/refs/heads/main"))

        # Create payload: name + description, public, no auto-init.
        create_payload = fake.calls[0][3]
        self.assertEqual(create_payload["name"], "stale-readme-watcher")
        self.assertEqual(create_payload["description"], "watch for stale READMEs")
        self.assertFalse(create_payload["private"])
        self.assertFalse(create_payload["auto_init"])

        # Seed and blob contents are base64 of the file text.
        seed_payload = fake.calls[1][3]
        self.assertEqual(
            base64.b64decode(seed_payload["content"]).decode("utf-8"),
            FAKE_FILES["README.md"],
        )
        decoded_blobs = {
            base64.b64decode(call[3]["content"]).decode("utf-8")
            for call in blob_calls
        }
        self.assertEqual(decoded_blobs, set(FAKE_FILES.values()))

        # Tree builds on the seed tree and lists every file.
        tree_payload = fake.calls[-3][3]
        self.assertEqual(tree_payload["base_tree"], "seed-tree")
        self.assertEqual(
            sorted(entry["path"] for entry in tree_payload["tree"]),
            sorted(FAKE_FILES),
        )
        # Commit parents on the seed commit; ref fast-forwards, no force.
        self.assertEqual(fake.calls[-2][3]["parents"], ["seed-commit"])
        self.assertEqual(fake.calls[-1][3], {"sha": "new-commit", "force": False})

    def test_publish_repo_exists_422_is_clear(self):
        fake = FakeGitHub(
            create_status=422,
            create_body={"message": "Repository creation failed.",
                         "errors": [{"message": "name already exists on this account"}]},
        )
        with self.assertRaises(PublishError) as caught:
            self.publish(fake)
        message = str(caught.exception)
        self.assertIn("422", message)
        self.assertIn("already exist", message)
        self.assertNotIn("secret-token", message)
        self.assertEqual(len(fake.calls), 1)  # stopped at create

    def test_publish_401_is_clear(self):
        fake = FakeGitHub(create_status=401, create_body={"message": "Bad credentials"})
        with self.assertRaises(PublishError) as caught:
            self.publish(fake)
        self.assertIn("401", str(caught.exception))
        self.assertIn("token", str(caught.exception))
        self.assertNotIn("secret-token", str(caught.exception))

    def test_publish_403_is_clear(self):
        fake = FakeGitHub(create_status=403, create_body={"message": "Forbidden"})
        with self.assertRaises(PublishError) as caught:
            self.publish(fake)
        self.assertIn("403", str(caught.exception))

    def test_publish_owner_mismatch_refuses_to_push(self):
        fake = FakeGitHub(
            create_body={
                "html_url": "https://github.com/SomeoneElse/stale-readme-watcher",
                "full_name": "SomeoneElse/stale-readme-watcher",
                "default_branch": "main",
            }
        )
        with self.assertRaises(PublishError) as caught:
            self.publish(fake)
        self.assertIn("SomeoneElse/stale-readme-watcher", str(caught.exception))
        self.assertEqual(len(fake.calls), 1)  # nothing pushed anywhere

    def test_publish_without_token_errors_before_network(self):
        fake = FakeGitHub()
        with self.assertRaises(PublishError):
            publish_project(dict(FAKE_FILES), "x", "GeltraxGT", "", "desc",
                            request_fn=fake)
        self.assertEqual(fake.calls, [])

    def test_publish_late_failure_names_created_repo(self):
        class FailsAtTree(FakeGitHub):
            def __call__(self, method, url, token, payload=None):
                if url.endswith("/git/trees"):
                    self.calls.append((method, url, token, payload))
                    return 500, {"message": "boom"}
                return super().__call__(method, url, token, payload)

        with self.assertRaises(PublishError) as caught:
            self.publish(FailsAtTree())
        message = str(caught.exception)
        self.assertIn("500", message)
        self.assertIn("https://github.com/GeltraxGT/stale-readme-watcher", message)
        self.assertIn("not fully populated", message)


class GalleryTests(unittest.TestCase):
    def test_gallery_files_exist_and_are_self_contained(self):
        index = (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")
        css = (REPO_ROOT / "web" / "gallery.css").read_text(encoding="utf-8")
        js = (REPO_ROOT / "web" / "gallery.js").read_text(encoding="utf-8")
        # No external resources.
        for text in (index, css, js):
            self.assertNotIn("http://", text)
            self.assertNotIn("https://", text)
        self.assertNotIn("@import", css)
        # Never blank: skeleton in markup, noscript fallback present.
        self.assertIn("skeleton", index)
        self.assertIn("Loading gallery", index)
        self.assertIn("<noscript>", index)
        # Keyboard access + reduced motion.
        self.assertIn("skip-link", index)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn(":focus-visible", css)
        # Examples linked by their contract names.
        for name in ("stale-readme-watcher", "link-checker", "changelog-reporter"):
            self.assertIn(name, js)
            self.assertIn(name, index)  # noscript list
        self.assertIn("../examples/", js)


if __name__ == "__main__":
    unittest.main()
