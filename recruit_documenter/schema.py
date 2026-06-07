"""
The structured artifacts the system produces.

Everything downstream — CRM writes, matching, the UI — depends on these shapes,
so they live in one place. The documenter fills a StructuredNote from raw input;
the matcher emits MatchResults; the adapters translate both into Bullhorn or
Salesforce records. Define the contract once, target many systems.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class NoteType(str, Enum):
    INTAKE = "intake"            # client/hiring-manager intake on a job
    SCREEN = "screen"            # candidate phone screen
    INTERVIEW = "interview"      # interview debrief
    SUBMISSION = "submission"    # candidate submitted to a job
    GENERAL = "general"


class Sentiment(str, Enum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    MIXED = "mixed"


class ActionItem(BaseModel):
    description: str = Field(..., description="What needs to happen")
    owner: str = Field(default="recruiter", description="Who owns it")
    due: Optional[str] = Field(default=None, description="Optional due date or relative timing")


class StructuredNote(BaseModel):
    """The documented output of a recruiter interaction, CRM-ready.

    This is what gets written into Bullhorn (as a Note) or Salesforce (as a
    Task/activity). Keeping it CRM-agnostic is the point: the recruiter's words
    become one clean object, and each adapter renders it natively.
    """
    note_type: NoteType = NoteType.GENERAL
    subject: str = Field(..., description="One-line headline for the note")
    summary: str = Field(..., description="Tight prose summary a recruiter would actually read")
    key_skills: list[str] = Field(default_factory=list, description="Skills surfaced in the conversation")
    sentiment: Sentiment = Sentiment.NEUTRAL
    follow_ups: list[ActionItem] = Field(default_factory=list)
    candidate_id: Optional[str] = Field(default=None, description="CRM id of the related candidate, if known")
    job_order_id: Optional[str] = Field(default=None, description="CRM id of the related job order, if known")
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    generated_by: str = Field(default="recruit-ai-documenter", description="Provenance — human or model")

    def to_comment_text(self) -> str:
        """Flatten to a readable note body shared across CRM targets."""
        lines = [self.summary.strip(), ""]
        if self.key_skills:
            lines.append("Skills: " + ", ".join(self.key_skills))
        if self.follow_ups:
            lines.append("Follow-ups:")
            for a in self.follow_ups:
                due = f" (due {a.due})" if a.due else ""
                lines.append(f"  - {a.description} [{a.owner}]{due}")
        lines.append("")
        lines.append(f"Sentiment: {self.sentiment.value} · auto-documented by {self.generated_by}")
        return "\n".join(lines)


class MatchComponent(BaseModel):
    """One explainable contributor to a match score."""
    name: str
    score: float = Field(..., ge=0, le=1)
    weight: float = Field(..., ge=0, le=1)
    detail: str


class MatchResult(BaseModel):
    """A candidate <-> job order match with a transparent rationale.

    Recruiters trust matches they can see the reasoning behind, so the score is
    never a bare number — it always carries its components and a plain-language
    rationale. No black box.
    """
    candidate_id: str
    job_order_id: str
    candidate_name: str
    job_title: str
    score: int = Field(..., ge=0, le=100)
    band: str = Field(..., description="strong | possible | weak")
    components: list[MatchComponent] = Field(default_factory=list)
    rationale: str = ""
