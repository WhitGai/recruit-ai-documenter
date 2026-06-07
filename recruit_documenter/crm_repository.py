"""
CRM-backed repository.

`Repository` (repository.py) reads candidates and job orders from local JSON.
This reads the same two collections live from Bullhorn or Salesforce and returns
them in the identical shape, so everything downstream — the matcher, the
shortlist builder, the MCP tools — is unchanged. Swapping the data source is a
configuration choice (RECRUIT_REPO=crm:bullhorn), not a code change. That is the
whole point of the repository seam.

Design notes:
- The transport is real httpx against the published query endpoints
  (Bullhorn /query, Salesforce SOQL /query). It is fully exercised in tests via
  httpx.MockTransport, so the request-building and response-mapping code is
  covered without a live org or network.
- Field mapping is the environment-specific part: every Bullhorn/Salesforce
  instance names and shapes its fields differently. The defaults below follow
  the common field names; pass a `field_map` to override per deployment rather
  than editing this file. Mapping is explicit on purpose — no silent guessing.
- Reads require credentials (same env vars as the write adapters). Without them
  this class raises a clear error; use the local Repository for offline work.
"""

from __future__ import annotations

import os
from typing import Optional

import httpx


def _split_skills(value) -> list[str]:
    """CRMs store skills as a list, or a delimited string. Normalize to a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(s).strip() for s in value if str(s).strip()]
    parts = str(value).replace(";", ",").split(",")
    return [p.strip() for p in parts if p.strip()]


def _to_int(value) -> Optional[int]:
    try:
        return int(float(value)) if value not in (None, "", "null") else None
    except (TypeError, ValueError):
        return None


DEFAULT_BULLHORN_FIELDS = {
    "candidate_id": "id", "candidate_name": "name", "candidate_skills": "skillSet",
    "candidate_seniority": "seniorityLevel", "candidate_work_pref": "workPreference",
    "candidate_comp": "desiredSalary", "candidate_location": "city",
    "job_id": "id", "job_title": "title", "job_required_skills": "requiredSkills",
    "job_nice_skills": "niceToHaveSkills", "job_seniority": "seniorityLevel",
    "job_work_pref": "workPreference", "job_comp_min": "salaryMin",
    "job_comp_max": "salaryMax", "job_location": "city",
}

DEFAULT_SALESFORCE_FIELDS = {
    "candidate_id": "Id", "candidate_name": "Name", "candidate_skills": "Skills__c",
    "candidate_seniority": "Seniority__c", "candidate_work_pref": "Work_Preference__c",
    "candidate_comp": "Desired_Comp__c", "candidate_location": "Location__c",
    "job_id": "Id", "job_title": "Name", "job_required_skills": "Required_Skills__c",
    "job_nice_skills": "Nice_Skills__c", "job_seniority": "Seniority__c",
    "job_work_pref": "Work_Preference__c", "job_comp_min": "Comp_Min__c",
    "job_comp_max": "Comp_Max__c", "job_location": "Location__c",
}


class CRMRepository:
    """Reads candidates and job orders from a live CRM, matcher-ready.

    Mirrors the local `Repository` interface: candidates(), job_orders(),
    get_candidate(id), get_job(id).
    """

    def __init__(self, backend: str, *, client: Optional[httpx.Client] = None,
                 field_map: Optional[dict] = None, timeout: float = 30.0,
                 # Bullhorn
                 rest_url: Optional[str] = None, bh_rest_token: Optional[str] = None,
                 # Salesforce
                 instance_url: Optional[str] = None, access_token: Optional[str] = None,
                 api_version: Optional[str] = None):
        backend = (backend or "").lower()
        if backend not in ("bullhorn", "salesforce"):
            raise ValueError("CRMRepository backend must be 'bullhorn' or 'salesforce'.")
        self.backend = backend
        self.timeout = timeout
        self._client = client  # injected (tests) or built per request from creds
        self.fields = dict(
            DEFAULT_BULLHORN_FIELDS if backend == "bullhorn" else DEFAULT_SALESFORCE_FIELDS
        )
        if field_map:
            self.fields.update(field_map)

        if backend == "bullhorn":
            self.rest_url = (rest_url or os.environ.get("BULLHORN_REST_URL", "")).rstrip("/")
            self.token = bh_rest_token or os.environ.get("BULLHORN_REST_TOKEN", "")
            if client is None and (not self.rest_url or not self.token):
                raise RuntimeError(
                    "CRMRepository(bullhorn) needs BULLHORN_REST_URL and BULLHORN_REST_TOKEN "
                    "(Bullhorn OAuth 2.0), or use the local Repository."
                )
        else:
            self.instance_url = (instance_url or os.environ.get("SALESFORCE_INSTANCE_URL", "")).rstrip("/")
            self.token = access_token or os.environ.get("SALESFORCE_ACCESS_TOKEN", "")
            self.api_version = api_version or os.environ.get("SALESFORCE_API_VERSION", "v60.0")
            if client is None and (not self.instance_url or not self.token):
                raise RuntimeError(
                    "CRMRepository(salesforce) needs SALESFORCE_INSTANCE_URL and "
                    "SALESFORCE_ACCESS_TOKEN (Salesforce OAuth 2.0), or use the local Repository."
                )

    # -- transport --------------------------------------------------------

    def _get_client(self) -> tuple[httpx.Client, bool]:
        if self._client is not None:
            return self._client, False
        return httpx.Client(timeout=self.timeout), True

    def _fetch_rows(self, entity: str) -> list[dict]:
        """Return raw CRM rows for an entity ('candidate' | 'job')."""
        client, owned = self._get_client()
        try:
            if self.backend == "bullhorn":
                ent = "Candidate" if entity == "candidate" else "JobOrder"
                wanted = [k for k in self.fields if k.startswith(entity + "_")]
                select = ",".join(sorted({self.fields[k] for k in wanted}))
                url = f"{self.rest_url}/query/{ent}"
                resp = client.get(url, params={"BhRestToken": self.token,
                                               "fields": select, "where": "isDeleted=false"})
                self._raise_for(resp, ent)
                return resp.json().get("data", [])
            else:
                sobject = "Candidate__c" if entity == "candidate" else "JobOrder__c"
                wanted = [k for k in self.fields if k.startswith(entity + "_")]
                select = ", ".join(sorted({self.fields[k] for k in wanted}))
                soql = f"SELECT {select} FROM {sobject}"
                url = f"{self.instance_url}/services/data/{self.api_version}/query"
                resp = client.get(url, params={"q": soql},
                                  headers={"Authorization": f"Bearer {self.token}"})
                self._raise_for(resp, sobject)
                return resp.json().get("records", [])
        finally:
            if owned:
                client.close()

    @staticmethod
    def _raise_for(resp: httpx.Response, what: str) -> None:
        if resp.status_code >= 400:
            raise RuntimeError(f"CRM read of {what} failed ({resp.status_code}): {resp.text[:300]}")

    # -- mapping ----------------------------------------------------------

    def _map_candidate(self, row: dict) -> dict:
        f = self.fields
        return {
            "id": str(row.get(f["candidate_id"], "")),
            "name": row.get(f["candidate_name"]) or "Candidate",
            "skills": _split_skills(row.get(f["candidate_skills"])),
            "seniority": row.get(f["candidate_seniority"]),
            "work_pref": row.get(f["candidate_work_pref"]),
            "desired_comp": _to_int(row.get(f["candidate_comp"])),
            "location": row.get(f["candidate_location"]),
        }

    def _map_job(self, row: dict) -> dict:
        f = self.fields
        return {
            "id": str(row.get(f["job_id"], "")),
            "title": row.get(f["job_title"]) or "Role",
            "required_skills": _split_skills(row.get(f["job_required_skills"])),
            "nice_skills": _split_skills(row.get(f["job_nice_skills"])),
            "seniority": row.get(f["job_seniority"]),
            "work_pref": row.get(f["job_work_pref"]),
            "comp_min": _to_int(row.get(f["job_comp_min"])),
            "comp_max": _to_int(row.get(f["job_comp_max"])),
            "location": row.get(f["job_location"]),
        }

    # -- public interface (mirrors Repository) ----------------------------

    def candidates(self) -> list[dict]:
        return [self._map_candidate(r) for r in self._fetch_rows("candidate")]

    def job_orders(self) -> list[dict]:
        return [self._map_job(r) for r in self._fetch_rows("job")]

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
