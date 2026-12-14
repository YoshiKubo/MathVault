"""Configuration loader for MathVault."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, TypeVar

import yaml

T = TypeVar("T")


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


def _from_mapping(cls: type[T], data: dict[str, Any] | None) -> T:
    """Instantiate a dataclass from a YAML dict, coercing types against its defaults."""
    defaults = cls()
    if not data:
        return defaults
    kwargs: dict[str, Any] = {}
    for f in fields(cls):  # type: ignore[arg-type]
        if f.name not in data or data[f.name] is None:
            continue
        default = getattr(defaults, f.name)
        val = data[f.name]
        if isinstance(default, tuple):
            kwargs[f.name] = tuple(str(x) for x in val)
        elif isinstance(default, float):
            kwargs[f.name] = float(val)
        elif isinstance(default, int):
            kwargs[f.name] = int(val)
        else:
            kwargs[f.name] = str(val)
    return cls(**kwargs)


def load_config(path: Path | str | None = None) -> MathVaultConfig:
    """Load MathVaultConfig from a YAML file, falling back to defaults if omitted."""
    if path is None or not Path(path).exists():
        return MathVaultConfig()
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return MathVaultConfig(
        lean=_from_mapping(LeanConfig, raw.get("lean")),
        kernels=_from_mapping(KernelsConfig, raw.get("kernels")),
        pagerank=_from_mapping(PageRankConfig, raw.get("pagerank")),
        review=_from_mapping(ReviewConfig, raw.get("review")),
        scoring=_from_mapping(ScoringConfig, raw.get("scoring")),
        security=_from_mapping(SecurityConfig, raw.get("security")),
    )
