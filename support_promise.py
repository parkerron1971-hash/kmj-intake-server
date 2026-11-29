"""
support_promise.py: when we promise a first reply, by plan level.

ONE CONFIG. Kevin's decision (2026-11-28): "reply-time promises go by the
church's PLAN LEVEL." Everything that tells a church or a practitioner when
they will hear from us reads this file: the instant "We got this" on a new
ticket (support_heard.py), and the Talk to us confirmation email
(marketing_pages.handle_lead_intake). Change a number here and every one of
those sentences changes with it. Nothing else may hardcode a reply time.

The numbers are a PROPOSAL for Kevin to set (M-10 review, section 4):

  plan                              first reply          blocker
  Large / Established church        4 business hours     2 hours, any day
  Growing / Small church, ChurchSavvy  1 business day    2 hours, any day
  Solutionist / Boss (practitioner) 4 business hours     4 hours, any day
  Professional / Booked             1 business day       4 hours, any day
  Starter / Solo, or no plan yet    2 business days      4 hours, any day
  Not a customer yet (Talk to us)   1 business day       -

Business hours are Monday to Friday, 9 to 5 Eastern. "Any day" for a
blocker (can't sign in, giving down, the app won't load) still means waking
hours, 8 AM to 9 PM Eastern: a blocker at 2 AM is promised for 10 AM.

SUNDAY MORNING (6 AM to 1 PM Eastern), for a church: the promise says
"Monday morning", whatever the plan (Kevin: "Sunday mornings say Monday
morning unless set otherwise"). SUPPORT_SUNDAY_MORNING=plan turns that off,
and the plan's own clock applies on Sunday like any other day. A BLOCKER
is never told Monday morning: urgent problems reach Kevin or his wife any
time, Sundays included (Kevin, 2026-11-28), so it keeps the blocker clock.

Pure: no I/O. promise_for() takes the time the ticket came in.
"""
from __future__ import annotations

import math
import os
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Tuple
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
TZ_WORDS = "Eastern time"

BUSINESS_DAYS = (0, 1, 2, 3, 4)          # Monday..Friday
BUSINESS_START, BUSINESS_END = 9, 17     # 9 AM to 5 PM
BUSINESS_DAY_HOURS = BUSINESS_END - BUSINESS_START
WAKING_START, WAKING_END = 8, 21         # a blocker's clock runs 8 AM to 9 PM
SUNDAY_MORNING = (6, 13)                 # 6 AM to 1 PM, a church's service hours
MONDAY_MORNING_HOUR = 12                 # "Monday morning" means by noon

# plan key -> (first reply in BUSINESS hours, blocker in clock hours).
# A business day is 8 business hours. The keys are feature_gates plan keys;
# None is "no plan yet", "lead" is someone who isn't a customer yet.
REPLY_TIMES: Dict[Optional[str], Tuple[int, Optional[int]]] = {
    "church_large":       (4, 2),
    "church_established": (4, 2),
    "church_growing":     (8, 2),
    "church_small":       (8, 2),
    "cs_both":            (8, 2),
    "cs_planning":        (8, 2),
    "cs_screens":         (8, 2),
    "practice":           (4, 4),        # shown as "Solutionist"
    "boss":               (4, 4),
    "professional":       (8, 4),
    "booked":             (8, 4),
    "starter":            (16, 4),
    "solo":               (16, 4),
    None:                 (16, 4),
    "lead":               (8, None),
}


def sunday_rule() -> str:
    """'monday_morning' (the default) or 'plan'."""
    v = (os.environ.get("SUPPORT_SUNDAY_MORNING") or "").strip().lower()
    return "plan" if v == "plan" else "monday_morning"


def reply_times(plan: Optional[str]) -> Tuple[int, Optional[int]]:
    return REPLY_TIMES.get(plan, REPLY_TIMES[None])


def _local(at: datetime) -> datetime:
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.astimezone(TZ)


def _is_business(t: datetime) -> bool:
    return t.weekday() in BUSINESS_DAYS and BUSINESS_START <= t.hour < BUSINESS_END


def pages_now(at: datetime) -> bool:
    """Whether a ticket below blocker may ring a phone now (Kevin,
    2026-11-29): only a blocker pages at night or on Sundays; a high one,
    billing included, pages during normal hours only. Normal hours are the
    business hours above, the same hours its reply clock runs on."""
    return _is_business(_local(at))


def _next_open(t: datetime) -> datetime:
    """The first business moment at or after t (local)."""
    while True:
        if t.weekday() in BUSINESS_DAYS:
            start = t.replace(hour=BUSINESS_START, minute=0, second=0, microsecond=0)
            end = t.replace(hour=BUSINESS_END, minute=0, second=0, microsecond=0)
            if t < start:
                return start
            if t < end:
                return t
        t = (t + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


def add_business_hours(at: datetime, hours: float) -> datetime:
    """at + N business hours, in local time."""
    t = _next_open(_local(at))
    left = timedelta(hours=hours)
    while left > timedelta(0):
        end = t.replace(hour=BUSINESS_END, minute=0, second=0, microsecond=0)
        room = end - t
        if left <= room:
            return t + left
        left -= room
        t = _next_open(end + timedelta(seconds=1))
    return t


def add_waking_hours(at: datetime, hours: float) -> datetime:
    """at + N clock hours, counting only 8 AM to 9 PM local."""
    t = _local(at)
    left = timedelta(hours=hours)
    while True:
        start = t.replace(hour=WAKING_START, minute=0, second=0, microsecond=0)
        end = t.replace(hour=WAKING_END, minute=0, second=0, microsecond=0)
        if t < start:
            t = start
        elif t >= end:
            t = start + timedelta(days=1)
            continue
        room = end - t
        if left <= room:
            return t + left
        left -= room
        t = start + timedelta(days=1)


def _round_up_half_hour(t: datetime) -> datetime:
    minutes = t.hour * 60 + t.minute + (1 if (t.second or t.microsecond) else 0)
    up = int(math.ceil(minutes / 30.0) * 30)
    base = t.replace(hour=0, minute=0, second=0, microsecond=0)
    return base + timedelta(minutes=up)


def _clock(t: datetime) -> str:
    hour = t.hour % 12 or 12
    ampm = "AM" if t.hour < 12 else "PM"
    if t.hour == 12 and t.minute == 0:
        return "noon"
    return f"{hour} {ampm}" if t.minute == 0 else f"{hour}:{t.minute:02d} {ampm}"


def words_for(due: datetime, now: datetime) -> str:
    """'3 PM today', '10:30 AM tomorrow', '9 AM Monday', '9 AM Monday, Dec 7'."""
    d, n = _local(due), _local(now)
    days = (d.date() - n.date()).days
    when = _clock(d)
    if days <= 0:
        return f"{when} today"
    if days == 1:
        return f"{when} tomorrow"
    if days < 7:
        return f"{when} {d:%A}"
    return f"{when} {d:%A}, {d:%b} {d.day}"


def _sunday_morning(t: datetime) -> bool:
    return t.weekday() == 6 and SUNDAY_MORNING[0] <= t.hour < SUNDAY_MORNING[1]


def promise_for(plan: Optional[str], *, church: bool, blocker: bool,
                at: datetime) -> Tuple[datetime, str]:
    """(when we promise to reply, in UTC, and the words for it).

    The words always finish the sentence "You'll hear from us by ...".
    """
    local = _local(at)
    # A blocker keeps its own clock any day, Sunday morning included (Kevin,
    # 2026-11-28: urgent problems reach Kevin or his wife any time).
    if (church and not blocker and _sunday_morning(local)
            and sunday_rule() == "monday_morning"):
        monday = (local + timedelta(days=1)).replace(
            hour=MONDAY_MORNING_HOUR, minute=0, second=0, microsecond=0)
        return monday.astimezone(timezone.utc), "Monday morning"
    first, blocker_hours = reply_times(plan)
    if blocker and blocker_hours:
        due = add_waking_hours(local, blocker_hours)
    else:
        due = add_business_hours(local, first)
    due = _round_up_half_hour(due)
    return due.astimezone(timezone.utc), f"{words_for(due, local)} ({TZ_WORDS})"


def sentence(words: str) -> str:
    return f"We got this. You'll hear from us by {words}."


def table_for_display() -> list:
    """The table as Mission Control shows it, so Kevin can read what is
    being promised without opening this file."""
    from billing_limits import PLAN_DISPLAY
    names = {**PLAN_DISPLAY, "cs_both": "ChurchSavvy", "cs_planning": "ChurchSavvy Planning",
             "cs_screens": "ChurchSavvy Screens", None: "No plan yet",
             "lead": "Not a customer yet (Talk to us)"}

    def bh(h: int) -> str:
        if h % BUSINESS_DAY_HOURS == 0:
            d = h // BUSINESS_DAY_HOURS
            return f"{d} business day" + ("" if d == 1 else "s")
        return f"{h} business hours"

    return [{"plan": k, "label": names.get(k, str(k)), "first_reply": bh(v[0]),
             "blocker": (f"{v[1]} hours, any day" if v[1] else None)}
            for k, v in REPLY_TIMES.items()]
