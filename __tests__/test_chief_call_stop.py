"""On a call, "Stop" is answered at once, and the answer it cut is not taken up again (chief_call_stop).

Kevin's thirteenth test call, 2026-12-06: he said "Stop" part-way through a long answer. The app cut the voice,
then sent "Stop" as a turn; the full model turn ran for about five seconds and came back with "Okay, I'll stop
there. One correction before I do..." about the answer he had stopped. Pins:
  * a lone stop is the word, stop-it/stop-talking, with a few soft words around it; never an ask ("Stop the
    stream", "Stop texting Mary", "Don't stop")
  * through the real stream endpoint, at a church with the natural flow on: "Okay." at once, no router plan and no
    model turn; a turn still running is stopped as any talked-over turn is
  * a typed chat, a church without the flow, and CHIEF_CALL_STOP=off get the full turn, as before
  * the turns after it: the cut answer is out of the history the model reads, with one line saying so; the stop
    and the question before it stay
A made-up church and made-up words.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402

import chief_call_stop as stop  # noqa: E402
import chief_call_turns as turns  # noqa: E402
import chief_of_staff as cos  # noqa: E402

BIZ = "33333333-3333-4333-8333-333333333333"
USER = "44444444-4444-4444-8444-444444444444"
SESSION = SimpleNamespace(user=SimpleNamespace(id=USER), token="jwt")
QUESTION = "Tell me everything that's going on this Sunday."
CUT = ("Today's service has wrapped up. Giving came to $210.00 in four gifts, all online. Thirty people came, five "
       "of them new. Next Sunday's plan is empty, seven serving spots are open, and the stream is ready for next "
       "week with one announcement set to show.")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("CHIEF_CALL_STOP", raising=False)
    monkeypatch.delenv("CHIEF_CALL_TURNS", raising=False)
    monkeypatch.setenv("CHIEF_CALL_ACK_HOLD_MS", "120")
    monkeypatch.setenv("CHIEF_ROUTER", "off")
    monkeypatch.setenv("ROUTER_LEDGER_ONLY", "off")
    turns._LIVE.clear()
    yield
    turns._LIVE.clear()


@pytest.fixture
def flow(monkeypatch):
    import chief_flow
    on = {"v": True}

    async def _on_for_turn(business_id):
        return on["v"] and business_id == BIZ
    monkeypatch.setattr(chief_flow, "on_for_turn", _on_for_turn)
    return on


# ── the words ───────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("said", ["Stop.", "stop", "Stop!", "Okay, stop.", "No, stop it.", "Stop that.",
                                  "Chief, stop talking, please.", "Please stop.", "Stop, stop.", "All right, stop.",
                                  "Stop there, thank you.", "Okay stop now"])
def test_a_lone_stop(said):
    assert stop.is_stop(said)


@pytest.mark.parametrize("said", ["Stop the stream.", "Stop texting Mary.", "Don't stop.", "Stop by the office.",
                                  "Stop sending the reminders, please.", "Wait.", "No.", "Hold on.", "",
                                  "Okay, so stop me if you've heard this one before, but who leads Welcome?", None])
def test_never_an_ask_or_another_cue(said):
    assert not stop.is_stop(said)


# ── through the stream endpoint ─────────────────────────────────────────────────────────────────────

def _frames_of(resp):
    async def read():
        out = []
        async for frame in resp.body_iterator:
            if frame.startswith("data: "):
                out.append(json.loads(frame[6:]))
        return out
    return read()


def _no_model(monkeypatch):
    import chief_fast_track
    monkeypatch.setattr(chief_fast_track, "plan", lambda *a, **k: pytest.fail("no router plan for a stop"))

    async def no_turn(*a, **k):
        pytest.fail("no model turn for a stop")
    monkeypatch.setattr(cos, "chief_chat", no_turn)


def test_a_stop_on_a_call_is_okay_at_once_with_no_model_turn(monkeypatch, flow):
    _no_model(monkeypatch)

    async def go():
        t = time.monotonic()
        req = cos.ChatRequest(business_id=BIZ, message="Stop.", client_surface="voice", request_id="s1")
        frames = await _frames_of(await cos.chief_chat_stream(req, SESSION))
        return frames, time.monotonic() - t
    frames, took = asyncio.run(go())
    assert [f["type"] for f in frames] == ["delta", "final"]
    assert frames[0]["text"] == "Okay." and frames[1]["payload"]["response"] == "Okay."
    assert frames[1]["payload"]["actions_taken"] == [] and frames[1]["payload"]["grounding"]["status"] == "stopped"
    assert took < 0.5, took
    # The app's plain re-send of the same turn gets the same "Okay." back, never a model turn.
    import chief_stream_replay
    req = cos.ChatRequest(business_id=BIZ, message="Stop.", client_surface="voice", request_id="s1")
    assert chief_stream_replay.recover(req, USER)["response"] == "Okay."
    assert USER not in {k[0] for k, t in turns._LIVE.items() if not t.done}, "the stop's call turn is finished"


def test_a_stop_while_the_answer_is_still_being_made_stops_it(monkeypatch, flow):
    import chief_fast_track
    monkeypatch.setattr(chief_fast_track, "plan", lambda req, session: None)
    saved, ran = [], []

    async def fake_chat(r, session):
        ran.append(r.message)
        if r.message != QUESTION:
            pytest.fail("no model turn for a stop")
        await asyncio.sleep(0.6)
        saved.append(r.message)
        return {"response": CUT, "actions_taken": []}
    monkeypatch.setattr(cos, "chief_chat", fake_chat)

    async def stream(message, rid):
        req = cos.ChatRequest(business_id=BIZ, message=message, client_surface="voice", request_id=rid)
        return await _frames_of(await cos.chief_chat_stream(req, SESSION))

    async def go():
        a = asyncio.ensure_future(stream(QUESTION, "q"))
        await asyncio.sleep(0.15)
        b = asyncio.ensure_future(stream("Stop.", "s"))
        return await a, await b
    first, second = asyncio.run(go())
    assert first[-1]["payload"]["superseded"] is True and first[-1]["payload"]["response"] == ""
    assert second[-1]["payload"]["response"] == "Okay." and ran == [QUESTION] and saved == []


@pytest.mark.parametrize("case", ["typed", "flow off", "switch off"])
def test_otherwise_a_stop_is_a_full_turn_as_before(monkeypatch, flow, case):
    import chief_fast_track
    monkeypatch.setattr(chief_fast_track, "plan", lambda req, session: None)
    ran = []

    async def fake_chat(r, session):
        ran.append(r.message)
        return {"response": "Okay, I'll stop there.", "actions_taken": []}
    monkeypatch.setattr(cos, "chief_chat", fake_chat)
    if case == "flow off":
        flow["v"] = False
    if case == "switch off":
        monkeypatch.setenv("CHIEF_CALL_STOP", "off")
    surface = "" if case == "typed" else "voice"

    async def go():
        req = cos.ChatRequest(business_id=BIZ, message="Stop.", client_surface=surface, request_id="x")
        return await _frames_of(await cos.chief_chat_stream(req, SESSION))
    frames = asyncio.run(go())
    assert ran == ["Stop."] and frames[-1]["payload"]["response"] == "Okay, I'll stop there."


# ── the turns after it ──────────────────────────────────────────────────────────────────────────────

def _history(*pairs):
    return [{"role": r, "content": c} for r, c in pairs]


def test_the_answer_a_stop_cut_is_not_read_again():
    h = _history(("user", QUESTION), ("assistant", CUT), ("user", "Stop."), ("assistant", "Okay."),
                 ("user", "Who's on Welcome today?"))
    out = stop.withdrawn(h)
    assert [m["content"] for m in out] == [QUESTION, stop.WITHDRAWN, "Stop.", "Okay.", "Who's on Welcome today?"]
    assert "$210.00" not in json.dumps(out) and h[1]["content"] == CUT, "the list it was given is not changed"


def test_an_answer_followed_by_an_ask_with_stop_in_it_stays():
    h = _history(("user", "Is the stream on?"), ("assistant", "Yes, it's live on YouTube."),
                 ("user", "Stop the stream."))
    assert stop.withdrawn(h) == h


def test_a_second_stop_after_okay_leaves_the_okay(monkeypatch):
    h = _history(("assistant", CUT), ("user", "Stop."), ("assistant", "Okay."), ("user", "Stop."))
    assert [m["content"] for m in stop.withdrawn(h)] == [stop.WITHDRAWN, "Stop.", "Okay.", "Stop."]
    monkeypatch.setenv("CHIEF_CALL_STOP", "off")
    assert stop.withdrawn(h) == h


@pytest.fixture
def chat_turn(monkeypatch, flow):
    """Drive the real chief_chat with its reads stubbed; returns run(history, surface) -> the messages the model
    was given."""
    import rate_limit
    monkeypatch.setattr(rate_limit, "allow", lambda *a, **k: True)
    biz = {"id": BIZ, "name": "Grace Hill Church", "type": "church", "owner_id": USER, "settings": {}}

    async def _instant(value=None):
        return value

    async def _fake_sb(client, method, path, body=None):
        return [biz]
    monkeypatch.setattr(cos, "_sb", _fake_sb)
    for name, value in (("_generate_missing_recurring_instances", 0), ("_autopilot_sweep", 0),
                        ("_evaluate_escalations", 0), ("_fetch_view_detail", ""), ("_get_voice_examples", ""),
                        ("_get_session_context", ""), ("_get_time_context", ""), ("_get_habit_insights", ""),
                        ("_should_show_mentor_tip", False), ("_forecast_revenue", None),
                        ("_analyze_relationships", []), ("_log_chief_activity", None),
                        ("_learn_patterns_async", None), ("_compose_post_action_reply", "")):
        monkeypatch.setattr(cos, name, lambda *a, _v=value, **k: _instant(_v))
    monkeypatch.setattr(cos, "_gather_context", lambda *a, **k: _instant({"business": biz, "contacts": []}))
    monkeypatch.setattr(cos, "_build_system_prompt", lambda *a, **k: "SYSTEM")
    import chief_bookkeeping
    import chief_proactive_suggestions
    import vertical_context
    monkeypatch.setattr(chief_bookkeeping, "gather_and_format", lambda *a, **k: "")
    monkeypatch.setattr(vertical_context, "build_vertical_learned_block", lambda *a, **k: "")
    monkeypatch.setattr(chief_proactive_suggestions, "maybe_emit_proactive_suggestions", lambda *a, **k: None)

    def run(history, surface="voice"):
        given = []

        async def fake_claude(client, system, messages, *a, **k):
            given.append([dict(m) for m in messages])
            return "Two people are on Welcome today."
        monkeypatch.setattr(cos, "_call_claude", fake_claude)
        req = cos.ChatRequest(business_id=BIZ, message="Who's on Welcome today?", client_surface=surface,
                              conversation_history=history)
        asyncio.run(cos.chief_chat(req, SESSION))
        assert given, "the model was called"
        return given[0]
    return run


def test_through_a_real_turn_the_cut_answer_is_not_in_what_the_model_reads(chat_turn):
    h = _history(("user", QUESTION), ("assistant", CUT), ("user", "Stop."), ("assistant", "Okay."))
    said = json.dumps(chat_turn(h))
    assert "$210.00" not in said and "cut off" in said and "Stop." in said
    # A typed chat reads its history as it was.
    assert "$210.00" in json.dumps(chat_turn(h, surface=""))


@pytest.mark.parametrize("kept", [
    "I'll text Mary: See you Sunday at ten. Want me to send it?",                        # heard whole: a no, kept
    ("Done, I sent the reminder to Mary about Sunday at ten, and I added the staff meeting to Tuesday at ten on "
     "the calendar, so both are set. The rest of this week looks quiet, with nothing else waiting on you."),
])
def test_a_reply_heard_whole_or_one_that_reports_work_stays(kept):
    """Review of the first version: it withdrew any answer before a stop, so "Done, I sent the reminder" then
    "Stop" made Chief forget the reminder went, and a read-back then "Stop" forgot what it asked."""
    h = _history(("user", "Remind Mary about Sunday."), ("assistant", kept), ("user", "Stop."))
    assert stop.withdrawn(h) == h


def test_the_cut_answer_is_long_enough_to_have_been_cut_and_reports_no_work():
    assert len(CUT.split()) > stop.HEARD_WHOLE_WORDS and not stop._stays(CUT)


def test_a_stop_between_a_read_back_and_a_yes_means_the_yes_runs_nothing(monkeypatch, flow):
    """Review of the first version: with no model turn, does a stop still close a read-back? It does: the stop is
    counted as a turn before the "Okay.", so a yes after it is not the very next turn after the read-back."""
    import chief_holds
    import chief_spoken_yes
    text = {"type": "send_sms", "contact_id": "c-1", "message": "See you Sunday at ten."}

    def read_back():
        chief_holds.clear()
        chief_holds.turn_began(USER, BIZ)
        chief_holds.remember(USER, BIZ, "send_sms", dict(text), now=time.time(), spoken=True)
        chief_holds.turn_ended(USER, BIZ)

    read_back()
    assert chief_spoken_yes.turn_begins(USER, BIZ, "Yes.", voice=True, request_id="y0")[0] is True, \
        "with nothing between, a plain yes is the go-ahead"
    read_back()
    _no_model(monkeypatch)

    async def say_stop():
        req = cos.ChatRequest(business_id=BIZ, message="Stop.", client_surface="voice", request_id="s2")
        return await _frames_of(await cos.chief_chat_stream(req, SESSION))
    assert asyncio.run(say_stop())[-1]["payload"]["response"] == "Okay."
    assert chief_spoken_yes.turn_begins(USER, BIZ, "Yes.", voice=True, request_id="y1") == \
        (False, "not right after a read-back")
    chief_holds.clear()
