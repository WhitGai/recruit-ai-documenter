# Recruit Ops — AI recruiting desk on the Claude stack

![CI](https://github.com/WhitGai/recruit-ai-documenter/actions/workflows/ci.yml/badge.svg) ![License: MIT](https://img.shields.io/badge/License-MIT-green.svg) ![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)

An AI-native recruiting operations layer. Intake enters where you already work
(**Slack, Teams, or Claude**), Claude documents and matches it, the slate gets
built in a **candidate-selection hub**, and everything writes automatically to
**Bullhorn or Salesforce**. The whole system is driven through an **MCP server**,
so one engine answers from Claude Desktop, a Slack bot, or a Teams message.

A clean-room, AI-native rebuild of a documentation-and-matching system
originally shipped on Microsoft 365 — re-imagined on Claude, on generic data.

---

## Preview

The candidate-selection hub: a client slate where every score carries a rationale and one click writes the decision back to the CRM.

![Recruit Ops candidate selection hub](docs/recruit-hub-demo.gif)

## The four layers

```
  CAPTURE            REASON                RECORD              PRESENT
  Slack / Teams  ->  Claude + MCP      ->  Bullhorn        ->  Candidate
  / Claude           document · match      Salesforce          selection hub
                     · shortlist           (auto-written)      (client slate)
```

Every feature is one of these layers, not a bolt-on. The MCP server is the spine
the other surfaces snap onto.

## Drive it from Claude

With the MCP server connected to Claude Desktop, the workflow is a conversation:

> *"Intake came in on Slack: senior platform engineer for Acme, remote, must
> know AWS, Terraform, Kubernetes, Python, budget 180. Document it and build me
> a starting slate of the top three."*

Claude calls `recruit_ingest_intake`, then `recruit_create_shortlist`
(auto-populated), and hands back a ranked slate where every candidate carries a
score and a plain-language rationale. You mark the client's pick selected; it
submits to the CRM.

### MCP tools

| Tool | Layer | Does |
|---|---|---|
| `recruit_ingest_intake` | capture | Document a Slack/Teams/typed intake and write the note to the CRM |
| `recruit_match_job_to_candidates` | reason | Rank candidates for a job order, explainably |
| `recruit_match_candidate_to_jobs` | reason | Rank open roles for a candidate (redeploy known talent) |
| `recruit_create_shortlist` | present | Create a client slate, optionally auto-filled with top matches |
| `recruit_add_candidate` / `recruit_remove_candidate` | present | Curate the slate |
| `recruit_set_candidate_status` | present | Capture client decisions (selected / rejected + note) |
| `recruit_get_shortlist` / `recruit_list_shortlists` | present | Review slates |
| `recruit_submit_selected` | record | Write selected candidates to the CRM as submissions |

### Connect to Claude Desktop

```json
{
  "mcpServers": {
    "recruit-ops": {
      "command": "python",
      "args": ["/absolute/path/to/recruit-ai-documenter/mcp_server.py"]
    }
  }
}
```

## Run / inspect locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e . "mcp[cli]"

python mcp_server.py                                   # run the server (stdio)
npx @modelcontextprotocol/inspector python mcp_server.py   # interactive inspect

python -m recruit_documenter.pipeline --demo           # CLI demo of doc + match
python -m pytest tests/ -q                             # 27 tests

python webhook_server.py                               # Slack/Teams intake receiver (:8088)
open hub/index.html                                    # candidate-selection hub (static)
```

## Intake from Slack and Teams

`recruit_documenter/intake.py` normalizes Slack Events API messages, Slack slash
commands, and Teams Bot Framework activities into one `IntakeEvent`, then the
documenter takes over. A webhook handler is a thin wrapper:

1. Receive the POST from Slack/Teams.
2. For Slack, echo the `url_verification` challenge on setup (`is_slack_url_verification`).
3. `normalize_intake(source, payload)` -> `document(...)` -> CRM.

Live bot deployment needs your Slack app / Teams bot tokens; the normalization
and documentation it depends on already work and are tested.

## CRM writes

Bullhorn (`PUT /entity/Note`, `JobSubmission`) and Salesforce (`POST /sobjects/Task`)
adapters share one interface; the default mock adapter runs with no credentials.
Live paths follow the published APIs and need your OAuth tokens (see `.env.example`).

## Roadmap

See `CLAUDE.md`. Shipped: the visual hub (`hub/index.html`, Claude Design), live
Slack/Teams intake webhook (`webhook_server.py`), and the CRM-backed repository
(`RECRUIT_REPO=crm:bullhorn|crm:salesforce`). All five roadmap items are now shipped, including silver-medalist mining
(`recruit_mine_silver_medalists`) and closed-loop feedback (decisions auto-write CRM notes).

## License

MIT.

## Run as a service (Docker)

```bash
docker compose up --build        # live hub + API on http://localhost:8090
```

The container auto-seeds a demo slate on first boot, so the hub is populated
immediately. Point it at a live CRM with `RECRUIT_REPO=crm:bullhorn` (plus the
OAuth env vars in `.env.example`); add `ANTHROPIC_API_KEY` for the LLM documenter
and `SLACK_BOT_TOKEN` for live Slack replies. Health check: `GET /health`.

Console scripts (after `pip install -e .`): `recruit-ops` (CLI), `recruit-ops-serve`
(hub + API), `recruit-ops-webhook` (Slack/Teams receiver), `recruit-ops-seed`.
