"""Tests for the intake normalizer and the shortlist store."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from recruit_documenter.intake import normalize_intake, is_slack_url_verification  # noqa: E402
from recruit_documenter.shortlist import ShortlistStore, ShortlistEntry  # noqa: E402


# -- intake ----------------------------------------------------------------

def test_slack_events_api_message():
    payload = {
        "team_id": "T1", "event": {"type": "message", "channel": "C9",
                                   "user": "U42", "text": "Need a senior SRE, remote", "ts": "123.45"},
        "type": "event_callback",
    }
    ev = normalize_intake("slack", payload)
    assert ev.text == "Need a senior SRE, remote"
    assert ev.author == "U42"
    assert ev.channel == "C9"
    assert ev.source == "slack"


def test_slack_slash_command():
    payload = {"command": "/intake", "text": "Backend role, Python, hybrid",
               "user_name": "whit", "channel_name": "hiring", "user_id": "U1"}
    ev = normalize_intake("slack", payload)
    assert ev.text == "Backend role, Python, hybrid"
    assert ev.author == "whit"
    assert ev.channel == "hiring"


def test_teams_activity():
    payload = {"type": "message", "text": "Looking for a Salesforce lead",
               "from": {"id": "29:abc", "name": "Hiring Manager"},
               "conversation": {"id": "19:xyz"}, "id": "act-1"}
    ev = normalize_intake("teams", payload)
    assert ev.text == "Looking for a Salesforce lead"
    assert ev.author == "Hiring Manager"
    assert ev.channel == "19:xyz"
    assert ev.source == "teams"


def test_manual_string_and_dict():
    assert normalize_intake("manual", "just text").text == "just text"
    assert normalize_intake("manual", {"text": "dict text"}).text == "dict text"


def test_slack_url_verification_challenge():
    assert is_slack_url_verification({"type": "url_verification", "challenge": "abc"}) == "abc"
    assert is_slack_url_verification({"type": "event_callback"}) is None


# -- shortlist --------------------------------------------------------------

def _store():
    f = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    f.close()
    os.remove(f.name)  # ShortlistStore creates it fresh
    return ShortlistStore(f.name)


def test_shortlist_create_add_status_flow():
    s = _store()
    sl = s.create("Acme", "J-2001", "Senior Platform Engineer")
    s.add_entry(sl.id, ShortlistEntry("C-1001", "Dana", 92, "strong", "great fit"))
    s.add_entry(sl.id, ShortlistEntry("C-1003", "Priya", 61, "possible", "partial fit"))
    got = s.get(sl.id)
    assert len(got["entries"]) == 2
    # sorted by score desc
    assert got["entries"][0]["candidate_name"] == "Dana"
    # status flow
    s.set_status(sl.id, "C-1001", "selected", note="client loved her")
    assert s.get(sl.id)["entries"][0]["status"] == "selected"
    assert s.get(sl.id)["entries"][0]["note"] == "client loved her"


def test_shortlist_rejects_duplicate_and_bad_status():
    s = _store()
    sl = s.create("Acme", "J-2001", "Role")
    s.add_entry(sl.id, ShortlistEntry("C-1", "A", 80, "strong", "r"))
    try:
        s.add_entry(sl.id, ShortlistEntry("C-1", "A", 80, "strong", "r"))
        assert False, "should reject duplicate"
    except ValueError:
        pass
    try:
        s.set_status(sl.id, "C-1", "bogus")
        assert False, "should reject bad status"
    except ValueError:
        pass


def test_shortlist_remove():
    s = _store()
    sl = s.create("Acme", "J-2001", "Role")
    s.add_entry(sl.id, ShortlistEntry("C-1", "A", 80, "strong", "r"))
    s.remove_entry(sl.id, "C-1")
    assert s.get(sl.id)["entries"] == []
