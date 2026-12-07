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
    import chief_call_turns
    chief_holds.clear()
    yes._SEEN.clear()
    chief_call_turns._LIVE.clear()
    cos._UNTRUSTED_TAINT.set(0)
    yield
    chief_holds.clear()
    yes._SEEN.clear()
    chief_call_turns._LIVE.clear()


def _read_back(kind: str = "spoken", at: float = T0) -> None:
    """A turn whose reply read TEXT back and held it, written and said."""
    chief_holds.turn_began(USER, BIZ["id"])
    chief_holds.remember(USER, BIZ["id"], TEXT["type"], dict(TEXT), now=at, spoken=kind == "spoken")
    chief_holds.turn_ended(USER, BIZ["id"])


def _say(words: str, gap: float = 10, confidence=None, voice: bool = True, **kw):
    said = yes.turn_begins(USER, BIZ["id"], words, voice=voice, confidence=confidence, now=T0 + gap, **kw)
    chief_holds.turn_ended(USER, BIZ["id"])
    return said


# ── rule 2 and 3: the grammar ────────────────────────────────────────

@pytest.mark.parametrize("said", ["yes", "Yes.", "Yeah.", "yep", "Yup!", "Sure.", "Okay, yes.", "OK, go ahead.",
                                  "Yes please.", "Yes, please do.", "Do it.", "Go ahead.", "Go ahead. Go ahead.",
                                  "Send it.", "Yes, send it.", "Go ahead and send it out.", "Yeah, yeah.",
                                  "Absolutely.", "That's right.", "Thats right.", "Oh, yes.", "Yes, thank you.",
                                  "Yes sir.", "Yes, ma'am.", "All right, go ahead.", "Let's do it.", "Yea.",
                                  "Sounds good, send it.", "Perfect, go ahead.", "Great, send it.",
                                  "Okay great, go ahead.", "Yes, that's fine.", "Yes — send it."])
def test_a_plain_yes(said):
    assert yes.plain_yes(said), said


@pytest.mark.parametrize("said", ["", "Yes?", "yes, but make it 3", "Yes, and also text Mary.", "Yes, and",
                                  "Yes um", "yes...", "No.", "Not yet.", "No, don't send it.", "please",
                                  "Send it to Mary instead.", "Go ahead and cancel it.", "Yes, tomorrow.",
                                  "全部。全部。", "Nobody uses this one but me.", "yesterday",
                                  # On a call these usually start a longer sentence a pause split in two.
                                  "OK.", "Okay.", "Alright.", "Sounds good.", "Thank you.", "Mm-hmm.", "Uh-huh.",
                                  "Okay, wait.", "Absolutely not.", "Yes and no.",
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

def _gate(action, said, scope=None, ran=None):
    """One action through the gate. `scope`: the turn's own dict, shared by the actions of one turn (a go-ahead
    that released a hold is a yes to that only). `ran`: a list that gets the action as the gate left it (a
    go-ahead runs what was read back, however the model wrote it)."""
    mine = dict(action)
    tokens = [(cos._TURN_IS_VOICE, cos._TURN_IS_VOICE.set(True)),
              (cos._TURN_CONFIRMED, cos._TURN_CONFIRMED.set(said)),
              (cos._TURN_GO_AHEAD, cos._TURN_GO_AHEAD.set(said)),
              (turn_scope, turn_scope.set(scope if scope is not None else {"user_id": USER, "words": ""}))]
    try:
        out = asyncio.run(cos._gate_class_c(None, BIZ, mine["type"], mine, 0))
        if ran is not None:
            ran.append(mine)
        return out
    finally:
        for var, tok in reversed(tokens):
            var.reset(tok)


def _turn(words=None, **kw):
    """One call turn: counted and judged (chief_spoken_yes), or a read-back turn when words is None."""
    if words is None:
        chief_holds.turn_began(USER, BIZ["id"])
        chief_holds.set_release_scope("last")
        return False
    said, _ = yes.turn_begins(USER, BIZ["id"], words, voice=True, **kw)
    return said


def _end():
    chief_holds.turn_ended(USER, BIZ["id"])


def test_the_call_reads_it_back_then_a_plain_yes_runs_it():
    _turn()
    verdict, res = _gate(TEXT, False)
    _end()
    assert verdict == "handled" and res["needs_confirmation"]
    assert res["label"] == ("I'm ready to text Pat Reed “See you Sunday at 10.” Nothing has run yet. "
                            "Want me to send it?")
    said = _turn("Yeah.", confidence=0.9)
    assert said is True
    verdict, _ = _gate(TEXT, said)
    assert verdict == "execute"


def test_yes_but_a_change_runs_nothing_and_is_read_back_again():
    _turn()
    _gate(TEXT, False)
    _end()
    said = _turn("Yes, but say 9 instead.")
    assert said is False
    changed = dict(TEXT, message="See you Sunday at 9.")
    verdict, res = _gate(changed, said)
    _end()
    assert verdict == "handled" and res["label"].endswith("Want me to send it?")
    said = _turn("Yes.")
    assert said is True
    verdict, _ = _gate(changed, said)
    assert verdict == "execute"


def test_a_yes_to_the_changed_text_never_runs_the_one_it_replaced():
    """The review's probe A: "See you Sunday at 10" read back, "Yes, but say 9 instead", the 9 version read
    back, "Yes." Only the 9 version is waiting, and only it can run, however the model writes it again."""
    _turn()
    _gate(TEXT, False)
    _end()
    _turn("Yes, but say 9 instead.")
    nine = dict(TEXT, message="See you Sunday at 9.")
    _gate(nine, False)
    _end()
    assert _turn("Yes.") is True
    assert [h["action"]["message"] for h in chief_holds.waiting(USER, BIZ["id"], last_read_back=True)] == \
        ["See you Sunday at 9."]
    turn, ran = {"user_id": USER, "words": "Yes."}, []
    verdict, _ = _gate(dict(TEXT, message="See you Sunday at 9!"), True, turn, ran)  # written a little differently
    assert verdict == "execute" and ran[-1]["message"] == "See you Sunday at 9.", "what was read back runs"
    verdict, res = _gate(TEXT, True, turn)                                          # and the 10 one, written too
    assert verdict == "handled" and res["needs_confirmation"], "the 10 one is read back, never run"


def test_a_yes_runs_the_changed_text_even_when_the_model_writes_the_old_one():
    _turn()
    _gate(TEXT, False)
    _end()
    _turn("Yes, but say 9 instead.")
    _gate(dict(TEXT, message="See you Sunday at 9."), False)
    _end()
    assert _turn("Yes.") is True
    ran = []
    assert _gate(TEXT, True, ran=ran)[0] == "execute"
    assert ran[-1]["message"] == "See you Sunday at 9.", "the 10 one, written again, runs as the 9 he said yes to"


def test_a_yes_to_mary_never_sends_pats_text_he_said_no_to():
    """The review's probe B: Pat read back, "No, don't.", Mary asked for and read back, "Yes."."""
    _turn()
    _gate(TEXT, False)
    _end()
    _turn("No, don't.")
    _end()
    _turn("Text Mary I'm running late.")
    mary = {"type": "send_sms", "contact_name": "Mary Cole", "message": "I'm running late."}
    _gate(mary, False)
    _end()
    assert _turn("Yes.") is True
    assert [h["action"]["contact_name"] for h in chief_holds.waiting(USER, BIZ["id"], last_read_back=True)] == \
        ["Mary Cole"]
    turn = {"user_id": USER, "words": "Yes."}
    assert _gate(mary, True, turn)[0] == "execute"
    verdict, res = _gate(TEXT, True, turn)
    assert verdict == "handled" and res["needs_confirmation"], "Pat's text is read back again, never sent"


def test_a_flagged_person_on_a_call_needs_the_words(monkeypatch):
    """The review's second finding: on a call the spoken hold came first, so a flagged person's text was held
    as a plain read-back and "Yeah." sent it. Now it is held as flagged, says why, and needs "go ahead"."""
    import inbound_hold
    monkeypatch.setattr(inbound_hold, "flagged_recipient", lambda biz, action: "the office marked them Scam")
    _turn()
    verdict, res = _gate(TEXT, False)
    _end()
    assert verdict == "handled" and "marked them Scam" in res["label"]
    assert _turn("Yeah.") is False
    assert yes.heard() == (False, "this hold needs the words go ahead")
    verdict, _ = _gate(TEXT, False)
    _end()
    assert verdict == "handled"
    assert _turn("Go ahead.") is True
    assert _gate(TEXT, True)[0] == "execute"


def test_instruction_shaped_text_on_a_call_needs_the_words():
    cos._UNTRUSTED_TAINT.set(1)
    try:
        _turn()
        verdict, res = _gate(TEXT, False)
        _end()
        assert verdict == "handled" and "instruction" in res["label"]
        assert _turn("Yes.") is False
    finally:
        cos._UNTRUSTED_TAINT.set(0)


def test_a_plain_yes_never_releases_an_older_hold():
    """The review's third finding: a hold outside the newest read-back, written again on a plain yes."""
    old = {"type": "send_sms", "to": "+15555550100", "message": "Old one."}
    _turn()
    _gate(old, False)
    _end()
    _turn("Never mind that.")
    _end()
    _turn()
    _gate(TEXT, False)
    _end()
    assert _turn("Yes.") is True
    turn, ran = {"user_id": USER, "words": "Yes."}, []
    verdict, _ = _gate(old, True, turn, ran)
    assert {k: v for k, v in ran[-1].items() if not k.startswith("_")} == TEXT,         "only what was just read back can run; the old text never does"
    verdict, res = _gate(old, True, turn)
    assert verdict == "handled" and res["needs_confirmation"], "the old one, written again, is read back"


def test_one_request_is_counted_once():
    """The stream wrapper counts a turn first (its fast lane may answer alone); chief_chat takes the same."""
    _read_back()
    first = yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True, request_id="r-1", now=T0 + 5)
    again = yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True, request_id="r-1", now=T0 + 6)
    assert first == again == (True, "yes to the read-back")
    assert chief_holds.this_turn() == 2


def test_room_talk_the_fast_lane_answered_still_counts():
    src = (ROOT / "chief_of_staff.py").read_text(encoding="utf-8")
    top = src.index("async def chief_chat_stream(")
    counted = src.index("chief_spoken_yes.turn_begins(", top)
    assert src.index("chief_call_turns.begin(", top) < counted < src.index("track.lead(_start_turn)", top)


def test_a_yes_split_by_a_pause_is_one_answer(monkeypatch):
    """The review's fifth finding: "Yes." [pause] "Go ahead." is two turns; the first, talked over before it
    changed anything, gives its number back, so "Go ahead." is still the next turn after the read-back."""
    import chief_call_turns
    monkeypatch.setenv("CHIEF_CALL_TURNS", "on")
    _read_back()
    chief_call_turns.begin(USER, BIZ["id"], "r-yes", voice=True, words="Yes.")
    yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True, request_id="r-yes", now=T0 + 5)
    chief_call_turns.begin(USER, BIZ["id"], "r-go", voice=True, words="Go ahead.")  # the rest: "Yes." is stopped
    assert yes.turn_begins(USER, BIZ["id"], "Go ahead.", voice=True, request_id="r-go", now=T0 + 7) == \
        (True, "yes to the read-back")
    chief_call_turns._LIVE.clear()


def test_a_yes_said_while_chief_was_still_talking_is_not_the_answer():
    _read_back()
    assert _say("Yes yes.", over_reply=True) == (False, "said before the question ended")


def test_a_yes_before_the_read_back_was_written_is_not_the_answer():
    chief_holds.turn_began(USER, BIZ["id"])
    chief_holds.remember(USER, BIZ["id"], TEXT["type"], dict(TEXT), now=T0, spoken=True)
    # the read-back turn is still writing its reply
    assert yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True, now=T0 + 3) == (False, "not right after a read-back")


def test_an_impossible_confidence_is_not_heard_clearly():
    _read_back()
    assert _say("Yes.", confidence=float("nan")) == (False, "not heard clearly")


def test_several_kinds_held_together_are_asked_once():
    _turn()
    _, text = _gate(TEXT, False)
    _, v1 = _gate({"type": "void_invoice", "invoice_number": "INV-1"}, False)
    _, v2 = _gate({"type": "void_invoice", "invoice_number": "INV-2"}, False)
    said = cos._deterministic_fallback_reply([text, v1, v2])
    assert said.count("?") == 1 and said.endswith("Nothing has run yet. Should I do all of them?")


def test_the_invoice_text_preview_ends_on_its_question():
    src = (ROOT / "chief_invoice_sms.py").read_text(encoding="utf-8")
    assert 'Nothing has been sent yet. Want me to send it?"' in src
    assert 'Say "send it" to confirm' not in src


def test_chief_is_told_to_end_on_one_question():
    import chief_models
    assert 'end on one yes-or-no question ("Want me to send it?")' in chief_models.VOICE_DELIVERY_BLOCK
    assert 'ask them to say "send it" or "go ahead"' not in chief_models.VOICE_DELIVERY_BLOCK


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
    _turn()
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



# ── the second review ────────────────────────────────────────────────

def test_a_talked_over_change_keeps_its_number(monkeypatch):
    """"Actually, make it nine instead." talked over before it changed anything is still a turn: the "Yes." after
    it is not the answer to the 10 o'clock read-back. Only a yes or a bare acknowledgment gives its number back."""
    import chief_call_turns
    monkeypatch.setenv("CHIEF_CALL_TURNS", "on")
    _read_back()
    chief_call_turns.begin(USER, BIZ["id"], "r-change", voice=True, words="Actually, make it nine instead.")
    yes.turn_begins(USER, BIZ["id"], "Actually, make it nine instead.", voice=True, request_id="r-change", now=T0 + 5)
    chief_call_turns.begin(USER, BIZ["id"], "r-yes", voice=True, words="Yes.")
    assert yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True, request_id="r-yes", now=T0 + 7) == \
        (False, "not right after a read-back")
    chief_call_turns._LIVE.clear()


def test_a_withdrawn_turn_never_marks_the_next_ones_reply_written():
    import contextvars
    _read_back()
    ctx = contextvars.copy_context()
    ctx.run(yes.turn_begins, USER, BIZ["id"], "Yes.", voice=True, request_id="r-1", now=T0 + 5)
    assert chief_holds.turn_withdrawn(USER, BIZ["id"], "r-1")
    # The next turn takes that number and reads something back; its reply is still being written ...
    chief_holds.turn_began(USER, BIZ["id"], "r-2")
    chief_holds.remember(USER, BIZ["id"], TEXT["type"], dict(TEXT), now=T0 + 8, spoken=True)
    ctx.run(chief_holds.turn_ended, USER, BIZ["id"])          # ... when the withdrawn one's cleanup runs
    assert yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True, request_id="r-3", now=T0 + 9) == \
        (False, "not right after a read-back")


def test_a_turn_that_wrote_its_reply_is_never_withdrawn():
    _read_back()
    yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True, request_id="r-1", now=T0 + 5)
    chief_holds.turn_ended(USER, BIZ["id"])
    assert not chief_holds.turn_withdrawn(USER, BIZ["id"], "r-1")


def test_a_reused_request_id_with_other_words_is_a_new_turn():
    _read_back()
    assert yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True, request_id="r-1", now=T0 + 5)[0] is True
    said = yes.turn_begins(USER, BIZ["id"], "Text the whole church.", voice=True, request_id="r-1", now=T0 + 6)
    assert said == (False, "not a plain yes") and chief_holds.this_turn() == 3


def test_a_plain_yes_runs_the_spoken_one_and_the_flagged_one_is_asked_again(monkeypatch):
    """A read-back that held a flagged person beside a plain text: the plain yes sends the plain text; the flagged
    one is read back again with its reason and its words, never sent on that yes."""
    import inbound_hold
    flagged = {"type": "send_sms", "to": "+15555550101", "message": "Hello."}
    monkeypatch.setattr(inbound_hold, "flagged_recipient",
                        lambda biz, action: "the office marked them Scam" if action.get("to") else None)
    _turn()
    _gate(TEXT, False)
    _gate(flagged, False)
    _end()
    assert _turn("Yes.") is True
    turn = {"user_id": USER, "words": "Yes."}
    assert _gate(TEXT, True, turn)[0] == "execute"
    verdict, res = _gate(flagged, True, turn)
    assert verdict == "handled" and "marked them Scam" in res["label"]


def test_the_invoice_text_preview_joins_the_one_question():
    preview = {"type": "send_invoice", "channel": "sms", "failed": True, "needs_confirmation": True,
               "label": "I'm ready to text invoice INV-7 for USD 10.00 to Ada, phone ending 0100. Nothing has been "
                        "sent yet. Want me to send it?",
               "hold_what": "text invoice INV-7 for USD 10.00 to Ada, phone ending 0100", "hold_target": "",
               "hold_plain": True, "hold_ask": cos.SPOKEN_NOT_YET, "hold_question": "Want me to send it?"}
    _turn()
    _, text = _gate(TEXT, False)
    said = cos._deterministic_fallback_reply([text, preview])
    assert said.count("?") == 1 and said.endswith("Should I do both?")


def test_an_action_written_first_on_the_yes_turn_never_strands_the_held_one():
    _turn()
    _gate(TEXT, False)
    _end()
    assert _turn("Yes.") is True
    turn = {"user_id": USER, "words": "Yes."}
    other = {"type": "void_invoice", "invoice_number": "INV-9"}
    verdict, _ = _gate(other, True, turn)
    assert verdict == "handled", "never read back: it is read back now"
    assert _gate(TEXT, True, turn)[0] == "execute", "the read-back's text still runs on its yes"


def test_a_hold_made_on_the_yes_turn_is_not_released_by_the_same_yes():
    _turn()
    _gate(TEXT, False)
    _end()
    assert _turn("Yes.") is True
    turn = {"user_id": USER, "words": "Yes."}
    assert _gate(TEXT, True, turn)[0] == "execute"
    other = {"type": "send_sms", "to": "+15555550102", "message": "Next step."}
    assert _gate(other, True, turn)[0] == "handled"
    turn.pop("released_a_hold", None)
    assert _gate(other, True, turn)[0] == "handled", "written twice on the yes turn, still read back first"
