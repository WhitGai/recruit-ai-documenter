"""
Shortlist store — the backend for the candidate-selection hub.

A shortlist is a curated slate of candidates for one client + one job order. It
is the thing a client actually interacts with: "here are the people we'd put in
front of you; pick the ones you want to interview." Each entry carries the match
score and the rationale, so the client sees *why* each person is on the slate,
and a status that moves candidate -> selected -> submitted as the deal advances.

State persists to a JSON file so the hub survives restarts. A production
deployment would back this with a database and read candidates/jobs live from
the CRM; the interface here is identical either way.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional

VALID_STATUSES = ("candidate", "selected", "submitted", "rejected")


@dataclass
class ShortlistEntry:
    candidate_id: str
    candidate_name: str
    score: int
    band: str
    rationale: str
    status: str = "candidate"
    note: str = ""


@dataclass
class Shortlist:
    id: str
    client_name: str
    job_order_id: str
    job_title: str
    created_at: str
    entries: list = field(default_factory=list)  # list[ShortlistEntry]

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


class ShortlistStore:
    def __init__(self, store_path: str = "shortlists.json"):
        self.store_path = store_path
        if not os.path.exists(store_path):
            self._write({})

    def _read(self) -> dict:
        with open(self.store_path) as f:
            return json.load(f)

    def _write(self, data: dict) -> None:
        with open(self.store_path, "w") as f:
            json.dump(data, f, indent=2)

    # -- CRUD ------------------------------------------------------------

    def create(self, client_name: str, job_order_id: str, job_title: str) -> Shortlist:
        data = self._read()
        sid = "SL-" + uuid.uuid4().hex[:6]
        sl = Shortlist(
            id=sid, client_name=client_name, job_order_id=str(job_order_id),
            job_title=job_title, created_at=datetime.now(timezone.utc).isoformat(),
        )
        data[sid] = sl.to_dict()
        self._write(data)
        return sl

    def get(self, shortlist_id: str) -> dict:
        data = self._read()
        if shortlist_id not in data:
            raise KeyError(f"No shortlist '{shortlist_id}'.")
        return data[shortlist_id]

    def list_all(self) -> list[dict]:
        return list(self._read().values())

    def add_entry(self, shortlist_id: str, entry: ShortlistEntry) -> dict:
        data = self._read()
        sl = data[shortlist_id]
        if any(e["candidate_id"] == entry.candidate_id for e in sl["entries"]):
            raise ValueError(f"{entry.candidate_name} is already on this shortlist.")
        sl["entries"].append(asdict(entry))
        sl["entries"].sort(key=lambda e: e["score"], reverse=True)
        self._write(data)
        return sl

    def remove_entry(self, shortlist_id: str, candidate_id: str) -> dict:
        data = self._read()
        sl = data[shortlist_id]
        before = len(sl["entries"])
        sl["entries"] = [e for e in sl["entries"] if e["candidate_id"] != candidate_id]
        if len(sl["entries"]) == before:
            raise ValueError(f"Candidate {candidate_id} not on this shortlist.")
        self._write(data)
        return sl

    def set_status(self, shortlist_id: str, candidate_id: str, status: str,
                   note: Optional[str] = None) -> dict:
        if status not in VALID_STATUSES:
            raise ValueError(f"Status must be one of {VALID_STATUSES}.")
        data = self._read()
        sl = data[shortlist_id]
        found = False
        for e in sl["entries"]:
            if e["candidate_id"] == candidate_id:
                e["status"] = status
                if note is not None:
                    e["note"] = note
                found = True
                break
        if not found:
            raise ValueError(f"Candidate {candidate_id} not on this shortlist.")
        self._write(data)
        return sl
