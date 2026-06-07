"""
Tests for the CRM-backed repository.

These exercise the real query-building and response-mapping code against a
mocked httpx transport — no live org, no network — so the path that reads
candidates/jobs from Bullhorn and Salesforce is actually covered. The proof that
matters: rows pulled from a CRM map into the exact shape the matcher consumes,
and ranking works end-to-end on CRM-sourced data.
"""

import os
import sys

import httpx
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from recruit_documenter.crm_repository import CRMRepository  # noqa: E402
from recruit_documenter.matcher import rank_candidates_for_job  # noqa: E402


# --- fake CRM responses ----------------------------------------------------

BULLHORN_CANDIDATES = {"data": [
    {"id": 101, "name": "Dana Whitfield", "skillSet": "Python;AWS;Terraform;Kubernetes",
     "seniorityLevel": "senior", "workPreference": "remote", "desiredSalary": 165000, "city": "San Diego"},
    {"id": 102, "name": "Tobias Fenn", "skillSet": "Java, Spring, AWS",
     "seniorityLevel": "senior", "workPreference": "onsite", "desiredSalary": 160000, "city": "Seattle"},
]}
BULLHORN_JOBS = {"data": [
    {"id": 2001, "title": "Senior Platform Engineer", "requiredSkills": "Python;AWS;Terraform;Kubernetes",
     "niceToHaveSkills": "Docker", "seniorityLevel": "senior", "workPreference": "remote",
     "salaryMin": 150000, "salaryMax": 185000, "city": "Remote"},
]}
SF_CANDIDATES = {"records": [
    {"Id": "003aaa", "Name": "Priya Anand", "Skills__c": "Python,AWS,Kubernetes",
     "Seniority__c": "senior", "Work_Preference__c": "hybrid", "Desired_Comp__c": 172000, "Location__c": "Austin"},
]}
SF_JOBS = {"records": [
    {"Id": "a01xx", "Name": "Senior Platform Engineer", "Required_Skills__c": "Python,AWS,Terraform,Kubernetes",
     "Nice_Skills__c": "Docker", "Seniority__c": "senior", "Work_Preference__c": "remote",
     "Comp_Min__c": 150000, "Comp_Max__c": 185000, "Location__c": "Remote"},
]}


def _bullhorn_client():
    def handler(req: httpx.Request) -> httpx.Response:
        assert "BhRestToken" in req.url.params
        if "/query/Candidate" in str(req.url):
            return httpx.Response(200, json=BULLHORN_CANDIDATES)
        if "/query/JobOrder" in str(req.url):
            return httpx.Response(200, json=BULLHORN_JOBS)
        return httpx.Response(404, json={})
    return httpx.Client(transport=httpx.MockTransport(handler))


def _salesforce_client():
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("Authorization", "").startswith("Bearer ")
        q = req.url.params.get("q", "")
        if "Candidate__c" in q:
            return httpx.Response(200, json=SF_CANDIDATES)
        if "JobOrder__c" in q:
            return httpx.Response(200, json=SF_JOBS)
        return httpx.Response(404, json={})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_bullhorn_candidates_map_to_matcher_shape():
    repo = CRMRepository("bullhorn", client=_bullhorn_client(), rest_url="https://bh.example/rest", bh_rest_token="tok")
    cands = repo.candidates()
    assert len(cands) == 2
    dana = cands[0]
    assert dana["id"] == "101" and dana["name"] == "Dana Whitfield"
    assert dana["skills"] == ["Python", "AWS", "Terraform", "Kubernetes"]   # ';' split
    assert dana["desired_comp"] == 165000 and isinstance(dana["desired_comp"], int)
    assert cands[1]["skills"] == ["Java", "Spring", "AWS"]                   # ', ' split


def test_bullhorn_end_to_end_ranking_on_crm_data():
    repo = CRMRepository("bullhorn", client=_bullhorn_client(), rest_url="https://bh.example/rest", bh_rest_token="tok")
    job = repo.get_job("2001")
    ranked = rank_candidates_for_job(repo.candidates(), job, top_n=5)
    assert ranked[0].candidate_name == "Dana Whitfield"   # full required-skill hit
    assert ranked[0].band == "strong"
    assert ranked[0].score > ranked[1].score


def test_salesforce_maps_and_ranks():
    repo = CRMRepository("salesforce", client=_salesforce_client(), instance_url="https://org.my.salesforce.com", access_token="tok")
    job = repo.get_job("a01xx")
    assert job["required_skills"] == ["Python", "AWS", "Terraform", "Kubernetes"]
    ranked = rank_candidates_for_job(repo.candidates(), job, top_n=5)
    assert ranked[0].candidate_name == "Priya Anand"


def test_custom_field_map_override():
    rows = {"data": [{"id": 7, "full_name": "X", "tags": "Go", "seniorityLevel": "mid",
                      "workPreference": "remote", "desiredSalary": 1, "city": "NYC"}]}
    def handler(req): return httpx.Response(200, json=rows)
    repo = CRMRepository("bullhorn", client=httpx.Client(transport=httpx.MockTransport(handler)),
                         rest_url="https://bh.example/rest", bh_rest_token="tok",
                         field_map={"candidate_name": "full_name", "candidate_skills": "tags"})
    c = repo.candidates()[0]
    assert c["name"] == "X" and c["skills"] == ["Go"]


def test_missing_candidate_raises():
    repo = CRMRepository("bullhorn", client=_bullhorn_client(), rest_url="https://bh.example/rest", bh_rest_token="tok")
    with pytest.raises(KeyError):
        repo.get_candidate("does-not-exist")


def test_http_error_surfaces():
    def handler(req): return httpx.Response(500, text="boom")
    repo = CRMRepository("salesforce", client=httpx.Client(transport=httpx.MockTransport(handler)),
                         instance_url="https://org.my.salesforce.com", access_token="tok")
    with pytest.raises(RuntimeError):
        repo.candidates()


def test_requires_creds_without_injected_client(monkeypatch):
    for v in ("BULLHORN_REST_URL", "BULLHORN_REST_TOKEN"):
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(RuntimeError):
        CRMRepository("bullhorn")


def test_bad_backend_rejected():
    with pytest.raises(ValueError):
        CRMRepository("greenhouse")
