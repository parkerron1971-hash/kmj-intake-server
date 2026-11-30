"""Every lookup Chief is offered runs when Chief calls it.

Kevin's sixth test call (2026-11-30): "Walk me through how This Sunday works" was answered "the step-by-step
page isn't something I can read from here", and "Who leads the greeters?" with "the leaders lookup came back
cut off". Both reads exist. #2140 and #2141 (2026-11-29) added `this_sunday`, `sunday_roles`,
`everyone_who_leads` and `group_leaders` to the list of lookups the model is shown
(`chief_tool_loop.read_tool_definitions`) and not to the list `execute_tool_use` lets run, so each call came
back "'<name>' is not a mid-turn lookup". Two lists that must agree; this file holds them together.
"""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import action_proposals  # noqa: E402
import action_registry  # noqa: E402
import chief_of_staff as chief  # noqa: E402
import chief_tool_loop as loop  # noqa: E402

# Handled before the dispatch gate, by its own branch of run_tool_round (its result is a picture).
OWN_BRANCH = {"view_website"}


def _offered_reads():
    names = []
    for tool in loop.read_tool_definitions():
        name = tool.get("name")
        if name in OWN_BRANCH or name in action_proposals.PROPOSALS:
            continue
        if action_registry.effect(name) != action_registry.READ:
            continue
        names.append(name)
    return sorted(set(names))


def test_there_are_lookups_to_check():
    names = _offered_reads()
    assert len(names) > 60
    for name in ("this_sunday", "sunday_roles", "everyone_who_leads", "group_leaders", "serving_week"):
        assert name in names, name


@pytest.mark.parametrize("name", _offered_reads())
def test_an_offered_lookup_reaches_its_handler(name, monkeypatch):
    called = []

    async def handler(client, biz, action):
        called.append(action.get("type"))
        return {"type": name, "result": "ok", "label": "ok"}

    monkeypatch.setitem(chief.ACTION_HANDLERS, name, handler)
    loop.reset_turn(writes_allowed=False)
    is_error, text = asyncio.run(loop.execute_tool_use(None, {"id": "biz-1", "type": "ministry"}, name, {}))
    assert "not a mid-turn lookup" not in text and "not available mid-turn" not in text, text
    assert called == [name] and not is_error, text


def test_the_four_from_the_sixth_call_by_name(monkeypatch):
    for name in ("this_sunday", "sunday_roles", "everyone_who_leads", "group_leaders"):
        assert action_registry.effect(name) == action_registry.READ
        assert name in chief.ACTION_HANDLERS


def test_a_write_or_an_unknown_verb_is_still_refused_as_a_lookup():
    loop.reset_turn(writes_allowed=False)
    is_error, text = asyncio.run(loop.execute_tool_use(None, {"id": "biz-1"}, "not_a_real_verb", {}))
    assert is_error
    is_error, text = asyncio.run(loop.execute_tool_use(None, {"id": "biz-1"}, "show_view", {}))
    assert is_error and "not a mid-turn lookup" in text
