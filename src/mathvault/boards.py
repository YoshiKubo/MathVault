"""Renderers for Markdown boards (BOARDS.md) and static GitHub Pages JSON."""

from __future__ import annotations

import json
from pathlib import Path

from mathvault.models import MachineStatus, PropositionState, ReviewStatus, VaultState
from mathvault.ranking import sorted_reviewer_leaderboard, sorted_solver_leaderboard


def _short_name(name: str) -> str:
    return f"`{name}`"


def render_markdown_boards(state: VaultState) -> str:
    """Render `BOARDS.md` with the 2 PageRank boards, registry, and 2-axis rankings."""
    mc = state.summary.get("machine_counts", {})
    rc = state.summary.get("review_counts", {})

    lines: list[str] = [
        "# MathVault Boards",
        "",
        f"> Generated at `{state.generated_at}` | Lean `{state.lean_version}` | "
        f"Total Propositions: **{state.summary.get('total_propositions', 0)}**",
        "",
        "## Overview",
        "",
        "| Machine Status | Count | External Review Status | Count |",
        "| :--- | :---: | :--- | :---: |",
        f"| `Verified` | {mc.get('Verified', 0)} | `Approved` | {rc.get('Approved', 0)} |",
        f"| `Conditional` | {mc.get('Conditional', 0)} | "
        f"`Unreviewed` | {rc.get('Unreviewed', 0)} |",
        f"| `Hypothesis` | {mc.get('Hypothesis', 0)} | `Disputed` | {rc.get('Disputed', 0)} |",
        f"| `Disproved` | {mc.get('Disproved', 0)} | Warnings (Disproved Dep) | "
        f"{state.summary.get('disproved_dependency_warnings', 0)} |",
        "",
    ]

    # Board 1: Unsolved Board (Hypothesis sorted by PageRank descending)
    hypotheses: list[PropositionState] = sorted(
        [
            p
            for p in state.propositions.values()
            if p.machine_status == MachineStatus.HYPOTHESIS
        ],
        key=lambda p: (-p.pagerank, -p.direct_domino_count, p.name),
    )

    lines.extend([
        "## 1. Unsolved Board (`Hypothesis` — Sorted by PageRank)",
        "",
        "Solving higher-ranked hypotheses unlocks downstream `Conditional` "
        "theorems into `Verified`.",
        "",
    ])
    if hypotheses:
        lines.extend([
            "| Rank | Proposition | Status | PageRank | Direct Domino | Downstream | Author |",
            "| :---: | :--- | :--- | :---: | :---: | :---: | :--- |",
        ])
        for idx, prop in enumerate(hypotheses, start=1):
            badge = f"`[{prop.machine_status.value} / {prop.review_status.value}]`"
            lines.append(
                f"| {idx} | {_short_name(prop.name)} | {badge} | "
                f"{prop.pagerank:.4f} | {prop.direct_domino_count} | "
                f"{prop.total_downstream_count} | `{prop.author}` |"
            )
    else:
        lines.append("_No open hypotheses._")
    lines.append("")

    # Board 2: Review Queue Board (Unreviewed sorted by PageRank descending)
    unreviewed: list[PropositionState] = sorted(
        [
            p
            for p in state.propositions.values()
            if p.review_status == ReviewStatus.UNREVIEWED
        ],
        key=lambda p: (-p.pagerank, p.name),
    )

    lines.extend([
        "## 2. Review Queue Board (`Unreviewed` — Sorted by PageRank)",
        "",
        "Propositions awaiting specification review (`Approved` requires "
        "multi-reviewer consensus).",
        "",
    ])
    if unreviewed:
        lines.extend([
            "| Rank | Proposition | Status | PageRank | Approval Progress | Author |",
            "| :---: | :--- | :--- | :---: | :---: | :--- |",
        ])
        for idx, prop in enumerate(unreviewed, start=1):
            badge = f"`[{prop.machine_status.value} / {prop.review_status.value}]`"
            warn = " ⚠️" if prop.has_disproved_dependency else ""
            progress = f"{prop.approval_points:.0f} / {prop.approval_threshold:.0f} pt"
            lines.append(
                f"| {idx} | {_short_name(prop.name)}{warn} | {badge} | "
                f"{prop.pagerank:.4f} | {progress} | `{prop.author}` |"
            )
    else:
        lines.append("_No propositions awaiting review._")
    lines.append("")

    # Disputed & Warning Alerts
    disputed_or_warn = sorted(
        [
            p
            for p in state.propositions.values()
            if p.review_status == ReviewStatus.DISPUTED
            or p.machine_status == MachineStatus.DISPROVED
            or p.has_disproved_dependency
        ],
        key=lambda p: (-p.pagerank, p.name),
    )
    if disputed_or_warn:
        lines.extend([
            "## Alerts: Disproved & Disputed Propositions",
            "",
            "| Proposition | Status | Details |",
            "| :--- | :--- | :--- |",
        ])
        for prop in disputed_or_warn:
            details: list[str] = []
            if prop.disproved_by:
                details.append(f"Disproved by `{prop.disproved_by}`")
            if prop.has_disproved_dependency:
                deps = ", ".join(f"`{d}`" for d in prop.disproved_dependencies)
                details.append(f"⚠️ Depends on disproved proposition: {deps}")
            if prop.review_status == ReviewStatus.DISPUTED:
                details.append(
                    f"Dispute ({prop.dispute_state.value}) by `{prop.dispute_initiator}`: "
                    f"{prop.dispute_reason}"
                )
            badge = f"`[{prop.machine_status.value} / {prop.review_status.value}]`"
            lines.append(f"| {_short_name(prop.name)} | {badge} | {'; '.join(details)} |")
        lines.append("")

    # 2-Axis User Leaderboard
    solvers = sorted_solver_leaderboard(state.users)
    reviewers = sorted_reviewer_leaderboard(state.users)

    lines.extend([
        "## 2-Axis User Leaderboard",
        "",
        "### Solver Rank (Sum of Verified PageRank)",
        "",
    ])
    if solvers:
        lines.extend([
            "| Rank | User | Solver Score | Verified Theorems |",
            "| :---: | :--- | :---: | :---: |",
        ])
        for idx, u in enumerate(solvers, start=1):
            lines.append(f"| {idx} | `{u.username}` | {u.solver_score:.4f} | {u.verified_count} |")
    else:
        lines.append("_No verified theorems attributed yet._")
    lines.append("")

    lines.extend([
        "### Reviewer Rank (Specification Audit Weight)",
        "",
        "| Rank | User | Reviewer Score | Base | External Boost | Community Delta | Penalties |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    for idx, u in enumerate(reviewers, start=1):
        lines.append(
            f"| {idx} | `{u.username}` | {u.reviewer_score:.1f} | "
            f"{u.base_score:.1f} | {u.external_boost:.1f} | "
            f"{u.community_delta:+.1f} | -{u.penalties:.1f} |"
        )
    lines.append("")

    return "\n".join(lines)


def write_outputs(
    state: VaultState,
    state_path: Path | None = None,
    markdown_path: Path | None = None,
    docs_dir: Path | None = None,
) -> None:
    payload = json.dumps(state.to_dict(), indent=2, ensure_ascii=False) + "\n"
    if state_path is not None:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(payload, encoding="utf-8")

    if markdown_path is not None:
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(render_markdown_boards(state), encoding="utf-8")

    if docs_dir is not None:
        docs_dir.mkdir(parents=True, exist_ok=True)
        (docs_dir / "state.json").write_text(payload, encoding="utf-8")
