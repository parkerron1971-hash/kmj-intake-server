"""
plan_pause.py — a paused church is read-only, and this is the one place that says so.

Kevin, 2026-11-30 (via KAI), "pause with limits": a church that pauses its
plan for 1 to 3 months isn't billed, and until it resumes it can look at
everything and take gifts, and nothing else.

  STILL WORKS   giving (the give page, checkout, recorded gifts, statements),
                the public website (as it stands), reading everything,
                exporting its data, Billing (to resume), writing to us.
  STOPS         Chief and all AI; outgoing texts and emails (the platform's
                own billing and account emails to the owner still go);
                adding or editing anything; inviting office logins; sermon
                clips and live streaming; website edits; the bank-feed sync;
                NEW kids check-ins (a child already checked in is always
                released: pickup, lookup and undo are never refused).

ONE CHECK. The pause is a row in plan_pauses (server only), with the window
it covers: from the day the paid period ends to the day billing starts
again. A church that pauses on the 1st and is paid to the 15th keeps
everything until the 15th ("scheduled"), is read-only from then
("paused"), and is whole again the day the next bill is due, with nothing
to do. Everything that stops asks this module:

  refuse(business_id, what)      a route or gate: 409 plan_paused, with the
                                 friendly words and the way to resume
  skip(business_id)              a sweep or a worker: pass this church by
  refuse_send(channel, id)       the text and email senders: SendRefused,
                                 which every caller already treats as a
                                 failed send
  guard(ids, method, path)       the write wall (sample_church_guard's ASGI
                                 layer): a write that names a paused church
                                 is refused unless its path is in KEPT

Giving is never broken: its paths are in KEPT, and a send made while
handling a gift (keep_for_this_task) goes out.

Time decides, not an event: the row carries its own dates, so a missed
webhook can't leave a church locked, and nothing has to run when a pause
ends. Reads are remembered for TTL seconds per process. Fails OPEN: if the
row can't be read (or the table isn't applied yet) nobody is refused, and
the pause route refuses to start a pause it couldn't record.

Switch: PLAN_PAUSE_LIMITS=on|off (default on). Off, nothing here refuses.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional, Tuple
from zoneinfo import ZoneInfo

from fastapi import HTTPException

logger = logging.getLogger("plan_pause")

TABLE = "/plan_pauses"
TZ = ZoneInfo("America/New_York")
# A paused row is re-read every few seconds, so a church that has just
# resumed is refused by another replica for 5 seconds at most, not 30 (the
# app holds its own guard off for 20). Paused churches are few; the read is
# one indexed row.
TTL = 5.0
# "No pause" is remembered longer: a new pause always starts in the future
# (the day the paid period ends), so a replica that hears of it five minutes
# late has refused nothing it shouldn't have, and the write wall asks about
# every id a write names.
NO_TTL = 300.0
MOST_KEPT = 4000             # ids remembered; past it the oldest half goes
DOWN_SECONDS = 120.0         # after a failed read, nobody is asked again for this long
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_SELECT = "business_id,subscription_id,starts_at,until,months,by"

# Write paths a paused church still has. A prefix: the path equals it or
# continues with "/". Everything else that names the church is refused.
KEPT = (
    "/billing",            # resume, the card, the portal, plans
    "/giving",             # recorded gifts, counts, deposits (/giving-deposits too)
    "/giving-deposits",
    "/church/giving",      # pledges, recurring gifts, who may see giving
    "/public",             # the give page's checkout and the public site's own forms
    "/payments",           # the church's own Stripe: gifts, refunds, payouts
    "/stripe",
    "/account",            # export, and deleting
    "/auth",
    "/support",            # writing to us
    "/platform",           # Solutionist's own people acting on the church
    "/push",
    "/telemetry",
    "/updates/seen",
    "/plaid/webhook",
    # A child who was checked in is always given back: the office's pickup
    # lookup and release, and undoing a check-in, are never refused. A NEW
    # check-in (/kids/checkin) is not here, so it waits.
    "/kids/checkout",
    "/kids/checkins",
)

# Under a kept prefix, but they sell something: with the bills voided, an
# extra login, extra storage or a move bought during a pause would be free.
NOT_KEPT = (
    "/billing/church/extra-logins",
    "/billing/church/extra-storage",
    "/billing/church/move",
)

# (monotonic at, window or None) per business id.
_cache: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}
_down_until = 0.0
_kept: ContextVar[bool] = ContextVar("plan_pause_kept", default=False)


def enabled() -> bool:
    return (os.environ.get("PLAN_PAUSE_LIMITS") or "on").strip().lower() != "off"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(value: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _id(business_id: Any) -> str:
    bid = str(business_id or "").strip().lower()
    return bid if _UUID.fullmatch(bid) else ""


# ─── The row ─────────────────────────────────────────────────────────

def forget(business_id: Any = None) -> None:
    global _down_until
    if business_id is None:
        _cache.clear()
        _down_until = 0.0
    else:
        _cache.pop(_id(business_id), None)


def _stale(bid: str, now: float) -> bool:
    hit = _cache.get(bid)
    if hit is None:
        return True
    return now - hit[0] >= (TTL if hit[1] else NO_TTL)


def prime(ids: Iterable[Any]) -> None:
    """One read for the ids this process hasn't asked about in the last
    TTL seconds. Never raises: an unreadable answer is remembered as "not
    paused" for the same TTL, so a missing table costs one read a while."""
    global _down_until
    now = time.monotonic()
    ask = sorted({i for i in (_id(x) for x in ids) if i and _stale(i, now)})
    if not ask:
        return
    found: Dict[str, Dict[str, Any]] = {}
    if now >= _down_until:
        try:
            import sb_clients
            rows = sb_clients.sb_get_as_service(
                f"{TABLE}?business_id=in.({','.join(ask)})&ended_at=is.null&select={_SELECT}",
                redact=True)
            if rows is None:
                raise RuntimeError("unreadable")
            for r in rows:
                found[str(r.get("business_id") or "").lower()] = r
        except Exception as e:  # noqa: BLE001
            # The table isn't applied yet, or the database is down: one
            # line, then quiet for a while rather than a read and a warning
            # for every write.
            _down_until = now + DOWN_SECONDS
            print(f"[pause] read failed open ({type(e).__name__}); not asking again for "
                  f"{int(DOWN_SECONDS)}s", flush=True)
    if len(_cache) + len(ask) > MOST_KEPT:
        for old in sorted(_cache, key=lambda k: _cache[k][0])[:len(_cache) // 2]:
            _cache.pop(old, None)
    for i in ask:
        _cache[i] = (now, found.get(i))


def window(business_id: Any) -> Optional[Dict[str, Any]]:
    """The church's open pause row, or None. Blocking on a cold read."""
    bid = _id(business_id)
    if not bid or not enabled():
        return None
    prime([bid])
    hit = _cache.get(bid)
    return hit[1] if hit else None


def state_of(row: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> Optional[str]:
    """"scheduled" before the paid period ends, "paused" inside the
    window, None once billing has started again (or for no row)."""
    if not row:
        return None
    start, until = _parse(row.get("starts_at")), _parse(row.get("until"))
    if not until:
        return None
    now = now or _now()
    if now >= until:
        return None
    return "scheduled" if (start and now < start) else "paused"


def is_paused(business_id: Any, now: Optional[datetime] = None) -> bool:
    return state_of(window(business_id), now) == "paused"


def skip(business_id: Any) -> bool:
    """For a sweep, a worker or a provider seam: pass a paused church by."""
    try:
        return is_paused(business_id)
    except Exception:  # noqa: BLE001 — can't tell: not paused
        return False


# ─── The words ───────────────────────────────────────────────────────

def _day(d: datetime) -> str:
    local = d.astimezone(TZ)
    return f"{local:%A, %B} {local.day}"


def resume_url() -> str:
    try:
        from app_base import app_base_url
        return f"{app_base_url()}/?settings=billing"
    except Exception:  # noqa: BLE001
        return "https://system.mysolutionist.app/?settings=billing"


def message(row: Optional[Dict[str, Any]]) -> str:
    until = _parse((row or {}).get("until"))
    when = f" until {_day(until)}" if until else ""
    return f"Your plan is paused{when}. Resume now to turn everything back on."


def detail(what: str, row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The 409 the app reads. Not a 402: nothing is owed, and the app's 402
    handling sells credits."""
    until = _parse((row or {}).get("until"))
    return {"error": "plan_paused", "what": what, "message": message(row),
            "until": _iso(until) if until else None, "resume_url": resume_url()}


def describe(business_id: Any, now: Optional[datetime] = None, *,
             fresh: bool = False) -> Optional[Dict[str, Any]]:
    """What the app's banner needs, or None when there is no pause. `fresh`
    reads the row again instead of trusting this replica's memory: the app
    asks right after a resume, and must not be told "paused" by a replica
    that hasn't heard."""
    if fresh:
        forget(business_id)
    row = window(business_id)
    state = state_of(row, now)
    if not state:
        return None
    start, until = _parse(row.get("starts_at")), _parse(row.get("until"))
    if state == "paused":
        words = message(row)
    else:
        words = (f"Your plan pauses on {_day(start)} and starts again on {_day(until)}. "
                 f"Everything works as usual until then.")
    return {"state": state, "starts_at": _iso(start) if start else None, "until": _iso(until),
            "months": row.get("months"), "by": row.get("by"), "message": words,
            "resume_url": resume_url()}


# ─── Refusing ────────────────────────────────────────────────────────

def refuse(business_id: Any, what: str = "this") -> None:
    """409 plan_paused when this church is paused. Blocking on a cold read."""
    row = window(business_id)
    if state_of(row) == "paused":
        raise HTTPException(status_code=409, detail=detail(what, row))


async def refuse_async(business_id: Any, what: str = "this") -> None:
    bid = _id(business_id)
    if not bid or not enabled():
        return
    if _stale(bid, time.monotonic()):
        await asyncio.to_thread(prime, [bid])
    refuse(bid, what)


async def skip_async(business_id: Any) -> bool:
    """skip() for the async seams: a cold read runs off the loop."""
    bid = _id(business_id)
    if not bid or not enabled():
        return False
    try:
        if _stale(bid, time.monotonic()):
            await asyncio.to_thread(prime, [bid])
        return skip(bid)
    except Exception:  # noqa: BLE001 — can't tell: not paused
        return False


def keep_for_this_task() -> None:
    """Called while handling a gift: a receipt or a statement sent in the
    rest of this request still goes out for a paused church. A ContextVar,
    so it never reaches another request."""
    _kept.set(True)


def refuse_send(channel: str, business_id: Any) -> None:
    """For the text and email senders. Raises sample_church.SendRefused,
    which every caller already treats as a failed send. A send with no
    business (the platform's own mail to an owner) is never refused here."""
    if not business_id or _kept.get() or not skip(business_id):
        return
    import sample_church
    logger.info(f"[pause] {channel} not sent: the plan is paused")
    raise sample_church.SendRefused(channel, "this church's plan is paused")


async def refuse_send_async(channel: str, business_id: Any) -> None:
    bid = _id(business_id)
    if not bid or _kept.get() or not enabled():
        return
    if _stale(bid, time.monotonic()):
        await asyncio.to_thread(prime, [bid])
    refuse_send(channel, bid)


# ─── The write wall ──────────────────────────────────────────────────

def write_kept(method: str, path: str) -> bool:
    """A write a paused church may still make: a KEPT path, or one of the
    POSTs that only read (sample_church.READ_POSTS: a search, a preview)."""
    p = (path or "").rstrip("/") or "/"
    if any(p == k or p.startswith(k + "/") for k in NOT_KEPT):
        return False
    if any(p == k or p.startswith(k + "/") or (k == "/giving" and p.startswith("/giving-"))
           for k in KEPT):
        return True
    if method == "POST":
        try:
            import sample_church_guard
            return any(r.match(p) for r in sample_church_guard._read_posts())
        except Exception:  # noqa: BLE001
            return False
    return False


def guard(ids: Iterable[str], method: str, path: str) -> Optional[Dict[str, Any]]:
    """For the ASGI write wall: the 409 detail when this write names a
    paused church and its path isn't kept, else None. Blocking on a cold
    read; fails open."""
    try:
        if not enabled() or write_kept(method, path):
            return None
        ids = [i for i in ids if _id(i)]
        if not ids:
            return None
        prime(ids)
        for i in ids:
            row = (_cache.get(_id(i)) or (0, None))[1]
            if state_of(row) == "paused":
                return detail("write", row)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[pause] guard failed open: {type(e).__name__}")
    return None


# ─── Starting and ending a pause (plan_cancel.py calls these) ────────

def start(business_id: str, *, subscription_id: str, starts_at: datetime, until: datetime,
          months: int, by: str, by_user: Optional[str] = None) -> bool:
    """Write the church's pause row (one a church: a new pause replaces an
    old one). False when it couldn't be written, and then no pause may be
    started: a pause nobody recorded would be free months. Blocking."""
    bid = _id(business_id)
    if not bid:
        return False
    row = {"business_id": bid, "subscription_id": subscription_id, "starts_at": _iso(starts_at),
           "until": _iso(until), "months": int(months), "by": by, "by_user": by_user,
           "created_at": _iso(_now()), "ended_at": None, "ended_why": None}
    try:
        import sb_clients
        got = sb_clients.sb_post_as_service(
            f"{TABLE}?on_conflict=business_id", row,
            prefer="resolution=merge-duplicates,return=representation", redact=True)
    except Exception as e:  # noqa: BLE001
        got = None
        logger.warning(f"[pause] start failed: {type(e).__name__}")
    forget(bid)
    return bool(got)


def end(business_id: Any, why: str) -> bool:
    """Close the church's open pause row (resumed, taken back, the plan
    ended). True when the write went through. Blocking."""
    bid = _id(business_id)
    if not bid:
        return False
    try:
        import sb_clients
        got = sb_clients.sb_patch_as_service(
            f"{TABLE}?business_id=eq.{bid}&ended_at=is.null",
            {"ended_at": _iso(_now()), "ended_why": why[:40]}, redact=True)
    except Exception as e:  # noqa: BLE001
        got = None
        logger.warning(f"[pause] end failed: {type(e).__name__}")
    forget(bid)
    return got is not None
