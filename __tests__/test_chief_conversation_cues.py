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
    "Answer first, only as long as the question needs", "Want the rest?",
    "Just asking", "Take no action, and don't ask who they have in mind",
    "\"Do it\", \"go ahead\"", "\"Wait\", \"hold on\", \"never mind\"", "drop that thread",
    "A follow-up on your last answer", "Don't restart", "\"You already said that\"",
    "Thinking out loud", "Ask ONE short question", "Frustration", "shorter and plainer",
    "most questions get two to four sentences", "More than five names or items", "Add nothing more on that subject",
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
    assert "a yes or no gets a sentence" in flow and "Want the rest?" in flow
    rest_today = chief_models.VOICE_DELIVERY_BLOCK.replace(cues._FIXED_LENGTH, "")
    # Discretion in place of the fixed length, and the same rule once more as the block's last line
    # (Kevin's third call, 2026-11-29: test_chief_call_ordinary_talk). Nothing else differs.
    assert flow.replace(cues._DISCRETION, "") == rest_today + cues._LAST_CHECK
    assert "No markdown, no bullet lists" in flow


def test_both_reach_the_turn_only_behind_chief_flow():
    src = inspect.getsource(cos.chief_chat)
    assert "_flow_on = await _chief_flow.on_for_turn(biz.get('id'))" in src
    assert "chief_conversation_cues.CUES_BLOCK\n                            if _flow_on and not is_coach_mode" in src
    assert "VOICE_DELIVERY_BLOCK_FLOW if _flow_on" in src


def test_a_call_answer_to_what_can_you_do_is_the_three_biggest_things_and_an_offer():
    """Kevin's second call (2026-11-29): "What can you do with roles and leaders?" ran about 190 and 230 words."""
    flow = cues.VOICE_DELIVERY_BLOCK_FLOW
    assert "Asked what you can do" in flow and "the three biggest things" in flow
    assert "about 60 to 80 words" in flow and "never the whole list on a call" in flow
    assert "three biggest things" not in cues.CUES_BLOCK, "a call's length only: the typed answer keeps its cues"
    assert "three biggest things" not in chief_models.VOICE_DELIVERY_BLOCK, "today's call block is untouched"
