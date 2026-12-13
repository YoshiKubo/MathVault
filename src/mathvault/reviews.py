"""Weighted external review parser and chronological consensus engine."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from mathvault.config import MathVaultConfig
from mathvault.models import (
    DisputeState,
    MachineStatus,
    ReviewAction,
    ReviewEvent,
    ReviewStatus,
)

_COMMAND_RE = re.compile(
    r"^\s*/(approve|dispute|confirm-dispute|reject-dispute)(?:\s+(.*))?$",
    re.IGNORECASE,
)


@dataclass(slots=True)
class ExternalReviewerProfile:
    username: str
    external_boost: float = 0.0
    credentials: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PropositionReviewSummary:
    review_status: ReviewStatus = ReviewStatus.UNREVIEWED
    dispute_state: DisputeState = DisputeState.NONE
    approval_points: float = 0.0
    approvers: dict[str, float] = field(default_factory=dict)
    dispute_initiator: str | None = None
    dispute_reason: str = ""
    dispute_confirm_points: float = 0.0
    dispute_reject_points: float = 0.0
    confirmers: dict[str, float] = field(default_factory=dict)
    rejecters: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class UserReviewerLedger:
    username: str
    base_score: float
    external_boost: float
    community_delta: float = 0.0
    penalties: float = 0.0
    credentials: list[str] = field(default_factory=list)

    def current_score(self, min_score: float) -> float:
        return max(
            min_score,
            self.base_score + self.external_boost + self.community_delta - self.penalties,
        )


@dataclass(slots=True)
class ReviewEvaluationResult:
    proposition_reviews: dict[str, PropositionReviewSummary]
    user_ledgers: dict[str, UserReviewerLedger]


def parse_review_commands(
    text: str,
    actor: str,
    timestamp: str,
    source: str,
    default_proposition: str | None = None,
    event_id_prefix: str = "cmd",
) -> list[ReviewEvent]:
    """Parse `/approve`, `/dispute`, `/confirm-dispute`, `/reject-dispute` lines."""
    events: list[ReviewEvent] = []
    for idx, line in enumerate(text.splitlines()):
        match = _COMMAND_RE.match(line)
        if not match:
            continue
        cmd = match.group(1).lower()
        rest = (match.group(2) or "").strip()

        action_map = {
            "approve": ReviewAction.APPROVE,
            "dispute": ReviewAction.DISPUTE,
            "confirm-dispute": ReviewAction.CONFIRM_DISPUTE,
            "reject-dispute": ReviewAction.REJECT_DISPUTE,
        }
        action = action_map[cmd]

        proposition = ""
        reason = ""
        if rest:
            parts = rest.split(None, 1)
            if parts[0].startswith("Vault.") or default_proposition is None:
                proposition = parts[0]
                reason = parts[1].strip() if len(parts) > 1 else ""
            else:
                proposition = default_proposition
                reason = rest
        elif default_proposition:
            proposition = default_proposition

        if not proposition:
            continue

        digest = hashlib.sha256(
            f"{event_id_prefix}:{idx}:{actor}:{timestamp}:{action.value}:{proposition}".encode()
        ).hexdigest()[:12]
        events.append(
            ReviewEvent(
                event_id=f"{event_id_prefix}-{digest}",
                timestamp=timestamp,
                actor=actor,
                proposition=proposition,
                action=action,
                reason=reason,
                source=source,
            )
        )
    return events


def evaluate_reviews(
    proposition_names: list[str],
    machine_statuses: dict[str, MachineStatus],
    authors: dict[str, str],
    events: list[ReviewEvent],
    external_profiles: dict[str, ExternalReviewerProfile],
    config: MathVaultConfig,
) -> ReviewEvaluationResult:
    """Replay review events chronologically to compute 2nd-axis status & Reviewer scores."""
    min_score = config.scoring.min_reviewer_score
    base_score = config.review.base_reviewer_score
    cap = config.review.per_reviewer_cap

    ledgers: dict[str, UserReviewerLedger] = {}

    def get_ledger(username: str) -> UserReviewerLedger:
        if username not in ledgers:
            prof = external_profiles.get(username)
            ledgers[username] = UserReviewerLedger(
                username=username,
                base_score=base_score,
                external_boost=prof.external_boost if prof else 0.0,
                credentials=list(prof.credentials) if prof else [],
            )
        return ledgers[username]

    # Seed known external reviewers and proposition authors
    for username in external_profiles:
        get_ledger(username)
    for author in authors.values():
        if author and author != "unknown":
            get_ledger(author)

    summaries: dict[str, PropositionReviewSummary] = {
        name: PropositionReviewSummary() for name in proposition_names
    }

    ordered_events = sorted(events, key=lambda e: (e.timestamp, e.event_id))

    for ev in ordered_events:
        if ev.proposition not in summaries:
            continue
        summary = summaries[ev.proposition]
        actor = ev.actor
        actor_ledger = get_ledger(actor)
        actor_score = actor_ledger.current_score(min_score)
        vote_weight = min(actor_score, cap)
        prop_author = authors.get(ev.proposition, "")

        if ev.action == ReviewAction.APPROVE:
            if actor == prop_author or vote_weight <= 0:
                continue
            summary.approvers[actor] = vote_weight
            summary.approval_points = sum(summary.approvers.values())
            if (
                summary.dispute_state in (DisputeState.NONE, DisputeState.REJECTED)
                and summary.approval_points >= config.review.approval_threshold
            ):
                summary.review_status = ReviewStatus.APPROVED

        elif ev.action == ReviewAction.DISPUTE:
            if actor_score < config.review.min_reviewer_score_to_dispute:
                continue
            if not ev.reason.strip():
                continue
            if summary.dispute_state in (DisputeState.OPEN, DisputeState.CONFIRMED):
                continue
            summary.review_status = ReviewStatus.DISPUTED
            summary.dispute_state = DisputeState.OPEN
            summary.dispute_initiator = actor
            summary.dispute_reason = ev.reason.strip()
            summary.confirmers = {}
            summary.rejecters = {}
            summary.dispute_confirm_points = 0.0
            summary.dispute_reject_points = 0.0

        elif ev.action == ReviewAction.CONFIRM_DISPUTE:
            if summary.dispute_state != DisputeState.OPEN:
                continue
            if actor == summary.dispute_initiator or vote_weight <= 0:
                continue
            summary.confirmers[actor] = vote_weight
            summary.dispute_confirm_points = sum(summary.confirmers.values())
            if summary.dispute_confirm_points >= config.review.dispute_confirm_threshold:
                summary.dispute_state = DisputeState.CONFIRMED
                summary.review_status = ReviewStatus.DISPUTED
                # Penalize faulty approvers
                for approver in summary.approvers:
                    get_ledger(approver).penalties += config.scoring.faulty_approval_penalty
                # Reward initiator and confirmers
                if summary.dispute_initiator:
                    get_ledger(summary.dispute_initiator).community_delta += (
                        config.scoring.confirmed_dispute_initiator_bonus
                    )
                for confirmer in summary.confirmers:
                    get_ledger(confirmer).community_delta += (
                        config.scoring.confirmed_dispute_confirmer_bonus
                    )

        elif ev.action == ReviewAction.REJECT_DISPUTE:
            if summary.dispute_state != DisputeState.OPEN:
                continue
            if actor == prop_author or actor == summary.dispute_initiator or vote_weight <= 0:
                continue
            summary.rejecters[actor] = vote_weight
            summary.dispute_reject_points = sum(summary.rejecters.values())
            if summary.dispute_reject_points >= config.review.dispute_reject_threshold:
                summary.dispute_state = DisputeState.REJECTED
                if summary.approval_points >= config.review.approval_threshold:
                    summary.review_status = ReviewStatus.APPROVED
                else:
                    summary.review_status = ReviewStatus.UNREVIEWED
                # Penalize initiator and any confirmers of the rejected dispute
                if summary.dispute_initiator:
                    get_ledger(summary.dispute_initiator).penalties += (
                        config.scoring.rejected_dispute_initiator_penalty
                    )
                for confirmer in summary.confirmers:
                    get_ledger(confirmer).penalties += (
                        config.scoring.rejected_dispute_confirmer_penalty
                    )

    # End-of-replay accuracy & formulation bonuses
    for name, summary in summaries.items():
        if summary.review_status == ReviewStatus.APPROVED:
            if machine_statuses.get(name) == MachineStatus.HYPOTHESIS:
                author = authors.get(name, "")
                if author and author != "unknown":
                    get_ledger(author).community_delta += (
                        config.scoring.approved_hypothesis_bonus
                    )
            for approver in summary.approvers:
                get_ledger(approver).community_delta += (
                    config.scoring.accurate_approval_bonus
                )

    return ReviewEvaluationResult(
        proposition_reviews=summaries,
        user_ledgers=ledgers,
    )
