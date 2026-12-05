"""chief_call_warmup.py: when a call opens and Chief's cached brief is cold, write it before he speaks.

Kevin's ninth test call (2026-12-02, kai/reviews/chief-progress.md, "Live: call 9"): the first call since a
deploy. Its first turn wrote 116,135 tokens to the prompt cache and read none; the model took 5.1 s where the
turns after it took about 2.5 s, and that turn cost 47 cents. The mic-open prewarm reads the business's
records but never calls the model, so nothing had written the brief before he spoke.

Kevin, 2026-12-02 (through KAI): a smart warm-up. When a call opens, warm the brief only if it is cold, in the
background, before he speaks; never warm one that is already warm, so a normal call costs nothing extra.

WHAT IS WARMED. The first cached part of a main turn: the tools, then the shared manual above
[[CHIEF_GLOBAL_SPLIT]] (one copy per edition, read by every business of that edition), with the turn's model,
thinking and cache header. `request_for` builds it the way chief_of_staff._call_claude builds a turn, and it
is sent with no reply asked for (max_tokens 0), as chief_keep_warm's pings are. The church's own part and the
day's records below it are left to the turn: they come from reads only a turn makes.

WARM OR COLD, decided without asking the API (asking is itself a paid read):
  1. this replica sent the same prefix (a turn or a warm-up) less than FRESH_S ago, the same UTC day: warm.
  2. the business's keep-warm row (chief_keep_warm) is live, was last used less than its LATE_S ago, the
     same UTC day, and the request it stores has the same prefix: warm.
  3. otherwise cold: one request writes it, in the background, while the hello plays.
Taking a warm copy for cold costs a read of it (about 3 cents); taking a cold one for warm costs what a call
cost before this.

A turn that comes while its warm-up is still out waits for it (at most WAIT_S) instead of writing the same
copy at the same moment (`settle`). The warm-up's api_usage row carries units=0: the platform's cost, never
the church's.

CHIEF_CALL_WARMUP = off | owner (the default: the platform owner's own churches, for Kevin's test call) | on.
A value that isn't one of the three is off.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote

logger = logging.getLogger("chief.call_warmup")
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] chief.call_warmup: %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)
    logger.propagate = False

# The copy lives an hour from its last use; this replica counts it warm for 55 minutes of that.
FRESH_S = 55 * 60
# How long a turn waits for a warm-up still writing its prefix. Writing it itself would take as long.
WAIT_S = 8.0
# The context keys the prompt builder reads directly. Their values never reach the shared part, which is all
# a warm-up sends: test_chief_call_warmup builds with these and with a full context and compares.
BLANK_CONTEXT = {"queue": [], "events": [], "sessions": [], "insights": [], "modules": [], "at_risk": [],
                 "contacts_lookup": [], "contacts_total": None, "contacts_by_status": {}, "avg_health": None}

# prefix key -> when this replica last sent that prefix (epoch seconds)
_last_use: Dict[str, float] = {}
# prefix key -> the warm-up writing it now
_inflight: Dict[str, "asyncio.Task"] = {}
# business id -> its warm-up, so four taps start one
_started: Dict[str, "asyncio.Task"] = {}


def mode() -> str:
    m = (os.environ.get("CHIEF_CALL_WARMUP") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def on_for(business_id: Any) -> bool:
    """Whether this business's calls get a warm-up. 'owner' reads who owns it: call it off the event loop.
    A read that fails is a no."""
    m = mode()
    if m == "on":
        return bool(business_id)
    if m != "owner" or not business_id:
        return False
    try:
        import member_asks
        return bool(member_asks.platform_church(str(business_id)))
    except Exception:  # noqa: BLE001 — can't tell: no warm-up, as before
        return False


def prefix_key(payload: Dict[str, Any], headers: Optional[Dict[str, str]]) -> Optional[str]:
    """What the prompt cache keys a request's first cached part on (its tools, its first system block with
    that block's cache setting, model, thinking, cache header), as one hash; None when the request caches
    nothing. Key order is kept: a tool schema with its keys in another order is another prompt."""
    system = (payload or {}).get("system")
    if not isinstance(system, list) or not system or not isinstance(system[0], dict):
        return None
    if "cache_control" not in system[0]:
        return None
    part = {"model": payload.get("model"), "tools": payload.get("tools"), "system": system[0],
            "output_config": payload.get("output_config"), "thinking": payload.get("thinking"),
            "headers": dict(headers or {})}
    text = json.dumps(part, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def request_for(business: Dict[str, Any], user_id: Any = "") -> Tuple[Dict[str, Any], Dict[str, str]]:
    """The warm-up request for a call at this business, and its headers: a main call turn's tools, shared
    manual, model and thinking, as _call_claude sends them, with no reply asked for. Builds the prompt (about
    0.3 s the first time on a replica): call it off the event loop. Raises when the prompt has no shared
    part."""
    import chief_lean_brief
    import chief_models
    import chief_of_staff as chief
    import chief_prompt
    import chief_tool_loop
    import model_ladder
    system = chief_prompt._build_system_prompt({"business": business, **BLANK_CONTEXT}, False)
    shared, split, _ = system.partition("[[CHIEF_GLOBAL_SPLIT]]")
    if not split:
        raise LookupError("the prompt has no shared part")
    extended = chief._extended_cache_enabled()
    try:
        import feature_gates
        plan = feature_gates.plan_of(business)
    except Exception:  # noqa: BLE001 — the voice lane has no plan ladder; the default model
        plan = None
    model = chief_models.model_for("voice", plan)
    effort = chief_models.effort_for("voice", model=model)
    # The turn's tools: the same reset, the same list, the same short-manual deferral (chief_chat, then
    # _call_claude with stable_tools). Who is signed in can add a pilot's tool, so the turn's login is set.
    writes = (os.environ.get("CHIEF_NATIVE_WRITES") or "on").strip().lower() != "off"
    token = chief._TURN_USER_ID.set(str(user_id or ""))
    try:
        chief_tool_loop.reset_turn(writes_allowed=writes)
        tools = [chief.WEB_SEARCH_TOOL] if chief.CHIEF_WEB_SEARCH_ENABLED else []
        tools.extend(chief_tool_loop.tool_definitions_for_turn(writes))
        if chief_lean_brief.active_for(system):
            tools = chief_lean_brief.tools_for_request(tools, system)
    finally:
        chief._TURN_USER_ID.reset(token)
    request: Dict[str, Any] = {
        "model": model, "max_tokens": 0,
        "system": [{"type": "text", "text": shared.rstrip(), "cache_control": chief._cache_control(extended)}],
        "messages": [{"role": "user", "content": "."}],
    }
    if effort:
        request.update(model_ladder.effort_kwargs(model, effort))
    if tools:
        request["tools"] = tools
    return request, dict(chief._beta_headers(extended) or {})


def _fresh(at: float, now: float) -> bool:
    day = lambda t: datetime.fromtimestamp(t, timezone.utc).date()  # noqa: E731
    return 0 <= now - at < FRESH_S and day(at) == day(now)


def _row_says_warm(business_id: str, key: str) -> bool:
    """The business's keep-warm row: live, last used within its LATE_S, today (UTC), and the request it
    stores has this prefix. Any failure says no."""
    try:
        import chief_keep_warm as kw
        if kw.table_state() is not True:
            return False
        import sb_clients
        rows = sb_clients.sb_get_as_service(
            f"/{kw.TABLE}?business_id=eq.{quote(str(business_id), safe='')}&stopped_at=is.null"
            "&select=touched_at,payload,headers&limit=1")
        row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
        if not row:
            return False
        touched, now = kw._parse(row.get("touched_at")), datetime.now(timezone.utc)
        if touched is None or (now - touched).total_seconds() >= kw.LATE_S or kw.crosses_midnight(touched, now):
            return False
        stored = json.loads(row.get("payload") or "")
        if not isinstance(stored, dict) or prefix_key(stored, row.get("headers") or {}) != key:
            return False
        _last_use[key] = max(_last_use.get(key, 0.0), touched.timestamp())
        return True
    except Exception as e:  # noqa: BLE001
        logger.info("biz=%s: keep-warm row not read (%s)", str(business_id)[:8], type(e).__name__)
        return False


async def _send(business_id: str, request: Dict[str, Any], headers: Dict[str, str]) -> Tuple[str, int, int]:
    """The one no-reply request. ('wrote' | 'read' | why not, tokens read, tokens written)."""
    import httpx
    import llm_call
    import spend_guard
    if not llm_call.api_key():
        return "off", 0, 0
    if await asyncio.to_thread(spend_guard.over_budget, business_id):
        return "budget", 0, 0
    async with httpx.AsyncClient() as client:
        resp = await llm_call.apost(client, request, timeout=httpx.Timeout(30.0, connect=5.0),
                                    extra_headers=headers or None, task="chief_call_warmup",
                                    business_id=business_id, units=0)
    if resp.status_code >= 400:
        return f"refused {resp.status_code}", 0, 0
    usage = (resp.json() or {}).get("usage") or {}
    read = int(usage.get("cache_read_input_tokens") or 0)
    wrote = int(usage.get("cache_creation_input_tokens") or 0)
    return ("wrote" if wrote > read else "read"), read, wrote


async def warm(business: Dict[str, Any], user_id: Any = "") -> str:
    """One warm-up: 'warm' (nothing sent), 'wrote', 'read', or why not. Never raises."""
    b = str((business or {}).get("id") or "")
    t0 = time.monotonic()
    try:
        request, headers = await asyncio.to_thread(request_for, business, user_id)
    except Exception as e:  # noqa: BLE001 — a warm-up that can't be built is one not worth doing
        logger.warning("biz=%s: not built (%s: %s)", b[:8], type(e).__name__, str(e)[:120])
        return "unbuilt"
    key = prefix_key(request, headers)
    if key is None:
        return "uncached"
    at = _last_use.get(key)
    if at is not None and _fresh(at, time.time()):
        logger.info("biz=%s: warm (sent from here %d s ago), nothing sent", b[:8], int(time.time() - at))
        return "warm"
    other = _inflight.get(key)
    if other is not None and not other.done():
        return "warming"
    me = asyncio.current_task()
    if me is not None:
        _inflight[key] = me
    try:
        if await asyncio.to_thread(_row_says_warm, b, key):
            logger.info("biz=%s: warm (its keep-warm copy is live), nothing sent", b[:8])
            return "warm"
        sent = time.monotonic()
        outcome, read, wrote = await _send(b, request, headers)
        if outcome in ("wrote", "read"):
            _last_use[key] = time.time()
        logger.info("biz=%s: cold, %s: wrote %d, read %d, request %d ms, ready %d ms after the call opened",
                    b[:8], outcome, wrote, read, int((time.monotonic() - sent) * 1000),
                    int((time.monotonic() - t0) * 1000))
        return outcome
    except Exception as e:  # noqa: BLE001 — never let a warm-up touch anything else
        logger.warning("biz=%s: failed (%s)", b[:8], type(e).__name__)
        return "failed"
    finally:
        if me is not None and _inflight.get(key) is me:
            _inflight.pop(key, None)


async def _run(business: Dict[str, Any], user_id: Any) -> str:
    b = str((business or {}).get("id") or "")
    try:
        if not await asyncio.to_thread(on_for, b):
            return "not here"
        import plan_pause
        if plan_pause.skip(b):
            return "paused"
    except Exception:  # noqa: BLE001
        return "not here"
    return await warm(business, user_id)


def start(business: Dict[str, Any], user_id: Any = "") -> str:
    """From the mic-open prewarm, which a call makes as it opens: begin a warm-up in the background for this
    business if it gets one. Returns at once: 'started', 'warming' (one is already out), or 'off'."""
    if mode() == "off":
        return "off"
    b = str((business or {}).get("id") or "")
    if not b:
        return "off"
    running = _started.get(b)
    if running is not None and not running.done():
        return "warming"
    try:
        _started[b] = asyncio.get_running_loop().create_task(_run(business, user_id))
    except RuntimeError:
        return "off"
    return "started"


async def settle(payload: Dict[str, Any], headers: Optional[Dict[str, str]]) -> None:
    """Before a main turn is sent. If a warm-up is still writing this same prefix, wait for it (at most WAIT_S)
    so the turn reads that copy instead of writing a second one; then note that this replica sent it."""
    if mode() == "off":
        return
    key = prefix_key(payload, headers)
    if key is None:
        return
    task = _inflight.get(key)
    if task is not None and not task.done():
        t0 = time.monotonic()
        try:
            await asyncio.wait_for(asyncio.shield(task), WAIT_S)
        except Exception:  # noqa: BLE001 — past WAIT_S (or the warm-up failed) the turn goes on as before
            pass
        logger.info("a turn waited %d ms for its warm-up", int((time.monotonic() - t0) * 1000))
    _last_use[key] = time.time()


def clear() -> None:
    """Tests only."""
    _last_use.clear()
    _inflight.clear()
    _started.clear()
