"""On a call, a turn the person talked over is stopped and never saved (chief_call_turns).

Kevin's fourth test call, 2026-11-30. A 0.9 s pause ends his turn, so one sentence reached the server as two
turns:

    12:23:30.09  "OK."                           12:25:27.74  "OK, great."
    12:23:33.13  "That sounds good. So, one..."  12:25:31.83  "And what is today, Monday."

Each first half started Chief talking over him 1.4 to 1.7 s later, ran on for 19 s and 14 s after he
interrupted it, and was saved with a reply he never heard (one was "Sorry, I couldn't confirm that answer").

Pins:
  * a new call turn from the same login at the same business supersedes the one still running, and stops it
    when it has changed nothing; a turn that changed something is never stopped
  * a typed chat, another login, another business and a finished turn are never touched; the switch turns it off
  * "OK.", "OK, great.", "That sounds good." wait a beat before the first sound; "yes" and "go ahead" do not
  * through the real stream endpoint: the first half says nothing and saves nothing, and the second half runs
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import sys
import time
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402

import chief_call_turns as turns  # noqa: E402
import chief_of_staff as cos  # noqa: E402

BIZ = "11111111-1111-4111-8111-111111111111"
USER = "22222222-2222-2222-2222-222222222222"
SESSION = SimpleNamespace(user=SimpleNamespace(id=USER), token="jwt")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("CHIEF_CALL_TURNS", raising=False)
    monkeypatch.setenv("CHIEF_CALL_ACK_HOLD_MS", "120")
    turns._LIVE.clear()
    yield
    turns._LIVE.clear()


# ── the rule ─────────────────────────────────────────────────────────────────────────────────────────

def test_a_new_call_turn_stops_the_one_still_running():
    async def go():
        first = turns.begin(USER, BIZ, "r1", voice=True)
        task = asyncio.ensure_future(asyncio.sleep(30))
        turns.attach(first, task)
        second = turns.begin(USER, BIZ, "r2", voice=True)
        await asyncio.sleep(0)
        with pytest.raises(asyncio.CancelledError):
            await task
        return first, second
    first, second = asyncio.run(go())
    assert first.superseded and first.done and not second.superseded
    assert turns._LIVE[(USER, BIZ)] is second


def test_a_turn_that_changed_something_is_never_stopped():
    async def go():
        first = turns.begin(USER, BIZ, "r1", voice=True)

        async def work():
            token = turns.TURN.set(first)
            try:
                turns.note_change()          # the door, before a write
                await asyncio.sleep(0.05)
                return "saved"
            finally:
                turns.TURN.reset(token)
        task = asyncio.ensure_future(work())
        turns.attach(first, task)
        await asyncio.sleep(0)
        turns.begin(USER, BIZ, "r2", voice=True)
        return first, await task
    first, result = asyncio.run(go())
    assert first.superseded and first.changed and result == "saved"


def test_a_turn_superseded_before_it_starts_is_stopped_as_it_starts():
    async def go():
        first = turns.begin(USER, BIZ, "r1", voice=True)
        turns.begin(USER, BIZ, "r2", voice=True)
        task = asyncio.ensure_future(asyncio.sleep(30))
        turns.attach(first, task)
        await asyncio.sleep(0)
        return task.cancelled()
    assert asyncio.run(go()) is True


def test_who_is_never_touched(monkeypatch):
    async def go():
        mine = turns.begin(USER, BIZ, "r1", voice=True)
        task = asyncio.ensure_future(asyncio.sleep(0.05))
        turns.attach(mine, task)
        assert turns.begin(USER, BIZ, "typed", voice=False) is None            # a typed chat
        assert turns.begin("someone-else", BIZ, "r2", voice=True) is not None  # another login
        assert turns.begin(USER, "another-church", "r3", voice=True) is not None
        assert turns.begin(None, BIZ, "r4", voice=True) is None
        assert not mine.superseded
        await task
        assert mine.done
        later = turns.begin(USER, BIZ, "r5", voice=True)                       # the first one had finished
        assert not mine.superseded and not later.superseded
        old = turns.begin(USER, "old-church", "r6", voice=True)
        old.started -= turns.LIVE_S + 1
        turns.begin(USER, "old-church", "r7", voice=True)
        assert not old.superseded, "a turn from minutes ago is not 'still being said'"
    asyncio.run(go())
    monkeypatch.setenv("CHIEF_CALL_TURNS", "off")
    assert turns.begin(USER, BIZ, "r8", voice=True) is None
    assert turns.note_change() is None and turns.superseded() is False


# ── a bare acknowledgment ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("message,ack", [
    ("OK.", True), ("OK, great.", True), ("That sounds good.", True), ("Alright then.", True), ("Okay", True),
    ("Yes.", False), ("Go ahead.", False), ("OK, send it.", False), ("OK, who leads prayer?", False),
    ("Thanks, that helps.", False), ("", False), (None, False),
])
def test_what_is_a_bare_acknowledgment(message, ack):
    assert turns.bare_ack(message) is ack


def test_a_bare_ok_waits_a_beat_and_the_rest_of_the_sentence_drops_it():
    async def go():
        t0 = time.monotonic()
        plain = turns.begin(USER, BIZ, "r1", voice=True)
        assert await turns.hold(plain, "Who's serving this Sunday?") is False
        assert time.monotonic() - t0 < 0.05, "a question is never held"
        ack = turns.begin(USER, "b2", "r2", voice=True)
        t1 = time.monotonic()
        assert await turns.hold(ack, "OK.") is False
        assert 0.1 <= time.monotonic() - t1 < 0.5, "held for the beat, then it goes on as before"
        first = turns.begin(USER, "b3", "r3", voice=True)

        async def rest_arrives():
            await asyncio.sleep(0.03)
            turns.begin(USER, "b3", "r4", voice=True)
        waiter = asyncio.ensure_future(rest_arrives())
        t2 = time.monotonic()
        dropped = await turns.hold(first, "OK, great.")
        await waiter
        assert dropped is True and time.monotonic() - t2 < 0.11
        assert await turns.hold(None, "OK.") is False
    asyncio.run(go())


# ── through the stream endpoint: the call's two split sentences ──────────────────────────────────────

def _run_split(monkeypatch, first_message, second_message, gap_s, first_takes_s=0.6, changes=False):
    """Two call turns `gap_s` apart through the real endpoint, with the full turn faked: it "saves" when it
    finishes. Returns (what each stream sent, what was saved)."""
    monkeypatch.setenv("CHIEF_ROUTER", "off")
    monkeypatch.setenv("ROUTER_LEDGER_ONLY", "off")
    monkeypatch.setattr(cos.chief_fast_track if hasattr(cos, "chief_fast_track") else __import__("chief_fast_track"),
                        "plan", lambda req, session: None)
    saved = []

    async def fake_chat(r, session):
        if changes:
            turns.note_change()
        await asyncio.sleep(first_takes_s if r.message == first_message else 0.02)
        saved.append(r.message)
        return {"response": "Answer to: " + r.message, "actions_taken": []}
    monkeypatch.setattr(cos, "chief_chat", fake_chat)

    async def stream(message, rid):
        req = cos.ChatRequest(business_id=BIZ, message=message, client_surface="voice", request_id=rid)
        resp = await cos.chief_chat_stream(req, SESSION)
        frames = []
        async for frame in resp.body_iterator:
            if frame.startswith("data: "):
                frames.append(json.loads(frame[6:]))
        return frames

    async def go():
        a = asyncio.ensure_future(stream(first_message, "a"))
        await asyncio.sleep(gap_s)
        b = asyncio.ensure_future(stream(second_message, "b"))
        return await a, await b
    first, second = asyncio.run(go())
    return first, second, saved


def test_ok_then_the_rest_of_the_sentence(monkeypatch):
    # "OK." then "That sounds good. So, one..." three seconds later (scaled down): the first half is
    # dropped inside its beat, says nothing and saves nothing.
    first, second, saved = _run_split(monkeypatch, "OK.", "That sounds good. So, one...", gap_s=0.05)
    # Nothing was said for the half he talked over: one empty final, so the app does not send it again.
    assert [f["type"] for f in first] == ["final"]
    assert first[0]["payload"]["response"] == "" and first[0]["payload"]["superseded"] is True
    assert saved == ["That sounds good. So, one..."]
    assert second[-1]["type"] == "final" and second[-1]["payload"]["response"].endswith("So, one...")


def test_a_question_he_talks_over_is_stopped_mid_turn(monkeypatch):
    first, second, saved = _run_split(monkeypatch, "Who's serving", "this Sunday?", gap_s=0.15)
    assert saved == ["this Sunday?"]
    assert first[-1]["type"] == "final" and first[-1]["payload"] == {
        "response": "", "actions_taken": [], "superseded": True,
        "grounding": {"status": "superseded", "sources": []}}
    # The app's plain re-send of a dropped turn gets that same empty answer back, never a second run.
    import chief_stream_replay
    again = cos.ChatRequest(business_id=BIZ, message="Who's serving", client_surface="voice", request_id="a")
    assert chief_stream_replay.recover(again, USER)["superseded"] is True


def test_a_turn_that_changed_something_finishes_and_is_saved(monkeypatch):
    first, second, saved = _run_split(monkeypatch, "Send the asks.", "And what is today?", gap_s=0.15, changes=True)
    assert sorted(saved) == ["And what is today?", "Send the asks."]
    assert first[-1]["type"] == "final"


def test_an_ok_with_nothing_after_it_is_answered_as_before(monkeypatch):
    first, second, saved = _run_split(monkeypatch, "OK.", "Who leads prayer?", gap_s=0.9, first_takes_s=0.05)
    assert saved == ["OK.", "Who leads prayer?"]
    assert first[-1]["type"] == "final" and second[-1]["type"] == "final"


def test_a_typed_chat_is_never_stopped(monkeypatch):
    monkeypatch.setattr(__import__("chief_fast_track"), "plan", lambda req, session: None)
    saved = []

    async def fake_chat(r, session):
        await asyncio.sleep(0.2 if r.message == "first" else 0.02)
        saved.append(r.message)
        return {"response": "ok", "actions_taken": []}
    monkeypatch.setattr(cos, "chief_chat", fake_chat)

    async def stream(message):
        resp = await cos.chief_chat_stream(cos.ChatRequest(business_id=BIZ, message=message), SESSION)
        async for _ in resp.body_iterator:
            pass

    async def go():
        a = asyncio.ensure_future(stream("first"))
        await asyncio.sleep(0.05)
        await stream("second")
        await a
    asyncio.run(go())
    assert sorted(saved) == ["first", "second"]


def test_the_door_marks_anything_that_is_not_a_read():
    door = inspect.getsource(cos._execute_actions)
    assert "if _registry.effect(atype or \"\") != _registry.READ:" in door and "_call_turns.note_change()" in door
    stream = inspect.getsource(cos.chief_chat_stream)
    assert "chief_call_turns.attach(call_turn, turn)" in stream
    assert "await chief_call_turns.hold(call_turn, req.message)" in stream
