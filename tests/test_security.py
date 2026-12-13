"""Tests for contributor PR path restriction and GitHub sync parsing."""

import json
from pathlib import Path

import httpx

from mathvault.config import SecurityConfig
from mathvault.github_sync import check_pr_paths, load_review_events, sync_github_reviews


def test_pr_path_policy():
    sec = SecurityConfig()

    ok, bad = check_pr_paths(["Vault/Examples/New.lean", "Vault.lean"], sec)
    assert ok is True
    assert bad == []

    ok2, bad2 = check_pr_paths(["Vault/A.lean", ".github/workflows/pr-verify.yml"], sec)
    assert ok2 is False
    assert bad2 == [".github/workflows/pr-verify.yml"]

    # Bypass label allows maintainer infrastructure edits
    ok3, bad3 = check_pr_paths(
        [".github/workflows/pr-verify.yml"],
        sec,
        pr_labels=["maintainer-infra"],
    )
    assert ok3 is True
    assert bad3 == []


def test_sync_github_reviews_with_mock_transport(tmp_path: Path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issues/comments"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 101,
                        "user": {"login": "alice_math"},
                        "body": "/approve Vault.Examples.add_comm_self",
                        "created_at": "2026-12-10T10:00:00Z",
                        "html_url": "https://github.com/org/repo/issues/1#issuecomment-101",
                    }
                ],
            )
        if request.url.path.endswith("/pulls"):
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 5,
                        "title": "Add Vault.Examples.new_lemma",
                        "body": "Formalizes Vault.Examples.new_lemma",
                    }
                ],
            )
        if request.url.path.endswith("/pulls/5/reviews"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 202,
                        "user": {"login": "bob_lean"},
                        "state": "APPROVED",
                        "body": "Statement looks accurate",
                        "submitted_at": "2026-12-10T12:00:00Z",
                        "html_url": "https://github.com/org/repo/pull/5#pullrequestreview-202",
                    }
                ],
            )
        return httpx.Response(404)

    reviews_file = tmp_path / "reviews.jsonl"
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.github.com")

    added = sync_github_reviews(
        repo="org/repo",
        token="test-token",
        reviews_path=reviews_file,
        client=client,
    )
    assert added == 2

    # Idempotent re-run adds 0 duplicates
    added_again = sync_github_reviews(
        repo="org/repo",
        token="test-token",
        reviews_path=reviews_file,
        client=client,
    )
    assert added_again == 0

    events = load_review_events(reviews_file)
    assert len(events) == 2
    assert events[0].proposition == "Vault.Examples.add_comm_self"
    assert events[1].proposition == "Vault.Examples.new_lemma"
    first_line = reviews_file.read_text(encoding="utf-8").splitlines()[0]
    assert json.loads(first_line)["actor"] == "alice_math"
