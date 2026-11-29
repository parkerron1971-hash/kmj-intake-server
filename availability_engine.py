"""
availability_engine.py — Phase D.1.1 backend foundation.

Pure slot-computation logic. No DB. Tests-friendly. Takes already-loaded
availability + bookings + offering duration and produces the list of
available slot starts in the requested window.

Per D.1 audit rulings:
- D2 α — real-time compute (no caching here; the caller decides)
- D7 γ — slot starts emitted as both UTC ISO and business-TZ local ISO
- D8 α — open-default treats no-availability-config as 24/7 bookable

Slot length per slot equals the picked offering's duration_min.
Slot starts are aligned to availability.slot_granularity_min increments
from midnight in the business timezone.

Edge cases handled:
- DST boundaries (via zoneinfo)
- Blocked ranges supersede weekly + overrides
- Date-specific overrides supersede weekly
- Existing bookings remove any slot whose [start, start+duration) interval
  overlaps the booking's interval
- Busy times from the practitioner's other calendar (outside_calendar)
  remove any slot they overlap, regardless of concurrent capacity
- Lead-time filter: slots with start < now + lead_time are removed
- Past slots: slots with start < now are removed
- Window clamp: only slots within [from, to] in business-TZ days
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover — Python 3.9+ stdlib
    ZoneInfo = None  # type: ignore[assignment]

from availability import (
    BusinessAvailability,
    DateOverride,
    TimeRange,
    WEEKDAY_KEYS,
    is_open_default,
)

logger = logging.getLogger("availability_engine")


# Default look-ahead window when caller doesn't specify. 30 days matches
# the customer-facing widget's "next 30 days" UX.
DEFAULT_LOOKAHEAD_DAYS = 30

# Hard cap to prevent abuse / accidental huge queries.
MAX_LOOKAHEAD_DAYS = 90


def resolved_tz_name(av: BusinessAvailability,
                     practitioner_tz: Optional[str]) -> str:
    """The ONE timezone chain (2026-07-10, the 9-to-5-as-UTC bug):
       1. availability.timezone (stamped by the editor on save)
       2. practitioner_profiles.timezone (onboarding)
       3. PLATFORM_DEFAULT_TZ env — the platform backstop: every
          un-stamped config used to fall to UTC, serving a 9am-5pm
          schedule as 5am-1pm Eastern. Set to e.g. America/New_York
          on Railway while the beta is single-region.
       4. UTC (last resort).
    Routers use this for the response's timezone label too — one chain,
    no drift."""
    import os as _os
    return ((av.timezone or practitioner_tz
             or _os.environ.get("PLATFORM_DEFAULT_TZ", "").strip()
             or "UTC").strip() or "UTC")


def _resolve_tz(av: BusinessAvailability, practitioner_tz: Optional[str]) -> Any:
    """resolved_tz_name → ZoneInfo instance (or None when zoneinfo is
    unavailable — callers then treat the times as naive in business-tz
    semantics, which is correct enough for slot math but doesn't
    survive DST)."""
    tz_name = resolved_tz_name(av, practitioner_tz)
    if ZoneInfo is None:
        return None
    try:
        return ZoneInfo(tz_name)
    except Exception:
        logger.warning(f"unknown timezone {tz_name!r}; falling back to UTC")
        try:
            return ZoneInfo("UTC")
        except Exception:
            return None


def _date_iter(start: date, end: date):
    """Yield each date in [start, end] inclusive."""
    d = start
    while d <= end:
        yield d
        d = d + timedelta(days=1)


def _parse_hhmm(hhmm: str) -> time:
    """Parse HH:MM string into a time object. Caller ensures the value
    passed pydantic validation in availability.py."""
    h, m = hhmm.split(":", 1)
    return time(int(h), int(m))


def _hours_for_date(
    av: BusinessAvailability, d: date
) -> List[TimeRange]:
    """Resolve the open hours for a specific date in priority order:
       1. If date is inside any BlockedRange → closed (empty list)
       2. If date matches a DateOverride → use the override's hours
          (which may be empty = closed)
       3. Otherwise → use the weekly schedule for that weekday
       4. Open-default (no config at all) → return None marker, caller
          treats as 24/7

    Returns a list of TimeRange entries. Empty list means closed on
    that date. None means "no config at all — caller decides default"."""
    # 1. Block check
    for blk in av.blocks:
        try:
            bstart = date.fromisoformat(blk.start)
            bend = date.fromisoformat(blk.end)
        except ValueError:
            continue
        if bstart <= d <= bend:
            return []

    # 2. Override check
    date_iso = d.isoformat()
    for ov in av.overrides:
        if ov.date == date_iso:
            return list(ov.hours)

    # 3. Weekly schedule — open-default returns None so caller treats as 24/7
    if is_open_default(av):
        return None  # type: ignore[return-value]

    weekday_key = WEEKDAY_KEYS[d.weekday()]
    return list(getattr(av.weekly, weekday_key))


# ─── Reading bookings out of module_entries ──────────────────────────
#
# module_entries has appointment_at and duration_min_at_booking COLUMNS
# (APPLY-2026-07-23) and no duration_min. Three reads named duration_min
# anyway, so PostgREST answered 400, sb_get_as_service gave None, `or []`
# made that "no bookings", and every slot read as open: the widget showed
# taken times and the double-book guard passed them (2026-10-07, found
# building B11).
#
# And nothing writes those two columns. The widget, Chief and weekly
# series put the time and the booked length in `data`, and reschedule
# moves data.appointment_at (production, 2026-10-07: 0 rows with the
# appointment_at column set; all 12 active bookings carry it in data).
# So a bookings read matches the column OR data, takes the time from
# data (what reschedule moves) else the column, and the length from the
# column else data else DEFAULT_BOOKED_MIN. A booking with no length
# still holds a chair: 0 minutes would block nothing at all.

BOOKING_SELECT = ("appointment_at,duration_min_at_booking,"
                  "booked_at:data->>appointment_at,"
                  "booked_min:data->>duration_min_at_booking")
DEFAULT_BOOKED_MIN = 60


def booking_window_filter(lo: date, hi: date) -> str:
    """PostgREST filter for bookings that start in [lo, hi), by the column
    or by data. Whole days on purpose: data.appointment_at is text and is
    compared as text, and every stored shape starts YYYY-MM-DD (Z, +00:00
    and date-only all seen in production), so a bare date bound sorts
    right whatever offset or precision follows it. Callers pad a day each
    side and do the exact overlap math in Python."""
    a, b = lo.isoformat(), hi.isoformat()
    return (f"or=(and(appointment_at.gte.{a},appointment_at.lt.{b}),"
            f"and(data->>appointment_at.gte.{a},data->>appointment_at.lt.{b}))")


def _minutes(v: Any) -> Optional[int]:
    if v in (None, ""):
        return None
    try:
        n = int(float(v))
    except (TypeError, ValueError, OverflowError):     # OverflowError: "Infinity"
        return None
    return n if n > 0 else None


def booked_rows(rows: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Rows read with BOOKING_SELECT → {appointment_at,
    duration_min_at_booking} dicts that _booking_intervals understands."""
    out: List[Dict[str, Any]] = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        start = r.get("booked_at") or r.get("appointment_at")
        if not start:
            continue
        minutes = (_minutes(r.get("duration_min_at_booking"))
                   or _minutes(r.get("booked_min"))
                   or DEFAULT_BOOKED_MIN)
        out.append({"appointment_at": start, "duration_min_at_booking": minutes})
    return out


# The shapes a stored booking time may take: a date, or a date and time
# (T or a space between, seconds and a fraction optional) with Z, an
# offset (+00, +0000, +00:00) or nothing. The same pattern as
# public.booking_ts (supabase/APPLY-2026-10-08-booking-columns.sql);
# __tests__/booking_time_cases.json holds the cases both must agree on.
_BOOKING_TIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"(?:[T ](?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9](?:\.[0-9]+)?)?"
    r"(?:[Zz]|[+-][0-9]{2}(?::?[0-9]{2})?)?)?")


def booking_instant(value: Any) -> Optional[datetime]:
    """A stored booking time as an aware UTC instant, read the way the
    database's public.booking_ts reads data->>appointment_at into the
    column: Z or an offset is that instant, a time without one is UTC (as
    _booking_intervals reads it), a bare date is its midnight UTC. None
    when there is no time or it is not one of those shapes."""
    if isinstance(value, datetime):
        d = value
    elif isinstance(value, str) and _BOOKING_TIME.fullmatch(value.strip()):
        s = value.strip()
        if s[-1] in "Zz":
            s = s[:-1] + "+00:00"
        try:
            d = datetime.fromisoformat(s)
        except ValueError:
            return None
    else:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def booked_start(row: Any) -> Optional[datetime]:
    """When a row read with BOOKING_SELECT starts, as an aware UTC instant:
    the time in data (what reschedule moves), else the column, the same
    pick booked_rows makes. For reads that need the instant itself (a
    history or a count), not the overlap math."""
    if not isinstance(row, dict):
        return None
    return booking_instant(row.get("booked_at") or row.get("appointment_at"))


def _booking_intervals(
    bookings: List[Dict[str, Any]],
) -> List[tuple]:
    """Project existing bookings into (start_utc, end_utc) tuples for
    overlap math. Reads appointment_at + duration_min_at_booking from
    each row; falls back to 0 minutes if duration missing so we at
    least block the start instant.

    bookings is a list of dicts as returned by Supabase. Tolerant of
    missing/malformed rows."""
    out = []
    for b in bookings or []:
        appt = b.get("appointment_at")
        if not appt:
            continue
        try:
            # Supabase returns either bare ISO (no tz) or with +00:00.
            # Coerce to aware UTC.
            s = appt
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                # Assume the bare timestamp is already UTC (matches
                # storage convention from the existing book-anon path).
                if ZoneInfo is not None:
                    dt = dt.replace(tzinfo=ZoneInfo("UTC"))
        except Exception:
            continue
        dur_min = b.get("duration_min_at_booking") or b.get("duration_min") or 0
        try:
            dur_min = int(dur_min)
        except (TypeError, ValueError):
            dur_min = 0
        end = dt + timedelta(minutes=max(dur_min, 0))
        out.append((dt, end))
    return out


def _busy_intervals(rows: List[Dict[str, Any]]) -> List[tuple]:
    """Outside busy blocks → (start_utc, end_utc). Accepts the rows
    outside_calendar returns ({starts_at, ends_at}) or (start, end)
    tuples. Malformed rows are skipped; a naive time is read as UTC,
    matching _booking_intervals."""
    out = []
    utc = _utc_zone()
    for r in rows or []:
        if isinstance(r, (tuple, list)) and len(r) == 2:
            raw = r
        elif isinstance(r, dict):
            raw = (r.get("starts_at"), r.get("ends_at"))
        else:
            continue
        pair = []
        for v in raw:
            if isinstance(v, datetime):
                dt = v
            else:
                try:
                    s = str(v or "")
                    if s.endswith("Z"):
                        s = s[:-1] + "+00:00"
                    dt = datetime.fromisoformat(s)
                except ValueError:
                    dt = None
            if dt is not None and dt.tzinfo is None and utc is not None:
                dt = dt.replace(tzinfo=utc)
            pair.append(dt)
        if pair[0] is None or pair[1] is None or pair[1] <= pair[0]:
            continue
        out.append((pair[0], pair[1]))
    return out


def _overlaps(a_start, a_end, b_start, b_end) -> bool:
    """Inclusive overlap test: returns True iff the two intervals
    share any time (treating both as half-open [start, end))."""
    return a_start < b_end and b_start < a_end


def _aligned_slot_starts(
    open_ranges: List[TimeRange],
    granularity_min: int,
    tz,
    target_date: date,
    duration_min: int,
) -> List[datetime]:
    """Generate slot start datetimes (timezone-aware in business tz)
    for the open intervals on a single date. Slots step by granularity
    from each range's start. A slot is included only if [start,
    start+duration) fits inside the open range."""
    out: List[datetime] = []
    if duration_min <= 0:
        return out
    for r in open_ranges:
        rstart = _parse_hhmm(r.start)
        rend = _parse_hhmm(r.end)
        if rend <= rstart:
            continue
        # Build aware datetimes for this date + range
        if tz is not None:
            s_dt = datetime.combine(target_date, rstart, tzinfo=tz)
            e_dt = datetime.combine(target_date, rend, tzinfo=tz)
        else:
            s_dt = datetime.combine(target_date, rstart)
            e_dt = datetime.combine(target_date, rend)
        cur = s_dt
        step = timedelta(minutes=granularity_min)
        dur = timedelta(minutes=duration_min)
        while cur + dur <= e_dt:
            out.append(cur)
            cur = cur + step
    return out


def compute_slots(
    *,
    availability: Optional[Any] = None,
    practitioner_tz: Optional[str] = None,
    existing_bookings: Optional[List[Dict[str, Any]]] = None,
    offering_duration_min: int,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    now: Optional[datetime] = None,
    open_default_window: Optional[tuple] = None,
    busy_blocks: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Compute available slots for an offering in a date window.

    Args:
      availability — BusinessAvailability instance OR raw dict OR None
                     (None / open-default → treated as 24/7 bookable
                     per D8-α; engine uses open_default_window for
                     bounded slot output).
      practitioner_tz — IANA tz string fallback when availability has
                        no timezone set (typically from
                        practitioner_profiles.timezone).
      existing_bookings — list of module_entries rows with appointment_at
                          + duration_min_at_booking. Engine subtracts any
                          slot overlapping a booking's [start, end)
                          interval.
      offering_duration_min — duration of the offering being booked,
                              drives slot length.
      from_date / to_date — window in business-tz calendar days
                            (inclusive). Defaults to [today,
                            today+30].
      now — current time (override for testing). Defaults to
            datetime.now(tz=business_tz).
      open_default_window — when availability is open-default, the
                            (start_hour, end_hour) tuple within which
                            to emit slots. Default (0, 24) = full 24h.
      busy_blocks — rows from the practitioner's OTHER calendar
                    (outside_calendar: starts_at / ends_at, aware ISO).
                    Unlike bookings these ignore concurrent capacity:
                    the practitioner is busy elsewhere, so any slot that
                    overlaps one is removed.

    Returns list of dicts:
        [
          {
            "start_utc": "2026-09-14T13:00:00+00:00",
            "start_local": "2026-09-14T09:00:00",
            "duration_min": 30,
          },
          ...
        ]

    Pure function — no DB, no side effects."""
    if offering_duration_min <= 0:
        return []

    # Normalize availability
    if isinstance(availability, dict):
        av = BusinessAvailability.from_settings_dict(availability)
    elif isinstance(availability, BusinessAvailability):
        av = availability
    elif availability is None:
        av = BusinessAvailability()
    else:
        # Unknown shape → open-default
        av = BusinessAvailability()

    tz = _resolve_tz(av, practitioner_tz)

    # Resolve `now` in business tz
    if now is None:
        now = datetime.now(tz=tz) if tz is not None else datetime.utcnow()
    elif now.tzinfo is None and tz is not None:
        now = now.replace(tzinfo=tz)

    # Resolve window
    if from_date is None:
        from_date = now.date() if hasattr(now, "date") else date.today()
    if to_date is None:
        to_date = from_date + timedelta(days=DEFAULT_LOOKAHEAD_DAYS)
    # Hard cap
    if (to_date - from_date).days > MAX_LOOKAHEAD_DAYS:
        to_date = from_date + timedelta(days=MAX_LOOKAHEAD_DAYS)
    if to_date < from_date:
        return []

    # Lead-time threshold
    lead = timedelta(minutes=max(av.lead_time_min, 0))
    earliest = now + lead

    # Booking intervals (already aware UTC)
    booked = _booking_intervals(existing_bookings or [])

    # Outside busy times (2026-09-26): the practitioner's other calendar.
    outside = _busy_intervals(busy_blocks or [])

    # Arrival windows (contractor scheduling): when the business quotes
    # windows, every emitted slot CARRIES the window so the widget can
    # render "Arrives between 9:00 and 12:00" instead of an exact-time
    # promise. The slot math itself is deliberately unchanged — a
    # windowed slot still occupies [start, start+duration) for fit and
    # overlap purposes (see availability.BusinessAvailability's
    # double-book semantics note). Window-start density is the existing
    # slot_granularity_min knob (a contractor wanting 8-11 / 9-12 / 10-1
    # sets granularity 60). No window set → no key emitted, so plain
    # businesses' slot payloads stay byte-identical.
    arrival_window_min = av.arrival_window_min or None

    # Concurrent capacity (multi-chair v1): a slot stays available while
    # the number of OVERLAPPING bookings is below capacity. capacity=1
    # (the default) is exactly the old single-occupancy rule — count>=1
    # ≡ "any overlap" — so plain businesses' slot output is
    # byte-identical. Validation guarantees 1..20; max() is belt-and-
    # braces for a hand-built BusinessAvailability in tests.
    capacity = max(int(av.concurrent_capacity or 1), 1)

    # Open-default window for emission
    open_start_hr, open_end_hr = (open_default_window or (0, 24))
    is_open = is_open_default(av)
    # TimeRange takes HH:MM up to 23:59, so the whole day's end is written
    # 23:59: "24:00" raised, every offering of a business with no hours set
    # came back with no times at all (the widget swallowed the error), from
    # June until the Book a call setup found it (2026-11-29).
    open_end = "23:59" if open_end_hr >= 24 else f"{open_end_hr:02d}:00"
    open_default_ranges = (
        [TimeRange(start=f"{open_start_hr:02d}:00", end=open_end)]
        if is_open
        else None
    )

    out: List[Dict[str, Any]] = []
    for d in _date_iter(from_date, to_date):
        hours = _hours_for_date(av, d)
        if hours is None:
            # Open-default
            hours = open_default_ranges or []
        if not hours:
            continue

        candidates = _aligned_slot_starts(
            hours,
            av.slot_granularity_min,
            tz,
            d,
            offering_duration_min,
        )
        for slot_start in candidates:
            slot_end = slot_start + timedelta(minutes=offering_duration_min)

            # Convert to UTC for comparison + emission
            if tz is not None and slot_start.tzinfo is not None:
                slot_start_utc = slot_start.astimezone(_utc_zone())
                slot_end_utc = slot_end.astimezone(_utc_zone())
            else:
                slot_start_utc = slot_start
                slot_end_utc = slot_end

            # Future-only (relative to now in business tz)
            if slot_start < earliest:
                continue

            # Subtract existing bookings — COUNT overlaps vs capacity
            # (multi-chair v1). The slot dies only when capacity is
            # full; capacity=1 reproduces the old any-overlap rule.
            overlap_count = 0
            for b_start, b_end in booked:
                if _overlaps(slot_start_utc, slot_end_utc, b_start, b_end):
                    overlap_count += 1
                    if overlap_count >= capacity:
                        break
            if overlap_count >= capacity:
                continue

            # Busy on the practitioner's other calendar → never offered,
            # whatever the capacity.
            if any(_overlaps(slot_start_utc, slot_end_utc, o_start, o_end)
                   for o_start, o_end in outside):
                continue

            slot: Dict[str, Any] = {
                "start_utc": slot_start_utc.isoformat(),
                "start_local": slot_start.replace(tzinfo=None).isoformat(),
                "duration_min": offering_duration_min,
            }
            if arrival_window_min:
                slot["arrival_window_min"] = arrival_window_min
            out.append(slot)

    return out


def _utc_zone():
    """Lazy UTC zone — fall back to None if zoneinfo isn't available
    so the engine still produces naive timestamps in that environment."""
    if ZoneInfo is not None:
        try:
            return ZoneInfo("UTC")
        except Exception:
            return None
    return None
