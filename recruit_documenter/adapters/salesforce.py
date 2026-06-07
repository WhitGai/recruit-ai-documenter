"""
Salesforce adapter.

Writes a StructuredNote as a Task (Salesforce's native activity-logging object —
what "log a call/note against a record" maps to), and a MatchResult as a Task on
the candidate's Contact linked to the related opportunity/job record.

Grounded in the Salesforce REST API:
  - Create a record:  POST {instance_url}/services/data/{version}/sobjects/Task
                      with field values in the JSON body. Returns {"id","success"}.
  - Auth:             OAuth 2.0 bearer token + per-org instance_url.

Like the Bullhorn adapter, this takes an already-issued access_token +
instance_url rather than embedding the org-specific OAuth flow. Set them via env.

NOTE: Requires live Salesforce credentials; not run against a real org here.
WhoId/WhatId expect Salesforce 15/18-char ids. Map your candidate/job ids to
Salesforce Contact/custom-object ids before writing in production.
"""

from __future__ import annotations

import os

import httpx

from .base import CRMAdapter
from ..schema import StructuredNote, MatchResult

DEFAULT_API_VERSION = os.environ.get("SALESFORCE_API_VERSION", "v60.0")


class SalesforceAdapter(CRMAdapter):
    name = "salesforce"

    def __init__(self, instance_url: str | None = None, access_token: str | None = None,
                 api_version: str = DEFAULT_API_VERSION, timeout: float = 30.0):
        self.instance_url = (instance_url or os.environ.get("SALESFORCE_INSTANCE_URL", "")).rstrip("/")
        self.token = access_token or os.environ.get("SALESFORCE_ACCESS_TOKEN", "")
        self.api_version = api_version
        self.timeout = timeout
        if not self.instance_url or not self.token:
            raise RuntimeError(
                "SalesforceAdapter needs SALESFORCE_INSTANCE_URL and SALESFORCE_ACCESS_TOKEN. "
                "Obtain them via the Salesforce OAuth 2.0 flow, or use the mock adapter."
            )

    def _create(self, sobject: str, fields: dict) -> dict:
        url = f"{self.instance_url}/services/data/{self.api_version}/sobjects/{sobject}"
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, headers=headers, json=fields)
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Salesforce {sobject} create failed ({resp.status_code}): {resp.text[:300]}"
                )
            return resp.json()

    def write_note(self, note: StructuredNote) -> dict:
        fields = {
            "Subject": note.subject[:255],
            "Description": note.to_comment_text(),
            "Status": "Completed",
            "Type": "Call",
        }
        if note.candidate_id:          # Contact/Lead the activity is about
            fields["WhoId"] = note.candidate_id
        if note.job_order_id:          # related Account/Opportunity/custom object
            fields["WhatId"] = note.job_order_id

        result = self._create("Task", fields)
        new_id = result.get("id")
        return {"id": new_id, "system": self.name,
                "url": f"{self.instance_url}/{new_id}"}

    def write_match(self, match: MatchResult) -> dict:
        fields = {
            "Subject": f"AI match: {match.candidate_name} -> {match.job_title} ({match.score}, {match.band})",
            "Description": match.rationale,
            "Status": "Open",
            "Type": "Other",
        }
        if match.candidate_id:
            fields["WhoId"] = match.candidate_id
        if match.job_order_id:
            fields["WhatId"] = match.job_order_id
        result = self._create("Task", fields)
        new_id = result.get("id")
        return {"id": new_id, "system": self.name,
                "url": f"{self.instance_url}/{new_id}"}
