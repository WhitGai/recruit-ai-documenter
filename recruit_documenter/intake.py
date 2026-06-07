"""
Intake normalizer — the front door.

Recruiters live in Teams and Slack, so that is where intake should originate: a
hiring manager describes a role in a channel, or a recruiter drops screen notes,
and it flows straight into documentation. This module turns the wildly different
payloads those platforms send into one clean IntakeEvent the rest of the system
understands.

It is deliberately defensive. Webhook payloads drift and vary by configuration,
so each extractor checks the known field locations and degrades to a sane
default rather than throwing. Getting a note in slightly imperfect beats losing
the recruiter's words.

Supported sources:
  - "slack"  : Events API message payload OR slash-command form dict
  - "teams"  : Bot Framework Activity
  - "manual" : a plain string or {"text": ...}
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class IntakeEvent:
    text: str
    source: str                      # slack | teams | manual
    author: Optional[str] = None     # display name or id of who sent it
    channel: Optional[str] = None    # channel / conversation id or name
    external_id: Optional[str] = None  # platform message id, for idempotency/threading


def _first(d: dict, *paths: str) -> Optional[Any]:
    """Return the first present, non-empty value among dotted paths."""
    for path in paths:
        cur: Any = d
        ok = True
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                ok = False
                break
        if ok and cur not in (None, "", [], {}):
            return cur
    return None


def _normalize_slack(payload: dict) -> IntakeEvent:
    # Slash command (form-encoded dict) — flat fields.
    if "command" in payload or ("text" in payload and "event" not in payload and "user_id" in payload):
        return IntakeEvent(
            text=str(payload.get("text", "")).strip(),
            source="slack",
            author=payload.get("user_name") or payload.get("user_id"),
            channel=payload.get("channel_name") or payload.get("channel_id"),
            external_id=payload.get("trigger_id"),
        )
    # Events API message — text/user/channel live under "event".
    return IntakeEvent(
        text=str(_first(payload, "event.text", "text") or "").strip(),
        source="slack",
        author=_first(payload, "event.user", "user"),
        channel=_first(payload, "event.channel", "channel"),
        external_id=_first(payload, "event.ts", "event_id"),
    )


def _normalize_teams(payload: dict) -> IntakeEvent:
    # Bot Framework Activity.
    return IntakeEvent(
        text=str(_first(payload, "text") or "").strip(),
        source="teams",
        author=_first(payload, "from.name", "from.id"),
        channel=_first(payload, "conversation.id", "channelData.teamsChannelId"),
        external_id=_first(payload, "id", "replyToId"),
    )


def normalize_intake(source: str, payload: Any) -> IntakeEvent:
    """Normalize a raw intake payload from any supported source.

    Args:
        source: "slack" | "teams" | "manual"
        payload: the platform payload (dict) or a plain string for manual intake.
    Returns:
        IntakeEvent with a guaranteed text field (may be empty if none found).
    """
    source = (source or "manual").lower()
    if isinstance(payload, str):
        return IntakeEvent(text=payload.strip(), source="manual")
    if not isinstance(payload, dict):
        raise ValueError("payload must be a dict or a string")

    if source == "slack":
        return _normalize_slack(payload)
    if source == "teams":
        return _normalize_teams(payload)
    # manual / unknown
    return IntakeEvent(
        text=str(payload.get("text", "")).strip(),
        source="manual",
        author=payload.get("author"),
        channel=payload.get("channel"),
    )


def is_slack_url_verification(payload: dict) -> Optional[str]:
    """Slack verifies a webhook URL by POSTing a challenge. Return it if present.

    A webhook handler should echo this value back before processing events.
    """
    if isinstance(payload, dict) and payload.get("type") == "url_verification":
        return payload.get("challenge")
    return None
