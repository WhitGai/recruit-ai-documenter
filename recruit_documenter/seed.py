"""
Seed a demo shortlist so the live hub works on a fresh clone.

Builds one realistic slate (Acme Robotics · Senior Platform Engineer) from the
sample data and the real matcher, with the top candidate pre-selected — the same
state the static hub snapshot shows. Idempotent: does nothing if a shortlist
already exists. Called automatically by the API server, or run directly:

    python -m recruit_documenter.seed
"""

from __future__ import annotations

import os

from .repository import get_repository
from .shortlist import ShortlistStore, ShortlistEntry
from .matcher import rank_candidates_for_job

DEMO_JOB = os.environ.get("RECRUIT_DEMO_JOB", "J-2001")
DEMO_CLIENT = os.environ.get("RECRUIT_DEMO_CLIENT", "Acme Robotics")


def seed_demo(store: ShortlistStore, repo=None, top_n: int = 6) -> str | None:
    """Create the demo shortlist if the store is empty. Returns its id or None."""
    if store.list_all():
        return None
    repo = repo or get_repository()
    job = repo.get_job(DEMO_JOB)
    sl = store.create(client_name=DEMO_CLIENT, job_order_id=DEMO_JOB, job_title=job["title"])
    ranked = rank_candidates_for_job(repo.candidates(), job, top_n=top_n)
    for r in ranked:
        store.add_entry(sl.id, ShortlistEntry(
            candidate_id=r.candidate_id, candidate_name=r.candidate_name,
            score=r.score, band=r.band, rationale=r.rationale))
    if ranked:
        store.set_status(sl.id, ranked[0].candidate_id, "selected",
                         note="Client wants to interview first.")
    return sl.id


def main() -> None:
    store = ShortlistStore(os.environ.get("RECRUIT_SHORTLIST_STORE", "shortlists.json"))
    sid = seed_demo(store)
    print(f"seeded demo shortlist {sid}" if sid else "store already has shortlists; nothing to do")


if __name__ == "__main__":
    main()
