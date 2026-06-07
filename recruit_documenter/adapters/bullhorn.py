"""
Bullhorn adapter.

Writes a StructuredNote as a Bullhorn Note, and a MatchResult as a
JobSubmission (the native object linking a Candidate to a JobOrder).

Grounded in the Bullhorn REST entity API:
  - Notes:        PUT {rest_url}/entity/Note    with personReference +
                  commentingPerson, which auto-associates the note to the
                  candidate (no separate NoteEntity call needed).
  - Submissions:  PUT {rest_url}/entity/JobSubmission with candidate + jobOrder.

Auth is Bullhorn OAuth 2.0: you exchange credentials for a BhRestToken and a
per-account rest_url. That handshake is environment-specific (swimlane URLs,
corp tokens), so this adapter takes an already-issued rest_url + BhRestToken
rather than embedding the login dance. Set them via env; see .env.example.

NOTE: This path requires live Bullhorn credentials and has not been run against
a production instance here. The request shapes follow the published API; verify
field IDs (e.g. commentingPerson) against your corp's data before going live.
"""

from __future__ import annotations

import os

import httpx

from .base import CRMAdapter
from ..schema import StructuredNote, MatchResult

NOTE_ACTION_DEFAULT = "AI Auto-Note"


class BullhornAdapter(CRMAdapter):
    name = "bullhorn"

    def __init__(self, rest_url: str | None = None, bh_rest_token: str | None = None,
                 commenting_person_id: int | None = None, timeout: float = 30.0):
        self.rest_url = (rest_url or os.environ.get("BULLHORN_REST_URL", "")).rstrip("/")
        self.token = bh_rest_token or os.environ.get("BULLHORN_REST_TOKEN", "")
        cp = commenting_person_id or os.environ.get("BULLHORN_COMMENTING_PERSON_ID")
        self.commenting_person_id = int(cp) if cp else None
        self.timeout = timeout
        if not self.rest_url or not self.token:
            raise RuntimeError(
                "BullhornAdapter needs BULLHORN_REST_URL and BULLHORN_REST_TOKEN. "
                "Obtain them via the Bullhorn OAuth 2.0 login flow, or use the mock adapter."
            )

    def _put(self, entity: str, payload: dict) -> dict:
        url = f"{self.rest_url}/entity/{entity}"
        params = {"BhRestToken": self.token}
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.put(url, params=params, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Bullhorn {entity} write failed ({resp.status_code}): {resp.text[:300]}"
                )
            return resp.json()

    def write_note(self, note: StructuredNote) -> dict:
        if not note.candidate_id:
            raise ValueError("Bullhorn note requires a candidate_id (personReference target).")
        payload: dict = {
            "action": NOTE_ACTION_DEFAULT,
            "comments": note.to_comment_text(),
            # personReference is a to-one association: associates the note to the
            # candidate automatically when paired with commentingPerson.
            "personReference": {"id": int(note.candidate_id)},
        }
        if self.commenting_person_id:
            payload["commentingPerson"] = {"id": self.commenting_person_id}
        if note.job_order_id:
            payload["jobOrder"] = {"id": int(note.job_order_id)}

        result = self._put("Note", payload)
        new_id = result.get("changedEntityId") or result.get("data", {}).get("id")
        return {"id": new_id, "system": self.name,
                "url": f"{self.rest_url}/entity/Note/{new_id}"}

    def write_match(self, match: MatchResult) -> dict:
        payload = {
            "candidate": {"id": int(match.candidate_id)},
            "jobOrder": {"id": int(match.job_order_id)},
            "status": "New Lead",
        }
        result = self._put("JobSubmission", payload)
        new_id = result.get("changedEntityId") or result.get("data", {}).get("id")
        return {"id": new_id, "system": self.name,
                "url": f"{self.rest_url}/entity/JobSubmission/{new_id}"}
