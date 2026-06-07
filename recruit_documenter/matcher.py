"""
Candidate <-> job order matcher.

Deterministic and explainable on purpose. A recruiter will not act on a score
they cannot interrogate, and a hiring manager will not trust a black box. So
every match carries its component scores and a plain-language rationale, and the
math is simple enough to defend in a room.

This is the kind of logic an LLM should orchestrate, not compute. The model is
great at reading a transcript and extracting that a candidate wants remote work
and knows Terraform; it should not be the thing deciding a 73 vs a 68. That
belongs in tested code.
"""

from __future__ import annotations

from .schema import MatchResult, MatchComponent

# Component weights. Tuned for a generic tech/staffing desk; a real deployment
# would expose these per client.
WEIGHTS = {
    "required_skills": 0.45,
    "nice_skills": 0.15,
    "seniority": 0.20,
    "work_pref": 0.10,
    "comp": 0.10,
}

SENIORITY_RANK = {"junior": 1, "mid": 2, "senior": 3, "lead": 4, "principal": 5, "director": 6}
BAND_THRESHOLDS = [(75, "strong"), (50, "possible"), (0, "weak")]


def _norm_skills(skills) -> set[str]:
    return {s.strip().lower() for s in (skills or []) if s and s.strip()}


def _skill_component(candidate, job) -> tuple[MatchComponent, MatchComponent]:
    cand = _norm_skills(candidate.get("skills"))
    req = _norm_skills(job.get("required_skills"))
    nice = _norm_skills(job.get("nice_skills"))

    req_hit = len(cand & req) / len(req) if req else 1.0
    matched = sorted(cand & req)
    missing = sorted(req - cand)
    req_detail = (
        f"{len(cand & req)}/{len(req)} required skills"
        + (f"; has {', '.join(matched)}" if matched else "")
        + (f"; missing {', '.join(missing)}" if missing else "")
    ) if req else "no required skills specified"

    nice_hit = len(cand & nice) / len(nice) if nice else 0.0
    nice_detail = (
        f"{len(cand & nice)}/{len(nice)} nice-to-haves" if nice else "none listed"
    )
    return (
        MatchComponent(name="required_skills", score=round(req_hit, 3),
                       weight=WEIGHTS["required_skills"], detail=req_detail),
        MatchComponent(name="nice_skills", score=round(nice_hit, 3),
                       weight=WEIGHTS["nice_skills"], detail=nice_detail),
    )


def _seniority_component(candidate, job) -> MatchComponent:
    c = SENIORITY_RANK.get(str(candidate.get("seniority", "")).lower())
    j = SENIORITY_RANK.get(str(job.get("seniority", "")).lower())
    if c is None or j is None:
        return MatchComponent(name="seniority", score=0.5, weight=WEIGHTS["seniority"],
                              detail="seniority not specified on one side")
    gap = abs(c - j)
    score = {0: 1.0, 1: 0.7}.get(gap, 0.3)
    rel = "exact" if gap == 0 else ("adjacent" if gap == 1 else "mismatch")
    return MatchComponent(name="seniority", score=score, weight=WEIGHTS["seniority"],
                          detail=f"{candidate.get('seniority','?')} vs {job.get('seniority','?')} ({rel})")


def _work_pref_component(candidate, job) -> MatchComponent:
    c = str(candidate.get("work_pref", "")).lower()
    j = str(job.get("work_pref", "")).lower()
    if not c or not j:
        return MatchComponent(name="work_pref", score=0.5, weight=WEIGHTS["work_pref"],
                              detail="work preference not specified")
    if c == j or "any" in (c, j) or (c == "remote" and j == "hybrid"):
        score, rel = (1.0, "compatible") if c == j or "any" in (c, j) else (0.7, "workable")
    else:
        score, rel = 0.2, "conflict"
    return MatchComponent(name="work_pref", score=score, weight=WEIGHTS["work_pref"],
                          detail=f"{c or '?'} vs {j or '?'} ({rel})")


def _comp_component(candidate, job) -> MatchComponent:
    want = candidate.get("desired_comp")
    lo, hi = (job.get("comp_min"), job.get("comp_max"))
    if not want or lo is None or hi is None:
        return MatchComponent(name="comp", score=0.5, weight=WEIGHTS["comp"],
                              detail="comp not fully specified")
    if lo <= want <= hi:
        return MatchComponent(name="comp", score=1.0, weight=WEIGHTS["comp"],
                              detail=f"desired {want:,} within band {lo:,}-{hi:,}")
    over = want > hi
    drift = (want - hi) / hi if over else (lo - want) / lo
    score = max(0.0, 1.0 - drift * 2)
    return MatchComponent(name="comp", score=round(score, 3), weight=WEIGHTS["comp"],
                          detail=f"desired {want:,} {'above' if over else 'below'} band {lo:,}-{hi:,}")


def score_match(candidate: dict, job: dict) -> MatchResult:
    """Score one candidate against one job order, with full component breakdown."""
    req_c, nice_c = _skill_component(candidate, job)
    components = [req_c, nice_c, _seniority_component(candidate, job),
                  _work_pref_component(candidate, job), _comp_component(candidate, job)]

    total = sum(c.score * c.weight for c in components)
    score100 = round(total * 100)
    band = next(label for cut, label in BAND_THRESHOLDS if score100 >= cut)

    top = max(components, key=lambda c: c.score * c.weight)
    drag = min((c for c in components if c.name != top.name), key=lambda c: c.score, default=top)
    rationale = (
        f"{candidate.get('name','Candidate')} scores {score100} ({band}) for "
        f"{job.get('title','this role')}. Strongest factor: {top.name} ({top.detail}). "
        f"Biggest drag: {drag.name} ({drag.detail})."
    )

    return MatchResult(
        candidate_id=str(candidate.get("id", "")),
        job_order_id=str(job.get("id", "")),
        candidate_name=candidate.get("name", "Candidate"),
        job_title=job.get("title", "Role"),
        score=score100,
        band=band,
        components=components,
        rationale=rationale,
    )


def rank_candidates_for_job(candidates: list[dict], job: dict, top_n: int = 5) -> list[MatchResult]:
    results = [score_match(c, job) for c in candidates]
    results.sort(key=lambda r: r.score, reverse=True)
    return results[:top_n]


def rank_jobs_for_candidate(candidate: dict, jobs: list[dict], top_n: int = 5) -> list[MatchResult]:
    results = [score_match(candidate, j) for j in jobs]
    results.sort(key=lambda r: r.score, reverse=True)
    return results[:top_n]
