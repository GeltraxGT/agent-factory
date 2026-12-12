"""Publish a generated project to GitHub via the REST API.

Sequence (per CONTRACT.md): create the repo with ``POST /user/repos``,
seed the first file through the Contents API (an empty repo has no ref
for the Git Data API to build on), then upload every file as Git Data
blobs, create a tree on top of the seed commit's tree, commit, and
fast-forward the default branch ref.

The token is only ever sent in the ``Authorization`` header. It is never
printed, logged, or included in error messages.

Tests inject ``request_fn`` to mock the HTTP layer; no network is used
in the test suite. ``request_fn(method, url, token, payload)`` must
return ``(status, body_dict)``.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://api.github.com"


class PublishError(Exception):
    """A publish step failed; the message is safe to show the user."""


def _request(method, url, token, payload=None):
    """Default HTTP layer: one JSON request via urllib.

    Returns ``(status, body)`` where body is the parsed JSON object
    (``{}`` when the response has no JSON object body). HTTP error
    statuses are returned, not raised, so the caller can produce a
    clear message per status. Network failures raise PublishError.
    """
    data = None
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "agent-factory",
    }
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, _parse_body(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, _parse_body(exc.read())
    except urllib.error.URLError as exc:
        raise PublishError(
            "network error talking to GitHub (%s): %s" % (method, exc.reason)
        ) from exc


def _parse_body(raw):
    if not raw:
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _github_message(body):
    """Best human-readable message from a GitHub error body."""
    parts = []
    message = body.get("message")
    if isinstance(message, str) and message:
        parts.append(message)
    errors = body.get("errors")
    if isinstance(errors, list):
        for error in errors:
            if isinstance(error, dict):
                detail = error.get("message")
                if isinstance(detail, str) and detail and detail not in parts:
                    parts.append(detail)
    return "; ".join(parts)


def _scrub(text, token):
    if token and token in text:
        return text.replace(token, "[redacted]")
    return text


def _call(request_fn, method, url, token, payload, expected, step):
    """Run one request; raise PublishError with a clear message on failure."""
    status, body = request_fn(method, url, token, payload)
    if status in expected:
        return body
    detail = _github_message(body)
    suffix = (": " + detail) if detail else ""
    if status == 401:
        raise PublishError(
            "%s failed: GitHub rejected the token (401)%s. "
            "Check GITHUB_TOKEN/GH_TOKEN is valid and not expired." % (step, suffix)
        )
    if status == 403:
        raise PublishError(
            "%s failed: GitHub forbade the request (403)%s. "
            "The token may lack repo-creation permission or be rate limited."
            % (step, suffix)
        )
    if status == 422 and step == "create repository":
        raise PublishError(
            "create repository failed (422)%s. A repository with this name "
            "may already exist under the token's account; pick another "
            "--name or delete/rename the existing repo." % suffix
        )
    raise PublishError("%s failed: GitHub returned %d%s." % (step, status, suffix))


def _validate(files, name, owner, token):
    if not token:
        raise PublishError(
            "no GitHub token: set GITHUB_TOKEN or GH_TOKEN in the environment"
        )
    if not name or "/" in name or name in (".", ".."):
        raise PublishError("invalid repository name: %r" % (name,))
    if not owner or "/" in owner:
        raise PublishError("invalid repository owner: %r" % (owner,))
    if not files:
        raise PublishError("nothing to publish: generated project is empty")
    for path in files:
        if (
            not path
            or path.startswith("/")
            or path.startswith("\\")
            or ".." in path.split("/")
        ):
            raise PublishError("unsafe generated file path: %r" % (path,))


def publish_project(files, name, owner, token, description, request_fn=None):
    """Create ``owner/name`` on GitHub and push ``files`` to it.

    ``files`` maps relative path -> text content. Returns the repo's
    ``html_url``. Raises PublishError on any failure; if the repo was
    already created when a later step fails, the message says so and
    includes its URL so the user can inspect or remove it.

    Note: creation uses ``POST /user/repos``, i.e. the repo is created
    under the account the token belongs to. If that account is not
    ``owner``, this raises instead of pushing to the wrong place.
    """
    _validate(files, name, owner, token)
    if request_fn is None:
        request_fn = _request

    try:
        return _publish(files, name, owner, token, description, request_fn)
    except PublishError as exc:
        # Belt and braces: the token must never reach the user via an
        # error message, even if a server echoed it back.
        raise PublishError(_scrub(str(exc), token)) from None


def _publish(files, name, owner, token, description, request_fn):
    repo = _call(
        request_fn,
        "POST",
        API_BASE + "/user/repos",
        token,
        {
            "name": name,
            "description": (description or "")[:350],
            "private": False,
            "auto_init": False,
        },
        expected=(201,),
        step="create repository",
    )
    html_url = repo.get("html_url") or "https://github.com/%s/%s" % (owner, name)
    full_name = repo.get("full_name")
    if isinstance(full_name, str) and full_name.lower() != (
        "%s/%s" % (owner, name)
    ).lower():
        raise PublishError(
            "repository was created as %s, not %s/%s: the token belongs to "
            "a different account than --owner. The empty repo is at %s; "
            "delete it or re-run with a token for %s."
            % (full_name, owner, name, html_url, owner)
        )
    default_branch = repo.get("default_branch") or "main"
    repo_api = "%s/repos/%s/%s" % (
        API_BASE,
        urllib.parse.quote(owner, safe=""),
        urllib.parse.quote(name, safe=""),
    )

    try:
        # Seed: an empty repo has no ref/commit for Git Data to extend,
        # so the first file (README.md when present) goes via Contents.
        seed_path = "README.md" if "README.md" in files else sorted(files)[0]
        _call(
            request_fn,
            "PUT",
            repo_api
            + "/contents/"
            + urllib.parse.quote(seed_path, safe="/"),
            token,
            {
                "message": "Seed repository (Agent Factory)",
                "content": base64.b64encode(
                    files[seed_path].encode("utf-8")
                ).decode("ascii"),
            },
            expected=(200, 201),
            step="seed first file (%s)" % seed_path,
        )

        ref = _call(
            request_fn,
            "GET",
            repo_api
            + "/git/ref/heads/"
            + urllib.parse.quote(default_branch, safe=""),
            token,
            None,
            expected=(200,),
            step="read seed ref",
        )
        seed_commit = (ref.get("object") or {}).get("sha")
        if not seed_commit:
            raise PublishError("read seed ref failed: no commit SHA in response")
        commit = _call(
            request_fn,
            "GET",
            repo_api + "/git/commits/" + urllib.parse.quote(seed_commit, safe=""),
            token,
            None,
            expected=(200,),
            step="read seed commit",
        )
        base_tree = (commit.get("tree") or {}).get("sha")
        if not base_tree:
            raise PublishError("read seed commit failed: no tree SHA in response")

        tree_entries = []
        for path in sorted(files):
            blob = _call(
                request_fn,
                "POST",
                repo_api + "/git/blobs",
                token,
                {
                    "content": base64.b64encode(
                        files[path].encode("utf-8")
                    ).decode("ascii"),
                    "encoding": "base64",
                },
                expected=(201,),
                step="upload blob (%s)" % path,
            )
            blob_sha = blob.get("sha")
            if not blob_sha:
                raise PublishError(
                    "upload blob (%s) failed: no SHA in response" % path
                )
            tree_entries.append(
                {"path": path, "mode": "100644", "type": "blob", "sha": blob_sha}
            )

        tree = _call(
            request_fn,
            "POST",
            repo_api + "/git/trees",
            token,
            {"base_tree": base_tree, "tree": tree_entries},
            expected=(201,),
            step="create tree",
        )
        tree_sha = tree.get("sha")
        if not tree_sha:
            raise PublishError("create tree failed: no SHA in response")

        new_commit = _call(
            request_fn,
            "POST",
            repo_api + "/git/commits",
            token,
            {
                "message": "Add generated agent project (Agent Factory)",
                "tree": tree_sha,
                "parents": [seed_commit],
            },
            expected=(201,),
            step="create commit",
        )
        commit_sha = new_commit.get("sha")
        if not commit_sha:
            raise PublishError("create commit failed: no SHA in response")

        _call(
            request_fn,
            "PATCH",
            repo_api
            + "/git/refs/heads/"
            + urllib.parse.quote(default_branch, safe=""),
            token,
            {"sha": commit_sha, "force": False},
            expected=(200,),
            step="update branch ref",
        )
    except PublishError as exc:
        raise PublishError(
            "%s The repository %s was created but not fully populated; "
            "inspect or delete it before retrying." % (exc, html_url)
        ) from None

    return html_url
