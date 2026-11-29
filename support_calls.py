"""
support_calls.py: churches book a call with the Solutionist support team.

Kevin (2026-11-28): "a booking calendar for Solutionist itself, so people
can book a call with the support team ... Reuse the system's own booking,
run on Solutionist's platform business ... Respect each person's available
hours."

So this is the practitioner booking feature, unchanged, on Solutionist's
own business (platform_suite.books_business), plus the one thing it does
not have: each person their own hours. The booking engine keeps one set of
hours per business (availability.py defers multi-staff to "v2"); rather
than reach into it, three narrow seams, all no-ops for every other
business:

  free_slots()   the times the engine offers are kept only where at least
                 one support person's own hours cover the whole call and
                 that person has no call then. (The business's own hours
                 can stay open; setup sets its seat count to the team.)
  assign()       at booking time, the call goes to the first person who is
                 free for it, stamped on the booking (data.support_person_id
                 / support_person_name). Nobody free: 409, like any other
                 time that was just taken.
  tell_team()    a booking emails the person who has it and the rest of the
                 team. The church's own confirmation (with the calendar
                 file) is the booking feature's, unchanged.

Each support person's hours live on support_team.hours:
  {"timezone": "America/New_York",
   "weekly": {"mon": [{"start": "09:00", "end": "17:00"}], ...}}
A person with no hours takes no calls. While nobody has hours, the platform
business's own slots stand as they are (nothing to filter by yet).

The call types are offerings on the platform business (CALL_TYPES); the
owner adds them in one press (POST /platform/support/calls/setup). Links
into it go through mysolutionist.app/book-a-call?type=<key>, which sends
the visitor to the booking page with that call already picked, so a
button in the app never depends on the platform business's slug.

Kill switch: SUPPORT_CALLS=off (the seams step aside, the booking page is
the platform business's ordinary one).
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import sb_clients
from lead_admin import require_owner
from support_staff import SupportUser, require_support

logger = logging.getLogger("support_calls")

router = APIRouter(tags=["support-calls"])

# Background email sends, held until they finish (see tell_team).
_tasks: set = set()

DEFAULT_TZ = "America/New_York"
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

# key -> (offering name, minutes, what it's for). The keys are what links
# carry (?type=onboarding); the names are what the church reads.
CALL_TYPES: Dict[str, Tuple[str, int, str]] = {
    "onboarding": ("Onboarding call", 45,
                   "We walk through your setup with you and answer what comes up."),
    "move": ("Moving your church over", 45,
             "We plan your move with you: people, giving history, songs and dates."),
    # Kevin (2026-11-28): "Questions before you sign up" is "Book a demo",
    # the way a church inside the sample church reaches a person.
    "demo": ("Book a demo", 30,
             "See Solutionist working for a church like yours, and ask anything before you choose a plan."),
    "help": ("Help with something", 30,
             "Show us what's wrong or what you're stuck on, and we'll work through it together."),
}


# Older link words that still land on the right call (a link handed out
# before the rename keeps working).
ALIASES = {"before": "demo"}


def call_key(kind: Optional[str]) -> str:
    k = (kind or "").strip().lower()
    return ALIASES.get(k, k)


def enabled() -> bool:
    return (os.environ.get("SUPPORT_CALLS") or "on").strip().lower() != "off"


def platform_business_id() -> Optional[str]:
    """Solutionist's own business, when it can be told; None otherwise.

    PLATFORM_BUSINESS_ID first: the server's own setting, no read at all.
    The seams below run inside the booking widget's async handlers, where
    platform_suite's sync lookup won't read on the event loop and answers
    "unknown" until a refresh lands; free_slots then left the times
    unfiltered and the booking page offered every hour of every day
    (2026-11-29, caught within minutes, nothing booked). The lookup stays
    the fallback for a server without the setting."""
    env = (os.environ.get("PLATFORM_BUSINESS_ID") or "").strip()
    if re.fullmatch(r"[0-9a-fA-F-]{36}", env):
        return env.lower()
    try:
        import platform_suite
        verdict, row = platform_suite.books_business()
        if verdict == platform_suite.VALID and row:
            return str(row.get("id"))
    except Exception as e:
        logger.warning(f"platform business lookup failed: {e}")
    return None


def applies(business: Optional[Dict[str, Any]]) -> bool:
    if not enabled() or not business or not business.get("id"):
        return False
    pid = platform_business_id()
    return bool(pid) and str(business["id"]) == pid


# ─── each person's hours ─────────────────────────────────────────────

_CLOCK = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$|^24:00$")


def clean_hours(raw: Any) -> Dict[str, Any]:
    """Validate {timezone, weekly}. Raises ValueError with a plain reason."""
    if not isinstance(raw, dict):
        raise ValueError("Hours must be a set of days.")
    tz = str(raw.get("timezone") or DEFAULT_TZ).strip()
    try:
        ZoneInfo(tz)
    except Exception:
        raise ValueError("That time zone isn't one we know.")
    weekly_in = raw.get("weekly") or {}
    if not isinstance(weekly_in, dict) or set(weekly_in) - set(DAYS):
        raise ValueError("Days must be mon to sun.")
    weekly: Dict[str, List[Dict[str, str]]] = {}
    for day in DAYS:
        spans = []
        for span in weekly_in.get(day) or []:
            start, end = str(span.get("start") or ""), str(span.get("end") or "")
            if not (_CLOCK.match(start) and _CLOCK.match(end)) or start >= end:
                raise ValueError(f"{day.title()}: each span needs a start before its end (HH:MM).")
            spans.append({"start": start, "end": end})
        spans.sort(key=lambda s: s["start"])
        for a, b in zip(spans, spans[1:]):
            if b["start"] < a["end"]:
                raise ValueError(f"{day.title()}: two spans overlap.")
        if spans:
            weekly[day] = spans
    return {"timezone": tz, "weekly": weekly}


def _minutes(clock: str) -> int:
    h, m = clock.split(":")
    return int(h) * 60 + int(m)


def covers(hours: Optional[Dict[str, Any]], start: datetime, minutes: int) -> bool:
    """True when [start, start+minutes) sits inside one span of the
    person's hours on that local day."""
    if not hours or not hours.get("weekly"):
        return False
    try:
        tz = ZoneInfo(hours.get("timezone") or DEFAULT_TZ)
    except Exception:
        tz = ZoneInfo(DEFAULT_TZ)
    local = start.astimezone(tz)
    end = local + timedelta(minutes=minutes)
    if end.date() != local.date() and not (end.hour == 0 and end.minute == 0):
        return False
    day = DAYS[local.weekday()]
    a = local.hour * 60 + local.minute
    b = a + minutes
    return any(_minutes(s["start"]) <= a and b <= _minutes(s["end"])
               for s in (hours["weekly"].get(day) or []))


# ─── reads ───────────────────────────────────────────────────────────

def team_with_hours() -> List[Dict[str, Any]]:
    """Active support people, oldest first. [] when the table or the hours
    column isn't there yet."""
    rows = sb_clients.sb_get_as_service(
        "/support_team?active=eq.true&select=id,name,email,hours&order=created_at.asc")
    return rows if isinstance(rows, list) else []


def _parse(ts: Any) -> Optional[datetime]:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def person_calls(business_id: str, lo: date, hi: date) -> Optional[Dict[str, List[Tuple[datetime, datetime]]]]:
    """person id -> [(start, end)] of their active calls in [lo, hi].
    None when the read fails: a failed read must never look free."""
    from availability_engine import DEFAULT_BOOKED_MIN, booking_window_filter
    rows = sb_clients.sb_get_as_service(
        f"/module_entries?business_id=eq.{business_id}&status=eq.active"
        f"&{booking_window_filter(lo, hi)}"
        "&select=appointment_at,data&limit=2000")
    if not isinstance(rows, list):
        return None
    out: Dict[str, List[Tuple[datetime, datetime]]] = {}
    for r in rows:
        d = r.get("data") or {}
        who = d.get("support_person_id")
        start = _parse(d.get("appointment_at") or r.get("appointment_at"))
        if not who or not start:
            continue
        try:
            mins = int(d.get("duration_min_at_booking") or DEFAULT_BOOKED_MIN)
        except (TypeError, ValueError):
            mins = DEFAULT_BOOKED_MIN
        out.setdefault(str(who), []).append((start, start + timedelta(minutes=mins)))
    return out


def _free(person: Dict[str, Any], calls: Dict[str, List[Tuple[datetime, datetime]]],
          start: datetime, minutes: int) -> bool:
    if not covers(person.get("hours"), start, minutes):
        return False
    end = start + timedelta(minutes=minutes)
    return not any(s < end and start < e for s, e in calls.get(str(person["id"]), []))


def first_free(team: List[Dict[str, Any]], calls: Dict[str, List[Tuple[datetime, datetime]]],
               start: datetime, minutes: int) -> Optional[Dict[str, Any]]:
    for p in team:
        if _free(p, calls, start, minutes):
            return p
    return None


# ─── the three seams ─────────────────────────────────────────────────

def free_slots(business: Optional[Dict[str, Any]], slots: List[Dict[str, Any]],
               minutes: int, lo: date, hi: date) -> List[Dict[str, Any]]:
    """The engine's slots, kept only where a support person is free. Any
    other business: the slots, untouched."""
    if not applies(business) or not slots:
        return slots
    team = [p for p in team_with_hours() if (p.get("hours") or {}).get("weekly")]
    if not team:
        return slots                      # nobody has hours yet: nothing to filter by
    calls = person_calls(str(business["id"]), lo - timedelta(days=1), hi + timedelta(days=2))
    if calls is None:
        return []                         # can't see who is busy: offer nothing
    kept = []
    for s in slots:
        start = _parse(s.get("start_utc"))
        if start and first_free(team, calls, start, int(s.get("duration_min") or minutes)):
            kept.append(s)
    return kept


def assign(business: Optional[Dict[str, Any]], data: Dict[str, Any],
           appointment_at: Any, minutes: int) -> Dict[str, Any]:
    """Stamp the person who takes this call. 409 when nobody is free.
    Any other business: data, untouched."""
    if not applies(business):
        return data
    team = [p for p in team_with_hours() if (p.get("hours") or {}).get("weekly")]
    if not team:
        return data                       # before anyone has hours: the owner takes it
    start = _parse(appointment_at)
    if not start:
        return data
    day = start.date()
    calls = person_calls(str(business["id"]), day - timedelta(days=1), day + timedelta(days=2))
    if calls is None:
        raise HTTPException(503, "We couldn't confirm that time is still free. Please try again.")
    who = first_free(team, calls, start, minutes or 30)
    if not who:
        raise HTTPException(409, "Sorry — that time was just booked. Please pick another.")
    return {**data, "support_person_id": who["id"], "support_person_name": who.get("name")}


def _when(start: datetime) -> str:
    t = start.astimezone(ZoneInfo(DEFAULT_TZ))
    hour = t.hour % 12 or 12
    return f"{t:%a %b} {t.day}, {hour}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'} Eastern"


def call_email(data: Dict[str, Any]) -> Tuple[str, str]:
    who = str(data.get("customer_name") or data.get("name") or "Someone").strip()
    what = str(data.get("service_name_at_booking") or data.get("offering_name")
               or "a call").strip()
    start = _parse(data.get("appointment_at"))
    when = _when(start) if start else "a time on the calendar"
    person = data.get("support_person_name") or "the team"
    subject = f"Call booked: {what} with {who}, {when}"
    body = "\n".join([
        f"{who} booked {what}.",
        "",
        f"When: {when}",
        f"With: {person}",
        f"Their email: {data.get('customer_email') or data.get('email') or 'not given'}",
        "",
        "Anything they wrote:",
        str(data.get("notes") or data.get("message") or "(nothing)").replace("<", "‹")[:1500],
        "",
        "It's on the calendar in Solutionist's own business. They got a confirmation "
        "with a calendar file.",
    ])
    return subject[:150], body


def tell_team(business_id: str, data: Dict[str, Any]) -> None:
    """Email the person who has the call and the rest of the team.
    Fail-soft: called from the booking's own notify step."""
    if not applies({"id": business_id}):
        return
    try:
        import asyncio
        from email_sender import send_via_resend
        from platform_addresses import operator_email, public_contact_email
        team = team_with_hours()
        emails = [p["email"] for p in team if p.get("email")] or [operator_email()]
        subject, body = call_email(data)

        async def _send():
            for to in dict.fromkeys(e.strip().lower() for e in emails):
                try:
                    await send_via_resend(
                        to_email=to, to_name=None,
                        from_email=os.environ.get("RESEND_FROM_EMAIL") or "noreply@mysolutionist.app",
                        from_name="Solutionist Support", subject=subject, body=body,
                        reply_to=public_contact_email())
                except Exception as e:
                    logger.warning(f"call alert to one person failed: {e}")

        try:
            # Kept until done: an unreferenced task can be collected mid-send.
            task = asyncio.get_running_loop().create_task(_send())
            _tasks.add(task)
            task.add_done_callback(_tasks.discard)
        except RuntimeError:
            asyncio.run(_send())
    except Exception as e:
        logger.warning(f"call alert failed: {e}")


# ─── the owner's side: hours, setup, status ──────────────────────────

class HoursBody(BaseModel):
    timezone: Optional[str] = None
    weekly: Dict[str, List[Dict[str, str]]] = {}


@router.put("/platform/support/team/{person_id}/hours")
async def set_person_hours(person_id: str, body: HoursBody,
                           who: SupportUser = Depends(require_support)):
    """The owner sets anyone's hours; a support person sets their own."""
    if not who.is_owner and str((who.person or {}).get("id")) != str(person_id):
        raise HTTPException(403, "You can set your own hours. Kevin sets everyone else's.")
    try:
        hours = clean_hours(body.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e))
    rows = sb_clients.sb_get_as_service(f"/support_team?id=eq.{_uuid(person_id)}&select=id")
    if not rows:
        raise HTTPException(404, "No such person on the team.")
    sb_clients.sb_patch_as_service(f"/support_team?id=eq.{_uuid(person_id)}",
                                   {"hours": hours})
    return {"ok": True, "hours": hours}


def _uuid(value: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", value or ""):
        raise HTTPException(404, "No such person on the team.")
    return value


def _offerings(business_id: str) -> List[Dict[str, Any]]:
    rows = sb_clients.sb_get_as_service(
        f"/offerings?business_id=eq.{business_id}&select=id,name,duration_min,is_active,category")
    return rows if isinstance(rows, list) else []


def call_type_ids(business_id: str) -> Dict[str, str]:
    """key -> offering id, for the call types that exist and are on."""
    by_name = {(o.get("name") or "").strip().lower(): o for o in _offerings(business_id)
               if o.get("is_active")}
    return {k: str(by_name[v[0].lower()]["id"]) for k, v in CALL_TYPES.items()
            if v[0].lower() in by_name}


# ─── the booking module ──────────────────────────────────────────────
# The public booking page lists services from its booking module's
# offering_ref field. Solutionist's own module (an early "Demos" one) had no
# such field and no booking settings, so the page offered nothing even with
# every call type added (found 2026-11-29). Setup makes sure it can: the
# standard booking fields every working Bookings module has, added by name,
# nothing already there touched.

BOOKING_FIELDS: List[Dict[str, Any]] = [
    {"name": "contact_id", "type": "contact_link", "label": "Who it's with",
     "required": True, "customer_facing": False},
    {"name": "appointment_at", "type": "date", "label": "Date & time",
     "required": True, "customer_facing": True},
    {"name": "service", "type": "offering_ref", "label": "Call", "required": True,
     "customer_facing": True, "offering_categories": ["service"]},
    {"name": "duration_min", "type": "number", "label": "Duration (minutes)",
     "required": False, "system_set": True, "customer_facing": False},
    {"name": "status", "type": "select", "label": "Status",
     "options": ["scheduled", "completed", "cancelled", "no_show"],
     "required": True, "system_set": True, "customer_facing": False},
    {"name": "customer_notes", "type": "textarea", "label": "Anything we should know?",
     "required": False, "customer_facing": True},
]
BOOKING_PARAMS = {"color_field": "service", "primary_date_field": "appointment_at",
                  "duration_minutes_field": "duration_min"}


def booking_module(business_id: str) -> Optional[Dict[str, Any]]:
    """The module the booking page uses (the widget's own query)."""
    rows = sb_clients.sb_get_as_service(
        f"/custom_modules?business_id=eq.{business_id}"
        "&archetype=eq.booking_calendar&is_active=eq.true&limit=1"
        "&select=id,name,schema,archetype_params")
    return rows[0] if isinstance(rows, list) and rows else None


def lists_calls(module: Optional[Dict[str, Any]]) -> bool:
    """Whether the booking page can list the call types from this module:
    a customer-facing service field over 'service' offerings, and a date
    field the booking settings point at."""
    if not module:
        return False
    fields = ((module.get("schema") or {}).get("fields") or [])
    names = {f.get("name") for f in fields if isinstance(f, dict)}
    has_service = any(isinstance(f, dict) and f.get("type") == "offering_ref"
                      and f.get("customer_facing")
                      and "service" in (f.get("offering_categories") or [])
                      for f in fields)
    date_field = (module.get("archetype_params") or {}).get("primary_date_field")
    return has_service and date_field in names


def make_bookable(module: Dict[str, Any]) -> bool:
    """Add the standard booking fields the module is missing (by name) and
    the booking settings it lacks. Keeps every field and setting it has.
    Returns whether anything was written."""
    schema = dict(module.get("schema") or {})
    fields = [f for f in (schema.get("fields") or []) if isinstance(f, dict)]
    have = {f.get("name") for f in fields}
    added = [dict(f) for f in BOOKING_FIELDS if f["name"] not in have]
    params = dict(module.get("archetype_params") or {})
    new_params = {**BOOKING_PARAMS, **{k: v for k, v in params.items() if v}}
    if not added and new_params == params:
        return False
    schema["fields"] = fields + added
    sb_clients.sb_patch_as_service(f"/custom_modules?id=eq.{module['id']}",
                                   {"schema": schema, "archetype_params": new_params})
    return True


def status() -> Dict[str, Any]:
    pid = platform_business_id()
    if not pid:
        return {"ok": True, "ready": False, "business_id": None,
                "blockers": ["Solutionist's own business isn't set (PLATFORM_BUSINESS_ID)."]}
    import booking_page_router
    from business_sites_helpers import booking_url_for_business
    blockers = booking_page_router.publish_blockers(pid)
    biz = (sb_clients.sb_get_as_service(f"/businesses?id=eq.{pid}&select=settings") or [{}])[0]
    page = ((biz.get("settings") or {}).get("booking_page") or {})
    if not page.get("published"):
        blockers.append("The booking page isn't published yet.")
    module = booking_module(pid)
    if module and not lists_calls(module):
        blockers.append("The booking page can't list the calls yet: press Add the call types "
                        "(or Check the setup again) and it gets the fields it needs.")
    have = call_type_ids(pid)
    missing = [CALL_TYPES[k][0] for k in CALL_TYPES if k not in have]
    team = team_with_hours()
    with_hours = [p for p in team if (p.get("hours") or {}).get("weekly")]
    if not with_hours:
        blockers.append("Nobody on the support team has hours yet.")
    return {"ok": True, "ready": not blockers and not missing, "business_id": pid,
            "booking_url": booking_url_for_business(pid), "public_link": public_link(),
            "blockers": blockers, "missing_call_types": missing,
            "call_types": [{"key": k, "name": v[0], "minutes": v[1],
                            "link": public_link(k), "on": k in have}
                           for k, v in CALL_TYPES.items()],
            "people_with_hours": len(with_hours),
            # Each active person and their hours, for the hours editor.
            "people": [{"id": p["id"], "name": p.get("name"), "hours": p.get("hours")}
                       for p in team]}


@router.get("/platform/support/calls")
async def get_calls_status(who: SupportUser = Depends(require_support)):
    """Status, links and hours. Setup stays the owner's (can_set_up)."""
    return {**status(), "can_set_up": who.is_owner,
            "me": (who.person or {}).get("id")}


@router.get("/platform/support/calls/bookings")
async def get_call_bookings(_who: SupportUser = Depends(require_support)):
    """The calls booked from today on, soonest first: when, which call, who
    booked and how to reach them, what they wrote, and who has it."""
    pid = platform_business_id()
    if not pid:
        return {"ok": True, "bookings": []}
    from availability_engine import booking_window_filter
    today = date.today()
    rows = sb_clients.sb_get_as_service(
        f"/module_entries?business_id=eq.{pid}&status=eq.active"
        f"&{booking_window_filter(today - timedelta(days=1), today + timedelta(days=60))}"
        "&select=id,appointment_at,data&limit=500")
    if not isinstance(rows, list):
        raise HTTPException(503, "Couldn't read the calls. Try again.")
    now = datetime.now(timezone.utc)
    out = []
    for r in rows:
        d = r.get("data") or {}
        start = _parse(d.get("appointment_at") or r.get("appointment_at"))
        if not start or start < now - timedelta(hours=1):
            continue
        out.append({
            "id": r.get("id"),
            "starts_at": start.isoformat(),
            "when": _when(start),
            "call": d.get("service_name_at_booking") or d.get("offering_name") or "A call",
            "minutes": d.get("duration_min_at_booking"),
            "name": d.get("customer_name") or d.get("name"),
            "email": d.get("customer_email") or d.get("email"),
            "notes": str(d.get("notes") or d.get("message") or "")[:1000],
            "with": d.get("support_person_name"),
            "with_id": d.get("support_person_id"),
        })
    out.sort(key=lambda b: b["starts_at"])
    return {"ok": True, "bookings": out}


@router.post("/platform/support/calls/setup")
async def setup_calls(_owner=Depends(require_owner)):
    """Add the call types that are missing (free, with their length), and
    give the booking page one seat per support person with hours, so two
    people can each take a call at the same time. Never removes or edits
    anything already there."""
    pid = platform_business_id()
    if not pid:
        raise HTTPException(409, "Solutionist's own business isn't set (PLATFORM_BUSINESS_ID).")
    existing = {(o.get("name") or "").strip().lower() for o in _offerings(pid)}
    added = []
    for key, (name, minutes, what) in CALL_TYPES.items():
        if name.lower() in existing:
            continue
        sb_clients.sb_post_as_service("/offerings", {
            "business_id": pid, "name": name, "slug": f"call-{key}",
            "description": what, "category": "service",
            "duration_min": minutes, "current_price": 0, "is_active": True,
        })
        added.append(name)
    module = booking_module(pid)
    fixed_module = bool(module) and not lists_calls(module) and make_bookable(module)
    seats = max(1, len([p for p in team_with_hours() if (p.get("hours") or {}).get("weekly")]))
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{pid}&select=settings") or []
    av = (((rows[0].get("settings") if rows else None) or {}).get("availability") or {})
    if int(av.get("concurrent_capacity") or 1) != seats:
        # By key, never a whole-settings copy (it would race any other
        # settings write): only availability.concurrent_capacity changes.
        import business_settings
        business_settings.merge(pid, set={"concurrent_capacity": seats}, under=["availability"])
    return {**status(), "added": added, "seats": seats, "fixed_module": fixed_module}


# ─── the public link ─────────────────────────────────────────────────

def public_link(kind: Optional[str] = None) -> str:
    base = (os.environ.get("PUBLIC_SITE_URL") or "https://mysolutionist.app").rstrip("/")
    return f"{base}/book-a-call" + (f"?type={kind}" if kind else "")


def redirect_target(kind: Optional[str]) -> Optional[str]:
    """Where /book-a-call sends someone: the booking page with the call
    picked. None while booking isn't ready: the route then shows soon_page()
    (never a dead end, and never the business trial page: a church clicking
    Book a demo landed on "7 days free" until 2026-11-29)."""
    if not enabled():
        return None
    pid = platform_business_id()
    if not pid:
        return None
    try:
        from business_sites_helpers import booking_url_for_business
        url = booking_url_for_business(pid)
        rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{pid}&select=settings") or []
        page = (((rows[0].get("settings") if rows else None) or {}).get("booking_page") or {})
        if not url or not page.get("published") or not lists_calls(booking_module(pid)):
            return None
        ids = call_type_ids(pid)
        oid = ids.get(call_key(kind))
        return f"{url}?service={oid}" if oid else url
    except Exception as e:
        logger.warning(f"book-a-call redirect failed: {e}")
        return None


def soon_page(kind: Optional[str] = None, *, at: Optional[datetime] = None) -> str:
    """The page /book-a-call shows while booking isn't open: write to us
    instead, with the time we promise (support_promise, the Talk to us row).
    No trial, no plan names: churches reach it from Book a demo."""
    import html as _html
    from platform_addresses import public_contact_email
    email = public_contact_email()
    name = CALL_TYPES.get(call_key(kind), ("a call",))[0]
    try:
        import support_promise
        _due, words = support_promise.promise_for("lead", church=False, blocker=False,
                                                  at=at or datetime.now(timezone.utc))
        promise = f"A person writes back by {words}."
    except Exception:
        promise = "A person writes back, usually within a business day."
    subject = _html.escape(name if kind else "Book a call", quote=True).replace(" ", "%20")
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Book a call · Solutionist</title>
<style>
body{{margin:0;background:#07080B;color:#F5F6F8;font-family:Inter,Arial,sans-serif;line-height:1.6}}
main{{max-width:560px;margin:0 auto;padding:64px 20px}}
h1{{font-size:30px;line-height:1.2;margin:0 0 16px}}
p{{font-size:17px;color:#C9CCD3;margin:0 0 16px}}
.btn{{display:inline-block;background:#F5F6F8;color:#07080B;text-decoration:none;font-weight:600;padding:14px 26px;border-radius:999px;margin:8px 0 24px}}
a.quiet{{color:#F5F6F8}}
</style></head><body><main>
<h1>Booking a call opens shortly</h1>
<p>Calendar times aren't open just yet. Write to us with what you'd like to talk about, and a good time for you. {_html.escape(promise)}</p>
<a class="btn" href="mailto:{_html.escape(email, quote=True)}?subject={subject}">Write to {_html.escape(email)}</a>
<p><a class="quiet" href="/churches">Back to Solutionist for churches</a></p>
</main></body></html>"""
