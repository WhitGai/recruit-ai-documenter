"""
Silver-medalist mining (roadmap #4).

Every search leaves strong candidates who weren't picked — "silver medalists."
They're the cheapest pipeline you have: already sourced, already screened, already
interested. This points the existing matcher at the *full* candidate pool for a
new role and surfaces the high scorers who aren't already on its shortlist.

Same rule as everywhere else: the score and the reasoning come from the
deterministic matcher, so every surfaced candidate carries a defensible rationale.
"""

from __future__ import annotations

from typing import Iterable, Optional

from .matcher import rank_candidates_for_job
from .schema import MatchResult


def mine_silver_medalists(
    repo,
    job_order_id: str,
    *,
    exclude_ids: Optional[Iterable[str]] = None,
    min_score: int = 50,
    top_n: int = 10,
) -> list[MatchResult]:
    """Rank the whole candidate pool for a job and return the best fits not excluded.

    Args:
        repo: a Repository / CRMRepository (anything with candidates() + get_job()).
        job_order_id: the role to mine against.
        exclude_ids: candidate ids to skip (e.g. those already shortlisted).
        min_score: floor below which a match isn't worth surfacing.
        top_n: cap on how many to return.
    """
    job = repo.get_job(job_order_id)
    candidates = repo.candidates()
    exclude = {str(x) for x in (exclude_ids or [])}
    ranked = rank_candidates_for_job(candidates, job, top_n=len(candidates) or 1)
    out = [r for r in ranked if r.candidate_id not in exclude and r.score >= min_score]
    return out[:top_n]


def mine_from_shortlist(repo, store, shortlist_id: str, **kwargs) -> list[MatchResult]:
    """Convenience: mine for a shortlist's job, excluding everyone already on it."""
    sl = store.get(shortlist_id)
    already = [e["candidate_id"] for e in sl["entries"]]
    return mine_silver_medalists(repo, sl["job_order_id"], exclude_ids=already, **kwargs)
