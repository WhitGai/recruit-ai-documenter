"""
The CRM adapter contract.

Every target CRM implements this interface. The pipeline talks only to this
abstraction, so adding a third system (Greenhouse, HubSpot, a custom ATS) is a
new file, not a rewrite. This is the seam that turns "I built a Bullhorn
integration" into "I built CRM-agnostic recruiting automation."
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..schema import StructuredNote, MatchResult


class CRMAdapter(ABC):
    """Write recruiter artifacts into a specific CRM."""

    name: str = "crm"

    @abstractmethod
    def write_note(self, note: StructuredNote) -> dict:
        """Persist a StructuredNote. Returns {'id': ..., 'system': ..., 'url': ...}."""
        raise NotImplementedError

    @abstractmethod
    def write_match(self, match: MatchResult) -> dict:
        """Persist a candidate<->job association/submission. Returns a record ref."""
        raise NotImplementedError
