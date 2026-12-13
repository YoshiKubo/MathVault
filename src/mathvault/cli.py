"""Command-line interface for MathVault."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from mathvault.aggregator import aggregate_vault
from mathvault.boards import write_outputs
from mathvault.config import load_config
from mathvault.github_sync import check_pr_paths, sync_github_reviews
from mathvault.kernels import run_all_kernels
from mathvault.models import (
    DisputeState,
    MachineStatus,
    PropositionState,
    ReviewStatus,
    UserRank,
    VaultState,
)


def _load_state_json(path: Path) -> VaultState:
    raw = json.loads(path.read_text(encoding="utf-8"))
    props: dict[str, PropositionState] = {}
    for name, p in raw.get("propositions", {}).items():
        props[name] = PropositionState(
            name=p["name"],
            module=p.get("module", ""),
            type_pretty=p.get("type_pretty", ""),
            author=p.get("author", "unknown"),
            solver=p.get("solver"),
            machine_status=MachineStatus(p["machine_status"]),
            review_status=ReviewStatus(p["review_status"]),
            dispute_state=DisputeState(p.get("dispute_state", "none")),
            pagerank=float(p.get("pagerank", 0.0)),
            dependencies=list(p.get("dependencies", [])),
            dependents=list(p.get("dependents", [])),
            unresolved_hypotheses=list(p.get("unresolved_hypotheses", [])),
            has_disproved_dependency=bool(p.get("has_disproved_dependency", False)),
            disproved_dependencies=list(p.get("disproved_dependencies", [])),
            disproof_of=p.get("disproof_of"),
            disproved_by=p.get("disproved_by"),
            unauthorized_axioms=list(p.get("unauthorized_axioms", [])),
            direct_domino_count=int(p.get("direct_domino_count", 0)),
            total_downstream_count=int(p.get("total_downstream_count", 0)),
            approval_points=float(p.get("approval_points", 0.0)),
            approval_threshold=float(p.get("approval_threshold", 100.0)),
            approvers={k: float(v) for k, v in p.get("approvers", {}).items()},
            dispute_initiator=p.get("dispute_initiator"),
            dispute_reason=p.get("dispute_reason", ""),
            dispute_confirm_points=float(p.get("dispute_confirm_points", 0.0)),
            dispute_reject_points=float(p.get("dispute_reject_points", 0.0)),
        )
    users: dict[str, UserRank] = {}
    for uname, u in raw.get("users", {}).items():
        users[uname] = UserRank(
            username=u["username"],
            solver_score=float(u.get("solver_score", 0.0)),
            verified_count=int(u.get("verified_count", 0)),
            verified_propositions=list(u.get("verified_propositions", [])),
            reviewer_score=float(u.get("reviewer_score", 0.0)),
            base_score=float(u.get("base_score", 0.0)),
            external_boost=float(u.get("external_boost", 0.0)),
            community_delta=float(u.get("community_delta", 0.0)),
            penalties=float(u.get("penalties", 0.0)),
            credentials=list(u.get("credentials", [])),
        )
    return VaultState(
        generated_at=raw.get("generated_at", ""),
        lean_version=raw.get("lean_version", "unknown"),
        propositions=props,
        edges=[(e[0], e[1]) for e in raw.get("edges", [])],
        users=users,
        summary=raw.get("summary", {}),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mathvault", description="MathVault CLI")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/mathvault.yaml"),
        help="Path to mathvault.yaml",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_verify = sub.add_parser("verify", help="Run multi-kernel verification & axiom audit")
    p_verify.add_argument("--modules", nargs="*", default=None)
    p_verify.add_argument("--output", type=Path, default=Path("data/extracted_graph.json"))
    p_verify.add_argument("--no-extract", action="store_true")

    p_agg = sub.add_parser("aggregate", help="Compute PageRank, statuses, and rankings")
    p_agg.add_argument("--extracted", type=Path, default=Path("data/extracted_graph.json"))
    p_agg.add_argument("--reviews", type=Path, default=Path("data/reviews.jsonl"))
    p_agg.add_argument("--reviewers", type=Path, default=Path("data/reviewers.yaml"))
    p_agg.add_argument("--attributions", type=Path, default=Path("data/attributions.yaml"))
    p_agg.add_argument("--output", type=Path, default=Path("data/state.json"))

    p_render = sub.add_parser("render", help="Render BOARDS.md and docs/state.json")
    p_render.add_argument("--state", type=Path, default=Path("data/state.json"))
    p_render.add_argument("--markdown", type=Path, default=Path("BOARDS.md"))
    p_render.add_argument("--docs", type=Path, default=Path("docs"))

    p_sync = sub.add_parser("sync-github", help="Sync PR reviews & comments from GitHub")
    p_sync.add_argument("--repo", required=True, help="owner/repo")
    p_sync.add_argument("--reviews", type=Path, default=Path("data/reviews.jsonl"))

    p_check = sub.add_parser("check-pr-paths", help="Check changed files against PR policy")
    p_check.add_argument("--files", nargs="*", default=[])
    p_check.add_argument("--labels", nargs="*", default=[])

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(args.config)

    if args.command == "verify":
        report = run_all_kernels(
            config=config,
            modules=args.modules,
            extracted_output=args.output,
            run_extract=not args.no_extract,
        )
        for res in report.results:
            status = "PASS" if res.passed else "FAIL"
            print(f"[{status}] {res.name} ({res.duration_seconds:.2f}s): {res.message}")
        for err in report.audit_errors:
            print(f"[AUDIT ERROR] {err}", file=sys.stderr)
        return 0 if report.passed else 1

    if args.command == "aggregate":
        state = aggregate_vault(
            extracted_path=args.extracted,
            reviews_path=args.reviews,
            reviewers_path=args.reviewers,
            attributions_path=args.attributions,
            config=config,
        )
        write_outputs(state, state_path=args.output)
        print(
            f"Aggregated {state.summary['total_propositions']} propositions "
            f"and {state.summary['total_users']} users -> {args.output}"
        )
        return 0

    if args.command == "render":
        state = _load_state_json(args.state)
        write_outputs(state, markdown_path=args.markdown, docs_dir=args.docs)
        print(f"Rendered {args.markdown} and {args.docs / 'state.json'}")
        return 0

    if args.command == "sync-github":
        token = os.environ.get("GITHUB_TOKEN")
        added = sync_github_reviews(
            repo=args.repo,
            token=token,
            reviews_path=args.reviews,
        )
        print(f"Synced {added} new review event(s) into {args.reviews}")
        return 0

    if args.command == "check-pr-paths":
        ok, disallowed = check_pr_paths(
            changed_files=args.files,
            security=config.security,
            pr_labels=args.labels,
        )
        if not ok:
            print(
                "Disallowed paths modified in contributor PR: " + ", ".join(disallowed),
                file=sys.stderr,
            )
            return 1
        print("All modified paths comply with contributor PR policy.")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
