"""
stream_attendance.py — "I'm here" on a streamed service counts as online
attendance, and the room is named for the message.

Mission M-14 (Kevin, 2026-11-30, on the Live room design
https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC: "go with the
suggestions", so: "'I'm here' on a streamed service counts as online
attendance").

A member's "I'm here" checks them in as online attendance only when the
live service is tied to one of the church's services or events
(live_sessions.entry_id; member_portal_live.mark_here). A service the team
starts by hand picks that on the Go live form. A service that comes in
through our relay opens by itself (stream_relay_open_live), titled "Live
now" and tied to nothing, and no route could tie it afterwards. So at a
church that streams through us, nobody watching online was ever counted.

Two fixes:

  dress(...)     when the relay opens a live service, tie it to the one
                 service or event the church has dated today, and name it
                 from Sunday's plan (what the sermon draft will be called).
                 With none dated today, or more than one, it is tied to
                 nothing: a guess would count people on the wrong service.

  count_earlier(...)  when the team ties a live service to an occasion
                 later (PATCH /live/{sid} now takes entry_id), everyone who
                 already tapped "I'm here" is counted for it too.

Never in the way of a stream. Every failure here leaves the live service
exactly as it opened: "Live now", tied to nothing, as before.

Behind LIVE_FLOW = off | owner | on (default owner: the platform owner's own
churches), M-14's one switch, read here on its own. Off, the relay's live
service opens as it always did. The team's own choice on PATCH is not
behind the switch: it is the same choice the Go live form already offers.
"""
from __future__ import annotations

import os
from datetime import date, datetime
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import sb_clients

# The name the relay gives a live service when it opens it. Only that name
# is ever replaced: a title a person typed is theirs.
DEFAULT_TITLE = "Live now"
# Counting earlier taps is one read and at most this many writes.
COUNT_MAX = 2000


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def mode() -> str:
    m = (os.environ.get("LIVE_FLOW") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(business_id: Any) -> bool:
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        try:
            import member_asks
            return bool(member_asks.platform_church(business_id))
        except Exception:  # noqa: BLE001 — a read that fails is a no
            return False
    return False


def occasion_on(business_id: str, day: date) -> Optional[str]:
    """The id of the church's one service or event dated `day`. "" when
    there is none, or more than one (which one a stream belongs to can't be
    told). None when they couldn't be read."""
    import live_router
    from events_rsvp_router import _parse_day
    got = live_router.occasions(business_id)
    if got is None:
        return None
    today = [o for o in got if _parse_day(o.get("when")) == day]
    return str(today[0]["id"]) if len(today) == 1 else ""


def dress(business_id: str, live_row: Dict[str, Any], when: datetime, title: str = "") -> Dict[str, Any]:
    """A live service the relay just opened: tie it to today's occasion and
    give it the message's name. `when` is when the stream started, on the
    church's own clock. Returns the row as it now is; on any failure, the
    row it was given. Never raises."""
    try:
        if not live_row.get("id") or not church_open(business_id):
            return live_row
        patch: Dict[str, Any] = {}
        if not live_row.get("entry_id"):
            entry = occasion_on(business_id, when.date())
            if entry:
                patch["entry_id"] = entry
        name = " ".join(str(title or "").split())[:120]
        if name and (live_row.get("title") or DEFAULT_TITLE) == DEFAULT_TITLE:
            patch["title"] = name
        if not patch:
            return live_row
        saved = sb_clients.sb_patch_as_service(
            f"/live_sessions?id=eq.{_q(live_row['id'])}&business_id=eq.{_q(business_id)}&status=eq.live", patch)
        if isinstance(saved, list) and saved:
            return {**live_row, **patch}
    except Exception as e:  # noqa: BLE001
        print(f"[stream_attendance] the live service kept its plain name: {type(e).__name__}", flush=True)
    return live_row


def count_earlier(business_id: str, session_id: str, entry_id: str) -> Optional[int]:
    """Everyone who tapped "I'm here" on this live service before it was
    tied to an occasion: check each in to it as online attendance, once
    (someone already checked in at the door is left alone). The number newly
    counted, or None when the taps or the names couldn't be read. One by
    one and safe to repeat: a write that fails is simply not counted."""
    import live_router
    people = live_router.here(business_id, session_id)
    if people is None:
        return None
    ids: List[str] = []
    for p in people[:COUNT_MAX]:
        cid = str(p.get("contact_id") or "")
        if cid and cid not in ids:
            ids.append(cid)
    if not ids:
        return 0
    have: set = set()
    for i in range(0, len(ids), 150):
        rows = sb_clients.sb_get_as_service(
            f"/attendance?entry_id=eq.{_q(entry_id)}&business_id=eq.{_q(business_id)}"
            f"&contact_id=in.({','.join(ids[i:i + 150])})&select=contact_id&limit=150")
        if not isinstance(rows, list):
            return None
        have.update(str(r.get("contact_id")) for r in rows)
    todo = [c for c in ids if c not in have]
    if not todo:
        return 0
    try:
        names = live_router._names(business_id, todo)
    except Exception:  # noqa: BLE001 — live_router raises its own 503 on a failed read
        return None
    counted = 0
    for cid in todo:
        made = sb_clients.sb_post_as_service("/attendance", {
            "business_id": business_id, "entry_id": entry_id, "contact_id": cid,
            "name": (names.get(cid) or "A member").strip()[:160] or "A member", "method": "online"})
        if isinstance(made, list) and made:
            counted += 1
    return counted
