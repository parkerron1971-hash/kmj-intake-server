"""chief_call_warmup: a call's warm-up writes exactly the cached part a first turn reads, and only when it is
cold (Kevin's ninth test call, 2026-12-02)."""
import asyncio
import json
import time
from datetime import datetime, timedelta, timezone

import pytest

import chief_call_warmup as warmup
import chief_of_staff as chief
import chief_prompt
import chief_tool_loop

CHURCH = {"id": "b-church", "name": "Grace Chapel", "type": "church", "settings": {}, "owner_id": "u1",
          "practitioner_name": "Pat Doe"}
SHOP = {"id": "b-shop", "name": "Fade Shop", "type": "barber", "settings": {}, "owner_id": "u2"}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("CHIEF_CALL_WARMUP", raising=False)
    warmup.clear()
    yield
    warmup.clear()


def _rich(biz):
    ctx = {"business": dict(biz, name="Another Name", practitioner_name="Sam Roe"), **warmup.BLANK_CONTEXT}
    ctx.update(contacts_total=3, avg_health=70, contacts_by_status={"active": 3},
               queue=[{"id": "q1", "title": "A draft", "agent_type": "nurture", "status": "pending"}])
    return ctx


class _Sent(BaseException):
    pass


def _turn_request(monkeypatch, biz):
    """What _call_claude would send for a first call turn at this business: captured, never sent."""
    import fallback_brain
    import llm_call
    import spend_guard
    got = {}

    class _Capture:
        def __init__(self, client, payload, **kw):
            got["payload"], got["headers"] = payload, kw.get("extra_headers")

        async def __aenter__(self):
            raise _Sent()

        async def __aexit__(self, *a):
            return False

    async def _no(*a, **k):
        raise _Sent()
    monkeypatch.setattr(llm_call, "astream", _Capture)
    monkeypatch.setattr(fallback_brain, "call_fallback", _no)
    monkeypatch.setattr(spend_guard, "over_budget", lambda *a, **k: False)
    monkeypatch.setattr(chief, "_anthropic_key", lambda: "test-key")
    import chief_models
    system = chief_prompt._build_system_prompt(_rich(biz), True, time_of_day="morning", church_facts="FACTS",
                                               office_roster="ROSTER", flow_block="FLOW", whats_new="NEW",
                                               time_block="TIME") + "\nVOICE TAIL"
    model = chief_models.model_for("voice", None)
    chief_tool_loop.reset_turn(writes_allowed=True)
    tools = chief_tool_loop.tool_definitions_for_turn(True)
    with pytest.raises(_Sent):
        asyncio.run(chief._call_claude(object(), system, [{"role": "user", "content": "Next Tuesday at 10."}],
                                       max_tokens=1400, model=model, enable_web_search=False, stable_tools=True,
                                       stream_sink=lambda piece: None, read_tools=tools, tool_biz=biz,
                                       effort=chief_models.effort_for("voice", model=model),
                                       timing_role="chief_main"))
    return got["payload"], got["headers"]


@pytest.mark.parametrize("brief", ["", "lean"])
def test_the_warm_up_is_exactly_what_a_first_call_turn_caches_first(monkeypatch, brief):
    """The same tools, shared manual, model, thinking and cache header as a real turn's request, though the
    turn's prompt was built from a full context, a greeting, the church's facts and roster."""
    monkeypatch.setenv("CHIEF_BRIEF", brief)
    turn, turn_headers = _turn_request(monkeypatch, CHURCH)
    request, headers = warmup.request_for(CHURCH, "u1")
    assert request["max_tokens"] == 0 and len(request["system"]) == 1
    for field in ("model", "tools", "output_config", "thinking"):
        assert request.get(field) == turn.get(field), field
    assert request["system"][0] == turn["system"][0]
    assert headers == dict(turn_headers or {})
    assert warmup.prefix_key(request, headers) == warmup.prefix_key(turn, turn_headers)
    # Below the shared part the turn has its own church part and records, which a warm-up never sends.
    assert len(turn["system"]) > 1 and "FACTS" not in request["system"][0]["text"]


def test_each_edition_is_its_own_copy(monkeypatch):
    """The full manual is one copy for everyone; the short one (CHIEF_BRIEF=lean, production's) has a
    church edition, one copy for every church."""
    text = lambda biz: warmup.request_for(biz, "u1")[0]["system"][0]["text"]  # noqa: E731
    monkeypatch.setenv("CHIEF_BRIEF", "")
    assert text(CHURCH) == text(SHOP)
    monkeypatch.setenv("CHIEF_BRIEF", "lean")
    assert text(CHURCH) != text(SHOP)
    assert text(dict(CHURCH, id="b-other", name="Other Church")) == text(CHURCH)


def _fake(monkeypatch, row_warm=False, outcome=("wrote", 0, 85000), delay=0.0):
    request = {"model": "m", "max_tokens": 0, "messages": [{"role": "user", "content": "."}],
               "system": [{"type": "text", "text": "SHARED", "cache_control": {"type": "ephemeral", "ttl": "1h"}}],
               "tools": [{"name": "t"}]}
    sent = []

    async def _send(b, req, headers):
        sent.append(b)
        await asyncio.sleep(delay)
        return outcome
    monkeypatch.setattr(warmup, "request_for", lambda biz, user_id="": (request, {"anthropic-beta": "x"}))
    monkeypatch.setattr(warmup, "_row_says_warm", lambda b, key: row_warm)
    monkeypatch.setattr(warmup, "_send", _send)
    return request, sent


def test_a_cold_brief_is_written_once_and_a_warm_one_sends_nothing(monkeypatch):
    _, sent = _fake(monkeypatch)
    assert asyncio.run(warmup.warm(CHURCH, "u1")) == "wrote"
    assert asyncio.run(warmup.warm(CHURCH, "u1")) == "warm"
    assert asyncio.run(warmup.warm(dict(CHURCH, id="b-two"), "u9")) == "warm"   # the same shared copy
    assert sent == ["b-church"]


def test_a_live_keep_warm_copy_counts_as_warm(monkeypatch):
    _, sent = _fake(monkeypatch, row_warm=True)
    assert asyncio.run(warmup.warm(CHURCH, "u1")) == "warm"
    assert sent == []


def test_a_turn_sent_from_here_makes_it_warm(monkeypatch):
    request, sent = _fake(monkeypatch)
    asyncio.run(warmup.settle(dict(request, max_tokens=1400), {"anthropic-beta": "x"}))
    assert asyncio.run(warmup.warm(CHURCH, "u1")) == "warm" and sent == []


def test_after_its_hour_or_past_midnight_it_is_cold_again():
    now = datetime(2026, 12, 2, 23, 50, tzinfo=timezone.utc).timestamp()
    assert warmup._fresh(now - 54 * 60, now)
    assert not warmup._fresh(now - 56 * 60, now)
    assert not warmup._fresh(now - 120, now + 15 * 60)     # 23:48 then 00:05: the copy is gone after midnight


def _row(touched, request, headers):
    return [{"touched_at": touched.isoformat(), "headers": headers,
             "payload": json.dumps(dict(request, system=request["system"] + [{"type": "text", "text": "CHURCH"}]))}]


def test_the_keep_warm_row_counts_only_when_live_and_the_same_brief(monkeypatch):
    import chief_keep_warm
    import sb_clients
    request = {"model": "m", "system": [{"type": "text", "text": "SHARED", "cache_control": {"type": "ephemeral"}}]}
    key = warmup.prefix_key(request, {})
    monkeypatch.setattr(chief_keep_warm, "table_state", lambda: True)
    now = datetime.now(timezone.utc)
    if now.hour == 0 and now.minute < 12:
        pytest.skip("just past midnight UTC: every copy is cold")
    for touched, req, want in ((now - timedelta(minutes=10), request, True),
                               (now - timedelta(minutes=57), request, False),
                               (now - timedelta(minutes=10), dict(request, model="other"), False)):
        monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, r=_row(touched, req, {}): r)
        warmup.clear()
        assert warmup._row_says_warm("b-church", key) is want
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: None)
    assert warmup._row_says_warm("b-church", key) is False


def test_a_turn_waits_for_a_warm_up_still_writing_its_brief(monkeypatch):
    request, sent = _fake(monkeypatch, delay=0.6)

    async def both():
        task = asyncio.ensure_future(warmup.warm(CHURCH, "u1"))
        await asyncio.sleep(0.2)
        t = time.monotonic()
        await warmup.settle(dict(request, max_tokens=1400), {"anthropic-beta": "x"})
        return time.monotonic() - t, task.done(), await task
    waited, done, outcome = asyncio.run(both())
    assert done and outcome == "wrote" and 0.2 < waited < 3.0 and sent == ["b-church"]


def test_a_turn_never_waits_past_its_limit(monkeypatch):
    request, _ = _fake(monkeypatch, delay=3.0)
    monkeypatch.setattr(warmup, "WAIT_S", 0.1)

    async def both():
        task = asyncio.ensure_future(warmup.warm(CHURCH, "u1"))
        await asyncio.sleep(0.2)
        t = time.monotonic()
        await warmup.settle(dict(request, max_tokens=1400), {"anthropic-beta": "x"})
        waited = time.monotonic() - t
        still = not task.done()
        task.cancel()
        return waited, still
    waited, still = asyncio.run(both())
    assert waited < 1.0 and still      # the warm-up is left to finish; the turn goes on


def test_the_switch(monkeypatch):
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda b: b == "b-church")
    assert warmup.mode() == "owner"
    assert warmup.on_for("b-church") and not warmup.on_for("b-shop")
    monkeypatch.setenv("CHIEF_CALL_WARMUP", "on")
    assert warmup.on_for("b-shop")
    for off in ("off", "sometimes"):
        monkeypatch.setenv("CHIEF_CALL_WARMUP", off)
        assert warmup.mode() == "off" and not warmup.on_for("b-church")
        assert asyncio.run(_start(CHURCH)) == "off"


async def _start(biz):
    return warmup.start(biz, "u1")


def test_start_runs_one_warm_up_per_business(monkeypatch):
    import member_asks
    import plan_pause
    monkeypatch.setattr(member_asks, "platform_church", lambda b: True)
    monkeypatch.setattr(plan_pause, "skip", lambda b: False)
    _, sent = _fake(monkeypatch, delay=0.2)

    async def taps():
        first, second = warmup.start(CHURCH, "u1"), warmup.start(CHURCH, "u1")
        await asyncio.gather(*warmup._started.values())
        return first, second
    assert asyncio.run(taps()) == ("started", "warming") and sent == ["b-church"]


def test_the_prewarm_starts_it_and_a_main_turn_settles_first():
    import inspect
    prewarm = inspect.getsource(chief.chief_prewarm_endpoint)
    assert "chief_call_warmup.start(biz, user_id)" in prewarm
    assert prewarm.index("chief_call_warmup.start") < prewarm.index("_context_sources(client, biz)")
    call = inspect.getsource(chief._call_claude)
    at = call.index("chief_call_warmup.settle(payload")
    assert 'timing_role == "chief_main"' in call[at - 300:at]
    assert at < call.index("started_ms = int(time.time() * 1000)")
