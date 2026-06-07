"""
Local mock CRM.

The default adapter. Writes notes and matches to a JSON file on disk so the
whole pipeline runs end-to-end with zero credentials — the right default for a
demo, a test suite, or a reviewer cloning the repo. It mimics the shape of a
real CRM response (returns an id, a system name, a fake URL) so swapping in the
Bullhorn or Salesforce adapter changes nothing upstream.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

from .base import CRMAdapter
from ..schema import StructuredNote, MatchResult


class LocalMockCRM(CRMAdapter):
    name = "mock"

    def __init__(self, store_path: str = "mock_crm_store.json"):
        self.store_path = store_path
        if not os.path.exists(store_path):
            self._write({"notes": [], "matches": []})

    def _read(self) -> dict:
        with open(self.store_path) as f:
            return json.load(f)

    def _write(self, data: dict) -> None:
        with open(self.store_path, "w") as f:
            json.dump(data, f, indent=2)

    def write_note(self, note: StructuredNote) -> dict:
        data = self._read()
        rec_id = "MOCK-N-" + uuid.uuid4().hex[:6]
        data["notes"].append({
            "id": rec_id,
            "written_at": datetime.now(timezone.utc).isoformat(),
            "subject": note.subject,
            "body": note.to_comment_text(),
            "candidate_id": note.candidate_id,
            "job_order_id": note.job_order_id,
        })
        self._write(data)
        return {"id": rec_id, "system": self.name, "url": f"mock://note/{rec_id}"}

    def write_match(self, match: MatchResult) -> dict:
        data = self._read()
        rec_id = "MOCK-M-" + uuid.uuid4().hex[:6]
        data["matches"].append({
            "id": rec_id,
            "candidate_id": match.candidate_id,
            "job_order_id": match.job_order_id,
            "score": match.score,
            "band": match.band,
        })
        self._write(data)
        return {"id": rec_id, "system": self.name, "url": f"mock://match/{rec_id}"}
