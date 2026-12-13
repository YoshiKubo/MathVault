"""GitHub REST API review/command synchronization and PR path security checks."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import httpx

from mathvault.config import SecurityConfig
from mathvault.models import ReviewAction, ReviewEvent
from mathvault.reviews import parse_review_commands

_PR_PROP_RE = re.compile(r"Vault\.[A-Za-z0-9_.]+")


def check_pr_paths(
    changed_files: list[str],
    security: SecurityConfig,
    pr_labels: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """Verify PR only edits allowed Vault paths unless a bypass label is present."""
    labels = set(pr_labels or [])
    if labels & set(security.bypass_labels):
        return True, []

    disallowed: list[str] = []
    allowed_files = set(security.allowed_pr_files)
    for raw_path in changed_files:
        norm = raw_path.replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
        if norm in allowed_files:
            continue
        if any(norm.startswith(prefix) for prefix in security.allowed_pr_prefixes):
            continue
        disallowed.append(norm)

    return len(disallowed) == 0, disallowed


def load_review_events(path: Path) -> list[ReviewEvent]:
    if not path.exists():
        return []
    events: list[ReviewEvent] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        events.append(ReviewEvent.from_dict(json.loads(stripped)))
    return events


def append_review_events(path: Path, new_events: list[ReviewEvent]) -> int:
    existing = load_review_events(path)
    seen_ids = {e.event_id for e in existing}
    to_add = [e for e in new_events if e.event_id not in seen_ids]
    if not to_add:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for ev in to_add:
            fh.write(json.dumps(ev.to_dict(), ensure_ascii=False) + "\n")
    return len(to_add)


def _extract_default_prop_from_text(text: str) -> str | None:
    match = _PR_PROP_RE.search(text)
    return match.group(0) if match else None


def sync_github_reviews(
    repo: str,
    token: str | None,
    reviews_path: Path,
    api_base: str = "https://api.github.com",
    client: httpx.Client | None = None,
) -> int:
    """Fetch PR reviews and issue/PR comments from GitHub and append new events."""
    headers: dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    own_client = client is None
    http = client or httpx.Client(base_url=api_base, headers=headers, timeout=30.0)

    collected: list[ReviewEvent] = []
    try:
        # 1. Issue & PR comments containing /approve, /dispute, etc.
        comments_resp = http.get(
            f"/repos/{repo}/issues/comments",
            params={"per_page": 100, "sort": "created", "direction": "asc"},
            headers=headers,
        )
        comments_resp.raise_for_status()
        for comment in comments_resp.json():
            user = (comment.get("user") or {}).get("login")
            body = comment.get("body") or ""
            created_at = comment.get("created_at") or ""
            comment_id = comment.get("id")
            if not user or not body:
                continue
            default_prop = _extract_default_prop_from_text(body)
            collected.extend(
                parse_review_commands(
                    text=body,
                    actor=user,
                    timestamp=created_at,
                    source=comment.get("html_url") or f"issue_comment:{comment_id}",
                    default_proposition=default_prop,
                    event_id_prefix=f"gh-ic-{comment_id}",
                )
            )

        # 2. Pull Request reviews (APPROVED / CHANGES_REQUESTED)
        prs_resp = http.get(
            f"/repos/{repo}/pulls",
            params={"state": "all", "per_page": 50},
            headers=headers,
        )
        prs_resp.raise_for_status()
        for pr in prs_resp.json():
            pr_number = pr.get("number")
            pr_title_body = f"{pr.get('title') or ''}\n{pr.get('body') or ''}"
            default_prop = _extract_default_prop_from_text(pr_title_body)

            reviews_resp = http.get(
                f"/repos/{repo}/pulls/{pr_number}/reviews",
                params={"per_page": 100},
                headers=headers,
            )
            reviews_resp.raise_for_status()
            for rev in reviews_resp.json():
                user = (rev.get("user") or {}).get("login")
                state = (rev.get("state") or "").upper()
                body = rev.get("body") or ""
                submitted_at = rev.get("submitted_at") or ""
                rev_id = rev.get("id")
                if not user:
                    continue

                # Parse explicit slash commands in review body first
                parsed = parse_review_commands(
                    text=body,
                    actor=user,
                    timestamp=submitted_at,
                    source=rev.get("html_url") or f"pr_review:{pr_number}:{rev_id}",
                    default_proposition=default_prop,
                    event_id_prefix=f"gh-prr-{rev_id}",
                )
                collected.extend(parsed)

                # Fallback for bare APPROVED / CHANGES_REQUESTED on PRs naming Vault.*
                if not parsed and default_prop:
                    if state == "APPROVED":
                        digest = hashlib.sha256(
                            f"pr-rev:{rev_id}:{user}:{default_prop}".encode()
                        ).hexdigest()[:12]
                        collected.append(
                            ReviewEvent(
                                event_id=f"gh-pra-{rev_id}-{digest}",
                                timestamp=submitted_at,
                                actor=user,
                                proposition=default_prop,
                                action=ReviewAction.APPROVE,
                                reason=body.strip(),
                                source=rev.get("html_url")
                                or f"pr_review:{pr_number}:{rev_id}",
                            )
                        )
                    elif state == "CHANGES_REQUESTED" and body.strip():
                        digest = hashlib.sha256(
                            f"pr-cr:{rev_id}:{user}:{default_prop}".encode()
                        ).hexdigest()[:12]
                        collected.append(
                            ReviewEvent(
                                event_id=f"gh-prc-{rev_id}-{digest}",
                                timestamp=submitted_at,
                                actor=user,
                                proposition=default_prop,
                                action=ReviewAction.DISPUTE,
                                reason=body.strip(),
                                source=rev.get("html_url")
                                or f"pr_review:{pr_number}:{rev_id}",
                            )
                        )
    finally:
        if own_client:
            http.close()

    return append_review_events(reviews_path, collected)


def load_raw_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
