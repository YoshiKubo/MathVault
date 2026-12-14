"""GitHub API からのレビュー／コメント収集と、PR 編集対象パスのセキュリティ検査。"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import httpx

from mathvault.models import ReviewAction, ReviewEvent, SecurityConfig
from mathvault.reviews import parse_review_commands

_PR_PROP_RE = re.compile(r"Vault\.[A-Za-z0-9_.]+")


def check_pr_paths(
    changed_files: list[str],
    security: SecurityConfig,
    pr_labels: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """コントリビュータ PR が `Vault/` と `Vault.lean` 以外を書き換えていないか検査する。

    インフラやワークフローファイルの改ざんを防ぐためのセキュリティ境界。
    """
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
    """`data/reviews.jsonl` から既存のレビューイベントを読み込む。"""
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
    """重複イベントを除外して `reviews.jsonl` の末尾へ追記する。"""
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


def _find_proposition_name(text: str) -> str | None:
    match = _PR_PROP_RE.search(text)
    return match.group(0) if match else None


def sync_github_reviews(
    repo: str,
    token: str | None,
    reviews_path: Path,
    api_base: str = "https://api.github.com",
    client: httpx.Client | None = None,
) -> int:
    """GitHub の Issue/PR コメントおよび PR レビューを取得し、台帳へ同期する。"""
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
        # 1. Issue / PR コメント内のスラッシュコマンド（/approve, /dispute 等）を収集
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
            collected.extend(
                parse_review_commands(
                    text=body,
                    actor=user,
                    timestamp=created_at,
                    source=comment.get("html_url") or f"issue_comment:{comment_id}",
                    default_proposition=_find_proposition_name(body),
                    event_id_prefix=f"gh-ic-{comment_id}",
                )
            )

        # 2. Pull Request 本体のレビュー（Approve / Request changes）を収集
        prs_resp = http.get(
            f"/repos/{repo}/pulls",
            params={"state": "all", "per_page": 50},
            headers=headers,
        )
        prs_resp.raise_for_status()
        for pr in prs_resp.json():
            pr_number = pr.get("number")
            pr_text = f"{pr.get('title') or ''}\n{pr.get('body') or ''}"
            default_prop = _find_proposition_name(pr_text)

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

                # レビュー本文にコマンドが書かれていればそれを優先して解釈
                parsed = parse_review_commands(
                    text=body,
                    actor=user,
                    timestamp=submitted_at,
                    source=rev.get("html_url") or f"pr_review:{pr_number}:{rev_id}",
                    default_proposition=default_prop,
                    event_id_prefix=f"gh-prr-{rev_id}",
                )
                collected.extend(parsed)

                # コマンドが無くても PR が Vault 命題を指していれば GitHub 側の承認/差し戻しを使う
                if not parsed and default_prop:
                    action_map = {
                        "APPROVED": (ReviewAction.APPROVE, "gh-pra"),
                        "CHANGES_REQUESTED": (ReviewAction.DISPUTE, "gh-prc"),
                    }
                    if state in action_map and (state == "APPROVED" or body.strip()):
                        action, prefix = action_map[state]
                        digest = hashlib.sha256(
                            f"{prefix}:{rev_id}:{user}:{default_prop}".encode()
                        ).hexdigest()[:12]
                        collected.append(
                            ReviewEvent(
                                event_id=f"{prefix}-{rev_id}-{digest}",
                                timestamp=submitted_at,
                                actor=user,
                                proposition=default_prop,
                                action=action,
                                reason=body.strip(),
                                source=rev.get("html_url")
                                or f"pr_review:{pr_number}:{rev_id}",
                            )
                        )
    finally:
        if own_client:
            http.close()

    return append_review_events(reviews_path, collected)
