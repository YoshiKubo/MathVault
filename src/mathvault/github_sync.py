"""GitHub API からのレビュー／コメント収集と、PR 編集対象パスのセキュリティ検査。"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import yaml

from mathvault.models import ExtractedProposition, ReviewAction, ReviewEvent, SecurityConfig
from mathvault.reviews import parse_review_commands

_PR_PROP_RE = re.compile(r"Vault\.[A-Za-z0-9_.]+")
_NEXT_LINK_RE = re.compile(r'<([^>]+)>;\s*rel="next"')

# 検証環境・カーネル回避につながる危険構文の検出パターン（Vault/ 内では禁止）
_DANGEROUS_LEAN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("import Lean", re.compile(r"^\s*import\s+Lean\b")),
    ("unsafe", re.compile(r"\bunsafe\b")),
    (
        "FFI/runtime attribute",
        re.compile(r"@\[[^\]]*\b(?:extern|implemented_by|init|builtin_init)\b"),
    ),
    (
        "metaprogramming/syntax macro",
        re.compile(r"^\s*(?:macro|macro_rules|elab|elab_rules|syntax|declare_syntax_cat)\b"),
    ),
)


def _strip_lean_comments(text: str) -> str:
    """文字列リテラル（\"...\"）とネストした `/- ... -/` を区別しつつコメントのみ除去する。

    正規表現だけだと `\"/-\" ... \"-/\"` のような文字列リテラルで検査回避できるため、
    1文字ずつ状態追跡し、行番号を保ったままコメント部分だけを空白化する。
    """
    out: list[str] = []
    i = 0
    n = len(text)
    block_depth = 0
    in_line_comment = False
    in_string = False

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                out.append("\n")
            i += 1
            continue

        if block_depth > 0:
            if ch == "/" and nxt == "-":
                block_depth += 1
                out.extend((" ", " "))
                i += 2
            elif ch == "-" and nxt == "/":
                block_depth -= 1
                out.extend((" ", " "))
                i += 2
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
            continue

        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
            elif ch == '"':
                in_string = False
                i += 1
            else:
                if ch == "\n":
                    in_string = False
                i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "/" and nxt == "-":
            block_depth = 1
            out.extend((" ", " "))
            i += 2
        elif ch == "-" and nxt == "-":
            in_line_comment = True
            i += 2
        else:
            out.append(ch)
            i += 1

    return "".join(out)


def check_vault_lean_safety(
    changed_files: list[str],
    cwd: Path | None = None,
) -> tuple[bool, list[str]]:
    """変更された `.lean` に危険構文（`import Lean` / `unsafe` / FFI 等）が無いか検査する。"""
    base_dir = cwd or Path(".")
    violations: list[str] = []

    for raw_path in changed_files:
        norm = raw_path.replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
        if not norm.endswith(".lean"):
            continue

        target = base_dir / norm
        if not target.is_file():
            continue

        stripped = _strip_lean_comments(target.read_text(encoding="utf-8"))
        for line_no, line in enumerate(stripped.splitlines(), start=1):
            for label, pattern in _DANGEROUS_LEAN_PATTERNS:
                if pattern.search(line):
                    violations.append(f"{norm}:{line_no}: forbidden syntax ({label})")

    return len(violations) == 0, violations


def classify_pr_diff(
    base_extracted_path: Path,
    head_extracted_path: Path,
) -> dict[str, Any]:
    """PR 前後の `extracted_graph.json` を比較し、Proof-Only か Spec Change かを判定する。"""

    def _load_map(path: Path) -> dict[str, dict[str, Any]]:
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return {str(p["name"]): p for p in data.get("propositions", []) if p.get("name")}

    base_map = _load_map(base_extracted_path)
    head_map = _load_map(head_extracted_path)

    added = sorted(name for name in head_map if name not in base_map)
    removed = sorted(name for name in base_map if name not in head_map)
    type_changed: list[str] = []
    newly_proved: list[str] = []
    newly_sorry: list[str] = []

    for name in sorted(set(base_map) & set(head_map)):
        b_prop = base_map[name]
        h_prop = head_map[name]
        if b_prop.get("type_pretty") != h_prop.get("type_pretty"):
            type_changed.append(name)
            continue
        b_sorry = bool(b_prop.get("has_direct_sorry"))
        h_sorry = bool(h_prop.get("has_direct_sorry"))
        if b_sorry and not h_sorry:
            newly_proved.append(name)
        elif not b_sorry and h_sorry:
            newly_sorry.append(name)

    if added or removed or type_changed or newly_sorry:
        pr_kind = "spec_change"
        summary = "Spec Change (specification review required)"
    elif newly_proved:
        pr_kind = "proof_only"
        summary = "Proof-Only (no specification change — existing sorry closed)"
    else:
        pr_kind = "refactor_only"
        summary = "Refactor-Only (no specification or sorry status change)"

    return {
        "pr_kind": pr_kind,
        "summary": summary,
        "newly_proved": newly_proved,
        "added": added,
        "removed": removed,
        "type_changed": type_changed,
        "newly_sorry": newly_sorry,
    }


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
        in_allowed_dir = any(norm.startswith(p) for p in security.allowed_pr_prefixes)
        has_allowed_ext = any(norm.endswith(ext) for ext in security.allowed_pr_extensions)
        if in_allowed_dir and has_allowed_ext:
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


def _get_all_pages(
    http: httpx.Client,
    url: str,
    params: dict[str, Any],
    headers: dict[str, str],
    max_pages: int = 20,
) -> list[dict[str, Any]]:
    """GitHub API の `Link: <...>; rel="next"` を辿って全ページの要素を収集する。"""
    items: list[dict[str, Any]] = []
    next_url: str | None = url
    next_params: dict[str, Any] | None = params

    for _ in range(max_pages):
        if next_url is None:
            break
        resp = http.get(next_url, params=next_params, headers=headers)
        resp.raise_for_status()
        items.extend(resp.json())

        link = resp.headers.get("Link") or resp.headers.get("link") or ""
        match = _NEXT_LINK_RE.search(link)
        next_url = match.group(1) if match else None
        # 次ページ URL にはすでにクエリが含まれているため params は初回のみ渡す
        next_params = None

    return items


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
        # 1. Issue / PR コメント内のスラッシュコマンド（/approve, /dispute 等）を全ページ収集
        comments = _get_all_pages(
            http,
            f"/repos/{repo}/issues/comments",
            params={"per_page": 100, "sort": "created", "direction": "asc"},
            headers=headers,
        )
        for comment in comments:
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

        # 2. Pull Request 本体のレビュー（Approve / Request changes）を全ページ収集
        prs = _get_all_pages(
            http,
            f"/repos/{repo}/pulls",
            params={"state": "all", "per_page": 100},
            headers=headers,
        )
        for pr in prs:
            pr_number = pr.get("number")
            pr_text = f"{pr.get('title') or ''}\n{pr.get('body') or ''}"
            default_prop = _find_proposition_name(pr_text)

            reviews = _get_all_pages(
                http,
                f"/repos/{repo}/pulls/{pr_number}/reviews",
                params={"per_page": 100},
                headers=headers,
            )
            for rev in reviews:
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


GitRunner = Callable[[list[str], Path], subprocess.CompletedProcess[str]]


def _default_git_runner(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _resolve_commit_login(
    sha: str,
    fallback_name: str,
    repo: str | None,
    http: httpx.Client | None,
    headers: dict[str, str],
    cache: dict[str, str],
) -> str:
    """コミット SHA から GitHub login を取得する（失敗時は Git 作者名を返す）。"""
    if sha in cache:
        return cache[sha]
    if repo and http is not None:
        try:
            resp = http.get(f"/repos/{repo}/commits/{sha}", headers=headers)
            if resp.status_code == 200:
                author_info = resp.json().get("author") or {}
                login = author_info.get("login")
                if login:
                    cache[sha] = str(login)
                    return cache[sha]
        except httpx.HTTPError:
            pass
    cache[sha] = fallback_name
    return fallback_name


def sync_git_attributions(
    extracted_path: Path,
    attributions_path: Path,
    repo: str | None = None,
    token: str | None = None,
    cwd: Path | None = None,
    api_base: str = "https://api.github.com",
    client: httpx.Client | None = None,
    git_runner: GitRunner = _default_git_runner,
) -> int:
    """Git 履歴と GitHub API から各命題の author・solvers・完遂者（solver）を自動補完する。

    既存の `attributions.yaml` の手動指定は尊重しつつ、未登録の命題や
    後から `Verified`（sorry なし）になった定理の解決者を追記する。
    """
    if not extracted_path.exists():
        return 0

    work_dir = cwd or Path.cwd()
    raw_extract = json.loads(extracted_path.read_text(encoding="utf-8"))
    propositions = [
        ExtractedProposition.from_dict(p) for p in raw_extract.get("propositions", [])
    ]

    existing_raw: dict[str, dict[str, object]] = {}
    if attributions_path.exists():
        loaded = yaml.safe_load(attributions_path.read_text(encoding="utf-8")) or {}
        existing_raw = dict(loaded.get("propositions") or {})

    headers: dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    own_client = repo is not None and client is None
    http = client or (
        httpx.Client(base_url=api_base, headers=headers, timeout=15.0) if repo else None
    )
    sha_cache: dict[str, str] = {}
    updated_count = 0

    try:
        for prop in propositions:
            short_name = prop.name.split(".")[-1]
            # モジュール名（Vault.Foo.Bar）をファイルパス（Vault/Foo/Bar.lean）へ変換
            file_rel = prop.module.replace(".", "/") + ".lean" if prop.module else ""
            if not file_rel:
                continue

            # theorem / lemma の両方を拾う正規表現で該当ファイルの変更コミットを古い順に取得
            pattern = f"(theorem|lemma)[[:space:]]+{re.escape(short_name)}\\b"
            cmd = [
                "git",
                "log",
                "--reverse",
                "--format=%H\t%an",
                "-G",
                pattern,
                "--",
                file_rel,
            ]
            proc = git_runner(cmd, work_dir)
            lines = [ln for ln in proc.stdout.splitlines() if "\t" in ln]
            if not lines:
                # 定理行が見つからない場合はファイル自体の履歴へフォールバック
                fb_cmd = ["git", "log", "--reverse", "--format=%H\t%an", "--", file_rel]
                proc = git_runner(fb_cmd, work_dir)
                lines = [ln for ln in proc.stdout.splitlines() if "\t" in ln]
            if not lines:
                continue

            commits: list[str] = []
            for line in lines:
                sha, git_name = line.split("\t", 1)
                login = _resolve_commit_login(
                    sha.strip(), git_name.strip(), repo, http, headers, sha_cache
                )
                if login and login not in commits:
                    commits.append(login)

            if not commits:
                continue

            entry = dict(existing_raw.get(prop.name) or {})
            before = dict(entry)

            if not entry.get("author") or entry.get("author") == "unknown":
                entry["author"] = commits[0]

            # 関与したユーザー一覧（solvers）を順次追記（重複なし）
            prev_solvers = [str(s) for s in (entry.get("solvers") or []) if s]
            merged_solvers = list(prev_solvers)
            for c in commits:
                if c not in merged_solvers:
                    merged_solvers.append(c)

            # 直接 sorry が無くなった定理は、最新の変更者を完遂者（solver）として記録する
            if not prop.has_direct_sorry:
                if not entry.get("solver"):
                    entry["solver"] = commits[-1]
                if merged_solvers:
                    entry["solvers"] = merged_solvers

            if entry != before:
                existing_raw[prop.name] = entry
                updated_count += 1
    finally:
        if own_client and http is not None:
            http.close()

    if updated_count > 0:
        attributions_path.parent.mkdir(parents=True, exist_ok=True)
        attributions_path.write_text(
            yaml.safe_dump({"propositions": existing_raw}, sort_keys=True, allow_unicode=True),
            encoding="utf-8",
        )

    return updated_count
