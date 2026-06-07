"""
The pipeline: raw recruiter input -> documented note + ranked matches -> CRM.

This is the orchestration layer an agent (or a cron job, or a webhook) would
call. It is deliberately thin: the hard logic lives in documenter.py and
matcher.py; this just sequences them and routes output to whichever CRM adapter
is selected.

CLI:
  python -m recruit_documenter.pipeline --demo
  python -m recruit_documenter.pipeline --intake sample_data/intake_call.txt --crm mock
"""

from __future__ import annotations

import argparse
import json
import os

from .documenter import document
from .matcher import rank_jobs_for_candidate, rank_candidates_for_job
from .schema import NoteType
from .adapters.base import CRMAdapter
from .adapters.mock import LocalMockCRM


def get_adapter(name: str) -> CRMAdapter:
    """Select a CRM adapter by name. Mock is always available; the others need creds."""
    name = (name or "mock").lower()
    if name == "mock":
        return LocalMockCRM()
    if name == "bullhorn":
        from .adapters.bullhorn import BullhornAdapter
        return BullhornAdapter()
    if name == "salesforce":
        from .adapters.salesforce import SalesforceAdapter
        return SalesforceAdapter()
    raise ValueError(f"Unknown CRM '{name}'. Options: mock, bullhorn, salesforce.")


def document_and_write(raw_text: str, note_type: NoteType, adapter: CRMAdapter,
                       candidate_id=None, job_order_id=None) -> dict:
    note = document(raw_text, note_type=note_type,
                    candidate_id=candidate_id, job_order_id=job_order_id)
    ref = adapter.write_note(note)
    return {"note": note.model_dump(), "crm_record": ref}


def _load(path: str):
    with open(path) as f:
        return json.load(f)


def run_demo() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    candidates = _load(os.path.join(root, "sample_data", "candidates.json"))
    jobs = _load(os.path.join(root, "sample_data", "job_orders.json"))
    with open(os.path.join(root, "sample_data", "intake_call.txt")) as f:
        transcript = f.read()

    adapter = LocalMockCRM(store_path=os.path.join(root, "mock_crm_store.json"))

    print("=" * 70)
    print("1. AUTO-DOCUMENT a screen call -> structured note -> CRM")
    print("=" * 70)
    result = document_and_write(
        transcript, NoteType.SCREEN, adapter, candidate_id=candidates[0]["id"],
    )
    note = result["note"]
    print(f"Subject : {note['subject']}")
    print(f"Skills  : {', '.join(note['key_skills']) or '(none detected)'}")
    print(f"Mood    : {note['sentiment']}")
    print(f"By      : {note['generated_by']}")
    print(f"Written : {result['crm_record']['system']} record {result['crm_record']['id']}")

    print("\n" + "=" * 70)
    print(f"2. MATCH {candidates[0]['name']} against open job orders")
    print("=" * 70)
    matches = rank_jobs_for_candidate(candidates[0], jobs, top_n=3)
    for m in matches:
        print(f"  [{m.score:>3}] {m.band:<8} {m.job_title}")
        print(f"        {m.rationale}")
        ref = adapter.write_match(m)
        print(f"        -> wrote {ref['system']} match {ref['id']}")

    print("\n" + "=" * 70)
    print(f"3. Reverse view: best candidates for '{jobs[0]['title']}'")
    print("=" * 70)
    for m in rank_candidates_for_job(candidates, jobs[0], top_n=3):
        print(f"  [{m.score:>3}] {m.band:<8} {m.candidate_name}")

    print(f"\nMock CRM store written to {adapter.store_path}")
    print("Set ANTHROPIC_API_KEY for real LLM documentation; --crm bullhorn|salesforce for live writes.")


def main() -> None:
    p = argparse.ArgumentParser(description="AI recruiting documenter + matcher")
    p.add_argument("--demo", action="store_true", help="Run the end-to-end demo on sample data")
    p.add_argument("--intake", help="Path to a raw interaction text file to document")
    p.add_argument("--crm", default="mock", help="Target CRM: mock | bullhorn | salesforce")
    p.add_argument("--candidate-id", default=None)
    p.add_argument("--job-order-id", default=None)
    args = p.parse_args()

    if args.demo or not args.intake:
        run_demo()
        return

    with open(args.intake) as f:
        raw = f.read()
    adapter = get_adapter(args.crm)
    out = document_and_write(raw, NoteType.GENERAL, adapter,
                             candidate_id=args.candidate_id, job_order_id=args.job_order_id)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
