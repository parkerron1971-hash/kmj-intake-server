"""M-9 step 2 F and the conversation cues (behind CHIEF_FLOW).

Kevin, 2026-11-28, after his call at Love City: "I'm just trying to get an understanding of your limits"
was answered as if he wanted someone placed ("Who did you have in mind, and for what role?"), and a
142-word spoken answer ran about fifty seconds. Answer length is discretion, not a cap.

Pins: every cue is in the block, the block is compact, it rides the per-business stable segment (never
above the global split, never in the turn tail), the prompt is byte-identical with the switch off, the
voice block trades its fixed length for discretion and changes nothing else, and both reach the turn only
behind chief_flow.
"""
from __future__ import annotations

import collections
import inspect
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import chief_conversation_cues as cues  # noqa: E402
import chief_models  # noqa: E402
import chief_of_staff as cos  # noqa: E402


def _ctx():
    return collections.defaultdict(lambda: [], {
        "business": {"id": "b1", "name": "Biz", "settings": {"practitioner_name": "K"}, "voice_profile": {}}})


@pytest.mark.parametrize("cue", [
    "Answer what was actually asked, at the length a thoughtful person would use",
    "Just asking", "Take no action, and don't ask who they have in mind",
    "\"Do it\", \"go ahead\"", "\"Wait\", \"hold on\", \"never mind\"", "drop that thread",
    "A follow-up on your last answer", "Don't restart", "\"You already said that\"",
    "Thinking out loud", "Ask ONE short question", "Frustration", "shorter and plainer",
    "A long list is summed up with the few that matter most, not recited", "Add nothing more on that subject",
])
def test_every_cue_is_in_the_block(cue):
    assert cue in cues.CUES_BLOCK


def test_the_block_is_compact():
    assert len(cues.CUES_BLOCK) < 1900, len(cues.CUES_BLOCK)   # about 400 tokens
    assert cues.CUES_BLOCK.count("\n- ") == 8


def test_the_cues_ride_the_per_business_stable_segment_and_off_changes_nothing():
    off = cos._build_system_prompt(_ctx(), False)
    assert off == cos._build_system_prompt(_ctx(), False, flow_block=""), "off: byte-identical"
    assert "Keep responses concise unless asked for depth.\n\n[[CHIEF_CACHE_SPLIT]]" in off, "as before"
    on = cos._build_system_prompt(_ctx(), False, flow_block="\n" + cues.CUES_BLOCK)
    g, c = on.index("[[CHIEF_GLOBAL_SPLIT]]"), on.index("[[CHIEF_CACHE_SPLIT]]")
    at = on.index("CONVERSATION CUES")
    assert g < at < c, "between the global split and the cache split"
    assert on[:g] == off[:g], "the universal segment is the same for every business"
    assert on[c:] == off[off.index("[[CHIEF_CACHE_SPLIT]]"):], "the state and turn tail are untouched"


def test_the_call_trades_its_fixed_length_for_discretion_and_nothing_else():
    flow = cues.VOICE_DELIVERY_BLOCK_FLOW
    assert "110 words" in chief_models.VOICE_DELIVERY_BLOCK and "110 words" not in flow
    assert "You are talking, not writing" in flow and "gets the whole thing, start to finish" in flow
    rest_today = chief_models.VOICE_DELIVERY_BLOCK.replace(cues._FIXED_LENGTH, "")
    assert flow.replace(cues._DISCRETION, "") == rest_today
    assert "No markdown, no bullet lists" in flow


def test_both_reach_the_turn_only_behind_chief_flow():
    src = inspect.getsource(cos.chief_chat)
    assert "_flow_on = await _chief_flow.on_for_turn(biz.get('id'))" in src
    assert "chief_conversation_cues.CUES_BLOCK\n                            if _flow_on and not is_coach_mode" in src
    assert "VOICE_DELIVERY_BLOCK_FLOW if _flow_on" in src


def test_a_call_answer_is_sized_by_judgment_with_no_count_and_no_tag_line():
    """Kevin, 2026-11-30: "If it's not something Claude would do, I don't want Chief to do it either." No
    server-side cut, no fixed count, no set phrase. His fourth call: 177 words for "The roles and leaders."."""
    flow, block = cues.VOICE_DELIVERY_BLOCK_FLOW, cues.CUES_BLOCK
    for gone in ("Want the rest?", "two to four sentences", "three biggest things", "60 to 80 words",
                 "More than five names or items"):
        assert gone not in flow and gone not in block, gone
    assert not re.search(r"\b\d+\s+(?:words|sentences)\b", flow + block), "no count of words or sentences"
    for kept in ("one point, not a tour of what you found", "What you looked up is for you, not for reading out",
                 "is not a request for a report", "Offer more only when there really is more they would likely want",
                 "No set closing line", "An offer they didn't take up is not made again"):
        assert kept in flow, kept
    # The example in it is no church's own facts: the prompt is the same for every business.
    assert "Three of the eight are filled" in flow and "Prayer" not in flow
    assert "110 words" in chief_models.VOICE_DELIVERY_BLOCK, "today's call block (CHIEF_FLOW off) is untouched"
