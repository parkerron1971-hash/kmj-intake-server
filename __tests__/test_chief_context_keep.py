"""On a call, the context that does not depend on the message is read once, not every turn (chief_context_keep).

Kevin's fifth test call (2026-11-30): each turn spent 1.4 to 3.0 s "reading your business" before the model
was asked. Timed read by read, the slow ones were the memory recall by meaning (an embedding and a search on
every message) and prose blocks that depend only on which church is asking. On a call those blocks are kept
for 90 s per replica and dropped on any change, and the recall gets 0.8 s. Every record is still read fresh.
"""
import asyncio
import inspect
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chief_context_keep as keep  # noqa: E402
import chief_of_staff as chief  # noqa: E402


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("CHIEF_CALL_CONTEXT", raising=False)
    keep.clear()
    for k in keep.stats:
        keep.stats[k] = 0
    yield
    keep.clear()


def _run(coro):
    return asyncio.run(coro)


# --- the switch -------------------------------------------------------------------------------------------

def test_keep_is_the_default_and_one_switch_turns_it_off(monkeypatch):
    assert keep.mode() == "keep" and keep.on()
    for value in ("fresh", "off", "0", "false", "FRESH"):
        monkeypatch.setenv("CHIEF_CALL_CONTEXT", value)
        assert keep.mode() == "fresh" and not keep.on()
    monkeypatch.setenv("CHIEF_CALL_CONTEXT", "anything else")
    assert keep.on()


# --- keeping ----------------------------------------------------------------------------------------------

def test_a_block_is_read_once_and_then_kept():
    reads = []

    async def read():
        reads.append(1)
        return "the playbook"

    async def two_turns():
        return [await keep.kept("biz-1", "playbook", read), await keep.kept("biz-1", "playbook", read)]

    assert _run(two_turns()) == ["the playbook", "the playbook"] and len(reads) == 1
    assert keep.stats["hits"] == 1 and keep.stats["misses"] == 1


def test_one_business_never_gets_another_business_block():
    async def read_a():
        return "A's profile"

    async def read_b():
        return "B's profile"

    async def go():
        return [await keep.kept("biz-a", "profile", read_a), await keep.kept("biz-b", "profile", read_b),
                await keep.kept("biz-a", "profile", read_b)]

    assert _run(go()) == ["A's profile", "B's profile", "A's profile"]


def test_an_owner_block_is_kept_under_its_owner():
    keep.put("biz-1", ("owner", "owner-1", "voice_block"), "one voice")
    assert keep.get("biz-1", ("owner", "owner-1", "voice_block")) == (True, "one voice")
    assert keep.get("biz-1", ("owner", "owner-2", "voice_block")) == (False, None)


def test_an_empty_answer_is_kept_and_a_failed_read_is_not():
    calls = []

    async def no_row():
        calls.append("empty")
        return {}

    async def failed():
        calls.append("failed")
        return None

    async def go():
        await keep.kept("biz-1", "raw", no_row)
        await keep.kept("biz-1", "raw", no_row)
        await keep.kept("biz-1", "block", failed)
        await keep.kept("biz-1", "block", failed)

    _run(go())
    assert calls == ["empty", "failed", "failed"]       # {} is an answer; None is a read that failed


def test_a_read_that_raises_is_not_kept_and_the_error_reaches_the_caller():
    async def boom():
        raise RuntimeError("down")

    with pytest.raises(RuntimeError):
        _run(keep.kept("biz-1", "brand", boom))
    assert keep.get("biz-1", "brand") == (False, None)


def test_a_kept_block_runs_out_when_the_call_goes_quiet(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(keep.time, "monotonic", lambda: now[0])
    keep.put("biz-1", "playbook", "x")
    now[0] += keep.KEEP_S - 1
    assert keep.get("biz-1", "playbook") == (True, "x")
    now[0] += keep.KEEP_S + 1               # nothing used it for longer than a pause between two turns
    assert keep.get("biz-1", "playbook") == (False, None)


def test_a_long_spoken_answer_does_not_run_it_out(monkeypatch):
    """Kevin's seventh test call: the walkthrough of This Sunday took over 70 s to say, and by his next
    question the blocks read at the start of that turn were past their 90 s."""
    now = [1000.0]
    monkeypatch.setattr(keep.time, "monotonic", lambda: now[0])
    keep.put("biz-1", "playbook", "x")
    now[0] += 120.0                         # the answer is written, said (178 words), and he asks again
    assert keep.get("biz-1", "playbook") == (True, "x")
    assert keep.KEEP_S >= 150.0, "longer than a long answer and the pause after it"


def test_each_use_keeps_it_for_the_call_but_never_past_its_age(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(keep.time, "monotonic", lambda: now[0])
    keep.put("biz-1", "playbook", "x")
    turns = 0
    while now[0] - 1000.0 + 100.0 <= keep.MAX_AGE_S:        # a turn every 100 s, each inside KEEP_S of the last
        now[0] += 100.0
        assert keep.get("biz-1", "playbook") == (True, "x"), now[0]
        turns += 1
    assert turns >= 5, "a six-minute call reads these once"
    now[0] += 100.0                         # still in use, and older than MAX_AGE_S: read again
    assert keep.get("biz-1", "playbook") == (False, None)
    assert keep.MAX_AGE_S == 600.0, "the church fact sheet's own ten minutes"


def test_a_change_drops_everything_kept_for_that_business_only():
    keep.put("biz-1", "playbook", "x")
    keep.put("biz-1", "brand", "y")
    keep.put("biz-2", "playbook", "z")
    keep.drop("biz-1")
    assert keep.get("biz-1", "playbook") == (False, None) and keep.get("biz-1", "brand") == (False, None)
    assert keep.get("biz-2", "playbook") == (True, "z") and keep.stats["drops"] == 1
    keep.drop("biz-1")              # nothing kept: not counted
    assert keep.stats["drops"] == 1


def test_it_holds_a_bounded_number_of_businesses():
    for i in range(keep.MAX_BUSINESSES + 5):
        keep.put(f"biz-{i}", "playbook", i)
    assert len(keep._kept) == keep.MAX_BUSINESSES
    assert keep.get(f"biz-{keep.MAX_BUSINESSES + 4}", "playbook")[0]


# --- the memory recall's deadline -------------------------------------------------------------------------

def test_a_recall_that_answers_in_time_is_used():
    async def read():
        return [{"id": "m1"}]

    assert _run(keep.within(read, 0.5, [])) == [{"id": "m1"}] and keep.stats["semantic_late"] == 0


def test_a_late_recall_is_left_behind_and_the_turn_goes_on():
    finished = []

    async def slow():
        await asyncio.sleep(0.2)
        finished.append(1)
        return [{"id": "m1"}]

    async def go():
        got = await keep.within(slow, 0.02, [])
        await asyncio.sleep(0.3)        # it is not cancelled mid-work; its answer is dropped
        return got

    assert _run(go()) == [] and finished == [1] and keep.stats["semantic_late"] == 1


def test_a_late_recall_that_then_fails_never_surfaces():
    async def slow_then_boom():
        await asyncio.sleep(0.05)
        raise RuntimeError("down")

    async def go():
        got = await keep.within(slow_then_boom, 0.01, [])
        await asyncio.sleep(0.1)
        return got

    assert _run(go()) == []


def test_no_deadline_means_wait():
    async def read():
        await asyncio.sleep(0.02)
        return "x"

    assert _run(keep.within(read, None, "late")) == "x"


# --- one log line a call turn -------------------------------------------------------------------------------

def test_a_turn_counts_its_own_kept_and_read_blocks_and_the_recalls_time():
    tally = {}

    async def read():
        return "x"

    async def recall():
        await asyncio.sleep(0.01)
        return [1]

    async def go():
        await keep.kept("biz-1", "playbook", read, tally=tally)
        await keep.kept("biz-1", "playbook", read, tally=tally)
        await keep.kept("biz-1", "brand", read, tally=tally)
        return await keep.within(recall, 0.5, [], tally=tally)

    assert _run(go()) == [1]
    assert tally["read"] == 2 and tally["kept"] == 1 and tally["recall_ms"] >= 5 and "recall_late" not in tally


def test_a_late_recall_is_counted_and_says_how_long_it_took_in_the_end(caplog):
    tally = {}

    async def slow():
        await asyncio.sleep(0.08)
        return [1]

    async def go():
        got = await keep.within(slow, 0.01, [], tally=tally)
        await asyncio.sleep(0.15)
        return got

    with caplog.at_level("INFO", logger="chief.context_keep"):
        assert _run(go()) == []
    assert tally == {"recall_late": 1}
    assert any("the late recall took" in r.getMessage() for r in caplog.records)


def test_the_turn_logs_one_line_only_on_a_call():
    src = inspect.getsource(chief._gather_context)
    assert src.count("[chief context keep] kept=%d read=%d recall=%s") == 1
    line = src.index("[chief context keep] kept=")
    assert src.rindex("if _keep_on:", 0, line) > src.index("complete_lists(_ctx)") and line < src.rindex("return _ctx")


# --- wired into the turn ----------------------------------------------------------------------------------

def test_only_a_voice_turn_with_chief_flow_on_keeps():
    src = inspect.getsource(chief.chief_chat)
    assert 'chief_models.lane_for_chat(req.mode or "", req.client_surface or "") == "voice"' in src
    assert "_on_a_call = bool(await _flow_for_context.on_for_turn(req.business_id))" in src
    assert "on_a_call=_on_a_call" in src
    # Every other caller of the snapshot reads everything, as before.
    assert inspect.signature(chief._gather_context).parameters["on_a_call"].default is False


def test_the_records_are_never_kept():
    """Only the prose blocks and the raw profile rows go through the keep. No table read does."""
    src = inspect.getsource(chief._gather_context)
    kept_names = ["business_profile_block", "maturity", "growth", "business_profile_raw", "brand", "playbook",
                  "blueprint", "site_doors", "foundation", "practitioner_block", "practitioner_raw", "voice_block"]
    for name in kept_names:
        assert f'"{name}"' in src, name
    assert src.count("_soft(_block(") == 11      # eleven blocks read in a thread, each through the keep
    assert "_keep.kept(biz_id, \"foundation\"" in src
    # The primary reads are plain `_sb(client, "GET", ...)` calls in `tasks`, untouched by the keep.
    tasks = src[src.index("tasks = ["): src.index("context_unavailable = []")]
    assert "_keep" not in tasks and "_block(" not in tasks and tasks.count("_sb(client") >= 15


def test_the_recall_gets_its_deadline_only_on_a_call():
    src = inspect.getsource(chief._gather_context)
    assert "_keep.within(read, _keep.SEMANTIC_WAIT_S, [], tally=_keep_tally) if _keep_on else read()" in src
    assert keep.SEMANTIC_WAIT_S == 0.8


def test_dropping_reads_everything_again_and_never_raises():
    keep.put("biz-1", "playbook", "x")
    chief._drop_kept_context({"id": "biz-1"})
    assert keep.get("biz-1", "playbook") == (False, None)
    chief._drop_kept_context(None)          # never raises


# ─── What drops the kept context: an action that runs, never one that is only held ───────────────────────
# Kevin's seventh test call used the kept blocks on 2 of 8 turns. Four turns had an action that was held for
# his spoken yes, and the drop came before the action, "whatever comes of it".

BIZ = {"id": "biz-1", "name": "Grace Hill Church", "type": "church", "owner_id": "user-1", "settings": {}}
TEXT = {"type": "send_sms", "contact_name": "Dana Whitfield", "message": "See you Sunday."}


@pytest.fixture
def turn(monkeypatch):
    """One action through the real dispatcher and the real gate, with the handlers and the outside world
    stubbed. Returns run(action, message=..., voice=...) -> the results; `ran` lists what a handler got."""
    from types import SimpleNamespace

    import chief_holds
    import inbound_hold
    import no_card_trial
    import policy_engine
    from chief_code import turn_scope
    ran = []
    outcome = {"failed": False}

    async def handler(client, biz, action):
        ran.append(action.get("type"))
        if outcome["failed"]:
            return {"type": action.get("type"), "result": "Failed: no phone on file", "label": "x", "failed": True}
        return {"type": action.get("type"), "result": "sent", "label": "Text sent to Dana Whitfield"}

    async def no_block(client, bid):
        return None
    for verb in ("send_sms", "sms_status", "show_view"):
        monkeypatch.setitem(chief.ACTION_HANDLERS, verb, handler)
    monkeypatch.setattr(policy_engine, "evaluate", lambda *a, **k: SimpleNamespace(allowed=True, rule="owner", reason=""))
    monkeypatch.setattr(no_card_trial, "blocks_async", no_block)
    monkeypatch.setattr(inbound_hold, "flagged_recipient", lambda biz, action: None)
    chief_holds.clear()

    def run(action, *, message="text Dana", voice=True):
        go = chief._is_voice_confirmation(message)
        tokens = [(chief._TURN_IS_VOICE, chief._TURN_IS_VOICE.set(voice)),
                  (chief._TURN_CONFIRMED, chief._TURN_CONFIRMED.set(voice and go)),
                  (chief._TURN_GO_AHEAD, chief._TURN_GO_AHEAD.set(go)),
                  (turn_scope, turn_scope.set({"user_id": "user-1", "words": message}))]
        try:
            return _run(chief._execute_actions(None, BIZ, [dict(action)], owner_text=message))
        finally:
            for var, tok in reversed(tokens):
                var.reset(tok)
    yield SimpleNamespace(run=run, ran=ran, outcome=outcome)
    chief_holds.clear()


def _kept_now() -> bool:
    return keep.get("biz-1", "playbook") == (True, "x")


def test_an_action_held_for_a_spoken_yes_drops_nothing(turn):
    keep.put("biz-1", "playbook", "x")
    held = turn.run(TEXT)
    assert held[0].get("needs_confirmation") and turn.ran == [], "nothing ran"
    assert _kept_now(), "nothing changed, so the next turn does not read the church again"


def test_the_go_ahead_that_runs_it_drops_the_kept_context(turn):
    keep.put("biz-1", "playbook", "x")
    turn.run(TEXT)
    out = turn.run(TEXT, message="Go ahead.")
    assert turn.ran == ["send_sms"] and not out[0].get("failed")
    assert not _kept_now()


def test_an_action_that_ran_and_failed_still_drops_it(turn):
    """A handler that ran may have written something before it failed. It drops before it runs."""
    keep.put("biz-1", "playbook", "x")
    turn.outcome["failed"] = True
    out = turn.run(TEXT, voice=False)
    assert turn.ran == ["send_sms"] and out[0]["failed"] and not _kept_now()


@pytest.mark.parametrize("action", [{"type": "sms_status"}, {"type": "show_view", "view": "contacts"}],
                         ids=["a lookup", "a page shown"])
def test_a_lookup_and_a_view_drop_nothing(turn, action):
    import action_registry
    assert action_registry.effect(action["type"]) in (action_registry.READ, action_registry.UI)
    keep.put("biz-1", "playbook", "x")
    turn.run(action, voice=False)
    assert turn.ran == [action["type"]] and _kept_now()


def test_an_action_refused_before_its_handler_drops_nothing(turn, monkeypatch):
    import chief_areas
    monkeypatch.setattr(chief_areas, "refusal", lambda atype, action, scope: "That isn't yours to do here.")
    keep.put("biz-1", "playbook", "x")
    out = turn.run(TEXT, voice=False)
    assert out[0]["failed"] and turn.ran == [] and _kept_now()


def test_the_drop_sits_where_the_handler_is_about_to_run():
    src = inspect.getsource(chief._execute_actions)
    top = src[src.index("_call_turns.note_change()") - 300: src.index("_call_turns.note_change()") + 700]
    assert "_drop_kept_context(biz)" not in top, "no longer before every action"
    assert "_changes_records = True" in top, "an action the registry can't classify counts as a change"
    at = src.index("the handler is about to run: before it")
    assert "_drop_kept_context(biz)" in src[at - 80: at + 40] and src.index("if atype == 'agentcard_wallet'") > at
    assert src.count("_drop_kept_context(biz)") == 3      # the handler, a reasoned-out action, a gate that queued it


def test_call_sevens_own_timeline_reads_the_church_three_times_not_six(turn, monkeypatch):
    """The eight turns of Kevin's seventh test call, at the seconds they began and with what each did. On
    the call the kept blocks were used on 2 of 8 turns (turns 2 and 7). With a hold dropping nothing and a
    long answer not running them out, they are used on 5 of 8, and read on the first turn and once after
    each of the two actions that really ran."""
    now = [5000.0]
    monkeypatch.setattr(keep.time, "monotonic", lambda: now[0])
    monkeypatch.setitem(chief.ACTION_HANDLERS, "ask_to_serve", chief.ACTION_HANDLERS["send_sms"])
    serve = {"type": "ask_to_serve", "place": "Greeters", "person": "Dana Whitfield"}
    call = [(0, None, ""), (54, TEXT, "text me a reminder"), (78, TEXT, "Go ahead."),
            (120, serve, "put me on greeters"), (146, serve, "Go ahead."), (176, None, ""), (242, None, ""),
            (332, None, "")]
    used = []
    for at, action, message in call:
        now[0] = 5000.0 + at
        found, _ = keep.get("biz-1", "playbook")
        used.append(found)
        if not found:
            keep.put("biz-1", "playbook", "x")
        if action:
            now[0] += 6.0                           # the model writes, then the action reaches the door
            turn.run(action, message=message)
    assert used == [False, True, True, False, True, False, True, True]
    assert turn.ran == ["send_sms", "ask_to_serve"], "the two holds ran nothing; the two go-aheads ran"
