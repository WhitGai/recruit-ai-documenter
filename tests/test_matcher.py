"""
Tests for the matcher. The scoring has to be stable and explainable, so these
pin the band logic, the skill-overlap math, and the comp-band edges.
Run: python -m pytest tests/ -q
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from recruit_documenter.matcher import score_match, rank_jobs_for_candidate  # noqa: E402


PERFECT_CAND = {
    "id": "C1", "name": "Perfect",
    "skills": ["python", "aws", "terraform", "kubernetes", "docker"],  # incl. the nice-to-have
    "seniority": "senior", "work_pref": "remote", "desired_comp": 160000,
}
JOB = {
    "id": "J1", "title": "Platform Eng", "required_skills": ["python", "aws", "terraform", "kubernetes"],
    "nice_skills": ["docker"], "seniority": "senior", "work_pref": "remote",
    "comp_min": 150000, "comp_max": 185000,
}


def test_perfect_match_is_strong_and_high():
    r = score_match(PERFECT_CAND, JOB)
    assert r.band == "strong"
    assert r.score >= 90
    assert len(r.components) == 5
    assert r.rationale  # non-empty


def test_missing_required_skills_lowers_score():
    weak = dict(PERFECT_CAND, skills=["python"])  # 1 of 4 required
    r = score_match(weak, JOB)
    assert r.score < score_match(PERFECT_CAND, JOB).score
    req = next(c for c in r.components if c.name == "required_skills")
    assert abs(req.score - 0.25) < 1e-6


def test_comp_outside_band_drags_but_does_not_zero():
    rich = dict(PERFECT_CAND, desired_comp=400000)
    r = score_match(rich, JOB)
    comp = next(c for c in r.components if c.name == "comp")
    assert comp.score < 1.0
    assert r.band in ("strong", "possible")  # one weak factor shouldn't tank a great fit


def test_seniority_mismatch_penalized():
    junior = dict(PERFECT_CAND, seniority="junior")
    r = score_match(junior, JOB)
    sen = next(c for c in r.components if c.name == "seniority")
    assert sen.score < 0.7


def test_ranking_orders_by_score_desc():
    jobs = [JOB, dict(JOB, id="J2", title="Mismatch", required_skills=["salesforce"],
                      nice_skills=[], comp_min=80000, comp_max=90000)]
    ranked = rank_jobs_for_candidate(PERFECT_CAND, jobs)
    assert ranked[0].job_title == "Platform Eng"
    assert ranked[0].score >= ranked[1].score


def test_components_carry_explanations():
    r = score_match(PERFECT_CAND, JOB)
    for c in r.components:
        assert c.detail  # every component explains itself
        assert 0.0 <= c.score <= 1.0
