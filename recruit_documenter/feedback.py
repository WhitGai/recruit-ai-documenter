"""
Closed-loop feedback (roadmap #5).

Client decisions shouldn't die in the hub. When a candidate is selected,
rejected, or submitted, that decision is worth a CRM note — so the next recruiter
to open the record sees what the client thought and why. This turns the hub from
a one-way slate into a closed loop: decisions flow back as documented activity,
not just submissions.

The note goes through the same StructuredNote contract and CRM adapters as
everything else, so it lands natively in Bullhorn or Salesforce (or the mock).
"""

from __future__ import annotations

from typing import Optional

from .schema import StructuredNote, NoteType, Sentiment

_SENTIMENT = {
    "selected": Sentiment.POSITIVE,
    "submitted": Sentiment.POSITIVE,
    "rejected": Sentiment.NEGATIVE,
    "candidate": Sentiment.NEUTRAL,
}


def decision_note(shortlist: dict, entry: dict, status: str,
                  note: Optional[str] = None) -> StructuredNote:
    """Build a CRM-ready note capturing a client decision on a candidate."""
    verb = {"selected": "selected for interview", "rejected": "passed on",
            "submitted": "submitted to client", "candidate": "moved back to slate"}.get(status, status)
    summary = (f"Client decision on {entry['candidate_name']} for "
               f"{shortlist.get('job_title','the role')} ({shortlist.get('client_name','client')}): "
               f"{verb}. Match score {entry.get('score','?')} ({entry.get('band','?')}).")
    if note:
        summary += f" Note: {note}"
    return StructuredNote(
        note_type=NoteType.SUBMISSION if status == "submitted" else NoteType.GENERAL,
        subject=f"{entry['candidate_name']} — {verb}",
        summary=summary,
        sentiment=_SENTIMENT.get(status, Sentiment.NEUTRAL),
        candidate_id=entry.get("candidate_id"),
        job_order_id=shortlist.get("job_order_id"),
        generated_by="recruit-ai-documenter (closed-loop)",
    )


def record_decision(adapter, shortlist: dict, entry: dict, status: str,
                    note: Optional[str] = None) -> dict | None:
    """Write the decision note to the CRM. Returns the record ref, or None on skip.

    Only the meaningful decisions are logged (selected / rejected / submitted) —
    moving a card back to the slate is not noise worth a CRM note.
    """
    if status not in ("selected", "rejected", "submitted"):
        return None
    return adapter.write_note(decision_note(shortlist, entry, status, note))
