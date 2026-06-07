"""Tests for closed-loop feedback (roadmap #5)."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from recruit_documenter.feedback import decision_note, record_decision  # noqa: E402
from recruit_documenter.schema import NoteType, Sentiment  # noqa: E402
from recruit_documenter.adapters.mock import LocalMockCRM  # noqa: E402

SL = {"client_name": "Acme Robotics", "job_title": "Senior Platform Engineer", "job_order_id": "J-2001"}
ENTRY = {"candidate_id": "C-1001", "candidate_name": "Dana Whitfield", "score": 92, "band": "strong"}


def test_decision_note_shapes_correctly():
    n = decision_note(SL, ENTRY, "selected", note="Client loved her.")
    assert n.candidate_id == "C-1001" and n.job_order_id == "J-2001"
    assert n.sentiment == Sentiment.POSITIVE
    assert "selected for interview" in n.summary and "Client loved her." in n.summary
    assert "Dana Whitfield" in n.subject


def test_rejected_is_negative_submitted_is_submission_type():
    assert decision_note(SL, ENTRY, "rejected").sentiment == Sentiment.NEGATIVE
    assert decision_note(SL, ENTRY, "submitted").note_type == NoteType.SUBMISSION


def test_record_decision_writes_for_real_decisions():
    crm = LocalMockCRM(os.path.join(tempfile.mkdtemp(), "crm.json"))
    ref = record_decision(crm, SL, ENTRY, "selected", "interview Tuesday")
    assert ref and ref["system"] == "mock"


def test_record_decision_skips_noise():
    crm = LocalMockCRM(os.path.join(tempfile.mkdtemp(), "crm.json"))
    assert record_decision(crm, SL, ENTRY, "candidate") is None
