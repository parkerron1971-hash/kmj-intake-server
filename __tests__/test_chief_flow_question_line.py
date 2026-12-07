"""M-9 step 2 E (CHIEF_FLOW): a withheld answer to a QUESTION says so in a question's words.

Kevin's call at Love City, 2026-11-28 (request 70897048): "No, I don't have no one specific. I'm just
trying to get an understanding of your limits and what you can and cannot do." After 16 s of silence he
heard "No action ran in this request. I couldn't verify my proposed answer. Would you like me to try
again?" and hung up. He asked nothing to be done, so "No action ran" answered the wrong thing.
"""
from __future__ import annotations

import asyncio
import inspect
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import chief_flow  # noqa: E402
import chief_truth as truth  # noqa: E402

TODAY = [
    "I kind of wanna know, do you know how all works at the office?",
    "I know if you actually know the list of fairly well. Are you able to, if I was to request, are you able "
    "to put someone in position based on my request?",
    "No, I don't have no one specific. I'm just trying to get an understanding of your limits and what you can "
    "and cannot do. So that's me just asking.",
]


@pytest.mark.parametrize("message", TODAY + ["What's on the calendar tomorrow?", "Never mind.",
                                             "Hmm, I'm thinking about moving the youth night."])
def test_a_question_or_thinking_out_loud_does_not_ask_for_work(message):
    assert not truth.asks_for_work(message), message


@pytest.mark.parametrize("message", ["Send Mirela the ask for prayer leader.", "Can you text the guests from Sunday?",
                                     "Okay so put Tasha over hospitality", "go ahead", "Yes, send it.",
                                     "Please record the gifts for the 22nd."])
def test_a_request_asks_for_work(message):
    assert truth.asks_for_work(message), message


def test_the_question_line_replaces_only_a_withheld_line_on_a_question_with_nothing_written():
    q = TODAY[2]
    assert truth.question_withheld_reply(truth.NO_ACTION_REPLY, q, []) == truth.QUESTION_WITHHELD_REPLY
    assert truth.question_withheld_reply(truth.UNVERIFIED_REPLY, q, [{"type": "list_map"}]) \
        == truth.QUESTION_WITHHELD_REPLY, "a lookup that ran is not work done"
    assert truth.question_withheld_reply(truth.NO_ACTION_REPLY, "Send the ask to Mirela.", []) \
        == truth.NO_ACTION_REPLY, "a request keeps 'No action ran'"
    assert truth.question_withheld_reply(truth.UNVERIFIED_REPLY, q, [{"type": "change_map"}]) \
        == truth.UNVERIFIED_REPLY, "after a write, 'ask me again' could do it twice"
    assert truth.question_withheld_reply("A real answer.", q, []) == "A real answer."


def test_the_line_is_honest_and_every_wall_count_still_sees_it():
    line = truth.QUESTION_WITHHELD_REPLY
    assert "couldn't confirm" in line and "won't guess" in line
    import chief_quality
    import chief_rail
    import chief_of_staff
    assert any(line.startswith(p) for p in chief_quality.WALL_PREFIXES)
    assert chief_rail._WALL.search(line)
    assert any(line.startswith(p) for p in chief_of_staff._WITHHELD_REPLIES)
    assert line in truth.WITHHELD_REPLIES


def test_the_swap_runs_only_behind_chief_flow():
    import chief_of_staff
    src = inspect.getsource(chief_of_staff.chief_chat)
    at = src.index("chief_truth.question_withheld_reply(")
    assert "_chief_flow.on_for_turn(biz.get('id'))" in src[at - 400:at]


def test_the_switch(monkeypatch):
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda b: b == "kevins")
    # Unset, it is on: every church (pushed 2026-12-07, Kevin's yes after his fourteenth test call). Until then
    # unset was owner, only the platform owner's own businesses (KAI, 2026-11-29).
    monkeypatch.delenv("CHIEF_FLOW", raising=False)
    assert chief_flow.mode() == "on"
    assert chief_flow.on_for("kevins") and chief_flow.on_for("someone-else")
    assert asyncio.run(chief_flow.on_for_turn("someone-else")) is True
    monkeypatch.setenv("CHIEF_FLOW", "off")
    assert chief_flow.mode() == "off" and not chief_flow.on_for("kevins")
    assert asyncio.run(chief_flow.on_for_turn("kevins")) is False
    monkeypatch.setenv("CHIEF_FLOW", "on")
    assert chief_flow.on_for("b") and asyncio.run(chief_flow.on_for_turn("b"))
    monkeypatch.setenv("CHIEF_FLOW", "owner")
    assert chief_flow.on_for("kevins") and not chief_flow.on_for("someone-else")
    monkeypatch.setenv("CHIEF_FLOW", "sideways")
    assert chief_flow.mode() == "off"
