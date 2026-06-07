"""
recruit_ops_mcp — the operating surface.

This is the spine of the system. It exposes the documenter, the matcher, and the
shortlist/hub as MCP tools, so the whole workflow is drivable from Claude in
plain language:

    "Intake just came in on Slack: senior platform engineer, remote, must know
     AWS and Terraform, budget 180. Document it, then build me a shortlist for
     Acme and put the top three on it."

Claude calls: recruit_ingest_intake -> recruit_create_shortlist (auto_populate)
-> returns the slate, with each candidate's score and rationale. The same tools
back the Slack/Teams bots and the visual hub — one brain, many front doors.

Run locally:   python mcp_server.py
Inspect:       npx @modelcontextprotocol/inspector python mcp_server.py
"""

from __future__ import annotations

import json
import os
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field
from mcp.server.fastmcp import FastMCP

from recruit_documenter.documenter import document
from recruit_documenter.mining import mine_silver_medalists
from recruit_documenter.feedback import record_decision
from recruit_documenter.schema import NoteType
from recruit_documenter.matcher import (
    score_match, rank_candidates_for_job, rank_jobs_for_candidate,
)
from recruit_documenter.repository import Repository
from recruit_documenter.shortlist import ShortlistStore, ShortlistEntry
from recruit_documenter.intake import normalize_intake
from recruit_documenter.adapters.mock import LocalMockCRM

mcp = FastMCP("recruit_ops_mcp")

# Shared state. Paths are env-configurable so a real deployment points them at
# durable storage; defaults keep the local experience zero-config.
REPO = Repository()
SHORTLISTS = ShortlistStore(os.environ.get("RECRUIT_SHORTLIST_STORE", "shortlists.json"))


def _adapter(crm: str):
    crm = (crm or "mock").lower()
    if crm == "mock":
        return LocalMockCRM(os.environ.get("RECRUIT_MOCK_STORE", "mock_crm_store.json"))
    if crm == "bullhorn":
        from recruit_documenter.adapters.bullhorn import BullhornAdapter
        return BullhornAdapter()
    if crm == "salesforce":
        from recruit_documenter.adapters.salesforce import SalesforceAdapter
        return SalesforceAdapter()
    raise ValueError(f"Unknown CRM '{crm}'. Options: mock, bullhorn, salesforce.")


def _err(e: Exception) -> str:
    return f"Error: {e}"


def _slate_markdown(sl: dict) -> str:
    lines = [
        f"**Shortlist {sl['id']} — {sl['client_name']} · {sl['job_title']}**",
        f"Job order {sl['job_order_id']} · {len(sl['entries'])} candidate(s)",
        "",
    ]
    if not sl["entries"]:
        lines.append("_No candidates yet._")
    for e in sl["entries"]:
        flag = {"selected": " ✓ selected", "submitted": " → submitted",
                "rejected": " ✗ rejected"}.get(e["status"], "")
        lines.append(f"- [{e['score']:>3}] {e['band']:<8} **{e['candidate_name']}**{flag}")
        lines.append(f"    {e['rationale']}")
        if e.get("note"):
            lines.append(f"    note: {e['note']}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Input models                                                                  #
# --------------------------------------------------------------------------- #

class IngestInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(..., description="Raw intake or screen text (from Slack, Teams, or typed)", min_length=1)
    source: str = Field(default="manual", description="Where it came from: slack | teams | manual", pattern=r"^(slack|teams|manual)$")
    note_type: str = Field(default="intake", description="intake | screen | interview | submission | general")
    candidate_id: Optional[str] = Field(default=None, description="CRM candidate id, if this is about a person")
    job_order_id: Optional[str] = Field(default=None, description="CRM job order id, if this is about a role")
    crm: str = Field(default="mock", description="Where to write the note: mock | bullhorn | salesforce")


class MatchJobInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    job_order_id: str = Field(..., description="Job order id to rank candidates against")
    top_n: int = Field(default=5, ge=1, le=25)


class MatchCandidateInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    candidate_id: str = Field(..., description="Candidate id to rank open roles for")
    top_n: int = Field(default=5, ge=1, le=25)


class CreateShortlistInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    client_name: str = Field(..., description="Client this slate is for", min_length=1)
    job_order_id: str = Field(..., description="Job order the slate fills")
    auto_populate: int = Field(default=3, description="Auto-add this many top matches (0 to start empty)", ge=0, le=25)


class ShortlistCandidateInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    shortlist_id: str = Field(..., description="Shortlist id (e.g. SL-ab12cd)")
    candidate_id: str = Field(..., description="Candidate id")


class StatusInput(ShortlistCandidateInput):
    status: str = Field(..., description="candidate | selected | submitted | rejected",
                        pattern=r"^(candidate|selected|submitted|rejected)$")
    note: Optional[str] = Field(default=None, description="Optional note, e.g. client feedback")


class ShortlistRefInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    shortlist_id: str = Field(..., description="Shortlist id")


class SubmitInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    shortlist_id: str = Field(..., description="Shortlist id")
    crm: str = Field(default="mock", description="Where to write submissions: mock | bullhorn | salesforce")

class MineInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    job_order_id: str = Field(..., description="Role to mine the full candidate pool against")
    exclude_shortlist_id: Optional[str] = Field(default=None, description="Skip candidates already on this shortlist")
    min_score: int = Field(default=50, ge=0, le=100, description="Only surface matches at/above this score")
    top_n: int = Field(default=10, ge=1, le=50)



# --------------------------------------------------------------------------- #
# Tools — Capture / document                                                    #
# --------------------------------------------------------------------------- #

@mcp.tool(
    name="recruit_ingest_intake",
    annotations={"title": "Document an intake/screen and write it to the CRM", "readOnlyHint": False,
                 "destructiveHint": False, "idempotentHint": False, "openWorldHint": True},
)
async def recruit_ingest_intake(params: IngestInput) -> str:
    """Document a raw intake or screen note and write it to the chosen CRM.

    This is the focal point for intakes from Slack, Teams, or typed directly into
    Claude. It normalizes the source, runs the documenter (Claude when an API key
    is set, deterministic offline otherwise), and writes a structured note.
    """
    try:
        event = normalize_intake(params.source, params.text)
        note = document(event.text, note_type=NoteType(params.note_type),
                        candidate_id=params.candidate_id, job_order_id=params.job_order_id)
        ref = _adapter(params.crm).write_note(note)
        out = [
            f"**Documented ({event.source})** → {ref['system']} record `{ref['id']}`",
            f"Subject: {note.subject}",
            f"Skills: {', '.join(note.key_skills) or '(none detected)'}",
            f"Sentiment: {note.sentiment.value}",
        ]
        if note.follow_ups:
            out.append("Follow-ups:")
            out += [f"  - {a.description}" for a in note.follow_ups]
        return "\n".join(out)
    except Exception as e:  # noqa: BLE001
        return _err(e)


# --------------------------------------------------------------------------- #
# Tools — Reason / match                                                         #
# --------------------------------------------------------------------------- #

@mcp.tool(
    name="recruit_match_job_to_candidates",
    annotations={"title": "Rank candidates for a job order", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
)
async def recruit_match_job_to_candidates(params: MatchJobInput) -> str:
    """Rank candidates against a job order, with an explainable score for each."""
    try:
        job = REPO.get_job(params.job_order_id)
        results = rank_candidates_for_job(REPO.candidates(), job, top_n=params.top_n)
        lines = [f"**Top candidates for {job.get('title')} ({job.get('id')})**", ""]
        for r in results:
            lines.append(f"- [{r.score:>3}] {r.band:<8} {r.candidate_name} — {r.rationale}")
        return "\n".join(lines)
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(
    name="recruit_match_candidate_to_jobs",
    annotations={"title": "Rank open roles for a candidate", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
)
async def recruit_match_candidate_to_jobs(params: MatchCandidateInput) -> str:
    """Rank open job orders for a candidate (great for redeploying known talent)."""
    try:
        cand = REPO.get_candidate(params.candidate_id)
        results = rank_jobs_for_candidate(cand, REPO.job_orders(), top_n=params.top_n)
        lines = [f"**Best roles for {cand.get('name')} ({cand.get('id')})**", ""]
        for r in results:
            lines.append(f"- [{r.score:>3}] {r.band:<8} {r.job_title} — {r.rationale}")
        return "\n".join(lines)
    except Exception as e:  # noqa: BLE001
        return _err(e)


# --------------------------------------------------------------------------- #
# Tools — Present / shortlist hub                                               #
# --------------------------------------------------------------------------- #

@mcp.tool(
    name="recruit_create_shortlist",
    annotations={"title": "Create a client shortlist", "readOnlyHint": False,
                 "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
)
async def recruit_create_shortlist(params: CreateShortlistInput) -> str:
    """Create a candidate shortlist for a client and a job order.

    With auto_populate > 0, the top matching candidates are added immediately,
    each with their score and rationale — an instant starting slate.
    """
    try:
        job = REPO.get_job(params.job_order_id)
        sl = SHORTLISTS.create(params.client_name, str(job["id"]), job.get("title", "Role"))
        if params.auto_populate:
            for r in rank_candidates_for_job(REPO.candidates(), job, top_n=params.auto_populate):
                SHORTLISTS.add_entry(sl.id, ShortlistEntry(
                    candidate_id=r.candidate_id, candidate_name=r.candidate_name,
                    score=r.score, band=r.band, rationale=r.rationale,
                ))
        return _slate_markdown(SHORTLISTS.get(sl.id))
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(
    name="recruit_add_candidate",
    annotations={"title": "Add a candidate to a shortlist", "readOnlyHint": False,
                 "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
)
async def recruit_add_candidate(params: ShortlistCandidateInput) -> str:
    """Add a candidate to a shortlist, scoring them against that slate's job order."""
    try:
        sl = SHORTLISTS.get(params.shortlist_id)
        job = REPO.get_job(sl["job_order_id"])
        cand = REPO.get_candidate(params.candidate_id)
        r = score_match(cand, job)
        SHORTLISTS.add_entry(params.shortlist_id, ShortlistEntry(
            candidate_id=r.candidate_id, candidate_name=r.candidate_name,
            score=r.score, band=r.band, rationale=r.rationale,
        ))
        return _slate_markdown(SHORTLISTS.get(params.shortlist_id))
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(
    name="recruit_remove_candidate",
    annotations={"title": "Remove a candidate from a shortlist", "readOnlyHint": False,
                 "destructiveHint": True, "idempotentHint": False, "openWorldHint": False},
)
async def recruit_remove_candidate(params: ShortlistCandidateInput) -> str:
    """Remove a candidate from a shortlist."""
    try:
        SHORTLISTS.remove_entry(params.shortlist_id, params.candidate_id)
        return _slate_markdown(SHORTLISTS.get(params.shortlist_id))
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(
    name="recruit_set_candidate_status",
    annotations={"title": "Set a candidate's status on a shortlist", "readOnlyHint": False,
                 "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
)
async def recruit_set_candidate_status(params: StatusInput) -> str:
    """Update a candidate's status (e.g. mark client-selected) and optional note.

    Capturing client feedback here is what closes the loop — a 'selected' or
    'rejected' with a note becomes the basis for the CRM submission record.
    """
    try:
        SHORTLISTS.set_status(params.shortlist_id, params.candidate_id, params.status, params.note)
        sl = SHORTLISTS.get(params.shortlist_id)
        try:  # closed-loop: log the decision to the CRM
            entry = next((e for e in sl["entries"] if e["candidate_id"] == params.candidate_id), None)
            if entry is not None:
                record_decision(_adapter("mock"), sl, entry, params.status, params.note)
        except Exception:  # noqa: BLE001
            pass
        return _slate_markdown(sl)
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(
    name="recruit_get_shortlist",
    annotations={"title": "View a shortlist", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
)
async def recruit_get_shortlist(params: ShortlistRefInput) -> str:
    """Return the full slate with scores, rationales, and statuses."""
    try:
        return _slate_markdown(SHORTLISTS.get(params.shortlist_id))
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(
    name="recruit_list_shortlists",
    annotations={"title": "List all shortlists", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
)
async def recruit_list_shortlists(params: BaseModel) -> str:
    """List every shortlist with its client, role, and candidate count."""
    try:
        sls = SHORTLISTS.list_all()
        if not sls:
            return "No shortlists yet. Create one with recruit_create_shortlist."
        return "\n".join(
            f"- `{s['id']}` {s['client_name']} · {s['job_title']} "
            f"({len(s['entries'])} candidate(s))" for s in sls
        )
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(
    name="recruit_submit_selected",
    annotations={"title": "Submit selected candidates to the CRM", "readOnlyHint": False,
                 "destructiveHint": False, "idempotentHint": False, "openWorldHint": True},
)
async def recruit_submit_selected(params: SubmitInput) -> str:
    """Write a submission record to the CRM for every 'selected' candidate.

    Turns the client's picks into Bullhorn JobSubmissions (or Salesforce Tasks).
    """
    try:
        sl = SHORTLISTS.get(params.shortlist_id)
        adapter = _adapter(params.crm)
        selected = [e for e in sl["entries"] if e["status"] == "selected"]
        if not selected:
            return "No candidates marked 'selected' on this shortlist yet."
        from recruit_documenter.schema import MatchResult
        written = []
        for e in selected:
            mr = MatchResult(candidate_id=e["candidate_id"], job_order_id=sl["job_order_id"],
                             candidate_name=e["candidate_name"], job_title=sl["job_title"],
                             score=e["score"], band=e["band"], rationale=e["rationale"])
            ref = adapter.write_match(mr)
            SHORTLISTS.set_status(params.shortlist_id, e["candidate_id"], "submitted")
            written.append(f"  - {e['candidate_name']} → {ref['system']} `{ref['id']}`")
        return f"Submitted {len(written)} candidate(s):\n" + "\n".join(written)
    except Exception as e:  # noqa: BLE001
        return _err(e)



@mcp.tool(
    name="recruit_mine_silver_medalists",
    annotations={"title": "Surface past candidates who fit a new role", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
)
async def recruit_mine_silver_medalists(params: MineInput) -> str:
    """Find strong past candidates for a role from the full pool ('silver medalists').

    Already-sourced, already-screened talent is the cheapest pipeline there is.
    This ranks every candidate against the role and surfaces the best fits not
    already on the given shortlist — each with the matcher's rationale.
    """
    try:
        exclude = []
        if params.exclude_shortlist_id:
            sl = SHORTLISTS.get(params.exclude_shortlist_id)
            exclude = [e["candidate_id"] for e in sl["entries"]]
        results = mine_silver_medalists(REPO, params.job_order_id, exclude_ids=exclude,
                                        min_score=params.min_score, top_n=params.top_n)
        if not results:
            return f"No silver-medalist candidates at/above score {params.min_score} for {params.job_order_id}."
        lines = [f"**Silver medalists for {params.job_order_id}** ({len(results)} found):"]
        for r in results:
            lines.append(f"- [{r.score:>3}] {r.band:<8} **{r.candidate_name}** — {r.rationale}")
        return "\n".join(lines)
    except Exception as e:  # noqa: BLE001
        return _err(e)


if __name__ == "__main__":
    mcp.run()
