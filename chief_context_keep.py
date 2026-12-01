"""chief_context_keep.py: on a call, the context that does not depend on the message is read once, not every turn.

Kevin's fifth test call (2026-11-30): before the model was even asked, each turn spent 1.4 to 3.0 seconds
"reading your business". Timed read by read (the same snapshot a turn loads, three runs), the slow ones were:

  * the memory recall by meaning (`chief_memory_semantic.match`): 1.7 to 3.2 s. It embeds the message and
    searches, so it is new work on every message;
  * the prose blocks that depend only on WHICH church is asking: the business profile, the practitioner's
    profile and voice, the brand, the playbook, the blueprint, the maturity and growth blocks, the site's
    doors: 0.6 to 1.8 s each, the same answer from one sentence of a conversation to the next.

So on a call (a voice turn with CHIEF_FLOW on):

  * those blocks are kept on this replica, per business, for as long as the call goes on: KEEP_S seconds
    after they were last used, and never longer than MAX_AGE_S after they were read. They are dropped the
    moment a turn changes anything (`drop`, called from `_execute_actions` when an action that changes
    records is about to run);
  * the memory recall gets SEMANTIC_WAIT_S to answer. Late, the turn goes on without the meaning-matched
    extras; the memories ranked by importance and recency are read as always.

The records themselves (people, the schedule, the queue, invoices, messages) are read fresh on every turn,
exactly as before. Nothing here is a cache of an answer.

Per replica by design, like chief_prewarm: a turn that lands on another replica reads everything, which is
today's behaviour. Correctness never depends on a hit.

Kevin's seventh test call (2026-11-30) used the kept blocks on 2 of 8 turns, for two reasons:

  * every action dropped them before it ran, "whatever comes of it", and four of the eight turns had an
    action that was only HELD for his spoken yes or shown on screen. Nothing had changed. Now a hold, a
    refusal at the gate, a lookup and a view drop nothing; an action whose handler runs still does, before
    it runs, whether or not it then succeeds.
  * they were kept 90 s from the read, and a spoken answer runs long: the walkthrough of This Sunday took
    over 70 s to say, so by his next question they had run out. Now each use keeps them KEEP_S longer, up to
    MAX_AGE_S from the read. MAX_AGE_S is the church fact sheet's own ten minutes (church_facts.SHEET_SECONDS):
    a change made on a page, outside Chief, reaches a call in progress within that.

Switch: CHIEF_CALL_CONTEXT = keep (default) | fresh. It only applies where CHIEF_FLOW does.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, Hashable, Optional, Tuple

KEEP_S = 180.0              # since a kept block was last used: the longest pause between two turns of one call
MAX_AGE_S = 600.0           # since it was read: however the call goes on, it is read again after this
SEMANTIC_WAIT_S = 0.8
MAX_BUSINESSES = 200

# business -> name -> [when it was read, the value, when it was last used]
_kept: Dict[str, Dict[Hashable, list]] = {}
stats = {"hits": 0, "misses": 0, "drops": 0, "semantic_late": 0}
logger = logging.getLogger("chief.context_keep")


def mode() -> str:
    m = (os.environ.get("CHIEF_CALL_CONTEXT") or "keep").strip().lower()
    return "fresh" if m in ("fresh", "off", "0", "false", "no") else "keep"


def on() -> bool:
    return mode() == "keep"


def get(business_id: Any, name: Hashable) -> Tuple[bool, Any]:
    """(found, value) for one kept block of one business. Found only while it is still fresh."""
    row = _kept.get(str(business_id or ""), {}).get(name)
    now = time.monotonic()
    if row is None or now - row[2] > KEEP_S or now - row[0] > MAX_AGE_S:
        stats["misses"] += 1
        return False, None
    row[2] = now                # used on this turn: the call is still going on
    stats["hits"] += 1
    return True, row[1]


def put(business_id: Any, name: Hashable, value: Any) -> None:
    """Keep one block. Only a value that was really read: the caller never passes a failed read's fallback."""
    key = str(business_id or "")
    if not key:
        return
    if key not in _kept and len(_kept) >= MAX_BUSINESSES:
        oldest = min(_kept, key=lambda k: min((row[0] for row in _kept[k].values()), default=0.0))
        _kept.pop(oldest, None)
    now = time.monotonic()
    _kept.setdefault(key, {})[name] = [now, value, now]


def drop(business_id: Any) -> None:
    """Something changed for this business: its next turn reads everything again."""
    if _kept.pop(str(business_id or ""), None) is not None:
        stats["drops"] += 1


def clear() -> None:
    _kept.clear()


async def kept(business_id: Any, name: Hashable, read, *, failed=None, tally: Optional[dict] = None) -> Any:
    """The kept block, or `await read()` and keep it. `failed` is what `read` returns when it could not read
    (None by default): such a value is passed on and never kept, so one bad read is not repeated all call.
    `tally`: this turn's own count of kept and read blocks, for its log line."""
    found, value = get(business_id, name)
    if tally is not None:
        tally["kept" if found else "read"] = tally.get("kept" if found else "read", 0) + 1
    if found:
        return value
    value = await read()
    if value is not failed and value is not None:
        put(business_id, name, value)
    return value


async def within(read, seconds: Optional[float], late, *, tally: Optional[dict] = None):
    """`await read()`, or `late` when it has not answered in `seconds`. The read is not cancelled in the
    middle of its work (a worker thread cannot be): it finishes and its answer is dropped. `tally` gets how
    long the recall took (`recall_ms`) or that it was late; a late one logs how long it took in the end, so
    the deadline can be set from what production shows."""
    import asyncio
    if seconds is None:
        return await read()
    t0 = time.monotonic()
    task = asyncio.ensure_future(read())
    done, _pending = await asyncio.wait({task}, timeout=seconds)
    if task in done:
        if tally is not None:
            tally["recall_ms"] = int((time.monotonic() - t0) * 1000)
        return task.result()
    stats["semantic_late"] += 1
    if tally is not None:
        tally["recall_late"] = 1

    def _finished(t):
        if t.cancelled():
            return
        t.exception()               # read, so a late failure is never an unretrieved-exception warning
        logger.info("[chief context keep] the late recall took %d ms (the turn went on at %d ms)",
                    int((time.monotonic() - t0) * 1000), int(seconds * 1000))
    task.add_done_callback(_finished)
    return late
