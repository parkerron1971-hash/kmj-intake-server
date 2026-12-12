"""chief_church_parts.py — Chief turns a part of the church on or off.

Kevin, 2026-12-11: a part that's off "keeps it from overwhelming someone
learning the system", and Chief offers it when it's needed. The offer is words
(church_parts.chief_block); this is the press.

    set_church_part {"part": "kids", "on": true}

The rule is the page's (PUT /church/parts): the owner or an Admin, at a church
where Parts of your church is on, and only the named part. It runs for someone
signed in, never unattended. On a turn that read instruction-shaped text from
somewhere else it waits for the person to say it again (chief_said_again).
Cleanly undone by the other press, so class A; nothing is deleted either way.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict

import church_parts as cp

logger = logging.getLogger("chief_church_parts")

VERB = "set_church_part"
NAV = {"tab": "operate", "sub": "church-parts"}


def _fail(msg: str) -> Dict[str, Any]:
    return {"type": VERB, "result": f"Failed: {msg}", "label": msg[:80], "failed": True, "nav": NAV}


def _set(biz: Dict[str, Any], action: Dict[str, Any]) -> Dict[str, Any]:
    if action.get("_unattended"):
        return _fail("parts are turned on and off only when someone at the church asks.")
    from chief_duties import _turn_user
    uid = _turn_user()
    if not uid:
        return _fail("parts are for someone signed in to the church's office.")
    bid = str((biz or {}).get("id") or "")
    if not cp.parts_open(bid):
        return _fail(cp.NOT_ON)
    import business_users_router
    try:
        role = business_users_router.role_of(bid, uid)
    except Exception:  # noqa: BLE001 — unread is not a yes
        return _fail("who you are here couldn't be checked just now. Nothing changed. Try again.")
    if role not in ("owner", "admin"):
        return _fail(cp.WHO)
    part = cp.part_named(action.get("part"))
    if not part:
        return _fail(f"which part? They are {cp.named(list(cp.PARTS))}.")
    on = action.get("on")
    on = True if on is None else on
    if not isinstance(on, bool):
        return _fail("say on or off.")
    try:
        from chief_of_staff import untrusted_taint
        tainted = bool(untrusted_taint())
    except Exception:  # noqa: BLE001 — unread is not a yes
        tainted = True
    import chief_said_again
    held = chief_said_again.gate(bid, uid, VERB, action, tainted=tainted, nav=NAV,
                                 heading="Turn a part of the church on or off", keys=("part", "on"),
                                 defaults={"on": "on"})
    if held:
        return held
    # Read fresh, so "already on" is what the church has now and the undo puts back what it had.
    import sb_clients
    from urllib.parse import quote
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{quote(bid, safe='')}&select=settings&limit=1")
    if not isinstance(rows, list) or not rows:
        return _fail("the church's parts couldn't be read just now. Nothing changed. Try again.")
    was_on = part not in cp.off_parts(rows[0])
    p = cp.PARTS[part]
    if was_on == on:
        return {"type": VERB, "result": f"{p['name']} was already {'on' if on else 'off'}", "nav": NAV,
                "label": f"{p['name']} is {'on' if on else 'off'}", "part": part, "on": on, "changed": False}
    if cp.set_part(bid, part, on) is None:
        return _fail(cp.NOT_SAVED)
    said = (f"{p['name']} is on. It puts {p['holds']} on the menu." if on else
            f"{p['name']} is off the menu. Nothing was deleted, and what was running keeps running.")
    return {"type": VERB, "result": said, "label": f"{p['name']} is {'on' if on else 'off'}", "nav": NAV,
            "part": part, "on": on, "changed": True,
            # The app re-reads the menu without a reload.
            "frontend_event": {"name": "solutionist-church-parts", "detail": {"business_id": bid}}}


async def handle_set_church_part(client, biz, action) -> Dict[str, Any]:
    try:
        return await asyncio.to_thread(_set, biz or {}, action if isinstance(action, dict) else {})
    except Exception as e:  # noqa: BLE001 — a plain refusal, never a blank reply
        logger.warning("set_church_part failed: %s", type(e).__name__)
        return _fail(cp.NOT_SAVED)


# Where the switch is closed here, the answer check and the playbooks never say Chief can (chief_truth).
handle_set_church_part.open_here = cp.parts_open

HANDLERS = {VERB: handle_set_church_part}
PROGRESS = {VERB: "changing your church's menu"}
