"""Tests for contributor PR path restriction and GitHub sync parsing."""

import json
import subprocess
from pathlib import Path

import httpx
import yaml

from mathvault.github_sync import (
    check_pr_paths,
    check_vault_lean_safety,
    classify_pr_diff,
    load_review_events,
    sync_git_attributions,
    sync_github_reviews,
)
from mathvault.models import SecurityConfig


def test_pr_path_policy():
    sec = SecurityConfig()

    ok, bad = check_pr_paths(["Vault/Examples/New.lean", "Vault/README.md", "Vault.lean"], sec)
    assert ok is True
    assert bad == []

    # Reject binary/PDF files even under Vault/
    ok_pdf, bad_pdf = check_pr_paths(["Vault/paper.pdf"], sec)
    assert ok_pdf is False
    assert bad_pdf == ["Vault/paper.pdf"]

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


def test_sync_git_attributions_with_mock_git_and_github(tmp_path: Path):
    extracted = tmp_path / "extracted_graph.json"
    extracted.write_text(
        json.dumps(
            {
                "propositions": [
                    {
                        "name": "Vault.Init.lemma_a",
                        "module": "Vault.Init",
                        "type_pretty": "True",
                        "has_direct_sorry": False,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    attributions = tmp_path / "attributions.yaml"

    def fake_git(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            cmd, 0, stdout="sha111\talice-local\nsha222\tbob-local\n", stderr=""
        )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/commits/sha111"):
            return httpx.Response(200, json={"author": {"login": "alice_gh"}})
        if request.url.path.endswith("/commits/sha222"):
            return httpx.Response(200, json={"author": {"login": "bob_gh"}})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.github.com")
    updated = sync_git_attributions(
        extracted_path=extracted,
        attributions_path=attributions,
        repo="org/repo",
        token="t",
        cwd=tmp_path,
        client=client,
        git_runner=fake_git,
    )
    assert updated == 1

    saved = yaml.safe_load(attributions.read_text(encoding="utf-8"))
    entry = saved["propositions"]["Vault.Init.lemma_a"]
    assert entry["author"] == "alice_gh"
    assert entry["solver"] == "bob_gh"
    assert entry["solvers"] == ["alice_gh", "bob_gh"]


def test_vault_lean_safety_blocks_dangerous_syntax_and_ignores_comments(tmp_path: Path):
    safe_dir = tmp_path / "Vault"
    safe_dir.mkdir(parents=True)

    clean_file = safe_dir / "Clean.lean"
    clean_file.write_text(
        "/-- Comment mentioning unsafe and import Lean and @[extern] -/\n"
        "-- another comment: macro foo\n"
        "theorem ok : True := trivial\n",
        encoding="utf-8",
    )
    ok, violations = check_vault_lean_safety(["Vault/Clean.lean"], cwd=tmp_path)
    assert ok is True
    assert violations == []

    bad_file = safe_dir / "Bad.lean"
    bad_file.write_text(
        "import Lean\n"
        "@[extern \"evil\"] constant cheat : Nat\n"
        "unsafe def exploit : Nat := 0\n"
        "macro \"hack\" : tactic => `(tactic| trivial)\n",
        encoding="utf-8",
    )
    ok_bad, bad_violations = check_vault_lean_safety(["Vault/Bad.lean"], cwd=tmp_path)
    assert ok_bad is False
    assert len(bad_violations) == 4
    assert "Vault/Bad.lean:1:" in bad_violations[0]
    assert "import Lean" in bad_violations[0]
    assert "Vault/Bad.lean:2:" in bad_violations[1]
    assert "Vault/Bad.lean:3:" in bad_violations[2]
    assert "Vault/Bad.lean:4:" in bad_violations[3]


def test_classify_pr_diff_proof_only_and_spec_change(tmp_path: Path):
    base = tmp_path / "base.json"
    head_proof = tmp_path / "head_proof.json"
    head_spec = tmp_path / "head_spec.json"

    base.write_text(
        json.dumps(
            {
                "propositions": [
                    {"name": "Vault.A", "type_pretty": "P", "has_direct_sorry": True},
                    {"name": "Vault.B", "type_pretty": "Q", "has_direct_sorry": False},
                ]
            }
        ),
        encoding="utf-8",
    )
    head_proof.write_text(
        json.dumps(
            {
                "propositions": [
                    {"name": "Vault.A", "type_pretty": "P", "has_direct_sorry": False},
                    {"name": "Vault.B", "type_pretty": "Q", "has_direct_sorry": False},
                ]
            }
        ),
        encoding="utf-8",
    )
    res_proof = classify_pr_diff(base, head_proof)
    assert res_proof["pr_kind"] == "proof_only"
    assert res_proof["newly_proved"] == ["Vault.A"]

    head_spec.write_text(
        json.dumps(
            {
                "propositions": [
                    {"name": "Vault.A", "type_pretty": "True", "has_direct_sorry": False},
                    {"name": "Vault.B", "type_pretty": "Q", "has_direct_sorry": False},
                    {"name": "Vault.C", "type_pretty": "R", "has_direct_sorry": True},
                ]
            }
        ),
        encoding="utf-8",
    )
    res_spec = classify_pr_diff(base, head_spec)
    assert res_spec["pr_kind"] == "spec_change"
    assert res_spec["type_changed"] == ["Vault.A"]
    assert res_spec["added"] == ["Vault.C"]


def test_vault_lean_safety_blocks_string_and_nested_comment_bypasses(tmp_path: Path):
    vault_dir = tmp_path / "Vault"
    vault_dir.mkdir(parents=True)

    # Attempt 1: wrap dangerous code between string literals containing "/-" and "-/"
    # Attempt 2: break out of an outer comment with a nested comment close
    bypass_file = vault_dir / "Bypass.lean"
    bypass_file.write_text(
        'def openStr := "/-"\n'
        "unsafe def exploit1 : Nat := 0\n"
        'def closeStr := "-/"\n'
        "/- /- inner comment -/ outer close -/\n"
        "unsafe def exploit2 : Nat := 0\n",
        encoding="utf-8",
    )
    ok, violations = check_vault_lean_safety(["Vault/Bypass.lean"], cwd=tmp_path)
    assert ok is False
    assert len(violations) == 2
    assert "Vault/Bypass.lean:2:" in violations[0]
    assert "Vault/Bypass.lean:5:" in violations[1]


def test_sync_github_reviews_follows_pagination(tmp_path: Path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issues/comments"):
            page = request.url.params.get("page")
            if page == "2":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": 102,
                            "user": {"login": "bob_math"},
                            "body": "/approve Vault.Page2",
                            "created_at": "2026-12-10T10:05:00Z",
                        }
                    ],
                )
            next_link = (
                '<https://api.github.com/repos/org/repo/issues/comments?page=2>; rel="next"'
            )
            return httpx.Response(
                200,
                headers={"Link": next_link},
                json=[
                    {
                        "id": 101,
                        "user": {"login": "alice_math"},
                        "body": "/approve Vault.Page1",
                        "created_at": "2026-12-10T10:00:00Z",
                    }
                ],
            )
        if request.url.path.endswith("/pulls"):
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    reviews_file = tmp_path / "reviews.jsonl"
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.github.com")
    added = sync_github_reviews(
        repo="org/repo",
        token="t",
        reviews_path=reviews_file,
        client=client,
    )
    assert added == 2
    props = [ev.proposition for ev in load_review_events(reviews_file)]
    assert props == ["Vault.Page1", "Vault.Page2"]


def test_cli_check_pr_paths_files_from(tmp_path: Path, monkeypatch):
    from mathvault.cli import main

    vault_dir = tmp_path / "Vault"
    vault_dir.mkdir(parents=True)
    spaced = vault_dir / "My Theorem.lean"
    spaced.write_text("theorem ok : True := trivial\n", encoding="utf-8")

    files_list = tmp_path / "files.txt"
    files_list.write_text("Vault/My Theorem.lean\n", encoding="utf-8")
    labels_list = tmp_path / "labels.txt"
    labels_list.write_text("", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    code = main(
        [
            "check-pr-paths",
            "--files-from",
            str(files_list),
            "--labels-from",
            str(labels_list),
        ]
    )
    assert code == 0

    files_list.write_text("--help\n", encoding="utf-8")
    bad_code = main(["check-pr-paths", "--files-from", str(files_list)])
    assert bad_code == 1
