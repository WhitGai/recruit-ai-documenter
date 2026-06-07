"""
Tests for the Slack/Teams intake webhook handler.

All offline: repo/store/adapter/poster are injected, so the full capture ->
document -> slate -> post-back path runs with no server, network, or tokens.
Covers the Slack setup handshake, normalization across sources, CRM note
writing, slate building when a known job is named, and the reply posted back.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from recruit_documenter.webhook import handle_intake_webhook, MockPoster  # noqa: E402
from recruit_documenter.repository import Repository  # noqa: E402
from recruit_documenter.shortlist import ShortlistStore  # noqa: E402
from recruit_documenter.adapters.mock import LocalMockCRM  # noqa: E402


def _deps():
    tmp = tempfile.mkdtemp()
    repo = Repository()  # sample_data
    store = ShortlistStore(os.path.join(tmp, "sl.json"))
    adapter = LocalMockCRM(os.path.join(tmp, "crm.json"))
    poster = MockPoster()
    return repo, store, adapter, poster


def test_slack_url_verification_echoes_challenge():
    res = handle_intake_webhook("slack", {"type": "url_verification", "challenge": "abc123"})
    assert res.challenge == "abc123"
    code, body = res.to_response()
    assert code == 200 and body == {"challenge": "abc123"}


def test_slack_slash_command_documents_and_builds_slate():
    repo, store, adapter, poster = _deps()
    payload = {"command": "/intake", "user_name": "hm_dana", "channel_id": "C42",
               "trigger_id": "T1",
               "text": "Need a Senior Platform Engineer for J-2001, remote, AWS/Terraform/K8s."}
    res = handle_intake_webhook("slack", payload, repo=repo, store=store,
                                adapter=adapter, poster=poster, auto_populate=3)
    assert res.note_ref and res.note_ref["system"] == "mock"     # documented to CRM
    assert res.shortlist_id is not None                          # slate built (J-2001 known)
    assert len(res.slate["entries"]) == 3
    assert len(poster.sent) == 1                                 # posted back once
    assert "Starting slate" in poster.sent[0]["text"]
    assert poster.sent[0]["channel"] == "C42"


def test_teams_activity_documents_without_job_builds_no_slate():
    repo, store, adapter, poster = _deps()
    payload = {"text": "General candidate availability update, no specific role.",
               "from": {"name": "Recruiter Sam"}, "conversation": {"id": "19:abc"}, "id": "m1"}
    res = handle_intake_webhook("teams", payload, repo=repo, store=store,
                                adapter=adapter, poster=poster)
    assert res.note_ref is not None                              # still documented
    assert res.shortlist_id is None                             # no known job named
    assert poster.sent[0]["channel"] == "19:abc"
    assert poster.sent[0]["thread"] == "m1"


def test_empty_text_is_ignored_gracefully():
    repo, store, adapter, poster = _deps()
    res = handle_intake_webhook("slack", {"event": {"text": "", "channel": "C1"}},
                                repo=repo, store=store, adapter=adapter, poster=poster)
    assert res.note_ref is None
    assert res.body.get("note") == "empty intake ignored"
    assert poster.sent == []


def test_slate_entries_are_ranked_desc():
    repo, store, adapter, poster = _deps()
    payload = {"command": "/intake", "text": "Fill J-2001 please", "channel_id": "C9"}
    res = handle_intake_webhook("slack", payload, repo=repo, store=store,
                                adapter=adapter, poster=poster, auto_populate=5)
    scores = [e["score"] for e in res.slate["entries"]]
    assert scores == sorted(scores, reverse=True)
