"""Domain models for MathVault."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class MachineStatus(StrEnum):
    HYPOTHESIS = "Hypothesis"
    CONDITIONAL = "Conditional"
    VERIFIED = "Verified"
    DISPROVED = "Disproved"


class ReviewStatus(StrEnum):
    UNREVIEWED = "Unreviewed"
    APPROVED = "Approved"
    DISPUTED = "Disputed"


class DisputeState(StrEnum):
    NONE = "none"
    OPEN = "open"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class ReviewAction(StrEnum):
    APPROVE = "approve"
    DISPUTE = "dispute"
    CONFIRM_DISPUTE = "confirm_dispute"
    REJECT_DISPUTE = "reject_dispute"


@dataclass(slots=True)
class ExtractedProposition:
    name: str
    module: str
    type_pretty: str
    dependencies: list[str] = field(default_factory=list)
    axioms: list[str] = field(default_factory=list)
    has_direct_sorry: bool = False
    disproof_of: str | None = None
    disproof_type_valid: bool | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExtractedProposition:
        return cls(
            name=str(data["name"]),
            module=str(data.get("module", "")),
            type_pretty=str(data.get("type_pretty", "")),
            dependencies=[str(d) for d in data.get("dependencies", [])],
            axioms=[str(a) for a in data.get("axioms", [])],
            has_direct_sorry=bool(data.get("has_direct_sorry", False)),
            disproof_of=data.get("disproof_of"),
            disproof_type_valid=data.get("disproof_type_valid"),
        )


@dataclass(slots=True)
class ReviewEvent:
    event_id: str
    timestamp: str
    actor: str
    proposition: str
    action: ReviewAction
    reason: str = ""
    source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "actor": self.actor,
            "proposition": self.proposition,
            "action": self.action.value,
            "reason": self.reason,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReviewEvent:
        return cls(
            event_id=str(data["event_id"]),
            timestamp=str(data["timestamp"]),
            actor=str(data["actor"]),
            proposition=str(data["proposition"]),
            action=ReviewAction(str(data["action"])),
            reason=str(data.get("reason", "")),
            source=str(data.get("source", "")),
        )


@dataclass(slots=True)
class PropositionState:
    name: str
    module: str
    type_pretty: str
    author: str
    solver: str | None
    machine_status: MachineStatus
    review_status: ReviewStatus
    dispute_state: DisputeState = DisputeState.NONE
    pagerank: float = 0.0
    dependencies: list[str] = field(default_factory=list)
    dependents: list[str] = field(default_factory=list)
    unresolved_hypotheses: list[str] = field(default_factory=list)
    has_disproved_dependency: bool = False
    disproved_dependencies: list[str] = field(default_factory=list)
    disproof_of: str | None = None
    disproved_by: str | None = None
    unauthorized_axioms: list[str] = field(default_factory=list)
    direct_domino_count: int = 0
    total_downstream_count: int = 0
    approval_points: float = 0.0
    approval_threshold: float = 100.0
    approvers: dict[str, float] = field(default_factory=dict)
    dispute_initiator: str | None = None
    dispute_reason: str = ""
    dispute_confirm_points: float = 0.0
    dispute_reject_points: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["machine_status"] = self.machine_status.value
        d["review_status"] = self.review_status.value
        d["dispute_state"] = self.dispute_state.value
        return d


@dataclass(slots=True)
class UserRank:
    username: str
    solver_score: float = 0.0
    verified_count: int = 0
    verified_propositions: list[str] = field(default_factory=list)
    reviewer_score: float = 0.0
    base_score: float = 0.0
    external_boost: float = 0.0
    community_delta: float = 0.0
    penalties: float = 0.0
    credentials: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class VaultState:
    generated_at: str
    lean_version: str
    propositions: dict[str, PropositionState]
    edges: list[tuple[str, str]]
    users: dict[str, UserRank]
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "lean_version": self.lean_version,
            "summary": self.summary,
            "propositions": {k: v.to_dict() for k, v in self.propositions.items()},
            "edges": [list(e) for e in self.edges],
            "users": {k: v.to_dict() for k, v in self.users.items()},
        }
