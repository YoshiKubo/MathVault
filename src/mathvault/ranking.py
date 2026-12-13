"""2-axis user ranking computation (Solver Rank & Reviewer Rank)."""

from __future__ import annotations

from mathvault.config import MathVaultConfig
from mathvault.models import MachineStatus, PropositionState, UserRank
from mathvault.reviews import UserReviewerLedger


def compute_user_rankings(
    propositions: dict[str, PropositionState],
    ledgers: dict[str, UserReviewerLedger],
    config: MathVaultConfig,
) -> dict[str, UserRank]:
    """Compute Solver and Reviewer rankings for all participating users."""
    min_score = config.scoring.min_reviewer_score
    users: dict[str, UserRank] = {}

    def ensure_user(username: str) -> UserRank:
        if username not in users:
            ledger = ledgers.get(username)
            if ledger is not None:
                users[username] = UserRank(
                    username=username,
                    reviewer_score=round(ledger.current_score(min_score), 4),
                    base_score=ledger.base_score,
                    external_boost=ledger.external_boost,
                    community_delta=round(ledger.community_delta, 4),
                    penalties=round(ledger.penalties, 4),
                    credentials=list(ledger.credentials),
                )
            else:
                users[username] = UserRank(
                    username=username,
                    reviewer_score=config.review.base_reviewer_score,
                    base_score=config.review.base_reviewer_score,
                )
        return users[username]

    for username in ledgers:
        ensure_user(username)

    for prop in propositions.values():
        if prop.author and prop.author != "unknown":
            ensure_user(prop.author)
        if prop.solver and prop.solver != "unknown":
            ensure_user(prop.solver)
        if prop.machine_status == MachineStatus.VERIFIED:
            solver = prop.solver or prop.author
            if solver and solver != "unknown":
                u = ensure_user(solver)
                u.solver_score += prop.pagerank
                u.verified_count += 1
                u.verified_propositions.append(prop.name)

    for u in users.values():
        u.solver_score = round(u.solver_score, 6)
        u.verified_propositions.sort()

    return users


def sorted_solver_leaderboard(users: dict[str, UserRank]) -> list[UserRank]:
    return sorted(
        [u for u in users.values() if u.verified_count > 0 or u.solver_score > 0],
        key=lambda u: (-u.solver_score, -u.verified_count, u.username),
    )


def sorted_reviewer_leaderboard(users: dict[str, UserRank]) -> list[UserRank]:
    return sorted(
        users.values(),
        key=lambda u: (-u.reviewer_score, -u.external_boost, u.username),
    )
