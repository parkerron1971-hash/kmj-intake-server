"""On a call, a plain yes as the caller's very next turn after a read-back is the go-ahead (chief_spoken_yes).

Kevin, 2026-12-01, after Elevation of Grace's call (a pastor said "Go ahead. Go ahead." and was asked again;
the room's talk got the same read-back three times):
  1. the read-back ends in a clear yes-or-no question;
  2. any short, clear yes is the go-ahead, but only as the caller's reply directly after that question;
  3. anything beyond a plain yes runs nothing, and Chief asks again;
  4. speech that isn't the caller's answer never approves: the next turn only, and a confidence floor when the
     transcriber gives one.
"""
from __future__ import annotations

import asyncio
import pathlib
import sys
from zoneinfo import ZoneInfo

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "__tests__"))

import chief_hold_words  # noqa: E402
import chief_holds  # noqa: E402
import chief_of_staff as cos  # noqa: E402
import chief_spoken_yes as yes  # noqa: E402
from chief_code import turn_scope  # noqa: E402

USER = "user-1"
BIZ = {"id": "biz-1", "name": "Grace Hill Church", "type": "church", "owner_id": USER, "settings": {}}
TEXT = {"type": "send_sms", "contact_name": "Pat Reed", "message": "See you Sunday at 10."}
T0 = 1_000_000.0


@pytest.fixture(autouse=True)
def _world(monkeypatch):
    import group_gatherings
    import inbound_hold
    monkeypatch.setattr(group_gatherings, "zone", lambda biz: ZoneInfo("America/New_York"))
    monkeypatch.setattr(inbound_hold, "flagged_recipient", lambda biz, action: None)
    monkeypatch.delenv("CHIEF_SPOKEN_YES_MIN_CONFIDENCE", raising=False)
    chief_holds.clear()
    cos._UNTRUSTED_TAINT.set(0)
    yield
    chief_holds.clear()


def _read_back(kind: str = "spoken", at: float = T0) -> None:
    """A turn whose reply read TEXT back and held it."""
    chief_holds.turn_began(USER, BIZ["id"])
    chief_holds.remember(USER, BIZ["id"], TEXT["type"], dict(TEXT), now=at, spoken=kind == "spoken")


def _say(words: str, gap: float = 10, confidence=None, voice: bool = True):
    return yes.turn_begins(USER, BIZ["id"], words, voice=voice, confidence=confidence, now=T0 + gap)


# ── rule 2 and 3: the grammar ────────────────────────────────────────

@pytest.mark.parametrize("said", ["yes", "Yes.", "Yeah.", "yep", "Yup!", "Sure.", "OK.", "Okay, yes.",
                                  "Yes please.", "Do it.", "Go ahead.", "Go ahead. Go ahead.", "Send it.",
                                  "Yes, send it.", "Go ahead and send it out.", "Yeah, yeah.", "Sounds good.",
                                  "Absolutely.", "That's right.", "Oh, yes."])
def test_a_plain_yes(said):
    assert yes.plain_yes(said), said


@pytest.mark.parametrize("said", ["", "Yes?", "yes, but make it 3", "Yes, and also text Mary.", "Yes, and",
                                  "Yes um", "yes...", "No.", "Not yet.", "No, don't send it.", "please",
                                  "Send it to Mary instead.", "Go ahead and cancel it.", "Yes, tomorrow.",
                                  "全部。全部。", "Nobody uses this one but me.", "yesterday",
                                  "Yeah, I told her that already, it's fine, whatever she wants."])
def test_more_than_a_plain_yes_is_not_one(said):
    assert not yes.plain_yes(said), said


# ── rule 2 and 4: only as the caller's very next turn ────────────────

def test_a_plain_yes_right_after_the_read_back_is_the_go_ahead():
    _read_back()
    assert _say("Yes.") == (True, "yes to the read-back")
    assert yes.heard() == (True, "yes to the read-back")


def test_a_yes_a_turn_later_is_not_the_answer():
    """The room spoke first. The caller's yes after it is not right after the read-back: it is read back
    again (by the gate, when the model writes the action), and the yes after THAT runs it."""
    _read_back()
    assert _say("Turn that down a little.")[0] is False
    assert _say("Yes.", gap=20) == (False, "not right after a read-back")


def test_the_room_never_approves():
    _read_back()
    assert _say("全部。全部。") == (False, "not a plain yes")


def test_a_yes_with_no_read_back_before_it_is_not_a_go_ahead():
    """Chief offered in its own words and held nothing: the action is read back first, then asked."""
    chief_holds.turn_began(USER, BIZ["id"])
    assert _say("Send it.") == (False, "not right after a read-back")


def test_a_yes_long_after_the_read_back_is_not_one():
    _read_back()
    assert _say("Yes.", gap=yes.YES_S + 1) == (False, "not right after a read-back")


def test_a_yes_heard_unclearly_is_not_one(monkeypatch):
    _read_back()
    assert _say("Yeah.", confidence=0.31) == (False, "not heard clearly")
    _read_back()
    assert _say("Yeah.", confidence=0.93)[0] is True
    monkeypatch.setenv("CHIEF_SPOKEN_YES_MIN_CONFIDENCE", "0.95")
    _read_back()
    assert _say("Yeah.", confidence=0.93) == (False, "not heard clearly")


def test_no_confidence_given_is_not_held_against_the_yes():
    _read_back()
    assert _say("Yes.", confidence=None)[0] is True


def test_a_hold_for_another_reason_still_needs_the_words():
    """A person the office flagged, or instruction-shaped text: a plain yes does not answer it."""
    _read_back("flagged")
    assert _say("Yes.") == (False, "this hold needs the words go ahead")
    _read_back("flagged")
    assert _say("Go ahead.")[0] is True


def test_a_typed_turn_is_judged_as_before():
    _read_back()
    assert _say("Yes.", voice=False) == (False, "typed")
    src = (ROOT / "chief_of_staff.py").read_text(encoding="utf-8")
    at = src.index("_said_yes = (chief_spoken_yes.heard()[0] if _is_voice_turn")
    assert 'else _is_voice_confirmation(req.message or ""))' in src[at:at + 200]
    assert "_TURN_CONFIRMED.set(_is_voice_turn and _said_yes)" in src
    assert "_TURN_GO_AHEAD.set(_said_yes)" in src


def test_every_turn_is_counted_before_any_reply_path():
    src = (ROOT / "chief_of_staff.py").read_text(encoding="utf-8")
    top = src.index("async def chief_chat(")
    counted = src.index("chief_spoken_yes.turn_begins(", top)
    first_reply = src.index("_spoken_opener_block(req.spoken_opener)", top)
    assert counted < first_reply


# ── through the gate ─────────────────────────────────────────────────

def _gate(action, said):
    tokens = [(cos._TURN_IS_VOICE, cos._TURN_IS_VOICE.set(True)),
              (cos._TURN_CONFIRMED, cos._TURN_CONFIRMED.set(said)),
              (cos._TURN_GO_AHEAD, cos._TURN_GO_AHEAD.set(said)),
              (turn_scope, turn_scope.set({"user_id": USER, "words": ""}))]
    try:
        return asyncio.run(cos._gate_class_c(None, BIZ, action["type"], dict(action), 0))
    finally:
        for var, tok in reversed(tokens):
            var.reset(tok)


def test_the_call_reads_it_back_then_a_plain_yes_runs_it():
    chief_holds.turn_began(USER, BIZ["id"])
    verdict, res = _gate(TEXT, False)
    assert verdict == "handled" and res["needs_confirmation"]
    assert res["label"] == ("I'm ready to text Pat Reed “See you Sunday at 10.” Nothing has run yet. "
                            "Want me to send it?")
    said, _ = yes.turn_begins(USER, BIZ["id"], "Yeah.", voice=True, confidence=0.9)
    assert said is True
    verdict, _ = _gate(TEXT, said)
    assert verdict == "execute"


def test_yes_but_a_change_runs_nothing_and_is_read_back_again():
    chief_holds.turn_began(USER, BIZ["id"])
    _gate(TEXT, False)
    said, _ = yes.turn_begins(USER, BIZ["id"], "Yes, but say 9 instead.", voice=True)
    assert said is False
    changed = dict(TEXT, message="See you Sunday at 9.")
    verdict, res = _gate(changed, said)
    assert verdict == "handled" and res["label"].endswith("Want me to send it?")
    said, _ = yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True)
    assert said is True
    verdict, _ = _gate(changed, said)
    assert verdict == "execute"


# ── rule 1: the read-back ends on a yes-or-no question ───────────────

@pytest.mark.parametrize("action,question", [
    (TEXT, "Want me to send it?"),
    ({"type": "add_to_serving_team", "person": "me", "place": "Greeters"}, "Should I add you?"),
    ({"type": "add_to_serving_team", "person": "Maria Diaz", "place": "Greeters"}, "Should I add them?"),
    ({"type": "ask_to_serve", "person": "Maria Diaz", "place": "Sound"}, "Should I ask them?"),
    ({"type": "schedule_action", "run_at": "2099-12-01T14:00:00Z"}, "Want me to set it?"),
    ({"type": "void_invoice", "invoice_number": "INV-1"}, "Should I go ahead?"),
])
def test_each_read_back_has_its_question(action, question):
    assert chief_hold_words.question(action) == question


def test_two_read_back_together_are_asked_once():
    chief_holds.turn_began(USER, BIZ["id"])
    _, add = _gate({"type": "add_to_serving_team", "person": "me", "place": "Greeters"}, False)
    _, ask = _gate({"type": "ask_to_serve", "person": "me", "place": "Greeters"}, False)
    said = cos._deterministic_fallback_reply([add, ask])
    assert said.startswith("I'm ready to add you to Greeters, and then ask you to serve on Greeters")
    assert said.endswith("Nothing has run yet. Should I do both?")
    assert said.count("?") == 1


def test_the_replay_table():
    """scripts/chief_spoken_yes_replay.py: recorded call turns and the cases the rules are about."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("replay", ROOT / "scripts" / "chief_spoken_yes_replay.py")
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)
    for group, name, words, got_main, got_new, why, want_main, want_new in replay.rows():
        assert (got_main, got_new) == (want_main, want_new), (name, words, why)


# ── voice_stream: the transcriber's confidence ───────────────────────

def test_the_relay_asks_for_log_probabilities_on_its_own_event():
    import voice_stream as vs
    up = vs.logprobs_update()
    assert up["event_id"] == vs.LOGPROBS_EVENT_ID
    assert up["session"] == {"type": "transcription", "include": ["item.input_audio_transcription.logprobs"]}


def test_a_final_carries_the_confidence_when_given():
    import voice_stream as vs
    ev = {"type": "conversation.item.input_audio_transcription.completed", "item_id": "i1", "transcript": "Yes.",
          "logprobs": [{"token": "Yes", "logprob": -0.02, "bytes": [89]}, {"token": ".", "logprob": -0.1, "bytes": [46]}]}
    out = vs.map_event(ev)
    assert out["type"] == "final" and out["text"] == "Yes." and 0.93 < out["confidence"] < 0.95
    ev.pop("logprobs")
    assert "confidence" not in vs.map_event(ev)


def test_a_refused_log_probability_request_never_reaches_the_app():
    import voice_stream as vs
    assert vs.map_event({"type": "error", "error": {"event_id": vs.LOGPROBS_EVENT_ID, "code": "invalid_value"}}) is None
    assert vs.map_event({"type": "error", "error": {"param": "session.include", "code": "unknown_parameter"}}) is None
    assert vs.map_event({"type": "error", "error": {"code": "other", "message": "x"}})["type"] == "error"
