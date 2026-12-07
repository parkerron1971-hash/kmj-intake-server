"""
stream_end.py — End stream ends the stream, everywhere.

Mission M-14 (Kevin, 2026-11-30, on the Live room design
https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC: "go with the
suggestions", so: "End stream stops every destination").

Until now the team's "End live" closed the members' room and nothing else:
the relay went on recording and sending its copies to YouTube and Facebook
until someone stopped the switcher, and no route of the team's could stop
it (docs/desks/live-media.md).

POST /stream-relay/end does three things, in this order:

  1. CLOSES the church's stream (church_streams.closed_until). From then the
     relay's every call for this church is refused (403), which the relay
     already understands: it stops the recording and every copy at once and
     disconnects the switcher. It asks once a minute, so YouTube and
     Facebook stop within a minute.
  2. FINISHES the session that was live, exactly as the relay's own end
     would (stream_relay_router.finalize): the members' room closes now and
     the sermon draft is made from what is saved. The relay's own end, when
     it comes, adds the last minute's length.
  3. Says what happened.

A switcher left on keeps trying to come back. So the close holds for as long
as it keeps trying, and LIFTS BY ITSELF once it has been quiet for QUIET_S:
a church with two services presses End after the first, stops the switcher,
and the second service streams with no extra press. Pressing Go live again
on a stream that is still arriving is not possible; "Open the stream again"
(POST /stream-relay/reopen) lifts the close at once for that.

What is stored (supabase/APPLY-2026-11-30-stream-end.sql):
    church_streams.closed_until   the relay is refused until then
    church_streams.closed_at      when End was pressed
    church_streams.closed_by      who pressed it

Fails safe. A close that didn't save is a 503 and nothing else is done. A
close that saved but whose finish failed is a 503 too, and pressing End
again finishes it: the stream is already refused. Refusing is decided from
the church's own row, which the relay's calls read anyway, so a closed
church costs no extra read and an open one costs none at all.

Behind LIVE_FLOW = off | owner | on (default owner: the platform owner's own
churches), M-14's one switch, read here on its own. Off, or before the
columns are applied, the two routes answer 404 and no stream is ever
refused for being closed.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import quote

import sb_clients

# The close lifts once the switcher has stopped trying to come back for this long.
QUIET_S = 180
# A refused call pushes the close out again once it has less than this left,
# so a switcher retrying every few seconds costs one write a minute.
EXTEND_UNDER_S = 120
READY_RETRY_S = 300


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _ts(v: Any) -> Optional[datetime]:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# ── the switch ───────────────────────────────────────────────────────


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


_ready_lock = threading.Lock()
_ready: Dict[str, Any] = {"yes": False, "asked": 0.0}


def ready() -> bool:
    """Are the columns there? A yes is kept for the life of the process; a
    no is asked again after READY_RETRY_S."""
    with _ready_lock:
        if _ready["yes"]:
            return True
        if time.time() - _ready["asked"] < READY_RETRY_S:
            return False
        _ready["asked"] = time.time()
    rows = sb_clients.sb_get_as_service("/church_streams?select=business_id,closed_until,closed_at,closed_by&limit=1")
    yes = isinstance(rows, list)
    with _ready_lock:
        _ready["yes"] = yes
    return yes


def forget_ready() -> None:
    """For tests."""
    with _ready_lock:
        _ready.update(yes=False, asked=0.0)


def available(business_id: Any) -> bool:
    return church_open(business_id) and ready()


# ── closed or not ────────────────────────────────────────────────────


def closed_until(row: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> Optional[datetime]:
    """When this church's close runs out, or None when its stream is open.
    Pure: read from the row the caller already has."""
    until = _ts((row or {}).get("closed_until"))
    return until if until and until > (now or now_utc()) else None


def refused(row: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> bool:
    """Is the relay to be turned away for this church right now? Called on
    its every call. While it is, the close is pushed out again (the switcher
    is still trying), at most one write a minute, best effort."""
    now = now or now_utc()
    until = closed_until(row, now)
    if until is None:
        return False
    if (until - now).total_seconds() < EXTEND_UNDER_S:
        try:
            sb_clients.sb_patch_as_service(
                f"/church_streams?business_id=eq.{_q(row['business_id'])}&closed_until=not.is.null",
                {"closed_until": (now + timedelta(seconds=QUIET_S)).isoformat()})
        except Exception:  # noqa: BLE001 — still refused this time; the next call tries again
            pass
    return True


# ── changes ──────────────────────────────────────────────────────────


def close(business_id: str, by: Optional[str], now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """Close the church's stream. The saved row, or None when it didn't save."""
    now = now or now_utc()
    out = sb_clients.sb_patch_as_service(
        f"/church_streams?business_id=eq.{_q(business_id)}",
        {"closed_until": (now + timedelta(seconds=QUIET_S)).isoformat(), "closed_at": now.isoformat(),
         "closed_by": by})
    return out[0] if isinstance(out, list) and out else None


def reopen(business_id: str) -> Optional[Dict[str, Any]]:
    """Lift the close now. The saved row, or None when it didn't save."""
    out = sb_clients.sb_patch_as_service(f"/church_streams?business_id=eq.{_q(business_id)}",
                                         {"closed_until": None})
    return out[0] if isinstance(out, list) and out else None


def view(row: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> Dict[str, Any]:
    """For the team's screens: is the stream closed, since when, and until
    when unless the switcher keeps trying."""
    until = closed_until(row, now)
    return {"closed": until is not None, "until": until.isoformat() if until else None,
            "closed_at": (row or {}).get("closed_at") if until else None}
