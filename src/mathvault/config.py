"""Configuration loader for MathVault."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class LeanConfig:
    allowed_axioms: tuple[str, ...] = ("propext", "Classical.choice", "Quot.sound")
    vault_prefix: str = "Vault."
    default_module: str = "Vault"


@dataclass(slots=True)
class KernelsConfig:
    required: tuple[str, ...] = ("lean4", "lean4lean", "nanoda")
    timeout_seconds: int = 600
    lean4_command: tuple[str, ...] = ("lake", "build")
    lean4lean_command: tuple[str, ...] = ("lake", "env", "lean4lean")
    lean4export_command: tuple[str, ...] = ("lake", "env", "lean4export")
    nanoda_command: tuple[str, ...] = ("nanoda",)


@dataclass(slots=True)
class PageRankConfig:
    alpha: float = 0.85
    max_iter: int = 100
    tol: float = 1.0e-6


@dataclass(slots=True)
class ReviewConfig:
    approval_threshold: float = 100.0
    dispute_confirm_threshold: float = 100.0
    dispute_reject_threshold: float = 100.0
    per_reviewer_cap: float = 40.0
    min_reviewer_score_to_dispute: float = 20.0
    base_reviewer_score: float = 10.0


@dataclass(slots=True)
class ScoringConfig:
    approved_hypothesis_bonus: float = 5.0
    accurate_approval_bonus: float = 2.0
    confirmed_dispute_initiator_bonus: float = 15.0
    confirmed_dispute_confirmer_bonus: float = 5.0
    faulty_approval_penalty: float = 25.0
    rejected_dispute_initiator_penalty: float = 15.0
    rejected_dispute_confirmer_penalty: float = 5.0
    min_reviewer_score: float = 0.0


@dataclass(slots=True)
class SecurityConfig:
    allowed_pr_prefixes: tuple[str, ...] = ("Vault/",)
    allowed_pr_files: tuple[str, ...] = ("Vault.lean",)
    bypass_labels: tuple[str, ...] = ("maintainer-infra",)


@dataclass(slots=True)
class MathVaultConfig:
    lean: LeanConfig = field(default_factory=LeanConfig)
    kernels: KernelsConfig = field(default_factory=KernelsConfig)
    pagerank: PageRankConfig = field(default_factory=PageRankConfig)
    review: ReviewConfig = field(default_factory=ReviewConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)


def _as_tuple(value: Any, default: tuple[str, ...]) -> tuple[str, ...]:
    if value is None:
        return default
    return tuple(str(item) for item in value)


def load_config(path: Path | str | None = None) -> MathVaultConfig:
    """Load MathVaultConfig from a YAML file, falling back to defaults if omitted."""
    if path is None:
        return MathVaultConfig()
    cfg_path = Path(path)
    if not cfg_path.exists():
        return MathVaultConfig()
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    lean_raw = raw.get("lean", {})
    kernels_raw = raw.get("kernels", {})
    pr_raw = raw.get("pagerank", {})
    rev_raw = raw.get("review", {})
    score_raw = raw.get("scoring", {})
    sec_raw = raw.get("security", {})

    return MathVaultConfig(
        lean=LeanConfig(
            allowed_axioms=_as_tuple(
                lean_raw.get("allowed_axioms"),
                LeanConfig.allowed_axioms,
            ),
            vault_prefix=str(lean_raw.get("vault_prefix", LeanConfig.vault_prefix)),
            default_module=str(lean_raw.get("default_module", LeanConfig.default_module)),
        ),
        kernels=KernelsConfig(
            required=_as_tuple(kernels_raw.get("required"), KernelsConfig.required),
            timeout_seconds=int(
                kernels_raw.get("timeout_seconds", KernelsConfig.timeout_seconds)
            ),
            lean4_command=_as_tuple(
                kernels_raw.get("lean4_command"),
                KernelsConfig.lean4_command,
            ),
            lean4lean_command=_as_tuple(
                kernels_raw.get("lean4lean_command"),
                KernelsConfig.lean4lean_command,
            ),
            lean4export_command=_as_tuple(
                kernels_raw.get("lean4export_command"),
                KernelsConfig.lean4export_command,
            ),
            nanoda_command=_as_tuple(
                kernels_raw.get("nanoda_command"),
                KernelsConfig.nanoda_command,
            ),
        ),
        pagerank=PageRankConfig(
            alpha=float(pr_raw.get("alpha", PageRankConfig.alpha)),
            max_iter=int(pr_raw.get("max_iter", PageRankConfig.max_iter)),
            tol=float(pr_raw.get("tol", PageRankConfig.tol)),
        ),
        review=ReviewConfig(
            approval_threshold=float(
                rev_raw.get("approval_threshold", ReviewConfig.approval_threshold)
            ),
            dispute_confirm_threshold=float(
                rev_raw.get(
                    "dispute_confirm_threshold",
                    ReviewConfig.dispute_confirm_threshold,
                )
            ),
            dispute_reject_threshold=float(
                rev_raw.get(
                    "dispute_reject_threshold",
                    ReviewConfig.dispute_reject_threshold,
                )
            ),
            per_reviewer_cap=float(
                rev_raw.get("per_reviewer_cap", ReviewConfig.per_reviewer_cap)
            ),
            min_reviewer_score_to_dispute=float(
                rev_raw.get(
                    "min_reviewer_score_to_dispute",
                    ReviewConfig.min_reviewer_score_to_dispute,
                )
            ),
            base_reviewer_score=float(
                rev_raw.get("base_reviewer_score", ReviewConfig.base_reviewer_score)
            ),
        ),
        scoring=ScoringConfig(
            approved_hypothesis_bonus=float(
                score_raw.get(
                    "approved_hypothesis_bonus",
                    ScoringConfig.approved_hypothesis_bonus,
                )
            ),
            accurate_approval_bonus=float(
                score_raw.get(
                    "accurate_approval_bonus",
                    ScoringConfig.accurate_approval_bonus,
                )
            ),
            confirmed_dispute_initiator_bonus=float(
                score_raw.get(
                    "confirmed_dispute_initiator_bonus",
                    ScoringConfig.confirmed_dispute_initiator_bonus,
                )
            ),
            confirmed_dispute_confirmer_bonus=float(
                score_raw.get(
                    "confirmed_dispute_confirmer_bonus",
                    ScoringConfig.confirmed_dispute_confirmer_bonus,
                )
            ),
            faulty_approval_penalty=float(
                score_raw.get(
                    "faulty_approval_penalty",
                    ScoringConfig.faulty_approval_penalty,
                )
            ),
            rejected_dispute_initiator_penalty=float(
                score_raw.get(
                    "rejected_dispute_initiator_penalty",
                    ScoringConfig.rejected_dispute_initiator_penalty,
                )
            ),
            rejected_dispute_confirmer_penalty=float(
                score_raw.get(
                    "rejected_dispute_confirmer_penalty",
                    ScoringConfig.rejected_dispute_confirmer_penalty,
                )
            ),
            min_reviewer_score=float(
                score_raw.get("min_reviewer_score", ScoringConfig.min_reviewer_score)
            ),
        ),
        security=SecurityConfig(
            allowed_pr_prefixes=_as_tuple(
                sec_raw.get("allowed_pr_prefixes"),
                SecurityConfig.allowed_pr_prefixes,
            ),
            allowed_pr_files=_as_tuple(
                sec_raw.get("allowed_pr_files"),
                SecurityConfig.allowed_pr_files,
            ),
            bypass_labels=_as_tuple(
                sec_raw.get("bypass_labels"),
                SecurityConfig.bypass_labels,
            ),
        ),
    )
