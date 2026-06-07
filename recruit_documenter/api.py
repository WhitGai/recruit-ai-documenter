"""
HTTP API + static host for the candidate-selection hub.

Turns the hub from a static snapshot into a live app: it serves hub/index.html
and exposes REST over the same shortlist store and matcher the MCP tools use, so
Select / Reject / Submit are real writes, not a preview. Pure stdlib (no web
framework dependency) and dependency-injectable, so it is testable offline.

Endpoints:
  GET  /                         -> the hub (index.html)
  GET  /health                   -> {"ok": true}
  GET  /api/shortlists           -> [{id, client_name, job_title, n}]
  GET  /api/shortlist/{id}       -> shortlist enriched with per-entry score components
  POST /api/shortlist/{id}/status  {candidate_id, status, note?}  -> updated shortlist
  POST /api/shortlist/{id}/submit  {crm?}                         -> CRM submission refs

Run:  python -m recruit_documenter.api         (or the `recruit-ops-serve` script)
Env:  RECRUIT_SHORTLIST_STORE, RECRUIT_MOCK_STORE, RECRUIT_REPO, PORT, HUB_DIR
"""

from __future__ import annotations

import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .repository import get_repository
from .shortlist import ShortlistStore, ShortlistEntry
from .matcher import score_match
from .mining import mine_from_shortlist
from .feedback import record_decision
from .adapters.mock import LocalMockCRM

log = logging.getLogger("recruit_ops.api")

HUB_DIR = os.environ.get(
    "HUB_DIR",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hub"),
)


def _adapter(crm: str):
    crm = (crm or "mock").lower()
    if crm == "mock":
        return LocalMockCRM(os.environ.get("RECRUIT_MOCK_STORE", "mock_crm_store.json"))
    if crm == "bullhorn":
        from .adapters.bullhorn import BullhornAdapter
        return BullhornAdapter()
    if crm == "salesforce":
        from .adapters.salesforce import SalesforceAdapter
        return SalesforceAdapter()
    raise ValueError(f"Unknown CRM '{crm}'.")


def _enrich(shortlist: dict, repo) -> dict:
    """Attach matcher component breakdowns to each entry (best-effort)."""
    try:
        job = repo.get_job(shortlist["job_order_id"])
    except Exception:
        job = None
    out = dict(shortlist)
    out["entries"] = []
    for e in shortlist["entries"]:
        entry = dict(e)
        if job is not None:
            try:
                cand = repo.get_candidate(e["candidate_id"])
                mr = score_match(cand, job)
                entry["components"] = [c.model_dump() for c in mr.components]
                entry["candidate"] = {k: cand.get(k) for k in
                                      ("skills", "seniority", "work_pref", "desired_comp", "location")}
            except Exception:
                entry.setdefault("components", [])
        out["entries"].append(entry)
    return out


class App:
    """Routing core, independent of the HTTP server for easy testing."""

    def __init__(self, store=None, repo=None, hub_dir: str = HUB_DIR):
        self.store = store or ShortlistStore(os.environ.get("RECRUIT_SHORTLIST_STORE", "shortlists.json"))
        self.repo = repo or get_repository()
        self.hub_dir = hub_dir

    def get(self, path: str):
        if path in ("/", "/index.html", "/hub", "/hub/"):
            return self._file("index.html", "text/html")
        if path == "/health":
            return 200, {"ok": True}, "json"
        if path == "/api/shortlists":
            data = [{"id": s["id"], "client_name": s["client_name"],
                     "job_title": s["job_title"], "n": len(s["entries"])}
                    for s in self.store.list_all()]
            return 200, data, "json"
        if path.startswith("/api/shortlist/") and path.endswith("/mine"):
            sid = path[len("/api/shortlist/"):-len("/mine")]
            try:
                mined = mine_from_shortlist(self.repo, self.store, sid, min_score=50, top_n=10)
                return 200, {"shortlist_id": sid,
                             "candidates": [m.model_dump() for m in mined]}, "json"
            except KeyError:
                return 404, {"error": f"no shortlist {sid}"}, "json"
            except Exception as e:  # noqa: BLE001
                return 400, {"error": str(e)}, "json"
        if path.startswith("/api/shortlist/"):
            sid = path.rsplit("/", 1)[-1]
            try:
                return 200, _enrich(self.store.get(sid), self.repo), "json"
            except KeyError:
                return 404, {"error": f"no shortlist {sid}"}, "json"
        return 404, {"error": "not found"}, "json"

    def post(self, path: str, body: dict):
        parts = path.strip("/").split("/")
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "shortlist":
            sid, action = parts[2], parts[3]
            try:
                if action == "status":
                    sl = self.store.set_status(sid, body["candidate_id"], body["status"],
                                               body.get("note"))
                    try:  # closed-loop: log the decision to the CRM
                        entry = next((e for e in sl["entries"]
                                      if e["candidate_id"] == body["candidate_id"]), None)
                        if entry is not None:
                            record_decision(_adapter(os.environ.get("RECRUIT_FEEDBACK_CRM", "mock")),
                                             sl, entry, body["status"], body.get("note"))
                    except Exception as fe:  # noqa: BLE001
                        log.warning("decision note skipped: %s", fe)
                    return 200, _enrich(sl, self.repo), "json"
                if action == "add":
                    cand = self.repo.get_candidate(body["candidate_id"])
                    job = self.repo.get_job(self.store.get(sid)["job_order_id"])
                    mr = score_match(cand, job)
                    self.store.add_entry(sid, ShortlistEntry(
                        candidate_id=mr.candidate_id, candidate_name=mr.candidate_name,
                        score=mr.score, band=mr.band, rationale=mr.rationale))
                    return 200, _enrich(self.store.get(sid), self.repo), "json"
                if action == "submit":
                    sl = self.store.get(sid)
                    adapter = _adapter(body.get("crm", "mock"))
                    refs = []
                    for e in sl["entries"]:
                        if e["status"] == "selected":
                            from .schema import MatchResult
                            mr = MatchResult(candidate_id=e["candidate_id"], job_order_id=sl["job_order_id"],
                                             candidate_name=e["candidate_name"], job_title=sl["job_title"],
                                             score=e["score"], band=e["band"], rationale=e.get("rationale", ""))
                            refs.append(adapter.write_match(mr))
                            self.store.set_status(sid, e["candidate_id"], "submitted")
                    return 200, {"submitted": len(refs), "records": refs}, "json"
            except KeyError as e:
                return 400, {"error": f"missing field {e}"}, "json"
            except Exception as e:  # noqa: BLE001
                return 400, {"error": str(e)}, "json"
        return 404, {"error": "not found"}, "json"

    def _file(self, name: str, ctype: str):
        fp = os.path.join(self.hub_dir, name)
        if not os.path.exists(fp):
            return 404, {"error": f"{name} not found"}, "json"
        with open(fp, "rb") as f:
            return 200, f.read(), ctype


class Handler(BaseHTTPRequestHandler):
    app: App = None  # set by serve()

    def _send(self, code, payload, kind):
        if kind == "json":
            body = json.dumps(payload).encode(); ctype = "application/json"
        elif kind == "text/html":
            body = payload if isinstance(payload, bytes) else str(payload).encode(); ctype = "text/html"
        else:
            body = payload if isinstance(payload, bytes) else str(payload).encode(); ctype = kind
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(204, b"", "text/plain")

    def do_GET(self):
        code, payload, kind = self.app.get(urlparse(self.path).path)
        self._send(code, payload, kind)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode() if length else ""
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return self._send(400, {"error": "invalid JSON"}, "json")
        code, payload, kind = self.app.post(urlparse(self.path).path, body)
        self._send(code, payload, kind)

    def log_message(self, *a):
        pass


def serve(port: int = None) -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    port = port or int(os.environ.get("PORT", "8090"))
    app = App()
    try:
        from .seed import seed_demo
        seeded = seed_demo(app.store, app.repo)
        if seeded:
            log.info("seeded demo shortlist %s", seeded)
    except Exception as e:  # noqa: BLE001
        log.warning("seed skipped: %s", e)
    Handler.app = app
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    log.info("recruit-ops hub + API on :%s", port)
    print(f"recruit-ops hub + API listening on http://localhost:{port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    serve()
