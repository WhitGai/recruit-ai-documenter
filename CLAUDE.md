# CLAUDE.md

Project guide for working on this repo with Claude Code.

## What this is

An AI-native recruiting documenter and matcher. It turns raw recruiter input
(call transcripts, screening notes, resume blurbs) into clean, structured CRM
records, and matches candidates to job orders with explainable scoring. It
writes to Bullhorn and Salesforce through a single adapter interface, and runs
fully offline against a local mock CRM for development and demos.

This is a clean-room rebuild of a pattern Whit Gerrity originally shipped on
Microsoft 365 at LHH — re-imagined AI-native on the Claude stack. It uses
synthetic data and generic schemas only; no former-employer IP.

## Architecture (where things live)

| Module | Responsibility |
|---|---|
| `recruit_documenter/schema.py` | The shared data contract: `StructuredNote`, `MatchResult`. Change shapes here only. |
| `recruit_documenter/documenter.py` | Raw text -> `StructuredNote`. Claude when `ANTHROPIC_API_KEY` set; deterministic offline fallback otherwise. |
| `recruit_documenter/matcher.py` | Explainable candidate<->job scoring. Pure, deterministic, tested. |
| `recruit_documenter/adapters/` | `base.py` interface + `mock`, `bullhorn`, `salesforce` implementations. |
| `recruit_documenter/pipeline.py` | Orchestration + CLI. Thin by design. |
| `recruit_documenter/intake.py` | Normalizes Slack / Teams / manual payloads into one `IntakeEvent`. |
| `recruit_documenter/shortlist.py` | The selection-hub backend: shortlists, entries, statuses. |
| `recruit_documenter/repository.py` | Candidate / job data access (local JSON now, CRM later). |
| `mcp_server.py` | The spine. Exposes intake, matching, and the hub as MCP tools. |

## Design rules (please preserve)

1. **The schema is the contract.** Everything flows through `StructuredNote` and
   `MatchResult`. Adapters translate; they don't invent fields.
2. **Matching stays explainable.** Every `MatchResult` carries component scores
   and a rationale. Never replace the deterministic scorer with an opaque model
   call — the LLM extracts inputs, code computes the score.
3. **The LLM extracts; code decides.** Anything that must be exact (scores,
   rules, CRM field mapping) lives in tested Python, not in a prompt.
4. **Offline must always work.** No change should make `--demo` require network
   or credentials. The mock adapter and offline documenter are load-bearing.
5. **Degrade gracefully.** If the model path fails, fall back to a labeled
   offline note rather than dropping the recruiter's words.

## Common tasks

```bash
# set up
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# run the demo (offline, no creds)
python -m recruit_documenter.pipeline --demo

# run tests
python -m pytest tests/ -q

# document a real file into the mock CRM
python -m recruit_documenter.pipeline --intake sample_data/intake_call.txt --crm mock
```

## Adding a new CRM

1. Create `recruit_documenter/adapters/<name>.py` subclassing `CRMAdapter`.
2. Implement `write_note` and `write_match` against that CRM's API.
3. Register it in `pipeline.get_adapter`.
4. That's the whole change — nothing upstream should need to move.

## The four layers (mental model)

Capture (Slack/Teams/Claude) -> Reason (Claude + MCP) -> Record (Bullhorn/
Salesforce) -> Present (selection hub). New work should land cleanly in one
layer. If a change touches three layers, the seam is probably wrong.

## Roadmap / next builds

1. **Visual hub (Claude Design).** ✅ Built (`hub/index.html`). A client-facing view of a shortlist: ranked
   slate, rationale per candidate, one-click select/reject that calls
   `recruit_set_candidate_status`. Reads the same shortlist store.
2. **Live Slack/Teams bots.** ✅ Built (`recruit_documenter/webhook.py`, `webhook_server.py`; live posting needs tokens). Thin webhook receivers that call
   `normalize_intake` -> `recruit_ingest_intake`, and post the starting slate
   back into the thread. The reasoning already exists; this is wiring + auth.
3. **CRM-backed repository.** ✅ Built (`recruit_documenter/crm_repository.py`, `get_repository()`; set `RECRUIT_REPO=crm:bullhorn|crm:salesforce`). Reads candidates/jobs live from Bullhorn/Salesforce, interface unchanged.
4. **Silver-medalist mining.** ✅ Built (`recruit_documenter/mining.py`; `recruit_mine_silver_medalists` tool; `GET /api/shortlist/{id}/mine`). Ranks the full pool for a role and surfaces strong past applicants not already shortlisted.
5. **Closed-loop feedback.** ✅ Built (`recruit_documenter/feedback.py`). Select/reject/submit decisions auto-write a CRM note via the shared adapter — not just submissions.
