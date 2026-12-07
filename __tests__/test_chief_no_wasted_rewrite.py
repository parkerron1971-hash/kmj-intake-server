# __tests__/test_chief_no_wasted_rewrite.py
#
# Kevin's seventh test call, 2026-11-30. After each action that was held for a spoken yes, and after the one
# that failed, the turn asked the model to rewrite its reply (1.2 to 2.1 s each, three turns), and then said
# the receipts' own report instead: when any action failed or was held, chief_truth._finalize_reply always
# does. The rewrite was written, waited for, paid for and thrown away.
#
#   * a failed or held action: no rewrite is asked for, and what goes out is word for word what went out
#     before;
#   * actions that all went through: the rewrite is still asked for, as before.

from __future__ import annotations

import asyncio

import pytest

import chief_of_staff as cos
import chief_truth

HELD = {"type": "schedule_action", "failed": True, "needs_confirmation": True, "nav": None,
        "result": "Failed: HELD FOR A SPOKEN YES — this arrived by voice and schedule action is not reversible.",
        "label": "Before I schedule action I need your spoken go-ahead — nothing has run yet. "
                 "Say \"go ahead\" or \"send it\" and I will do it."}
FAILED = {"type": "ask_to_serve", "failed": True, "label": "ask to serve",
          "result": "failed: \"Dana Whitfield\" isn't on Welcome. Add them to the team first. Nothing changed."}
DONE = {"type": "create_task", "result": "added", "label": "✅ Task: Call the plumber"}
DRAFT = "Done. I've scheduled that for you and you're all set."


@pytest.fixture
def model(monkeypatch):
    calls = []

    async def _call_claude(client, system, messages, **kw):
        calls.append(system)
        return "A rewrite the model wrote."
    monkeypatch.setattr(cos, "_call_claude", _call_claude)
    return calls


def _compose(taken):
    return asyncio.run(cos._compose_post_action_reply(
        None, original_message="Text me a reminder", first_pass_clean=DRAFT, taken=taken, business_id="b1"))


def _heard(reply, taken):
    return asyncio.run(chief_truth._finalize_reply(
        None, reply, ctx={}, view_detail=None, taken=taken, message="Text me a reminder", business_id="b1",
        reviewer=None))[0]


@pytest.mark.parametrize("taken", [[HELD], [FAILED], [DONE, FAILED], [HELD, HELD]],
                         ids=["held", "failed", "one done and one failed", "two held"])
def test_no_rewrite_is_asked_for_and_the_same_words_go_out(model, taken):
    composed = _compose([dict(t) for t in taken])
    assert model == [], "the model was asked for a rewrite that is never said"
    assert composed == cos._deterministic_fallback_reply(taken)
    # What reaches the person is the receipts' report either way: with the rewrite (before) or without it.
    assert _heard("A rewrite the model wrote.", taken) == _heard(composed, taken) == cos._deterministic_fallback_reply(taken)
    assert DRAFT not in composed, "the optimistic draft never survives a failure"


def test_a_turn_whose_actions_all_went_through_still_gets_its_rewrite(model):
    assert _compose([dict(DONE)]) == "A rewrite the model wrote."
    assert len(model) == 1


def test_the_finalizer_rule_this_rests_on_still_holds():
    """If a failed action ever stopped winning the reply, the skipped rewrite would matter again."""
    assert _heard("Anything at all.", [FAILED]) == cos._deterministic_fallback_reply([FAILED])
    assert _heard("Anything at all.", [HELD]) == HELD["label"]
