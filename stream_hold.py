"""
stream_hold.py — a church's stream waits for a check before it goes out.

Mission M-14 (Kevin, 2026-11-30, on the Live room design
https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC: "go with the
suggestions", so: "hold video for a check before live (live at Go live or
the service start time)").

Until now the first frame from a church's switcher was public: the members'
app said "Live now", members could be pushed, and the copies to YouTube and
Facebook started (docs/desks/live-media.md §4: "A run on a church's real key
has no quiet mode"). So nobody could test on their own key, and a pre-flight
check was impossible.

With the hold on for a church (church_streams.hold_for_check), a stream that
arrives is HELD:

    the relay records it and the team can watch it (a signed staff link)
    no live service opens, so members see nothing and nobody is pushed
    the relay is given no destinations, so nothing goes to YouTube or Facebook

It goes ON AIR when either happens, whichever is first:

    someone on the team presses Go live (POST /stream-relay/go-live)
    the start time of a service the church planned for today arrives; a
    stream that only starts after that time is on air at once, so one press
    of On Air on a Sunday still works

Then it is exactly today's stream: the live service opens, the alert may go,
and the next heartbeat hands the relay its destinations (the relay asks once
a minute, so YouTube and Facebook follow within a minute).

A held stream that ends without ever going on air was a CHECK: it leaves no
sermon draft.

What is stored (supabase/APPLY-2026-11-30-stream-hold.sql):
    church_streams.hold_for_check   the church's setting; false = as before
    church_streams.checked_at       when a held stream last arrived
    stream_sessions.held            this stream was held when it arrived
    stream_sessions.on_air_at       when it went on air (null while held)
    stream_sessions.on_air_by       who pressed Go live (null: by itself)

Fails closed: a failed read HOLDS, it never releases (the cross-review's
M1 and M2, 2026-11-30). Whether a church holds is read from its own row and
nothing else, so no other read can let a holding church's stream out. When
the hold's state can't be read or saved, the relay is answered "held, no
destinations" (a 200, never a 503: on a 503 the relay falls back to the
destinations it remembers from last Sunday). The watch page answers 503.

A stream that COMES BACK is not a new check (M3). The relay opens a new
stream when the switcher was gone ten minutes, on a split or on a handover.
If this church was on air in the last REARRIVE_MIN minutes, the stream
that arrives is on air at once: unless the team ended the stream on purpose
since, or another service planned for today is still to come (then it is
that service's check).

Behind LIVE_FLOW = off | owner | on (default owner: the platform owner's own
churches), M-14's one switch, read here on its own. Off, or before the
columns are applied, a church's setting is ignored and every stream is
public at once, exactly as before.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import quote

import sb_clients

# No recording is this long: a check never becomes a sermon draft.
NEVER = 10 ** 9
# A service is taken to last its plan's minutes, never less than this...
SERVICE_FLOOR_MIN = 60
# ...plus this much, so a stream that starts late in it still goes on air.
SERVICE_MARGIN_MIN = 15
READY_RETRY_S = 300
# A stream that arrives this soon after the church was on air has come back
# (the relay's own grace is ten minutes), and is on air at once.
REARRIVE_MIN = 30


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
    no is asked again after READY_RETRY_S, so applying the file needs no
    redeploy."""
    with _ready_lock:
        if _ready["yes"]:
            return True
        if time.time() - _ready["asked"] < READY_RETRY_S:
            return False
        _ready["asked"] = time.time()
    a = sb_clients.sb_get_as_service("/stream_sessions?select=id,held,on_air_at,on_air_by&limit=1")
    b = sb_clients.sb_get_as_service("/church_streams?select=business_id,hold_for_check,checked_at&limit=1")
    yes = isinstance(a, list) and isinstance(b, list)
    with _ready_lock:
        _ready["yes"] = yes
    return yes


def forget_ready() -> None:
    """For tests."""
    with _ready_lock:
        _ready.update(yes=False, asked=0.0)


def available(business_id: Any, row: Optional[Dict[str, Any]] = None) -> bool:
    """May this church turn the hold on at all? (The Live room's flow shows
    where this is yes.) A church whose row already holds has it: the setting
    could only be saved while it was available, and its column in the row
    is the proof the SQL is applied. So a church in the middle of a held
    stream never loses the room to one failed read."""
    if mode() == "off":
        return False
    if row and row.get("hold_for_check"):
        return True
    if not church_open(business_id):
        return False
    return (row is not None and "hold_for_check" in row) or ready()


def wants(row: Optional[Dict[str, Any]]) -> bool:
    """Does this church hold its stream for a check? Decided from its own
    row and the switch, with NO other read: hold_for_check can only be true
    if it was set while the hold was available, and the column being in the
    row is the proof the SQL is applied. An owner read or a column probe
    that fails must never let a holding church's stream out (M1)."""
    return bool(row) and bool(row.get("hold_for_check")) and mode() != "off"


# ── a session's own state ────────────────────────────────────────────


def state(session_id: str) -> Optional[Dict[str, Any]]:
    """{id, status, held, on_air_at, live_session_id} for one session, {}
    when there is none, None when the read failed."""
    # select=*: the same read works before the hold's columns exist (nothing
    # is held then), so no column probe stands between a held stream and
    # the answer.
    rows = sb_clients.sb_get_as_service(f"/stream_sessions?id=eq.{_q(session_id)}&select=*&limit=1")
    if not isinstance(rows, list):
        return None
    return rows[0] if rows else {}


def is_held(s: Optional[Dict[str, Any]]) -> bool:
    """Held and not yet on air. Pure."""
    return bool(s) and bool(s.get("held")) and not s.get("on_air_at")


def session_held(session_id: str) -> Optional[bool]:
    """Is this stream being held right now? False before the columns exist
    (nothing was ever held) and with the switch off. None when it can't be
    told: the caller must not treat that as public."""
    if mode() == "off":
        return False
    s = state(session_id)
    if s is None:
        return None
    return is_held(s)


def was_check(session_id: str) -> Optional[bool]:
    """Did this stream stay held to its end? Then it was a check, not a
    service. None when it can't be told."""
    return session_held(session_id)


def church_holding(row: Optional[Dict[str, Any]]) -> Optional[bool]:
    """Should the relay be given NO destinations for this church right now?
    Yes while it holds for a check and nothing of its is on air (a stream
    about to arrive, or one still held). None when it can't be told."""
    if not wants(row):
        return False
    rows = sb_clients.sb_get_as_service(
        f"/stream_sessions?business_id=eq.{_q(row['business_id'])}&status=eq.live"
        "&select=id,held,on_air_at&order=started_at.desc&limit=1")     # the newest, if a stale one isn't swept yet
    if not isinstance(rows, list):
        return None
    return not rows or is_held(rows[0])


# ── today's service ──────────────────────────────────────────────────


def _minutes(items: Any) -> float:
    total = 0.0
    for i in (items if isinstance(items, list) else []):
        try:
            total += float((i or {}).get("minutes") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
    return total


def today(business_id: str, tz: Any, now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """The service the church planned for today that matters now: the one
    under way, else the next one still to come. {"starts", "ends", "due"}
    (aware datetimes), {} when there is none left today, None when the plans
    couldn't be read. Never a template, an archived plan or an event date."""
    now = now or now_utc()
    local = now.astimezone(tz)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    lo, hi = start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)
    try:
        import serve_dates
        plans_only = serve_dates.plans_only()
    except Exception:  # noqa: BLE001
        plans_only = ""
    rows = sb_clients.sb_get_as_service(
        f"/worship_services?business_id=eq.{_q(business_id)}&archived_at=is.null&is_template=eq.false{plans_only}"
        f"&starts_at=gte.{_q(lo.isoformat())}&starts_at=lt.{_q(hi.isoformat())}"
        "&select=id,title,starts_at,items&order=starts_at.asc&limit=10")
    if not isinstance(rows, list):
        return None
    coming: Optional[Dict[str, Any]] = None
    for r in rows:
        starts = _ts(r.get("starts_at"))
        if starts is None or not (lo <= starts < hi):
            continue
        ends = starts + timedelta(minutes=max(_minutes(r.get("items")), SERVICE_FLOOR_MIN) + SERVICE_MARGIN_MIN)
        one = {"id": r.get("id"), "title": r.get("title") or "", "starts": starts, "ends": ends,
               "due": starts <= now <= ends}
        if one["due"]:
            return one
        if starts > now and coming is None:
            coming = one
    return coming or {}


def due(business_id: str, now: Optional[datetime] = None) -> bool:
    """Has a service the church planned for today started (and not yet run
    its course)? False when it can't be told: a held stream stays held."""
    try:
        import stream_relay_router as sr
        svc = today(business_id, sr._church_tz(business_id), now)
    except Exception:  # noqa: BLE001 — the church's clock or its plans couldn't be read
        return False
    return bool(svc) and bool(svc.get("due"))


def came_back(business_id: str, row: Dict[str, Any], session_id: str,
              now: Optional[datetime] = None) -> Optional[bool]:
    """Is the stream arriving now one that came back, not a new check (M3)?
    Yes when this church was ON AIR within the last REARRIVE_MIN minutes
    (a stream that went on air, or one that was never held), the team has
    not ended the stream on purpose since, and no other service planned for
    today is still to come. None when it can't be told: the stream stays
    held, and the next heartbeat asks again."""
    now = now or now_utc()
    since = now - timedelta(minutes=REARRIVE_MIN)
    rows = sb_clients.sb_get_as_service(
        f"/stream_sessions?business_id=eq.{_q(business_id)}&status=eq.ended&id=neq.{_q(session_id)}"
        f"&ended_at=gte.{_q(since.isoformat())}&select=id,held,on_air_at,started_at,ended_at"
        "&order=ended_at.desc&limit=5")
    if not isinstance(rows, list):
        return None
    aired = [r for r in rows if r.get("on_air_at") or not r.get("held")]     # a check that stayed held was never on air
    if not aired:
        return False
    # End stream (stream_end, its own PR) stamps closed_at: the team said the
    # service is over, so what arrives next is a new check.
    ended_on_purpose = _ts(row.get("closed_at"))
    first_start = min((t for t in (_ts(r.get("started_at")) for r in aired) if t), default=None)
    if ended_on_purpose and first_start and ended_on_purpose >= first_start:
        return False
    try:
        import stream_relay_router as sr
        svc = today(business_id, sr._church_tz(business_id), now)
    except Exception:  # noqa: BLE001: the church's clock couldn't be read
        return None
    if svc is None:
        return None
    if svc and not svc.get("due"):
        return False                # another service is still to come today: this is its check
    return True


def alert_on(business_id: str) -> Optional[bool]:
    """Will members be told when this church goes on air? The church's own
    "Live now" switch (member_push.church_kinds; each member still chooses
    for themselves). None when it couldn't be read: the pre-flight then
    says so and never shows a tick it can't stand behind."""
    try:
        import member_push
        rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{_q(business_id)}&select=id,settings&limit=1")
        if not isinstance(rows, list) or not rows:
            return None
        return "live" in member_push.church_kinds(rows[0].get("settings"))
    except Exception:  # noqa: BLE001
        return None


# ── changes ──────────────────────────────────────────────────────────


def mark_held(session_id: str) -> bool:
    """This stream arrived while its church holds for a check. Only a
    stream nothing has made public yet. True when it is marked."""
    out = sb_clients.sb_patch_as_service(
        f"/stream_sessions?id=eq.{_q(session_id)}&status=eq.live&live_session_id=is.null&on_air_at=is.null",
        {"held": True})
    return isinstance(out, list) and bool(out)


def air(session_id: str, by: Optional[str] = None, now: Optional[datetime] = None) -> Optional[bool]:
    """Put a held stream on air. True when this call did it, False when it
    already was (or the stream is over), None when the write failed."""
    out = sb_clients.sb_patch_as_service(
        f"/stream_sessions?id=eq.{_q(session_id)}&status=eq.live&held=eq.true&on_air_at=is.null",
        {"on_air_at": (now or now_utc()).isoformat(), "on_air_by": by})
    if not isinstance(out, list):
        return None
    return bool(out)


def note_checked(business_id: str, now: Optional[datetime] = None) -> None:
    """A held stream is arriving: the church's check has something to show.
    Best effort."""
    try:
        sb_clients.sb_patch_as_service(f"/church_streams?business_id=eq.{_q(business_id)}",
                                       {"checked_at": (now or now_utc()).isoformat()})
    except Exception:  # noqa: BLE001
        pass


def held_now(business_id: str, row: Dict[str, Any], s: Dict[str, Any],
             now: Optional[datetime] = None) -> Optional[bool]:
    """The relay's heartbeat asks: is this stream still held? It is where a
    new stream is first marked held, and where a held one goes on air by
    itself once a service planned for today has started.

    False: public, as always. True: held. None: it should be held but that
    couldn't be saved or read, so the caller answers 503 and nothing opens."""
    held, aired = bool(s.get("held")), bool(s.get("on_air_at"))
    if aired or mode() == "off":
        return False
    if not held:
        if s.get("live_session_id") or not wants(row):
            return False            # already public, or this church doesn't hold
        # A stream that came back mid-service is on air at once (M3). When
        # that can't be told it is held, and asked again below every minute.
        if came_back(business_id, row, str(s["id"]), now) is True:
            return False
        if not mark_held(str(s["id"])):
            cur = state(str(s["id"]))
            if cur is None:
                return None
            if not is_held(cur):
                # Made public (or put on air) by another request in between.
                return False if cur.get("live_session_id") or cur.get("on_air_at") else None
        s["held"] = True
    elif came_back(business_id, row, str(s["id"]), now) is True:
        # Held a minute ago only because that couldn't be read then.
        done = air(str(s["id"]), None, now)
        if done is None:
            return True
        s["on_air_at"] = (now or now_utc()).isoformat()
        return False
    if due(business_id, now):
        done = air(str(s["id"]), None, now)
        if done is None:
            return True             # stays held; the next heartbeat tries again
        s["on_air_at"] = (now or now_utc()).isoformat()
        return False
    note_checked(business_id, now)
    return True
