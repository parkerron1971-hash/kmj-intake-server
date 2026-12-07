"""On a call, "put me on" takes one yes (chief_serving_spots.yes_to_my_question, chief_of_staff._gate_class_c).

Kevin's eleventh test call (2026-12-03): "Put me on the usher's team for Sunday the 13th." Chief looked the spot up
and asked in its own words, "...I'll put you in that spot with one action. Nothing has been sent or changed yet.
Should I go ahead?" His "Yes." wrote the action, which was held and read back again ("Should I put you on?"),
and only a second "Yes." put him on. And for Sunday the 6th his own unanswered ask read as his name, so Chief told
him "You're already on the list". A made-up church below.
"""
from __future__ import annotations

import asyncio
import inspect
import pathlib
import sys
import time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chief_holds  # noqa: E402
import chief_of_staff as cos  # noqa: E402
import chief_serving_spots as spots  # noqa: E402
import chief_spoken_yes as yes  # noqa: E402
from chief_code import turn_scope  # noqa: E402

USER = "user-1"
BIZ = {"id": "biz-1", "name": "Grace Hill Church", "type": "church", "owner_id": USER, "settings": {}}
PUT_ME_ON = {"type": "ask_to_serve", "day": "2026-12-13", "time": "11:00am", "place": "Usher", "person": "me"}
OFFER = ("The Usher spot on the Welcome team is open for Sunday, December 13 at 11:00 AM, and the Welcome team "
         "arrives by 10:30 AM. I'll put you in that spot with one action. Nothing has been sent or changed yet. "
         "Should I go ahead?")
TEXT = {"type": "send_sms", "contact_name": "Pat Reed", "message": "See you Sunday at 10."}


@pytest.fixture(autouse=True)
def _world(monkeypatch):
    import group_gatherings
    import inbound_hold
    import chief_call_turns
    monkeypatch.setattr(group_gatherings, "zone", lambda biz: ZoneInfo("America/New_York"))
    monkeypatch.setattr(inbound_hold, "flagged_recipient", lambda biz, action: None)
    monkeypatch.setattr(spots, "_open", lambda atype, biz, action: (None, BIZ["id"], SimpleNamespace(id=USER)))
    monkeypatch.setattr(spots, "_me_said", lambda bid, user, raw: (
        {"id": "c-lee", "name": "Lee Ford"} if str(raw or "").strip().lower() in ("me", "lee ford") else None))
    monkeypatch.delenv("CHIEF_SPOKEN_YES_MIN_CONFIDENCE", raising=False)
    chief_holds.clear()
    yes._SEEN.clear()
    chief_call_turns._LIVE.clear()
    cos._UNTRUSTED_TAINT.set(0)
    yield
    chief_holds.clear()
    yes._SEEN.clear()
    chief_call_turns._LIVE.clear()


def _turn(words, reply=None, voice=True, **kw):
    """One call turn: counted and judged, its reply (if any) kept as final, and ended. The verdict."""
    said, _ = yes.turn_begins(USER, BIZ["id"], words, voice=voice, **kw)
    return said


def _reply(text):
    chief_holds.reply_said(USER, BIZ["id"], text)
    chief_holds.turn_ended(USER, BIZ["id"])


def _gate(action, said):
    mine = dict(action)
    tokens = [(cos._TURN_IS_VOICE, cos._TURN_IS_VOICE.set(True)),
              (cos._TURN_CONFIRMED, cos._TURN_CONFIRMED.set(said)),
              (cos._TURN_GO_AHEAD, cos._TURN_GO_AHEAD.set(said)),
              (turn_scope, turn_scope.set({"user_id": USER, "words": ""}))]
    try:
        return asyncio.run(cos._gate_class_c(None, BIZ, mine["type"], mine, 0))
    finally:
        for var, tok in reversed(tokens):
            var.reset(tok)


def _offered_then(words, **kw):
    _turn("Put me on the usher's team for Sunday the 13th.")
    _reply(OFFER)
    return _turn(words, **kw)


def test_a_plain_yes_to_chiefs_own_offer_puts_them_on_at_once():
    said = _offered_then("Yes.")
    assert said is False                        # not a yes to a read-back: Chief asked in its own words
    verdict, res = _gate(PUT_ME_ON, said)
    assert verdict == "execute" and res is None


@pytest.mark.parametrize("words", ["Yes, but make it the 6th.", "Who else is on?", "Yes and text Pat too.",
                                   "Put Pat on it instead."])
def test_anything_more_than_a_plain_yes_is_read_back_and_asked(words):
    verdict, res = _gate(PUT_ME_ON, _offered_then(words))
    assert verdict == "handled" and res["needs_confirmation"]


def test_the_yes_must_be_their_very_next_turn():
    _turn("Put me on the usher's team for Sunday the 13th.")
    _reply(OFFER)
    _turn("Hold on, honey, I'm on the phone.")
    _reply("Take your time.")
    verdict, res = _gate(PUT_ME_ON, _turn("Yes."))
    assert verdict == "handled" and res["needs_confirmation"]


def test_a_yes_long_after_the_offer_is_read_back_and_asked():
    _turn("Put me on the usher's team for Sunday the 13th.")
    _reply(OFFER)
    chief_holds._ended_at[(USER, BIZ["id"])] = time.time() - yes.YES_S - 5
    verdict, _ = _gate(PUT_ME_ON, _turn("Yes."))
    assert verdict == "handled"


def test_a_yes_heard_unclearly_or_typed_is_read_back_and_asked():
    assert _gate(PUT_ME_ON, _offered_then("Yes.", confidence=0.2))[0] == "handled"
    chief_holds.clear()
    yes._SEEN.clear()
    assert _gate(PUT_ME_ON, _offered_then("Yes.", voice=False))[0] == "handled"


def test_a_yes_said_over_chief_is_read_back_and_asked():
    assert _gate(PUT_ME_ON, _offered_then("Yes.", over_reply=True))[0] == "handled"


@pytest.mark.parametrize("action", [
    {**PUT_ME_ON, "person": "Pat Reed"},     # someone else: always read back
    {**PUT_ME_ON, "day": "2026-12-06"},      # another day than the one offered
    {**PUT_ME_ON, "place": "Greeter"},       # another place than the one offered
])
def test_only_what_was_offered_to_the_person_speaking_runs(action):
    verdict, res = _gate(action, _offered_then("Yes."))
    assert verdict == "handled" and res["needs_confirmation"]


def test_a_yes_to_a_read_back_of_something_else_never_runs_the_offer():
    """A text read back and held, then the offer: the yes is the text's (chief_spoken_yes), and the put-me-on the
    model writes beside it is read back with its own question."""
    _turn("Text Pat and put me on Usher for the 13th.")
    chief_holds.remember(USER, BIZ["id"], TEXT["type"], dict(TEXT), spoken=True)
    _reply("I'm ready to text Pat Reed. I'll put you on Usher for Sunday the 13th too. Want me to send it?")
    said = _turn("Yes.")
    assert said is True
    verdict, res = _gate(PUT_ME_ON, said)
    assert verdict == "handled" and res["needs_confirmation"]


def test_a_reply_that_ends_on_a_choice_or_no_question_is_not_an_offer():
    assert spots.offered_me(OFFER, PUT_ME_ON)
    assert not spots.offered_me(OFFER.replace("Should I go ahead?", "Should I go ahead, or hand it to Jo?"),
                                PUT_ME_ON)
    assert not spots.offered_me(OFFER.replace(" Should I go ahead?", ""), PUT_ME_ON)
    assert not spots.offered_me("Want me to text Pat that the Usher spot on the 13th is open?", PUT_ME_ON)
    assert spots.offered_me("I'm ready to put you on Usher, Sunday, December 13 at 11:00am. Nothing has run yet. "
                            "Should I put you on?", PUT_ME_ON)
    assert not spots.offered_me(OFFER, {**PUT_ME_ON, "day": "2026-12-01"})      # "11:00", "10:30" aren't the 1st


def test_the_reply_is_kept_for_the_next_turn_only():
    _turn("Put me on Usher for the 13th.")
    _reply(OFFER)
    _turn("Yes.")
    assert chief_holds.last_reply(USER, BIZ["id"]) == OFFER
    _reply("You're on Usher.")
    _turn("Thanks.")
    assert chief_holds.last_reply(USER, BIZ["id"]) == "You're on Usher."
    _turn("And Pat?")                                  # the reply before this one was never written
    assert chief_holds.last_reply(USER, BIZ["id"]) == ""


def test_chief_chat_keeps_the_final_reply_before_the_turn_ends():
    src = inspect.getsource(cos.chief_chat)
    assert src.index("reply_said(") < src.index("_holds_end.turn_ended(")


def test_the_read_says_you_for_the_callers_own_unanswered_ask():
    """Call 11, Sunday the 6th: his own ask, not sent yet, read as his name, and Chief said he was on the list."""
    names = {"c-lee": "Lee Ford", "c-pat": "Pat Reed"}
    mine = spots._spot_words({"contact_id": "c-lee", "status": "asked"}, names, "c-lee")
    assert mine.startswith("you (Lee Ford), asked, not sent yet") and "aren't on it until you say yes" in mine
    assert spots._spot_words({"contact_id": "c-pat", "status": "asked"}, names, "c-lee") == "Pat Reed, asked, not sent yet"
    assert spots._spot_words({"contact_id": "c-lee", "status": "yes"}, names, "c-lee") == "you (Lee Ford), said yes"
    assert spots._spot_words({"contact_id": "c-lee", "status": "asked"}, names) == "Lee Ford, asked, not sent yet"
