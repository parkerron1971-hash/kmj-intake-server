"""After a read-back he answers something else first: the reply ends on that read-back again, and his yes counts.

Kevin's ninth test call, 2026-12-02. "You can put it on my calendar and send me a text to remind me of that."
The text was read back: "I'm ready to schedule a text to you for Tuesday, December 8 at 8:00 AM (…). Nothing has
run yet. Want me to set it?" He asked the date first. Chief answered, then asked about the text in its own words
("Want me to … set the 8 AM text?"). He said "Yes." The log: "[chief spoken yes] go=False why=not right after a
read-back". A yes counts only straight after a read-back (chief_spoken_yes, W2's rule, unchanged here), so
nothing ran, the same read-back came round again, and the text was never set.

  * on a call, the turn right after a read-back that is not its yes ends on that same read-back, in the same
    words, and is marked as the read-back, so his next plain yes counts and runs what was read back;
  * the model is told what still waits, and not to ask about it in its own words;
  * once only; never after a no; never for a hold that needs the words "go ahead"; never two turns on.
"""
from __future__ import annotations

import inspect
from zoneinfo import ZoneInfo

import pytest

import chief_hold_words as words
import chief_holds
import chief_of_staff as cos
import chief_spoken_yes as yes

USER = "user-1"
BIZ = {"id": "biz-1", "name": "Grace Hill Church", "type": "church", "owner_id": USER, "settings": {}}
TEXT = {"type": "send_sms", "contact_name": "Pat Reed", "message": "See you Sunday at 10."}
T0 = 1_000_000.0
DATE = "Can you share with me what today's date is?"


@pytest.fixture(autouse=True)
def _world(monkeypatch):
    import chief_call_turns
    import group_gatherings
    monkeypatch.setattr(group_gatherings, "zone", lambda biz: ZoneInfo("America/Detroit"))
    monkeypatch.delenv("CHIEF_SPOKEN_YES_MIN_CONFIDENCE", raising=False)
    chief_holds.clear()
    yes._SEEN.clear()
    chief_call_turns._LIVE.clear()
    yield
    chief_holds.clear()
    yes._SEEN.clear()
    chief_call_turns._LIVE.clear()


def _read_back(action=TEXT, *, spoken=True, at=T0):
    """Turn 2: a reply that read the action back and held it, written and said."""
    yes.turn_begins(USER, BIZ["id"], "You can put it on my calendar and send me a text.", voice=True, now=at)
    chief_holds.remember(USER, BIZ["id"], action["type"], dict(action), now=at, spoken=spoken)
    chief_holds.turn_ended(USER, BIZ["id"])


def _other_turn(said, *, at, read_again=True):
    """A turn that is not the yes. With read_again, what this change does at its end; without, what call 9 did."""
    verdict = yes.turn_begins(USER, BIZ["id"], said, voice=True, now=at)
    waiting = words.still_waiting(USER, BIZ["id"], said, now=at)
    marked = chief_holds.read_back_again(USER, BIZ["id"], now=at) if (read_again and waiting) else 0
    chief_holds.turn_ended(USER, BIZ["id"])
    return verdict, waiting, marked


def _yes(at):
    verdict = yes.turn_begins(USER, BIZ["id"], "Yes.", voice=True, now=at)
    # The gate runs the held copy only on a turn the call heard as the yes (_TURN_CONFIRMED); otherwise the
    # model's copy is held again and read back again.
    ran = chief_holds.held_to_run(USER, BIZ["id"], TEXT["type"], dict(TEXT), now=at) if verdict[0] else None
    chief_holds.turn_ended(USER, BIZ["id"])
    return verdict, ran


def test_before_this_change_call_nines_yes_did_nothing():
    _read_back()
    verdict, waiting, _ = _other_turn(DATE, at=T0 + 50, read_again=False)
    assert verdict == (False, "not a plain yes") and waiting
    assert _yes(T0 + 80) == ((False, "not right after a read-back"), None)      # the live log, word for word


def test_now_the_turn_after_reads_it_back_again_and_the_yes_runs_what_was_read_back():
    _read_back()
    _, waiting, marked = _other_turn(DATE, at=T0 + 50)
    assert [h["type"] for h in waiting] == ["send_sms"] and marked == 1
    verdict, ran = _yes(T0 + 80)
    assert verdict == (True, "yes to the read-back")
    assert ran == TEXT


def test_it_is_read_back_again_once_never_on_every_turn():
    _read_back()
    _other_turn(DATE, at=T0 + 50)
    _, waiting, marked = _other_turn("What's on Sunday?", at=T0 + 80)
    assert waiting == [] and marked == 0


@pytest.mark.parametrize("said", ["No, leave it.", "Never mind that.", "Don't send it.", "Cancel that.",
                                  "Not now. What's today's date?", "Wait, what time is it?"])
def test_a_no_is_never_read_back_again(said):
    _read_back()
    _, waiting, marked = _other_turn(said, at=T0 + 50)
    assert waiting == [] and marked == 0


def test_a_hold_that_needs_the_words_go_ahead_is_not_read_back_again():
    _read_back(spoken=False)                  # a flagged person or instruction-shaped text: its own read-back
    assert _other_turn(DATE, at=T0 + 50)[1] == []


def test_only_the_turn_right_after_the_read_back():
    _read_back()
    chief_holds.turn_began(USER, BIZ["id"])   # a turn between them
    chief_holds.turn_ended(USER, BIZ["id"])
    assert _other_turn(DATE, at=T0 + 60)[1] == []


def test_a_typed_turn_is_unchanged():
    src = inspect.getsource(cos)
    at = src.index("chief_hold_words.still_waiting(")
    assert "elif _is_voice_turn:" in src[at - 200:at]


def test_the_read_back_is_said_in_the_holds_own_words():
    said = cos._read_back_again(BIZ, [{"type": "send_sms", "action": dict(TEXT)}])
    assert said == cos._ready_to(words.says(BIZ, TEXT), words.question(TEXT))
    assert said == "I'm ready to text Pat Reed “See you Sunday at 10.” Nothing has run yet. Want me to send it?"


def test_call_nines_reminder_is_read_back_on_the_churchs_clock():
    held = {"type": "schedule_action", "run_at": "2026-12-08T08:00:00", "label": "Text me: staff meeting",
            "action": {"type": "send_sms", "to": "me", "message": "Reminder, staff meeting is today at 10:00 AM."}}
    said = cos._read_back_again(BIZ, [{"type": "schedule_action", "action": held}])
    assert said.startswith("I'm ready to schedule a text to you for Tuesday, December 8 at 8:00 AM")
    assert said.endswith("Nothing has run yet. Want me to set it?")


def test_two_waiting_are_one_sentence_with_one_question():
    other = {"type": "send_sms", "contact_name": "Lee Park", "message": "Doors open at 9."}
    said = cos._read_back_again(BIZ, [{"type": "send_sms", "action": dict(TEXT)}, {"type": "send_sms", "action": other}])
    assert said.count("I'm ready to") == 1 and ", and then text Lee Park" in said
    assert said.endswith("Should I do both?")


def test_the_model_is_told_what_waits_and_to_leave_the_asking():
    block = words.still_waiting_block([{"type": "send_sms", "action": dict(TEXT)}])
    assert "STILL WAITING FOR THEIR YES" in block and '"message": "See you Sunday at 10."' in block
    assert "don't ask about it in your own words" in block
    assert "write the changed action instead" in block
    assert words.still_waiting_block([]) == ""


def test_the_reply_ends_on_it_only_when_this_turn_held_nothing_of_its_own():
    src = inspect.getsource(cos)
    at = src.index("_read_back_again, biz, _reask)")
    before = src[at - 600:at]
    assert 'not any(' in before and 't.get("needs_confirmation")' in before
    assert src.index("response_text = _speech.final_reply(response_text, req.message)") < at
