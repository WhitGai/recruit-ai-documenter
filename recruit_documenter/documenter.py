"""
The auto-documenter.

Takes raw recruiter input — a call transcript, screening shorthand, a pasted
resume blurb — and returns a clean StructuredNote ready to write to a CRM.

Two execution paths:
  1. LLM path (default when ANTHROPIC_API_KEY is set): Claude reads the raw text
     and returns structured JSON conforming to StructuredNote. This is where the
     real lift is — turning messy human input into consistent, queryable records.
  2. Offline path (no key, or force_offline=True): a deterministic extractive
     pass produces a usable note so the pipeline runs anywhere, including a
     reviewer's machine with no credentials. Clearly labeled as offline so it is
     never mistaken for the model's judgment.

The prompt and schema here are a clean-room design — a generic staffing
documenter, not any one employer's internal implementation.
"""

from __future__ import annotations

import json
import os
import re
from typing import Optional

from .schema import StructuredNote, NoteType, Sentiment, ActionItem

DEFAULT_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")

SYSTEM_PROMPT = """You are a staffing documentation assistant for recruiters.
Given the raw text of a recruiter interaction, produce a single JSON object that
documents it cleanly for a CRM. Be accurate and conservative: never invent
skills, commitments, or facts that are not supported by the text. If something
is ambiguous, leave it out rather than guessing.

Return ONLY a JSON object, no prose, no markdown fences, matching this shape:
{
  "note_type": "intake|screen|interview|submission|general",
  "subject": "one-line headline",
  "summary": "2-5 sentence prose summary a recruiter would actually read",
  "key_skills": ["skill", ...],
  "sentiment": "positive|neutral|negative|mixed",
  "follow_ups": [{"description": "...", "owner": "recruiter|candidate|client", "due": "optional"}]
}"""


def _strip_fences(text: str) -> str:
    return re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()


def _build_note_from_payload(payload: dict, candidate_id, job_order_id, generated_by) -> StructuredNote:
    return StructuredNote(
        note_type=NoteType(payload.get("note_type", "general")),
        subject=payload.get("subject", "Recruiter note"),
        summary=payload.get("summary", "").strip(),
        key_skills=[s.strip() for s in payload.get("key_skills", []) if s.strip()],
        sentiment=Sentiment(payload.get("sentiment", "neutral")),
        follow_ups=[ActionItem(**a) if isinstance(a, dict) else ActionItem(description=str(a))
                    for a in payload.get("follow_ups", [])],
        candidate_id=candidate_id,
        job_order_id=job_order_id,
        generated_by=generated_by,
    )


# Small, dependency-free skill lexicon for the offline path. The LLM path is not
# limited to this list — this only exists so the demo produces something sane
# without a key.
_SKILL_LEXICON = [
    "python", "java", "javascript", "typescript", "react", "node", "sql", "aws",
    "azure", "gcp", "kubernetes", "docker", "terraform", "salesforce", "bullhorn",
    "power bi", "tableau", "excel", "project management", "agile", "scrum",
    "machine learning", "nlp", "data engineering", "etl", "rpa", "copilot",
    "recruiting", "sourcing", "account management", "sales", "customer success",
]

_POS = {"great", "strong", "excellent", "impressive", "enthusiastic", "perfect", "love", "ideal"}
_NEG = {"concern", "weak", "gap", "hesitant", "overqualified", "underqualified", "risk", "not a fit"}


def _offline_document(raw_text: str, note_type, candidate_id, job_order_id) -> StructuredNote:
    text = raw_text.strip()
    low = text.lower()
    skills = sorted({s for s in _SKILL_LEXICON if s in low})

    sentences = re.split(r"(?<=[.!?])\s+", text)
    summary = " ".join(sentences[:3]).strip() or text[:300]

    pos = sum(low.count(w) for w in _POS)
    neg = sum(low.count(w) for w in _NEG)
    if pos and neg:
        sentiment = Sentiment.MIXED
    elif pos > neg:
        sentiment = Sentiment.POSITIVE
    elif neg > pos:
        sentiment = Sentiment.NEGATIVE
    else:
        sentiment = Sentiment.NEUTRAL

    follow_ups = []
    for s in sentences:
        if re.search(r"\b(follow up|send|schedule|submit|call back|check|confirm)\b", s, re.I):
            follow_ups.append(ActionItem(description=s.strip()))

    subject = (sentences[0][:80] + "…") if sentences and len(sentences[0]) > 80 else (sentences[0] if sentences else "Recruiter note")

    return StructuredNote(
        note_type=note_type,
        subject=subject,
        summary=summary,
        key_skills=skills,
        sentiment=sentiment,
        follow_ups=follow_ups[:5],
        candidate_id=candidate_id,
        job_order_id=job_order_id,
        generated_by="recruit-ai-documenter (offline heuristic)",
    )


def document(
    raw_text: str,
    note_type: NoteType = NoteType.GENERAL,
    candidate_id: Optional[str] = None,
    job_order_id: Optional[str] = None,
    force_offline: bool = False,
    model: str = DEFAULT_MODEL,
) -> StructuredNote:
    """Convert raw recruiter input into a StructuredNote.

    Uses Claude when ANTHROPIC_API_KEY is present; otherwise falls back to a
    deterministic offline pass. The return type is identical either way, so the
    rest of the pipeline never branches on which path produced the note.
    """
    if not raw_text or not raw_text.strip():
        raise ValueError("raw_text is empty — nothing to document.")

    use_llm = (not force_offline) and bool(os.environ.get("ANTHROPIC_API_KEY"))
    if not use_llm:
        return _offline_document(raw_text, note_type, candidate_id, job_order_id)

    try:
        import anthropic
        client = anthropic.Anthropic()
        resp = client.messages.create(
            model=model,
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=[{
                "role": "user",
                "content": f"note_type hint: {note_type.value}\n\nRaw interaction:\n{raw_text}",
            }],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        payload = json.loads(_strip_fences(text))
        return _build_note_from_payload(payload, candidate_id, job_order_id,
                                        generated_by=f"recruit-ai-documenter ({model})")
    except Exception:
        # If the model path fails for any reason, degrade gracefully rather than
        # losing the recruiter's note. Accuracy over bravado: a labeled offline
        # note beats a dropped one.
        note = _offline_document(raw_text, note_type, candidate_id, job_order_id)
        note.generated_by = "recruit-ai-documenter (offline fallback after LLM error)"
        return note
