"""A negation isn't work done: "nothing is being changed" says what did NOT happen.

Kevin's second test call, 2026-11-29, Love City (kai/reviews/chief-test-call-2.md, turn b4470041): his
"What can you do with roles and leaders?" was withheld, and the repair was rejected too:

    reply recovery rejected (action claim without a write receipt :: nothing is being changed)

_DONE_CLAIM read "changed" as work done whatever came before it, so the honest line counted as a claim of
work, and on a turn that wrote nothing that rejects the reply outright.

Pins:
  * a clause that says something did not happen is not work done; any other clause still is
  * cited against the list of actions on a turn that wrote nothing, it is the turn's own state
  * the early sentence check's guard reads it the same way
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import chief_truth as truth  # noqa: E402

ACTIONS = {"system:chief_actions": {"kind": "capability", "complete": True, "text": (
    "- change_map: makes one change to a church's leaders map (owner or admin); undo_map_change puts it back")}}
QUOTE = "makes one change to a church's leaders map"


@pytest.mark.parametrize("sentence,done", [
    ("nothing is being changed", False),
    ("Nothing is being changed.", False),
    ("I haven't changed anything.", False),
    ("I've not changed the map.", False),
    ("Nothing has changed on the map yet.", False),
    ("No changes were made.", False),
    ("I haven't asked anyone yet.", False),
    ("I changed the map.", True),
    ("I set up your page.", True),
    ("I asked Minnie.", True),
    ("Nothing was sent, but I updated the map.", True),
    ("I haven't texted her, and I moved the meeting.", True),
])
def test_a_negation_is_not_work_done_and_anything_else_still_is(sentence, done):
    assert truth._says_done(sentence) is done, sentence


def _cite(claim, sources=ACTIONS):
    raw = json.dumps({"verdict": "supported", "claims": [
        {"text": claim, "kind": "fact", "source_id": "system:chief_actions", "quote": QUOTE}]})
    return truth.assess_review(raw, claim, sources)


@pytest.mark.parametrize("claim", ["nothing is being changed", "I haven't changed anything on the map."])
def test_the_repair_that_was_rejected_on_the_call_now_stands(claim):
    verdict, _, reason = _cite(claim)
    assert verdict == "supported", reason


def test_on_a_turn_that_wrote_something_the_negation_proves_nothing():
    wrote = {**ACTIONS, "receipt:1": {"kind": "receipt", "effect": "write", "text": '{"type": "change_map"}'}}
    verdict, _, _ = _cite("nothing is being changed", wrote)
    assert verdict == "unsupported"


@pytest.mark.parametrize("claim", ["I changed the map.", "Nothing was sent, but I updated the map.",
                                   "Nothing has changed for the 3 people on the map."])
def test_work_done_or_a_record_still_never_stands_on_the_list(claim):
    verdict, _, reason = _cite(claim)
    assert verdict == "unsupported", (claim, reason)


def _guarded(caplog, sentence):
    caplog.clear()
    with caplog.at_level("INFO", logger="chief.truth"):
        asyncio.run(truth.review_stream_prefix(None, sentence, sources={}, message="What can you do with roles?",
                                               business_id=None))
    return '"reason":"action_guard"' in caplog.text


def test_the_early_check_no_longer_holds_a_negation_as_work_done(caplog):
    assert not _guarded(caplog, "Nothing has changed on the map yet.")
    assert not _guarded(caplog, "I haven't changed anything.")
    assert _guarded(caplog, "I changed the map."), "work done is still held before any reviewer"
    assert _guarded(caplog, "Nothing was sent, but I updated the map.")
