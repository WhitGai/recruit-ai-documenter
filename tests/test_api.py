"""
Tests for the hub API routing core (App) — offline, no socket needed.

Exercises the real store + matcher behind the endpoints: list, get-with-
components, status update, and submit-to-CRM. This is what makes the hub a live
app rather than a static snapshot, so it gets the same test rigor as the engine.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from recruit_documenter.api import App  # noqa: E402
from recruit_documenter.repository import Repository  # noqa: E402
from recruit_documenter.shortlist import ShortlistStore  # noqa: E402
from recruit_documenter.seed import seed_demo  # noqa: E402


def _app():
    tmp = tempfile.mkdtemp()
    os.environ["RECRUIT_MOCK_STORE"] = os.path.join(tmp, "crm.json")
    store = ShortlistStore(os.path.join(tmp, "sl.json"))
    repo = Repository()
    sid = seed_demo(store, repo)
    return App(store=store, repo=repo), sid


def test_health():
    app, _ = _app()
    code, body, kind = app.get("/health")
    assert code == 200 and body == {"ok": True}


def test_list_and_get_with_components():
    app, sid = _app()
    code, lst, _ = app.get("/api/shortlists")
    assert code == 200 and lst[0]["id"] == sid and lst[0]["n"] == 6
    code, sl, _ = app.get(f"/api/shortlist/{sid}")
    assert code == 200 and len(sl["entries"]) == 6
    assert len(sl["entries"][0]["components"]) == 5          # enriched by matcher
    assert sl["entries"][0]["candidate"]["seniority"] == "senior"


def test_unknown_shortlist_404():
    app, _ = _app()
    code, body, _ = app.get("/api/shortlist/SL-nope")
    assert code == 404


def test_status_update_persists():
    app, sid = _app()
    cid = app.get(f"/api/shortlist/{sid}")[1]["entries"][1]["candidate_id"]
    code, sl, _ = app.post(f"/api/shortlist/{sid}/status", {"candidate_id": cid, "status": "rejected"})
    assert code == 200
    statuses = {e["candidate_id"]: e["status"] for e in sl["entries"]}
    assert statuses[cid] == "rejected"


def test_submit_writes_selected_to_crm():
    app, sid = _app()
    code, res, _ = app.post(f"/api/shortlist/{sid}/submit", {"crm": "mock"})
    assert code == 200 and res["submitted"] == 1          # Dana is pre-selected
    assert res["records"][0]["system"] == "mock"
    # after submit, the selected entry is marked submitted
    sl = app.get(f"/api/shortlist/{sid}")[1]
    assert any(e["status"] == "submitted" for e in sl["entries"])


def test_bad_status_field_400():
    app, sid = _app()
    code, body, _ = app.post(f"/api/shortlist/{sid}/status", {"candidate_id": "x"})
    assert code == 400


def test_add_candidate_from_mining():
    app, sid = _app()
    # someone strong who is NOT already on the slate
    mined = app.get(f"/api/shortlist/{sid}/mine")[1]["candidates"]
    assert mined, "expected at least one silver medalist"
    cid = mined[0]["candidate_id"]
    before = len(app.get(f"/api/shortlist/{sid}")[1]["entries"])
    code, sl, _ = app.post(f"/api/shortlist/{sid}/add", {"candidate_id": cid})
    assert code == 200
    ids = [e["candidate_id"] for e in sl["entries"]]
    assert cid in ids and len(sl["entries"]) == before + 1


def test_mine_excludes_shortlisted():
    app, sid = _app()
    ids_on_slate = {e["candidate_id"] for e in app.get(f"/api/shortlist/{sid}")[1]["entries"]}
    mined = app.get(f"/api/shortlist/{sid}/mine")[1]["candidates"]
    assert all(m["candidate_id"] not in ids_on_slate for m in mined)
