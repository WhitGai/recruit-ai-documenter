"""Tests for silver-medalist mining (roadmap #4)."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from recruit_documenter.repository import Repository  # noqa: E402
from recruit_documenter.shortlist import ShortlistStore, ShortlistEntry  # noqa: E402
from recruit_documenter.mining import mine_silver_medalists, mine_from_shortlist  # noqa: E402


def test_mine_ranks_pool_and_respects_floor():
    repo = Repository()
    res = mine_silver_medalists(repo, "J-2001", min_score=50, top_n=10)
    assert res, "should surface candidates"
    scores = [r.score for r in res]
    assert scores == sorted(scores, reverse=True)        # ranked
    assert all(r.score >= 50 for r in res)               # floor honored
    assert all(r.rationale for r in res)                 # every one explainable


def test_mine_excludes_given_ids():
    repo = Repository()
    full = mine_silver_medalists(repo, "J-2001", min_score=0, top_n=99)
    top_id = full[0].candidate_id
    res = mine_silver_medalists(repo, "J-2001", exclude_ids=[top_id], min_score=0, top_n=99)
    assert top_id not in [r.candidate_id for r in res]


def test_mine_from_shortlist_excludes_shortlisted():
    repo = Repository()
    store = ShortlistStore(os.path.join(tempfile.mkdtemp(), "sl.json"))
    sl = store.create("Acme", "J-2001", "Senior Platform Engineer")
    # shortlist the current top candidate
    top = mine_silver_medalists(repo, "J-2001", min_score=0, top_n=1)[0]
    store.add_entry(sl.id, ShortlistEntry(top.candidate_id, top.candidate_name, top.score, top.band, top.rationale))
    mined = mine_from_shortlist(repo, store, sl.id, min_score=0, top_n=99)
    assert top.candidate_id not in [m.candidate_id for m in mined]


def test_top_n_caps_results():
    repo = Repository()
    res = mine_silver_medalists(repo, "J-2001", min_score=0, top_n=2)
    assert len(res) <= 2
