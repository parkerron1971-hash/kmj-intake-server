"""chief_flow.py — M-9 step 2: Chief's natural conversation, behind one switch.

Kevin, 2026-11-28, after a voice call with Chief at Love City got stuck (kai/reviews/
chief-conversation-flow.md): a short opening that fits what he asked instead of "One second.", a
spoken failure line that suits a question, answers as long as the question needs, and the cues of a
conversation ("just asking", "never mind", "you already said that").

CHIEF_FLOW = off | owner | on (the default: every church and business, pushed 2026-12-07 on Kevin's yes after
his fourteenth test call passed the switch's four checks; it ran at owner, the platform owner's own businesses,
from 2026-11-29). Railway is the rollback: owner (Kevin's own businesses) or off (nobody), set on BOTH services.
Each piece checks on_for(); off, or any other business under owner, every turn is exactly as before. A value
that isn't one of the three is off.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any


def mode() -> str:
    m = (os.environ.get("CHIEF_FLOW") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def on_for(business_id: Any) -> bool:
    """Whether this business gets the new flow. 'owner' reads who owns it (kept ten minutes per
    replica): call it off the event loop. A read that fails is a no."""
    m = mode()
    if m == "on":
        return True
    if m != "owner" or not business_id:
        return False
    try:
        import member_asks
        return bool(member_asks.platform_church(str(business_id)))
    except Exception:  # noqa: BLE001 — can't tell: today's flow
        return False


async def warm(business_id: Any) -> None:
    """Read who owns the business ahead of the turn (the mic-open prewarm), so a call's first opener finds
    the answer kept instead of a cold read. Kevin's second test call, 2026-11-29: the opener's check gave up
    at 150 ms on a cold owner read, so the first turn got today's long opening and "One second."
    (kai/reviews/chief-test-call-2.md). Nothing when the switch is off or on; never raises."""
    if mode() != "owner" or not business_id:
        return
    try:
        await asyncio.to_thread(on_for, business_id)
    except Exception:  # noqa: BLE001 — a warm-up that fails is one that wasn't worth doing
        return


async def on_for_turn(business_id: Any) -> bool:
    """on_for() from a turn: at once when the switch is off, else off the event loop."""
    if mode() == "off":
        return False
    try:
        return bool(await asyncio.to_thread(on_for, business_id))
    except Exception:  # noqa: BLE001
        return False
