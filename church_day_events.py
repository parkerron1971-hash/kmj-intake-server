"""church_day_events.py — what else is on the church calendar on one day, for the This Sunday read.

Kevin's fourteenth test call (Monday 2026-12-07): "Tell me everything that's going on this Sunday" told him
what December 13's plan was still missing and never said the day is the Church Anniversary, which he had made
in Services & Events. Neither the This Sunday page's read (sunday_summary) nor Chief's read of it
(chief_sunday_hub.this_sunday) looked at Events.

    on_day(church, day, user) -> [item]    the day's other gatherings, events first; [] when there are none

Read where the church calendar reads them (the app's churchCalendar.ts; church_leaders_note's THIS WEEK):

  * Services & Events (the event_roster rooms): each occasion dated that day. One that is the service itself
    (a "service" occasion on the day of a planned service, within two hours of it or with no time on one
    side: the calendar's own rule, church_leaders_note.calendar) is the plan, not news, and stays out. An
    occasion whose room keeps an end day too (a field named end date, ends, until or through) is on every day
    from its date to that one. The stock room keeps one date, so there a weekend is one occasion a day.
  * The groups that meet that day (groups.meet_day on its cycle, skipped dates left out:
    group_gatherings.scheduled and on_cycle): what repeats on the calendar. An occasion has one date; a repeat
    written in its notes is not one the calendar shows, so it isn't one here either.

THE WALL. An invite-only occasion is for the people it was shared with or already on its roster
(events_rsvp_router.visible_to_member) and the owner, whose room it is; anyone else never hears it is there
(church_leaders_note keeps every one out of a note to all the leaders). A church-only (private) occasion is
for the church's own logins, which is everyone who reads This Sunday.

Each item: {"kind": "event" | "service" | "group", "title", "time": "HH:MM" or None, "where",
"with_service": a service that day starts within two hours of it, "first_day", "last_day" (ISO days, only for
an occasion over days), "needs": up to two of its volunteer roles still short ("Greeters, 2 more")}.
A read that fails raises: the summary names the part unavailable and the rest still answers.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional

SAME_GATHERING = timedelta(hours=2)   # a plan and its occasion, as the calendar says (church_leaders_note)
END_FIELD = re.compile(r"^_?(?:end|ends|end[ _-]?(?:date|day|on)|ends[ _-]?on|until|through|thru|last[ _-]?day)$",
                       re.I)
MAX_ITEMS = 6
MAX_NEEDS = 2


def _q(v: Any) -> str:
    from urllib.parse import quote
    return quote(str(v), safe="")


def _plain(v: Any) -> str:
    return " ".join(str(v or "").split())


def _rows(path: str) -> List[Dict[str, Any]]:
    import sb_clients
    rows = sb_clients.sb_get_as_service(path)
    if not isinstance(rows, list):
        raise RuntimeError("the church calendar couldn't be read")
    return rows


def _zone(church: Dict[str, Any]):
    import business_marketing
    return business_marketing.business_tz(church)


def _end_of(data: Dict[str, Any], date_field: str, start: date, tz) -> Optional[date]:
    """The last day of an occasion whose room keeps an end day, when it is after its first."""
    import church_leaders_note as cln
    for k, v in data.items():
        if not isinstance(k, str) or k == date_field or not END_FIELD.match(k.strip()):
            continue
        last, _ = cln._when_of(v, tz)
        if last and last > start:
            return last
    return None


def _services_on(biz: str, day: date, tz) -> List[datetime]:
    """The planned services that day (worship_services; an event date is the volunteers' schedule, not a plan)."""
    import serve_dates
    lo = datetime.combine(day, time(0), tzinfo=tz)
    hi = lo + timedelta(days=1)
    out = []
    for r in _rows(f"/worship_services?business_id=eq.{_q(biz)}&archived_at=is.null&is_template=eq.false"
                   f"{serve_dates.plans_only()}&starts_at=gte.{_q(lo.astimezone(timezone.utc).isoformat())}"
                   f"&starts_at=lt.{_q(hi.astimezone(timezone.utc).isoformat())}"
                   "&select=starts_at&order=starts_at.asc&limit=20"):
        try:
            out.append(datetime.fromisoformat(str(r.get("starts_at")).replace("Z", "+00:00")).astimezone(tz))
        except ValueError:
            continue
    return out


def _near(at: Optional[datetime], services: List[datetime]) -> bool:
    return at is not None and any(abs(s - at) <= SAME_GATHERING for s in services)


class _Asker:
    """Who is asking, worked out only when an invite-only occasion needs it."""

    def __init__(self, church: Dict[str, Any], user: Any):
        self.church, self.user = church, user
        self._me: Optional[str] = None

    def owner(self) -> bool:
        return bool(self.user is not None and str(getattr(self.user, "id", "") or "")
                    and str(getattr(self.user, "id", "")) == str(self.church.get("owner_id") or ""))

    def me(self) -> str:
        if self._me is None:
            import chief_serving_spots
            self._me = chief_serving_spots._my_id(str(self.church["id"]), self.user) if self.user is not None else ""
        return self._me


def _occasions(church: Dict[str, Any], day: date, tz, services: List[datetime], asker: _Asker) -> List[Dict[str, Any]]:
    import church_leaders_note as cln
    import events_rsvp_router as ev
    biz = str(church["id"])
    mods = _rows(f"/custom_modules?business_id=eq.{_q(biz)}&archetype=eq.event_roster&is_active=eq.true"
                 "&select=id,name,archetype_params&limit=50")
    if not mods:
        return []
    fields = {str(m["id"]): ev.resolve_fields(m.get("archetype_params")) for m in mods}
    out: List[Dict[str, Any]] = []
    for chunk in cln._chunks(fields):
        for e in _rows(f"/module_entries?business_id=eq.{_q(biz)}&module_id=in.({','.join(chunk)})"
                       "&status=eq.active&select=id,module_id,data&order=created_at.desc&limit=1000"):
            f = fields.get(str(e.get("module_id")))
            data = e.get("data") if isinstance(e.get("data"), dict) else {}
            if not f:
                continue
            first, at = cln._when_of(data.get(f["date_field"]), tz)
            if not first:
                continue
            last = _end_of(data, f["date_field"], first, tz)
            if not (first == day or (last and first <= day <= last)):
                continue
            if ev.occasion_visibility(data) == "invite" and not (
                    asker.owner() or (asker.me() and ev.visible_to_member(data, asker.me(), f["signups_field"]))):
                continue
            kind = cln._roster_kind(data, first, f["occasion_noun"])
            on_day_at = at if first == day else None
            if kind == "service" and services and (on_day_at is None or _near(on_day_at, services)):
                continue   # the service itself: the plan says it
            signups = ev.read_signups(data, f["signups_field"])
            needs = []
            for role in ev.occasion_roles(data, f["roles"]):
                fill = ev.role_fill(role, signups)
                if not fill["full"]:
                    needs.append(f"{_plain(fill['label'])}, {fill['needed'] - fill['filled']} more")
            item = {"kind": kind, "title": _plain(data.get(f["title_field"])) or "An event",
                    "time": on_day_at.strftime("%H:%M") if on_day_at else None,
                    "where": _plain(data.get(f["location_field"])),
                    "with_service": _near(on_day_at, services), "needs": needs[:MAX_NEEDS]}
            if last:
                item.update(first_day=first.isoformat(), last_day=last.isoformat())
            out.append(item)
    return out


def _groups(church: Dict[str, Any], day: date, services: List[datetime], tz) -> List[Dict[str, Any]]:
    import group_gatherings as gg
    out = []
    for g in _rows(f"/groups?business_id=eq.{_q(church['id'])}&active=eq.true"
                   "&select=id,name,meet_day,meet_time,meet_every,meet_from,meet_nth,meet_skips,location"
                   "&order=name.asc&limit=500"):
        if not gg.scheduled(g) or day.weekday() != int(g["meet_day"]) or not gg.on_cycle(g, day):
            continue
        if day.isoformat() in {str(s)[:10] for s in (g.get("meet_skips") or [])}:
            continue
        at = gg._time(g)
        when = datetime.combine(day, at, tzinfo=tz) if at else None
        out.append({"kind": "group", "title": _plain(g.get("name")) or "A group",
                    "time": at.strftime("%H:%M") if at else None, "where": _plain(g.get("location")),
                    "with_service": _near(when, services), "needs": []})
    return out


def on_day(church: Dict[str, Any], day: Optional[date], user: Any = None) -> List[Dict[str, Any]]:
    """The day's other gatherings: events (and any other service) first, then the groups that meet, each by
    its time. At most MAX_ITEMS."""
    if not day or not church.get("id"):
        return []
    tz = _zone(church)
    services = _services_on(str(church["id"]), day, tz)
    items = _occasions(church, day, tz, services, _Asker(church, user)) + _groups(church, day, services, tz)
    items.sort(key=lambda i: (i["kind"] == "group", i["time"] is None, i["time"] or "", i["title"].lower()))
    return items[:MAX_ITEMS]


def _clock(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    return f"{h % 12 or 12}{f':{m:02d}' if m else ''}{'am' if h < 12 else 'pm'}"


def line(items: List[Dict[str, Any]]) -> str:
    """The items as one line for a read: "Church Anniversary, at 11am, the service's time (still needs Greeters,
    2 more); Youth group, at 6pm"."""
    said = []
    for i in items:
        bits = [i["title"]]
        if i.get("first_day") and i.get("last_day"):
            a, b = date.fromisoformat(i["first_day"]), date.fromisoformat(i["last_day"])
            bits.append(f"{a.strftime('%a %b')} {a.day} to {b.strftime('%a %b')} {b.day}")
        if i.get("time"):
            bits.append(f"at {_clock(i['time'])}" + (", the service's time" if i.get("with_service") else ""))
        text = ", ".join(bits)
        if i.get("needs"):
            text += f" (still needs {'; '.join(i['needs'])})"
        said.append(text)
    return "; ".join(said)
