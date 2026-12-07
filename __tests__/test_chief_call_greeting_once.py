"""On a call, "Hey, Chief." is answered once.

Kevin's sixth test call (2026-11-30, deploy 98d9a333): he said "Hey, Chief." and heard an opening line of
two sentences, then the model's greeting, then the stock line "I'm here. I received your message. What
would you like help with?" Three causes, one each below:

  * the finalizer chose the stock line before the call-only check ran, and it was joined on after a
    greeting already spoken (new with the call-only check, which lets the greeting flow);
  * a greeting got an opening line in front of it at all;
  * the first turn after a restart was not yet "known good", so the CHIEF_FLOW check was skipped and the
    turn got the long two-sentence opening.

Typed chat keeps the stock line exactly as it was.
"""
import asyncio
import inspect
import os
import sys
import time
from unittest.mock import AsyncMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chief_call_check as call_check  # noqa: E402
import chief_fast_track as cft  # noqa: E402
import chief_of_staff as chief  # noqa: E402
import chief_truth as truth  # noqa: E402

STOCK = "I'm here. I received your message. What would you like help with?"
GREETING = "Hey, Pastor. Good to hear from you. What's on your heart?"


def _final(message, draft, *, on_a_call):
    return asyncio.run(truth.finalize_reply(
        None, draft, ctx={}, view_detail={}, taken=[], message=message, business_id="fixture",
        reviewer=AsyncMock(side_effect=RuntimeError("offline")), call_check=on_a_call))


def _heard(message, draft):
    """What the call says in all: the sentences spoken as they streamed, then the finalizer's answer joined on."""
    early = []
    streamer = chief._SentenceStreamer(early.append, call_check.CallProver(message), message=message)
    streamer(draft + " ")
    streamer.finish_input()
    said = "".join(s.replace(chief.PROSE_PREFIX, "") for s in early).strip()
    final, _meta = _final(message, draft, on_a_call=True)
    return chief._stitch_after_stream(said, final, asked_for_work=False) if said else final


# --- the stock line -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("message,draft", [
    ("Hey, Chief.", GREETING),
    ("Hello!", "Hello, Pastor. What can I do for you?"),
    ("Chief, are you there?", "I'm here. What do you need?"),
    ("Can you hear me?", "Yes, I've got you. Go ahead."),
    ("Thanks, Chief.", "You're welcome, Pastor."),
])
def test_on_a_call_the_greeting_is_heard_once(message, draft):
    heard = _heard(message, draft)
    assert heard == draft, heard
    assert "received your message" not in heard


@pytest.mark.parametrize("message", ["Hey, Chief.", "Hello!", "Can you hear me?"])
def test_on_a_call_the_models_own_greeting_is_the_answer(message):
    reply, meta = _final(message, GREETING, on_a_call=True)
    assert reply == GREETING and meta["status"] != "acknowledged"


def test_on_a_call_an_empty_reply_still_gets_the_stock_line():
    for empty in ("", "   ", None):
        reply, meta = _final("Hey, Chief.", empty, on_a_call=True)
        assert reply == STOCK and meta["status"] == "acknowledged"


def test_on_a_call_a_greeting_that_claims_work_is_still_blocked():
    draft = "Hey, Pastor. I texted the Welcome team about Sunday."
    reply, _meta = _final("Hey, Chief.", draft, on_a_call=True)
    assert "texted" not in reply
    assert "texted" not in _heard("Hey, Chief.", draft)


@pytest.mark.parametrize("message,want", [("Hey, Chief.", STOCK), ("Hello!", STOCK), ("Thanks, Chief.", "You're welcome.")])
def test_typed_chat_keeps_the_stock_line(message, want):
    reply, meta = _final(message, "Yes, I heard everything and sent your email.", on_a_call=False)
    assert reply == want and meta["status"] == "acknowledged"


def test_a_failed_action_still_wins_on_a_call():
    reply, meta = asyncio.run(truth.finalize_reply(
        None, "Hello!", ctx={}, view_detail={},
        taken=[{"type": "send_sms", "failed": True, "result": "Failed: offline", "label": "Message failed"}],
        message="Can you hear me?", business_id="fixture", reviewer=AsyncMock(), call_check=True))
    assert meta["status"] == "receipts"


# --- nothing in front of a greeting ---------------------------------------------------------------------------

def test_a_greeting_turn_is_the_check_in_set_and_nothing_else():
    for m in ("Hey, Chief.", "Hello!", "hey chief", "Chief, are you there?", "Can you hear me?", "Thanks, Chief.",
              "Thank you!"):
        assert cft.greeting_turn(m) and cft.says_nothing_first(m), m
    for m in ("Hey Chief, who's serving this Sunday?", "Hello, how many invoices are overdue?",
              "Thanks, now text the ushers.", "Who leads the greeters?", ""):
        assert not cft.greeting_turn(m), m
    assert cft.says_nothing_first("Actually, never mind.") and not cft.greeting_turn("Actually, never mind.")


def test_the_opening_line_and_the_lead_both_ask_the_same_rule():
    assert "says_nothing_first(self.message)" in inspect.getsource(cft.TwoTrack._full)
    assert "says_nothing_first(self.message)" in inspect.getsource(cft.TwoTrack._lead)


# --- the first turn of a call knows the flow ------------------------------------------------------------------

@pytest.fixture
def _clean_pairs():
    known, styles = dict(cft._KNOWN_GOOD), dict(cft._STYLES)
    cft._KNOWN_GOOD.clear()
    cft._STYLES.clear()
    yield
    cft._KNOWN_GOOD.clear()
    cft._KNOWN_GOOD.update(known)
    cft._STYLES.clear()
    cft._STYLES.update(styles)


def test_the_prewarm_read_is_enough_to_ask_about_the_flow_and_not_enough_for_the_fast_lane(_clean_pairs):
    assert not cft.read_allowed("user-1", "biz-1")
    cft.remember_style("user-1", {"id": "biz-1"})            # what the mic-open prewarm does after its RLS read
    assert cft.read_allowed("user-1", "biz-1")
    assert not cft.known_good("user-1", "biz-1")             # the fast lane still waits for a full turn
    assert not cft.read_allowed("user-2", "biz-1") and not cft.read_allowed("user-1", "biz-2")


def test_a_full_turn_is_enough_too_and_both_run_out(_clean_pairs, monkeypatch):
    cft.note_full_turn_ok("user-1", "biz-1")
    assert cft.read_allowed("user-1", "biz-1")
    cft._KNOWN_GOOD.clear()
    cft.remember_style("user-1", {"id": "biz-1"})
    real = time.time()
    monkeypatch.setattr(cft.time, "time", lambda: real + cft.KNOWN_GOOD_TTL_S + 5)
    assert not cft.read_allowed("user-1", "biz-1")


def test_the_lead_asks_about_the_flow_for_a_pair_the_prewarm_read():
    src = inspect.getsource(cft.TwoTrack.lead)
    assert "self.verified or read_allowed(self.user_id, self.business_id)" in src
    # The fast lane's own gate is untouched.
    assert "_on(\"CHIEF_ROUTER_FAST_LANE\") and self.verified" in inspect.getsource(cft.TwoTrack)
