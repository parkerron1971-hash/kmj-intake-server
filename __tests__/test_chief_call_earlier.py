"""On a call, what Chief's earlier turns looked up and what ran is shown again on the next turns (chief_call_earlier).

Kevin's eleventh test call (2026-12-03): Chief read Sunday's time (11:00) on one turn; on "Stop." it took the answer
back ("I never actually looked... my overnight notes said 10:30"), because the history carries only an earlier
turn's words. Replayed on the call's own prompt: 3 of 3 took it back on main, 0 of 3 with the earlier lookups shown.
A made-up church below.
"""
from __future__ import annotations

import inspect
import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chief_call_check as cc  # noqa: E402
import chief_call_earlier as earlier  # noqa: E402
import chief_truth as truth  # noqa: E402

USER, BIZ = "user-1", "biz-1"
SPOT = ("Usher (Welcome), Sunday, Dec 6 at 11:00am (Sunday service): spot 1: you (Lee Ford), asked, not sent yet. "
        "The Welcome team arrives by 10:30am.")
RAN = {"type": "ask_to_serve", "failed": False, "label": "Put Lee on Usher, Sun Dec 13 11:00am",
       "result": "You're on Usher (Welcome), Sunday, Dec 13 at 11:00am (Sunday service), with your own yes."}
HELD = {"type": "send_sms", "failed": True, "needs_confirmation": True, "label": "I'm ready to text Pat.",
        "result": "Failed: HELD FOR A SPOKEN YES"}
T = 1_000_000.0


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("CHIEF_CALL_EARLIER", raising=False)
    earlier.clear()
    yield
    earlier.clear()


def _turn_with(reads, taken=(), now=T):
    token = truth.begin(USER, "When is service?")
    try:
        for name, text in reads:
            truth.record("tool:" + name, {"result": text} if not isinstance(text, str) else text)
        truth.record("context:church_facts", "Sunday services: Sunday Worship at 11:00 AM.", kind="context")
        return earlier.keep(USER, BIZ, list(taken), now=now)
    finally:
        truth.end(token)


def test_the_next_turn_is_shown_what_the_last_one_looked_up_and_what_ran():
    assert _turn_with([("serving_spot", SPOT)], [RAN, HELD]) == 2
    out = earlier.block(USER, BIZ, now=T + 70)
    assert out.startswith("\nEARLIER ON THIS CALL:") and "OVERNIGHT NOTES are older" in out
    assert "- 1 min ago, a lookup (serving_spot): " in out and "Dec 6 at 11:00am" in out
    assert "- 1 min ago, ran (ask_to_serve): You're on Usher (Welcome), Sunday, Dec 13" in out
    assert "HELD" not in out and "text Pat" not in out          # held for a yes: nothing ran
    assert "Worship at 11:00 AM" not in out                      # the fact sheet is in every prompt already


def test_nothing_is_shown_for_another_login_another_church_or_an_old_call():
    _turn_with([("serving_spot", SPOT)])
    assert earlier.block("user-2", BIZ, now=T + 5) == "" and earlier.block(USER, "biz-2", now=T + 5) == ""
    assert earlier.block(USER, BIZ, now=T + earlier.MAX_AGE_S + 1) == ""


def test_a_short_receipt_says_what_it_did_in_its_own_label():
    _turn_with([], [{"type": "send_sms", "failed": False, "label": "Text sent to Pat Reed", "result": "sent"}])
    assert "ran (send_sms): Text sent to Pat Reed" in earlier.block(USER, BIZ, now=T + 1)


def test_the_newest_are_kept_and_the_block_stays_short():
    for i in range(earlier.MAX_ITEMS + 4):
        _turn_with([("serving_spot", f"Read number {i}. " + "x" * 2000)], now=T + i)
    out = earlier.block(USER, BIZ, now=T + 30)
    assert "Read number 0." not in out and f"Read number {earlier.MAX_ITEMS + 3}." in out
    assert len(out) <= earlier.MAX_CHARS + len(earlier.HEAD) + 4


def test_off_shows_and_keeps_nothing(monkeypatch):
    monkeypatch.setenv("CHIEF_CALL_EARLIER", "off")
    assert _turn_with([("serving_spot", SPOT)], [RAN]) == 0 and earlier.block(USER, BIZ, now=T + 1) == ""


def test_a_turn_with_no_lookup_and_nothing_run_keeps_nothing_and_never_raises():
    assert _turn_with([]) == 0
    assert earlier.keep(USER, BIZ, None) == 0                     # no turn evidence at all
    assert earlier.keep(USER, BIZ, [None, "x", {"type": "a"}]) == 0


def test_a_true_answer_said_again_from_an_earlier_lookup_stands():
    """The call check counts the earlier block as something read: "Service on the 6th is at 11:00" is said again
    on "Stop." without this turn's own lookup, and stays."""
    _turn_with([("serving_spot", SPOT)])
    token = truth.begin(USER, "Stop.")
    try:
        truth.record("context:earlier_on_call", earlier.block(USER, BIZ, now=T + 60), kind="context")
        reads = cc.turn_reads()
        assert cc.read_supports("The Usher spot on Sunday, Dec 6 is still asked, not sent yet.", reads, "Stop.")
        assert not cc.read_supports("I sent the Usher ask for Sunday, Dec 6.", reads, "Stop.")
    finally:
        truth.end(token)


def test_chief_chat_shows_it_on_call_turns_and_keeps_each_call_turns():
    import chief_of_staff as cos
    src = inspect.getsource(cos.chief_chat)
    shown = src.index("chief_call_earlier.block(")
    assert src.rindex('if lane == "voice":', 0, shown) > src.rindex("system = system", 0, src.index('if lane == "voice":'))
    assert "if _flow_on:" in src[src.rindex('if lane == "voice":', 0, shown):shown]
    assert "chief_truth.record('context:earlier_on_call'" in src
    assert src.index("chief_call_earlier.keep(") > shown and src.index("_earlier_keep = False") < shown


def test_the_overnight_note_gives_way_to_what_was_read_live(monkeypatch):
    import business_brain
    import vertical_context
    monkeypatch.setattr(business_brain, "digest_for", lambda bid: "The service shows 10:30 against the usual 11:00.")
    # The owner's alone (vertical_context.overnight_notes_block): its words are the same wherever it goes.
    block = vertical_context.overnight_notes_block({"id": BIZ, "owner_id": "owner-1", "type": "church",
                                                    "settings": {}}, "owner-1")
    assert "older than anything read today" in block and "Never take back an answer because of a note" in block
    assert "The service shows 10:30" in block
