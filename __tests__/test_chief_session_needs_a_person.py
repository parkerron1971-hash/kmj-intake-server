"""A calendar session is with one person; his own meeting is a task on its day.

Kevin's ninth test call (2026-12-02). "You can put it on my calendar and send me a text to remind me of that",
about his own staff meeting on Tuesday at 10. Chief wrote a calendar session with nobody, three times. The
database won't keep a session without the person it is with (sessions.contact_id is required), so each one
failed as "insert failed", and he heard "create session ×2 (I couldn't complete that just now — try again in a
moment.)". Trying again could never help.

  * a session with nobody named is refused before the database, in words that say why and where his own
    meeting goes;
  * a name that matches nobody is said as that, not as a database failure;
  * a session with a person is written as before;
  * the tool's own words and the guide say a session needs its person and his own meeting is a dated task.
"""
from __future__ import annotations

import asyncio

import pytest

import chief_of_staff as cos
import chief_prompt
import mcp_server

BIZ = {"id": "biz-1", "name": "Grace Chapel"}


@pytest.fixture
def calls(monkeypatch):
    seen = []

    async def _sb(client, method, path, body=None):
        seen.append((method, path, body))
        if method == "GET" and path.startswith("/contacts?id=eq.c-1"):
            return [{"id": "c-1", "name": "Dana Whitfield"}]
        if method == "GET" and "name=ilike.*Dana*" in path:
            return [{"id": "c-1", "name": "Dana Whitfield"}]
        if method == "GET" and path.startswith("/contacts"):
            return []
        if method == "POST" and path == "/sessions":
            return [{"id": "s-1", **(body or {})}]
        return None

    monkeypatch.setattr(cos, "_sb", _sb)
    return seen


def _run(action):
    return asyncio.run(cos.handle_create_session(None, BIZ, action))


def test_call_nines_own_meeting_is_refused_before_the_database(calls):
    out = _run({"type": "create_session", "title": "Staff meeting", "session_type": "meeting",
                "scheduled_for": "2026-12-08T10:00:00", "duration_minutes": 60})
    assert out["failed"] is True
    assert out["result"] == cos.SESSION_NEEDS_A_PERSON
    assert "try again" not in out["result"] and "couldn't complete" not in out["result"]
    assert not [c for c in calls if c[0] == "POST"]


def test_the_refusal_is_said_as_written_not_as_a_database_failure(calls):
    # _fail turns anything technical into "try again in a moment"; these words must pass through it whole.
    out = _run({"type": "create_session", "title": "Staff meeting", "scheduled_for": "2026-12-08"})
    assert out["result"].startswith("a calendar session is always with one person")
    assert out["result"].endswith("A meeting of your own goes on the calendar as a task on its day.")


def test_a_name_that_matches_nobody_is_said_as_that(calls):
    out = _run({"type": "create_session", "contact_name": "Jordan Ames", "scheduled_for": "2026-12-08T10:00:00"})
    assert out["failed"] is True
    assert out["result"] == "nobody named “Jordan Ames” is in your contacts, so nothing was added to the calendar."
    assert not [c for c in calls if c[0] == "POST"]


@pytest.mark.parametrize("who", [{"contact_id": "c-1"}, {"contact_name": "Dana"}])
def test_a_session_with_a_person_is_written_as_before(calls, who):
    out = _run({"type": "create_session", "title": "Coaching", "scheduled_for": "2026-12-08T15:00:00Z", **who})
    assert not out.get("failed") and out["session_id"] == "s-1"
    posted = [c for c in calls if c[0] == "POST"]
    assert len(posted) == 1 and posted[0][2]["contact_id"] == "c-1"


def test_the_tool_says_a_session_needs_its_person_and_sends_his_own_meeting_to_a_task():
    words, schema = mcp_server.WRITE_TOOL_SCHEMAS["create_session"][:2]
    assert "can't be saved without the person it is with" in words
    assert "create_task with due_date" in words
    assert "needed" in schema["properties"]["contact_id"]["description"]
    assert "Optional" not in schema["properties"]["contact_id"]["description"]


def test_the_guide_sends_his_own_meeting_to_a_dated_task():
    text = chief_prompt.__dict__.get("CHIEF_SYSTEM_PROMPT") or open(chief_prompt.__file__, encoding="utf-8").read()
    assert '"Put my staff meeting on my calendar Tuesday at 10" → create_task with due_date' in text
    assert "sessions and tasks are your words, not theirs" in text
