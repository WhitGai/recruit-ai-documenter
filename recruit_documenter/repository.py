"""
Candidate / job-order repository.

A thin data-access layer so the rest of the system never reads files directly.
Today it loads from local JSON (the sample data, or whatever RECRUIT_DATA_DIR
points at). Tomorrow it reads candidates and job orders live from Bullhorn or
Salesforce — and nothing downstream changes, because everyone depends on this
interface, not on where the data lives.
"""

from __future__ import annotations

import json
import os
from typing import Optional


class Repository:
    def __init__(self, data_dir: Optional[str] = None):
        self.data_dir = data_dir or os.environ.get(
            "RECRUIT_DATA_DIR",
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sample_data"),
        )

    def _load(self, name: str) -> list[dict]:
        path = os.path.join(self.data_dir, name)
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return json.load(f)

    def candidates(self) -> list[dict]:
        return self._load("candidates.json")

    def job_orders(self) -> list[dict]:
        return self._load("job_orders.json")

    def get_candidate(self, candidate_id: str) -> dict:
        for c in self.candidates():
            if str(c.get("id")) == str(candidate_id):
                return c
        raise KeyError(f"No candidate '{candidate_id}'.")

    def get_job(self, job_order_id: str) -> dict:
        for j in self.job_orders():
            if str(j.get("id")) == str(job_order_id):
                return j
        raise KeyError(f"No job order '{job_order_id}'.")


def get_repository(spec: Optional[str] = None):
    """Return a candidate/job repository from a config spec.

    spec (or env RECRUIT_REPO), defaulting to local JSON:
      "local"            -> Repository (sample_data / RECRUIT_DATA_DIR)
      "crm:bullhorn"     -> CRMRepository reading live from Bullhorn
      "crm:salesforce"   -> CRMRepository reading live from Salesforce

    The return value satisfies the same interface either way, so callers never
    branch on where the data lives.
    """
    spec = (spec or os.environ.get("RECRUIT_REPO", "local")).strip().lower()
    if spec in ("", "local", "json"):
        return Repository()
    if spec.startswith("crm:"):
        backend = spec.split(":", 1)[1]
        from .crm_repository import CRMRepository
        return CRMRepository(backend)
    raise ValueError(f"Unknown RECRUIT_REPO '{spec}'. Use local | crm:bullhorn | crm:salesforce.")
