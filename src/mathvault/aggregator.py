"""Vault state aggregation orchestrator."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from mathvault.config import MathVaultConfig
from mathvault.github_sync import load_review_events
from mathvault.graph import analyze_graph
from mathvault.models import (
    ExtractedProposition,
    MachineStatus,
    PropositionState,
    ReviewStatus,
    VaultState,
)
from mathvault.ranking import compute_user_rankings
from mathvault.reviews import ExternalReviewerProfile, evaluate_reviews


def load_external_profiles(path: Path | None) -> dict[str, ExternalReviewerProfile]:
    if path is None or not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    profiles: dict[str, ExternalReviewerProfile] = {}
    for username, entry in (raw.get("reviewers") or {}).items():
        entry = entry or {}
        profiles[str(username)] = ExternalReviewerProfile(
            username=str(username),
            external_boost=float(entry.get("external_boost", 0.0)),
            credentials=[str(c) for c in entry.get("credentials", [])],
        )
    return profiles


def load_attributions(path: Path | None) -> dict[str, dict[str, str]]:
    if path is None or not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, dict[str, str]] = {}
    for prop_name, entry in (raw.get("propositions") or {}).items():
        entry = entry or {}
        out[str(prop_name)] = {
            "author": str(entry.get("author", "unknown")),
            "solver": str(entry["solver"]) if entry.get("solver") else "",
        }
    return out


def aggregate_vault(
    extracted_path: Path,
    reviews_path: Path | None,
    reviewers_path: Path | None,
    attributions_path: Path | None,
    config: MathVaultConfig,
    generated_at: str | None = None,
) -> VaultState:
    """Combine Lean extraction, dependency PageRank, reviews, and user rankings."""
    raw_extract: dict[str, Any] = json.loads(
        extracted_path.read_text(encoding="utf-8")
    )
    extracted = [
        ExtractedProposition.from_dict(p)
        for p in raw_extract.get("propositions", [])
    ]
    lean_version = str(raw_extract.get("lean_version", "unknown"))

    graph_res = analyze_graph(extracted, config)
    attributions = load_attributions(attributions_path)
    external_profiles = load_external_profiles(reviewers_path)
    events = load_review_events(reviews_path) if reviews_path else []

    authors: dict[str, str] = {}
    solvers: dict[str, str | None] = {}
    for prop in extracted:
        attr = attributions.get(prop.name, {})
        author = attr.get("author") or "unknown"
        solver = attr.get("solver") or (
            author
            if graph_res.machine_statuses[prop.name] == MachineStatus.VERIFIED
            else None
        )
        authors[prop.name] = author
        solvers[prop.name] = solver

    review_res = evaluate_reviews(
        proposition_names=[p.name for p in extracted],
        machine_statuses=graph_res.machine_statuses,
        authors=authors,
        events=events,
        external_profiles=external_profiles,
        config=config,
    )

    propositions: dict[str, PropositionState] = {}
    for prop in extracted:
        name = prop.name
        rev = review_res.proposition_reviews[name]
        disproved_deps = graph_res.disproved_dependencies[name]
        propositions[name] = PropositionState(
            name=name,
            module=prop.module,
            type_pretty=prop.type_pretty,
            author=authors[name],
            solver=solvers[name],
            machine_status=graph_res.machine_statuses[name],
            review_status=rev.review_status,
            dispute_state=rev.dispute_state,
            pagerank=round(graph_res.pageranks.get(name, 0.0), 6),
            dependencies=sorted(
                d for d in prop.dependencies if d in graph_res.machine_statuses
            ),
            dependents=graph_res.dependents[name],
            unresolved_hypotheses=graph_res.unresolved_hypotheses[name],
            has_disproved_dependency=len(disproved_deps) > 0,
            disproved_dependencies=disproved_deps,
            disproof_of=prop.disproof_of,
            disproved_by=graph_res.disproved_by.get(name),
            unauthorized_axioms=graph_res.unauthorized_axioms[name],
            direct_domino_count=graph_res.direct_domino_counts[name],
            total_downstream_count=graph_res.total_downstream_counts[name],
            approval_points=round(rev.approval_points, 2),
            approval_threshold=config.review.approval_threshold,
            approvers={k: round(v, 2) for k, v in rev.approvers.items()},
            dispute_initiator=rev.dispute_initiator,
            dispute_reason=rev.dispute_reason,
            dispute_confirm_points=round(rev.dispute_confirm_points, 2),
            dispute_reject_points=round(rev.dispute_reject_points, 2),
        )

    users = compute_user_rankings(propositions, review_res.user_ledgers, config)

    summary = {
        "total_propositions": len(propositions),
        "machine_counts": {
            status.value: sum(
                1 for p in propositions.values() if p.machine_status == status
            )
            for status in MachineStatus
        },
        "review_counts": {
            status.value: sum(
                1 for p in propositions.values() if p.review_status == status
            )
            for status in ReviewStatus
        },
        "disproved_dependency_warnings": sum(
            1 for p in propositions.values() if p.has_disproved_dependency
        ),
        "total_users": len(users),
    }

    timestamp = generated_at or datetime.now(UTC).isoformat(timespec="seconds")
    return VaultState(
        generated_at=timestamp,
        lean_version=lean_version,
        propositions=propositions,
        edges=graph_res.edges,
        users=users,
        summary=summary,
    )
