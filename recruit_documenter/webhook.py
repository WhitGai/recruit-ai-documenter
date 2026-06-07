"""
Slack / Teams intake webhook — the live capture layer.

A hiring manager drops a role in a channel; this turns that message into a
documented CRM note and, when the message names a known job order, a starting
slate posted back into the thread. It is deliberately thin: all the reasoning
already exists (normalize_intake -> document -> matcher -> ShortlistStore); this
just wires a webhook to it.

The handler is a pure function so it is fully testable without a server or
network. The only credentialed part is posting the reply back to Slack/Teams,
which is isolated behind a ThreadPoster — the mock poster records messages, the
live posters need your bot tokens (see .env.example). Receiving and processing
work today; going live is auth, not logic.

Flow:
  1. Slack URL verification -> echo the challenge (setup handshake).
  2. normalize_intake(source, payload) -> IntakeEvent.
  3. document(text) -> StructuredNote -> CRM note (mock by default).
  4. If a known job order id appears in the text, build an auto-populated
     shortlist and render a slate message.
  5. Post the confirmation (+ slate) back via the ThreadPoster.
"""

from __future__ import annotations

import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

from .intake import normalize_intake, is_slack_url_verification
from .documenter import document
from .schema import NoteType
from .repository import get_repository
from .shortlist import ShortlistStore, ShortlistEntry
from .matcher import rank_candidates_for_job
from .adapters.mock import LocalMockCRM


# --------------------------------------------------------------------------- #
# Posting back to the thread (the only credentialed seam)                       #
# --------------------------------------------------------------------------- #

class ThreadPoster(ABC):
    @abstractmethod
    def post(self, channel: Optional[str], text: str, thread: Optional[str] = None) -> dict:
        raise NotImplementedError


class MockPoster(ThreadPoster):
    """Records what would be posted. The default — runs with no credentials."""
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def post(self, channel, text, thread=None) -> dict:
        rec = {"channel": channel, "text": text, "thread": thread}
        self.sent.append(rec)
        return {"ok": True, "mock": True, **rec}


class SlackPoster(ThreadPoster):
    """Posts via Slack chat.postMessage. Needs SLACK_BOT_TOKEN."""
    def __init__(self, token: Optional[str] = None, timeout: float = 15.0):
        self.token = token or os.environ.get("SLACK_BOT_TOKEN", "")
        self.timeout = timeout
        if not self.token:
            raise RuntimeError("SlackPoster needs SLACK_BOT_TOKEN (xoxb-...). Use MockPoster offline.")

    def post(self, channel, text, thread=None) -> dict:
        payload = {"channel": channel, "text": text}
        if thread:
            payload["thread_ts"] = thread
        with httpx.Client(timeout=self.timeout) as c:
            r = c.post("https://slack.com/api/chat.postMessage", json=payload,
                       headers={"Authorization": f"Bearer {self.token}"})
            return r.json()


class TeamsPoster(ThreadPoster):
    """Posts to a Teams conversation via an incoming webhook URL (TEAMS_WEBHOOK_URL)."""
    def __init__(self, webhook_url: Optional[str] = None, timeout: float = 15.0):
        self.webhook_url = webhook_url or os.environ.get("TEAMS_WEBHOOK_URL", "")
        self.timeout = timeout
        if not self.webhook_url:
            raise RuntimeError("TeamsPoster needs TEAMS_WEBHOOK_URL. Use MockPoster offline.")

    def post(self, channel, text, thread=None) -> dict:
        with httpx.Client(timeout=self.timeout) as c:
            r = c.post(self.webhook_url, json={"text": text})
            return {"ok": r.status_code < 400, "status": r.status_code}


def get_poster(source: str) -> ThreadPoster:
    """Pick a live poster by source if its credentials exist, else MockPoster."""
    try:
        if source == "slack" and os.environ.get("SLACK_BOT_TOKEN"):
            return SlackPoster()
        if source == "teams" and os.environ.get("TEAMS_WEBHOOK_URL"):
            return TeamsPoster()
    except RuntimeError:
        pass
    return MockPoster()


# --------------------------------------------------------------------------- #
# Result                                                                         #
# --------------------------------------------------------------------------- #

@dataclass
class WebhookResult:
    status: int = 200
    challenge: Optional[str] = None          # set for Slack URL verification
    note_ref: Optional[dict] = None          # CRM record reference
    shortlist_id: Optional[str] = None
    slate: Optional[dict] = None             # shortlist dict, if built
    messages: list = field(default_factory=list)  # what was posted back
    body: dict = field(default_factory=dict)

    def to_response(self) -> tuple[int, Any]:
        if self.challenge is not None:
            return 200, {"challenge": self.challenge}
        return self.status, self.body


def _find_job_id(text: str, repo) -> Optional[str]:
    """Return a known job order id mentioned in the text, if any.

    Matches an explicit id token against the repository's job orders, so we only
    build a slate when the role is real — no guessing at intent.
    """
    if not text:
        return None
    try:
        known = {str(j.get("id")) for j in repo.job_orders()}
    except Exception:
        return None
    for token in re.findall(r"[A-Za-z]+-?\d+", text):
        if token in known:
            return token
    return None


def _slate_message(sl: dict) -> str:
    head = f"Starting slate for *{sl['job_title']}* — {sl['client_name']} ({len(sl['entries'])} candidates):"
    rows = [f"{i+1}. {e['candidate_name']} — {e['score']} ({e['band']})"
            for i, e in enumerate(sl["entries"])]
    return "\n".join([head, *rows]) if rows else head


def handle_intake_webhook(
    source: str,
    payload: Any,
    *,
    repo=None,
    store: Optional[ShortlistStore] = None,
    adapter=None,
    poster: Optional[ThreadPoster] = None,
    auto_populate: int = 3,
    crm_note: bool = True,
) -> WebhookResult:
    """Process one inbound Slack/Teams/manual intake. Pure and testable.

    Dependencies are injected (repo/store/adapter/poster) so tests run fully
    offline; in production the defaults read env-configured stores and pick a
    live poster when tokens are present.
    """
    # 1. Slack setup handshake.
    challenge = is_slack_url_verification(payload) if isinstance(payload, dict) else None
    if challenge is not None:
        return WebhookResult(challenge=challenge)

    repo = repo or get_repository()
    store = store or ShortlistStore(os.environ.get("RECRUIT_SHORTLIST_STORE", "shortlists.json"))
    adapter = adapter or LocalMockCRM(os.environ.get("RECRUIT_MOCK_STORE", "mock_crm_store.json"))
    poster = poster or get_poster(source)

    # 2. Normalize.
    event = normalize_intake(source, payload)
    if not event.text:
        return WebhookResult(status=200, body={"ok": True, "note": "empty intake ignored"})

    # 3. Document -> CRM note.
    note_ref = None
    if crm_note:
        note = document(event.text, note_type=NoteType.INTAKE)
        note_ref = adapter.write_note(note)

    # 4. Build a slate if a real job order is named.
    slate = None
    shortlist_id = None
    job_id = _find_job_id(event.text, repo)
    if job_id and auto_populate > 0:
        job = repo.get_job(job_id)
        client_name = event.author or event.channel or "Client"
        sl = store.create(client_name=client_name, job_order_id=job_id, job_title=job["title"])
        for r in rank_candidates_for_job(repo.candidates(), job, top_n=auto_populate):
            store.add_entry(sl.id, ShortlistEntry(
                candidate_id=r.candidate_id, candidate_name=r.candidate_name,
                score=r.score, band=r.band, rationale=r.rationale))
        slate = store.get(sl.id)
        shortlist_id = sl.id

    # 5. Post back to the thread.
    confirm = "Documented your intake."
    if note_ref:
        confirm += f" ({note_ref['system']} note {note_ref['id']})"
    text = confirm if slate is None else confirm + "\n\n" + _slate_message(slate)
    posted = poster.post(event.channel, text, thread=event.external_id)

    return WebhookResult(
        status=200, note_ref=note_ref, shortlist_id=shortlist_id, slate=slate,
        messages=[posted],
        body={"ok": True, "documented": bool(note_ref), "shortlist_id": shortlist_id},
    )
