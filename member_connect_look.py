"""member_connect_look.py — Connect and Find a group, redesigned.

Kevin, 2026-12-09: "upgrade the look of the layout of things in the connect
tab. it look generic ... put your foot in the design ... keep it clean but put
a better approach into this look. do the same for the group layout part in
the app where people look to find groups to join."

What was generic: eight sections in one pattern (a heading, a link, a bordered
list), every group the same mint square with its initials, and a group finder
of identical cards in a sideways rail with Leave this group beside each of
the member's own. This keeps Look 5.1's type, tokens and church colour, and
changes the structure:

CONNECT (/my/connect)
  1. This week: one list, by day, of what is on for this member in the next
     seven days: the church's events (I'm coming), their groups' gatherings
     (the chat's unread count), their serving dates (I'll be there, You're
     on), their next class lesson. A strip of the seven days on top shows
     which have something, each a jump to its day. Later: the next few
     beyond the week. Every one of the member's own shows, and the church's
     next WEEK_CHURCH events; All events has the rest.
  2. Your groups: a shelf of crests (below), when each meets next, its
     unread count; Find a group at the end.
  3. Prayer: this week's requests from their groups, by first name and
     group; Pray for them, Ask for prayer.
  4. Groups to join: compact rows with Join or Ask to join; See all.
  5. Next steps: the class in progress and the next one to join, the
     "I'm new here" card, more asks to serve, baptism, a visit. Then More.

  This week keeps WEEK_SHOWN rows in view (Kevin, 2026-12-09: "make sure
  that the date list doesn't get too long"), the rest behind Show N more;
  an event with a flyer shows it tiny to the right of its time.

COMING UP (/my/events)
  The same days going down, month by month, under a strip of the days with
  something on; each event with its time and its line in the margin, its
  flyer at three quarters of the old card's size, what and where, its Share, the same
  answers as today's card, then Add to calendar and Sign up to serve.
  A tap on the flyer, or on Add to calendar, opens one sheet: the flyer
  large (when there is one), the day and time, Add to calendar (the
  calendar file, GET /my/events/<id>.ics, only for an event this person
  can see) and Google Calendar (first on Android). An event keeps no end
  time, so the calendar's copy runs an hour, or the whole day.

FIND A GROUP (/my/groups)
  Find your people: search, kind chips, "When are you free?" day buttons
  (the page's own script; without it every group shows and the filters stay
  hidden), the member's groups as a shelf, then every group open to join as
  a full card: its crest, what it is, when, where, how many and who leads,
  Join or Ask to join. Leave this group is on each group's page (its More
  menu), not on the list. Nothing fits: "Tell the office you'd like a group"
  (POST /my/groups/interest, the page's own form).

THE CREST. A group with no photo of its own gets a cover in its kind's
colour (small group teal, serving team violet, class gold, ministry coral,
anything else the church's colour, as are the church's own events), a pattern for its kind, and its initial
large in the serif, running off the edge. The church's own photo for the
group still wins (member_app_photos.choose). Same colour, same kind: the
chips use it too.

THE SWITCH. CONNECT_LOOK = off | preview | owner | on, on when unset or blank
(every church since 2026-12-09, Kevin: "yes push to everyone"; preview,
the platform owner alone, earlier that day). preview, owner or off rolls it
back, set on both services:
  preview .. only the platform owner, at a church they own: their "Preview
             as a member" session or their own member sign-in there
             (member_lumen's own rule, member_lumen.is_platform_owner).
  owner .... every member at the platform owner's own church.
  on ....... every church.
Only where the new look itself is on (member_lumen.page()). Decided once per
page (decide, from member_portal.serve) with no read for anyone but the
platform owner under preview and every page under owner (member_asks keeps
the church's owner ten minutes).

Reads: none of its own. Connect draws from member_portal_lumen.connect_data;
the finder from member_portal_church.groups_for, which now hands each group
open to join its regular time too (read with the group already).

CSS joins /my/lumen.<hash>.css (member_lumen_ui.templates), every rule under
.lm and this file's cx- / gf- classes, tokens only: Light, Dark and Same as
my phone all draw it. Movement only with reduced motion off.
"""
from __future__ import annotations

import asyncio
import contextvars
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from html import escape
from string import Template
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

MODES = ("off", "preview", "owner", "on")
CURRENT: contextvars.ContextVar[bool] = contextvars.ContextVar("member_connect_look", default=False)

WEEK_DAYS = 7           # This week: today and the six days after
WEEK_CHURCH = 3         # the church's events in This week (the member's own always show)
LATER_MAX = 3           # Later: the next few beyond the week
WEEK_SHOWN = 5          # rows in view on Connect; the rest behind "Show N more" (Kevin: not too long)
FIND_SHOWN = 2          # Groups to join on Connect, for someone in a group
FIND_ALONE = 4          # ...and for someone in none
PRAYER_SHOWN = 2

# A group's kind (member_portal_church.GROUP_KINDS' words) -> its colour
# family and its pattern: the crest, the finder's chips and This week's mark.
KINDS = {
    "Small group": ("teal", "rings"),
    "Serving team": ("violet", "rays"),
    "Class": ("gold", "lines"),
    "Ministry": ("coral", "waves"),
}
OTHER = ("acc", "arches")
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
# A weekday in a group's own words: the name or its short form, plural or not
# ("Tuesdays", "Thurs", "Sat."), never a word that only starts like one ("months").
_DAY_SHORT = {"mon", "tue", "tues", "wed", "weds", "thu", "thur", "thurs", "fri", "sat", "sun"}
_DAY_FULL = {d.lower() for d in DAY_NAMES}


# ─── the switch ──────────────────────────────────────────────────────

def mode() -> str:
    m = (os.environ.get("CONNECT_LOOK") or "on").strip().lower() or "on"
    return m if m in MODES else "off"


def visible(ctx: Optional[Dict[str, Any]]) -> bool:
    """ctx = {"business": the church's row, "session": the member session}."""
    import member_lumen as ml
    m = mode()
    if m == "off":
        return False
    if m == "on":
        return True
    biz = dict((ctx or {}).get("business") or {})
    session = (ctx or {}).get("session")
    if not biz.get("id"):
        return False
    if m == "owner":
        return ml._platform_church(biz["id"])
    if not session or session.get("unavailable") or not session.get("me"):
        return False
    if session.get("preview") or ml.is_platform_owner(session):
        return ml._platform_church(biz["id"])
    return False


def _needs_lookup(ctx: Optional[Dict[str, Any]]) -> bool:
    import member_lumen as ml
    m = mode()
    if m in ("off", "on"):
        return False
    if m == "owner":
        return True
    session = (ctx or {}).get("session")
    return bool(session and (session.get("preview") or ml.is_platform_owner(session)))


async def decide(ctx: Optional[Dict[str, Any]]) -> bool:
    """visible(), kept for the page being drawn (here())."""
    yes = (await asyncio.to_thread(visible, ctx)) if _needs_lookup(ctx) else visible(ctx)
    CURRENT.set(bool(yes))
    return bool(yes)


def here() -> bool:
    """The page being drawn wears the redesign: the switch said yes for this
    page, and the page wears the new look in Church (member_lumen.page)."""
    import member_lumen as ml
    return bool(CURRENT.get()) and ml.page()


# ─── small pieces ────────────────────────────────────────────────────

def _e(s: Any) -> str:
    return escape(str(s if s is not None else ""), quote=True)


def ic(name: str, size: int = 18) -> str:
    import member_lumen_connect as lc
    return lc.ic(name, size)


def kind_of(g: Dict[str, Any]) -> Tuple[str, str]:
    """(colour family, pattern) for a group's kind."""
    return KINDS.get(str(g.get("kind") or ""), OTHER)


def kind_key(g: Dict[str, Any]) -> str:
    """The kind as the finder's filter knows it ('small-group'…)."""
    return re.sub(r"[^a-z]+", "-", str(g.get("kind") or "Group").lower()).strip("-") or "group"


def _mono(name: Any) -> str:
    """The crest's letter: the first letter of the name, past a leading
    The / A / An."""
    words = [w for w in re.findall(r"[^\W_]+", str(name or ""))]
    while len(words) > 1 and words[0].lower() in ("the", "a", "an"):
        words = words[1:]
    return (words[0][0] if words else "G").upper()


_PATTERNS = {
    # people around a table: rings from one corner
    "rings": "".join(f'<circle cx="138" cy="18" r="{r}"/>' for r in (14, 30, 46, 62, 78, 94, 110)),
    # sent out: rays from the foot
    "rays": "".join(f'<path d="M150 132 L{x} -8"/>' for x in (-40, -6, 28, 62, 96, 130, 164)),
    # a notebook's ruled page and its margin
    "lines": "".join(f'<path d="M0 {y}H160"/>' for y in range(14, 120, 13)) + '<path d="M118 0V120"/>',
    # a river: waves
    "waves": "".join(f'<path d="M-10 {y}q20 -12 40 0t40 0t40 0t40 0t40 0"/>' for y in range(10, 130, 15)),
    # anything else: a sanctuary's nested arches
    "arches": "".join(f'<path d="M{80 - w} 132V{132 - 2 * w}a{w} {w} 0 0 1 {2 * w} 0V132"/>' for w in (14, 28, 42, 56, 70, 84)),
}


def crest(biz: Dict[str, Any], g: Dict[str, Any], pool: List[str], used: set, cls: str = "",
          *, eager: bool = False) -> str:
    """A group's cover: the church's own photo for it (or one named for it),
    else its kind's colour, pattern and initial. Decorative: the card around
    it carries the name."""
    import member_app_photos as photos
    import member_app_ui as ui
    pic, look = photos.choose(biz, "group:" + str(g.get("id")), pool or [], title=g.get("name") or "", used=used)
    fam, pat = kind_of(g)
    if pic:
        return f'<span class="cx-crest cx-k-{fam} has-ph {cls}" aria-hidden="true">{ui.photo(pic, look=look, eager=eager)}</span>'
    return (f'<span class="cx-crest cx-k-{fam} {cls}" aria-hidden="true">'
            f'<svg class="cx-pat" viewBox="0 0 160 120" preserveAspectRatio="xMidYMid slice" fill="none" '
            f'stroke="currentColor" stroke-width="1.1" focusable="false">{_PATTERNS[pat]}</svg>'
            f'<b>{_e(_mono(g.get("name")))}</b></span>')


def _badge(n: int) -> str:
    return f'<span class="cx-badge" aria-label="{n} new">{n if n < 100 else "99+"}</span>' if n > 0 else ""


def _sample(item: Dict[str, Any]) -> str:
    import member_app_samples as samples
    import member_app_ui as ui
    return ui.sample_tag() if samples.is_sample(item) else ""


def _clock(dt: datetime) -> Tuple[str, str]:
    """('7:30', 'PM')."""
    hour = dt.hour % 12 or 12
    return f"{hour}:{dt.minute:02d}", ("AM" if dt.hour < 12 else "PM")


def _hm(v: Any) -> Optional[time]:
    """A stored time of day: "19:00", "09:45:00", "9:45"."""
    try:
        h, m = (int(x) for x in str(v or "").split(":")[:2])
        return time(h, m)
    except (TypeError, ValueError):
        return None


def _day_label(d: date, today: date) -> str:
    days = (d - today).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Tomorrow"
    return DAY_NAMES[d.weekday()]


def _short(d: date) -> str:
    return f"{d.strftime('%b')} {d.day}"


def group_days(g: Dict[str, Any]) -> List[int]:
    """The weekdays a group meets (0 = Monday): its regular day, else the
    days its own words name ("Tuesdays 7 pm", "Second Saturdays")."""
    import group_gatherings as gg
    sched = g.get("sched") or {}
    if gg.scheduled(sched):
        return [int(sched["meet_day"]) % 7]
    found = []
    for w in re.findall(r"[a-z]+", str(g.get("meets") or "").lower()):
        if w not in _DAY_SHORT | _DAY_FULL and w.endswith("s"):
            w = w[:-1]                              # Tuesdays, Thurs
        if w in _DAY_SHORT | _DAY_FULL:
            n = ("mon", "tue", "wed", "thu", "fri", "sat", "sun").index(w[:3])
            if n not in found:
                found.append(n)
    return found


def when_regular(g: Dict[str, Any]) -> str:
    """How the group says when it meets: "Tuesdays at 7 PM", else its words."""
    import member_lumen_connect as lc
    sched = g.get("sched") or {}
    return (lc.regular(sched) if sched else "") or str(g.get("meets") or "")


# ─── This week ───────────────────────────────────────────────────────

def _local(at: Any, tz) -> Optional[datetime]:
    if isinstance(at, datetime):
        return at.astimezone(tz) if at.tzinfo else at.replace(tzinfo=tz)
    if isinstance(at, str) and at:
        try:
            d = datetime.fromisoformat(at.replace("Z", "+00:00"))
        except ValueError:
            return None
        return d.astimezone(tz) if d.tzinfo else d.replace(tzinfo=tz)
    return None


def agenda(data: Dict[str, Any], now: datetime) -> List[Dict[str, Any]]:
    """Everything dated for this member from now on, soonest first:
    {day, at (datetime or None), fam, kind, own, ...}. The member's own (their
    groups, serving, class, an event they answered) are own=True."""
    import member_lumen_connect as lc
    today = now.date()
    out: List[Dict[str, Any]] = []
    for o in data.get("occasions") or []:
        try:
            d = date.fromisoformat(str(o.get("date"))[:10])
        except ValueError:
            continue
        if d < today:
            continue
        t = _hm(o.get("time"))
        at = datetime.combine(d, t, tzinfo=now.tzinfo) if t else None
        mine = o.get("mine") or {}
        signed = ((o.get("signup") or {}).get("mine") or {}).get("status") in ("paid", "confirmed", "waiting")
        out.append({"day": d, "at": at, "fam": "acc", "kind": "event", "o": o,     # the church's own: its colour
                    "own": mine.get("status") == "yes" or signed})
    for g in (data.get("groups") or {}).get("mine") or []:
        if g.get("live"):
            out.append({"day": today, "at": now, "fam": kind_of(g)[0], "kind": "group", "g": g, "own": True, "live": True})
            continue
        start = lc.next_start(g, now)
        if start:
            out.append({"day": start.date(), "at": start, "fam": kind_of(g)[0], "kind": "group", "g": g, "own": True})
    serving = data.get("serving") or {}
    asks = {str(c.get("id")) for c in serving.get("asks") or []}
    for c in (serving.get("asks") or []) + (serving.get("coming") or []):
        at = _local((c.get("service") or {}).get("at"), now.tzinfo)
        call = _hm(c.get("call_time")) if at else None
        if call:
            at = datetime.combine(at.date(), call, tzinfo=at.tzinfo)     # when they're asked to be there
        if at and at.date() >= today:
            out.append({"day": at.date(), "at": at, "fam": "violet", "kind": "serve", "c": c, "own": True,
                        "ask": str(c.get("id")) in asks})
    classes = data.get("classes") or {}
    for c in [c for c in classes.get("mine") or [] if c.get("status") != "completed"][:1]:
        at = _local((c.get("next") or {}).get("starts_at"), now.tzinfo)
        if at and at.date() >= today:
            out.append({"day": at.date(), "at": at, "fam": "gold", "kind": "class", "c": c, "own": True})
    out.sort(key=lambda r: (r["day"], r["at"].timetz().replace(tzinfo=None) if r["at"] else time(23, 59), not r["own"]))
    return out


def _split(items: List[Dict[str, Any]], today: date) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(this week, later). This week keeps every one of the member's own and
    adds the church's next WEEK_CHURCH events; a weekly event shows once.
    Later: the next LATER_MAX beyond the week, one per title."""
    end = today + timedelta(days=WEEK_DAYS)
    week = [r for r in items if r["day"] < end]
    own = [r for r in week if r["own"]]
    seen: set = set()
    church = []
    for r in week:
        if r["own"]:
            continue
        key = " ".join(str(r["o"].get("title") or "").split()).casefold()
        if key in seen:
            continue
        seen.add(key)
        church.append(r)
    keep = own + church[:WEEK_CHURCH]
    shown = [r for r in week if any(r is k for k in keep)]
    later, titles = [], {" ".join(str(r["o"].get("title") or "").split()).casefold() for r in shown if r["kind"] == "event"}
    kinds_later: set = set()
    for r in items:
        if r["day"] < end or len(later) >= LATER_MAX:
            continue
        if r["kind"] == "event":
            key = " ".join(str(r["o"].get("title") or "").split()).casefold()
            if key in titles:
                continue
            titles.add(key)
        elif r["kind"] in kinds_later:
            continue                       # one serving date, one lesson, one gathering per group kind
        else:
            kinds_later.add(r["kind"])
        later.append(r)
    return shown, later


def _row_parts(r: Dict[str, Any], unread: Dict[str, int]) -> Tuple[str, str, str, str]:
    """(href, title html, line, action html) for one row of This week."""
    import member_lumen_connect as lc
    if r["kind"] == "event":
        o = r["o"]
        eid = _e(o.get("entry_id"))
        href, hid = f"/my/events#mp-occ-{eid}", f"cx-ev-{eid}"
        line = str(o.get("location") or "")
        if (o.get("mine") or {}).get("status") == "no":
            line = " · ".join(x for x in (line, "You said you can't make it") if x)
        title = f'<b id="{hid}">{_e(o.get("title") or "An event")}{_sample(o)}</b>'
        return href, title, line, lc._event_act(o, href, hid)
    if r["kind"] == "group":
        g = r["g"]
        gid = str(g["id"])
        n = int(unread.get(gid.lower()) or 0)
        bits = [g.get("location") or ""]
        if g.get("role") == "leader":
            bits.insert(0, "You lead")
        if r.get("live"):
            href = f"/my/groups/live/{_e(g['live']['id'])}"
            act = f'<a class="lm-cpill sm pri" href="{href}">{ic("video", 15)}Join</a>'
            return href, f'<b>{_e(g.get("name"))}{_sample(g)}</b>', "Meeting now", act
        act = (f'<a class="cx-new" href="/my/groups/{_e(gid)}/chat" aria-label="{n} new in the chat">{n if n < 100 else "99+"}</a>'
               if n else "")
        return f"/my/groups/{_e(gid)}", f'<b>{_e(g.get("name"))}{_sample(g)}</b>', " · ".join(b for b in bits if b), act
    if r["kind"] == "serve":
        c = r["c"]
        cid = _e(c.get("id"))
        names = [str(n).split(" ")[0] for n in (c.get("with") or []) if n]
        place = str(c.get("place") or "")
        line = f"{place} with {lc._and(names)}" if names and place else place
        team = str(c.get("team") or "Serving")
        if r.get("ask"):
            line = " · ".join(x for x in (f'{c.get("asked_by") or "Your team"} asked you', place) if x)
            act = (f'<form method="post" action="/my/serving/answer"><input type="hidden" name="id" value="{cid}">'
                   f'<input type="hidden" name="ans" value="yes"><button class="lm-cpill sm pri" type="submit">I\'ll be there</button></form>')
            return f"/my/serving/{cid}", f"<b>{_e(team)}</b>", line, act
        if c.get("swap_name"):
            line = f'{str(c["swap_name"]).split(" ")[0]} was asked to cover'
            return "/my/serving", f"<b>{_e(team)}</b>", line, ""
        act = f'<a class="lm-cpill sm on" href="/my/serving?sub={cid}#sv-{cid}">{ic("check", 15)}You\'re on</a>'
        return "/my/serving", f"<b>{_e(team)}</b>", line, act
    c = r["c"]
    total, done = int(c.get("total") or 0), int(c.get("done") or 0)
    nxt = c.get("next") or {}
    line = " · ".join(x for x in (f"Lesson {done + 1} of {total}" if total and done < total else "",
                                  nxt.get("lesson") or "") if x)
    return "/my/classes", f'<b>{_e(c.get("program") or c.get("title") or "Your class")}</b>', line, ""


def _when_cell(r: Dict[str, Any]) -> str:
    if r.get("live"):
        return '<span class="cx-time is-live"><b>Now</b></span>'
    if not r["at"]:
        return '<span class="cx-time"><b>All</b><small>day</small></span>'
    hm, ap = _clock(r["at"])
    return f'<span class="cx-time"><b>{hm}</b><small>{ap}</small></span>'


def flyer_thumb(o: Dict[str, Any], href: str, cls: str = "cx-fly") -> str:
    """An event's flyer, tiny, to the right of its time (Kevin, 2026-12-09):
    the thumb the church gave it (event_volunteers.flyer_of, only for an
    event this member may see), and a way to the event. '' without one."""
    f = o.get("flyer")
    if not isinstance(f, dict) or not f.get("thumb"):
        return ""
    return (f'<a class="{cls}" href="{href}" tabindex="-1" aria-hidden="true">'
            f'<img src="{_e(f["thumb"])}" alt="" loading="lazy" decoding="async"></a>')


def _week_row(r: Dict[str, Any], unread: Dict[str, int]) -> str:
    href, title, line, act = _row_parts(r, unread)
    what = {"event": "Event", "group": "Your group", "serve": "Serving", "class": "Class"}[r["kind"]]
    fly = flyer_thumb(r["o"], href) if r["kind"] == "event" else ""
    return (f'<div class="cx-it cx-k-{r["fam"]}">{_when_cell(r)}{fly}<a class="cx-itl" href="{href}">{title}'
            f'<span>{_e(what)}{f" · {_e(line)}" if line else ""}</span></a>{act}</div>')


def _later_row(r: Dict[str, Any], unread: Dict[str, int]) -> str:
    import member_lumen_connect as lc
    href, title, line, act = _row_parts(r, unread)
    when = r["day"].strftime("%A")
    if r["at"]:
        hm, ap = _clock(r["at"])
        when += f" at {hm.removesuffix(':00')} {ap}"
    sub = " · ".join(x for x in (when, line) if x)
    fly = flyer_thumb(r["o"], href) if r["kind"] == "event" else ""
    return (f'<div class="cx-it cx-later cx-k-{r["fam"]}">{lc._leaf(r["day"])}{fly}<a class="cx-itl" href="{href}">{title}'
            f'<span>{_e(sub)}</span></a>{act}</div>')


def week(data: Dict[str, Any], now: datetime) -> str:
    """This week: the seven-day strip, the days that have something, Later.
    In view: whole days up to WEEK_SHOWN rows (the first day always), and
    Later when it still fits; the rest behind "Show N more" (a <details>,
    so it opens without the script too). A tap on a day behind it opens it."""
    import member_lumen_ui as lm
    today = now.date()
    items = agenda(data, now)
    shown, later = _split(items, today)
    if not shown and not later:
        return ""
    unread = data.get("unread") or {}
    by_day: Dict[date, List[Dict[str, Any]]] = {}
    for r in shown:
        by_day.setdefault(r["day"], []).append(r)
    cells = []
    for i in range(WEEK_DAYS):
        d = today + timedelta(days=i)
        fams = []
        for r in by_day.get(d, []):
            if r["fam"] not in fams:
                fams.append(r["fam"])
        dots = "".join(f'<i class="cx-k-{f}"></i>' for f in fams[:3])
        label = f"{_day_label(d, today)}, {_short(d)}"
        inner = (f'<small>{"Today" if i == 0 else d.strftime("%a")}</small><b>{d.day}</b>'
                 f'<span class="cx-dots" aria-hidden="true">{dots}</span>')
        cls = "cx-sd" + (" is-today" if i == 0 else "") + (" has" if fams else "")
        if fams:
            n = len(by_day[d])
            cells.append(f'<a class="{cls}" href="#cx-d-{d.isoformat()}" aria-label="{_e(label)}: '
                         f'{n} thing{"" if n == 1 else "s"}">{inner}</a>')
        else:
            cells.append(f'<span class="{cls}" aria-label="{_e(label)}: nothing on">{inner}</span>')
    vis, hid, n = [], [], 0
    for d in sorted(by_day):
        k = len(by_day[d])
        if not vis or (not hid and n + k <= WEEK_SHOWN):
            vis.append(d)
            n += k
        else:
            hid.append(d)
    later_in_view = bool(later) and not hid and n + len(later) <= WEEK_SHOWN + 1

    def day_html(d: date) -> str:
        rows = "".join(_week_row(r, unread) for r in by_day[d])
        return (f'<div class="cx-day" id="cx-d-{d.isoformat()}"><h3 class="cx-dh">{_e(_day_label(d, today))}'
                f'<small>{_e(_short(d))}</small></h3>{rows}</div>')
    days = [day_html(d) for d in vis]
    if not days:
        days.append('<p class="cx-quiet">Nothing on your calendar this week.</p>')
    later_html = ""
    if later:
        later_html = (f'<div class="cx-day"><h3 class="cx-dh">Later</h3>'
                      f'{"".join(_later_row(r, unread) for r in later)}</div>')
    more, script = "", ""
    if hid or (later and not later_in_view):
        m = sum(len(by_day[d]) for d in hid) + (0 if later_in_view else len(later))
        inner = "".join(day_html(d) for d in hid) + ("" if later_in_view else later_html)
        more = (f'<details class="cx-wkmore" id="cx-wkmore"><summary><span class="cx-mo">Show {m} more</span>'
                f'<span class="cx-le">Show less</span>{ic("chevron", 16)}</summary>{inner}</details>')
        script = WEEK_JS
    return (f'<section class="cx-week" aria-labelledby="cx-week-h">'
            f'{lm.section("This week", "/my/events", "All events", hid="cx-week-h")}'
            f'<nav class="cx-strip" aria-label="Days this week">{"".join(cells)}</nav>'
            f'{"".join(days)}{later_html if later_in_view else ""}{more}</section>{script}')


# A tap on a day whose rows are behind "Show N more" opens it first, so the
# jump lands (a closed <details> hides its days).
WEEK_JS = """<script>(function(){var w=document.getElementById('cx-wkmore');if(!w)return;
[].forEach.call(document.querySelectorAll('.cx-strip a.cx-sd'),function(a){a.addEventListener('click',function(){
var t=document.getElementById(a.getAttribute('href').slice(1));if(t&&w.contains(t))w.open=true;});});})();</script>"""


# ─── Your groups: the shelf ──────────────────────────────────────────

def _order_mine(mine: List[Dict[str, Any]], now: datetime) -> List[Dict[str, Any]]:
    import member_lumen_connect as lc
    far = now.replace(year=now.year + 5)
    return sorted(mine, key=lambda g: (not g.get("live"), lc.next_start(g, now) or far, str(g.get("name") or "").lower()))


def shelf(biz: Dict[str, Any], mine: List[Dict[str, Any]], unread: Dict[str, int], pool: List[str], used: set,
          now: datetime, *, title: str = "Your groups", find: bool = True, hid: str = "cx-grp-h",
          link: Tuple[str, str] = ("/my/groups", "All groups")) -> str:
    """The member's groups, each a crest with when it meets next and its
    unread count; Find a group at the end."""
    import member_lumen_connect as lc
    import member_lumen_ui as lm
    if not mine:
        return ""
    cards = []
    for g in _order_mine(mine, now):
        gid = str(g["id"])
        n = int(unread.get(gid.lower()) or 0)
        if g.get("live"):
            href, when = f"/my/groups/live/{_e(g['live']['id'])}", "Meeting now"
        else:
            href, when = f"/my/groups/{_e(gid)}", (lc.next_text(biz, g, now) or when_regular(g) or g.get("kind") or "")
        lead = '<span class="cx-lead">You lead</span>' if g.get("role") == "leader" else ""
        live = '<span class="cx-livedot">Live</span>' if g.get("live") else ""
        cards.append(f'<a class="cx-gc" href="{href}"><span class="cx-gcart">{crest(biz, g, pool, used)}{_badge(n)}{live}</span>'
                     f'<span class="cx-gcn">{_e(g.get("name"))}{_sample(g)}</span>'
                     f'<span class="cx-gcw">{_e(when)}</span>{lead}</a>')
    if find:
        cards.append(f'<a class="cx-gc cx-gfind" href="/my/groups"><span class="cx-gcart"><span class="cx-plus">{ic("plus", 22)}</span></span>'
                     f'<span class="cx-gcn">Find a group</span><span class="cx-gcw">See what\'s open</span></a>')
    return (f'<section aria-labelledby="{hid}">{lm.section(title, link[0], link[1], hid=hid)}'
            f'<div class="cx-shelf">{"".join(cards)}</div></section>')


# ─── Prayer ──────────────────────────────────────────────────────────

def prayer(items: Optional[List[Dict[str, Any]]], me_id: str, groups: List[Dict[str, Any]]) -> str:
    """This week's requests from the member's groups (never their own), by
    first name and group; Pray for them, Ask for prayer. None: the private
    ask."""
    import member_lumen_connect as lc
    import member_lumen_ui as lm
    names = {str(g["id"]): g.get("name") or "" for g in groups or []}
    shown = [p for p in (items or []) if str(p.get("contact_id") or "") != str(me_id)]
    if not shown:
        return (f'<section aria-labelledby="cx-pray-h">{lm.section("Prayer", hid="cx-pray-h")}'
                f'<div class="cx-pray is-ask"><p class="cx-pq">How can we pray for you?</p>'
                f'<p class="cx-pn">It goes privately to the pastors.</p>'
                f'<a class="lm-cpill sm pri" href="/my/prayer">{ic("pray", 15)}Ask for prayer</a></div></section>')
    wall = f"/my/groups/{_e(shown[0]['group_id'])}/prayer"
    rows = []
    for p in shown[:PRAYER_SHOWN]:
        first = str(p.get("first") or "Someone")
        rows.append(f'<div class="cx-pr"><span class="cx-pav" aria-hidden="true">{_e(first[:1].upper())}</span>'
                    f'<span class="cx-prt"><b>{_e(first)}<small>{_e(names.get(str(p.get("group_id")), ""))}</small></b>'
                    f'<span>{_e(lc._clip(p.get("body"), 110))}</span></span></div>')
    more = len(shown) - min(len(shown), PRAYER_SHOWN)
    note = f'<p class="cx-pn">and {more} more this week</p>' if more > 0 else ""
    return (f'<section aria-labelledby="cx-pray-h">{lm.section("Pray for your people", wall, "Prayer wall", hid="cx-pray-h")}'
            f'<div class="cx-pray">{"".join(rows)}{note}<div class="lm-cpills">'
            f'<a class="lm-cpill pri" href="{wall}">{ic("pray", 15)}Pray for them</a>'
            f'<a class="lm-cpill" href="/my/prayer">Ask for prayer</a></div></div></section>')


# ─── joining ─────────────────────────────────────────────────────────

def join_button(g: Dict[str, Any], hid: str, cls: str = "sm") -> str:
    """Join (in right away), Ask to join (a leader says yes), or Asked: the
    groups' own join, POST /my/groups/ask."""
    gid = _e(g["id"])
    if g.get("asked"):
        return f'<a class="lm-cpill {cls} on" href="/my/groups/{gid}">{ic("check", 15)}Asked</a>'
    label = "Join" if g.get("mode") == "open" else "Ask to join"
    return (f'<form method="post" action="/my/groups/ask"><input type="hidden" name="group_id" value="{gid}">'
            f'<button class="lm-cpill {cls}{" pri" if g.get("mode") == "open" else ""}" type="submit" '
            f'aria-describedby="{hid}">{label}</button></form>')


def to_join(biz: Dict[str, Any], open_: List[Dict[str, Any]], pool: List[str], used: set, *, alone: bool) -> str:
    """Groups to join on Connect: compact rows, See all."""
    import member_lumen_ui as lm
    shown = open_[:FIND_ALONE if alone else FIND_SHOWN]
    if not shown:
        return ""
    rows = []
    for g in shown:
        gid = _e(g["id"])
        hid = f"cx-j-{gid}"
        n = int(g.get("count") or 0)
        line = " · ".join(x for x in (when_regular(g) or g.get("kind") or "", f"{n} {'person' if n == 1 else 'people'}" if n else "") if x)
        rows.append(f'<div class="cx-jr"><a class="cx-jl" href="/my/groups/{gid}">{crest(biz, g, pool, used, "sm")}'
                    f'<span class="lm-wt"><b id="{hid}">{_e(g.get("name"))}{_sample(g)}</b><span>{_e(line)}</span></span></a>'
                    f'{join_button(g, hid)}</div>')
    title = "Find your people" if alone else "Groups to join"
    label = f"See all {len(open_)}" if len(open_) > len(shown) else "Browse"
    return (f'<section aria-labelledby="cx-join-h">{lm.section(title, "/my/groups", label, hid="cx-join-h")}'
            f'<div class="cx-jlist">{"".join(rows)}</div></section>')


# ─── Next steps ──────────────────────────────────────────────────────

def next_steps(data: Dict[str, Any], *, new_card: str = "", in_week: bool = False) -> str:
    """The class in progress and the next one open, the "I'm new here" card,
    more asks to serve (or the teams), baptism, a visit."""
    import member_lumen_ui as lm
    import member_portal_classes as mcl
    rows: List[str] = []
    classes = data.get("classes") or {}
    tz = classes.get("tz") or "UTC"
    mine = [c for c in classes.get("mine") or [] if c.get("status") != "completed"]
    if mine:
        c = mine[0]
        total, done = int(c.get("total") or 0), int(c.get("done") or 0)
        pct = round(100 * done / total) if total else 0
        line = (f"{done} of {total} lessons done" if total else "Just started")
        bar = (f'<span class="cx-bar" role="progressbar" aria-label="Lessons done" aria-valuemin="0" aria-valuemax="{total}" '
               f'aria-valuenow="{done}"><i style="width:{pct}%"></i></span>' if total else "")
        rows.append(f'<a class="cx-st cx-k-gold" href="/my/classes"><span class="cx-sti">{ic("cap", 20)}</span>'
                    f'<span class="lm-wt"><b>{_e(c.get("program") or c.get("title") or "Your class")}</b>'
                    f'<span>{_e(line)}</span>{bar}</span>{ic("chevron", 18)}</a>')
    if classes.get("open"):
        o = classes["open"][0]
        hid = f"cx-co-{_e(o.get('course_id'))}"
        when = mcl.date_text(o.get("starts_at"), tz)
        line = " · ".join(b for b in (f"Starts {when}" if when else "", f"with {o['teacher']}" if o.get("teacher") else "")
                          if b) or "Open to join"
        rows.append(f'<div class="cx-st cx-k-gold"><span class="cx-sti">{ic("book2", 20)}</span>'
                    f'<span class="lm-wt"><b id="{hid}">{_e(o.get("title") or "A class")}</b><span>{_e(line)}</span></span>'
                    f'<form method="post" action="/my/classes/join"><input type="hidden" name="course_id" value="{_e(o.get("course_id"))}">'
                    f'<button class="lm-cpill sm" type="submit" aria-describedby="{hid}">Sign up</button></form></div>')
    serving = data.get("serving") or {}
    asks = serving.get("asks") or []
    extra = len(asks) - (1 if in_week and asks else 0)
    if extra > 0:
        rows.append(f'<a class="cx-st cx-k-violet" href="/my/serving"><span class="cx-sti">{ic("give", 20)}</span>'
                    f'<span class="lm-wt"><b>{extra} {"ask" if extra == 1 else "asks"} to serve</b>'
                    f'<span>Say yes, or that you can\'t that day</span></span>{ic("chevron", 18)}</a>')
    elif serving.get("teams") and not (serving.get("coming") or asks):
        rows.append(f'<a class="cx-st cx-k-violet" href="/my/serving"><span class="cx-sti">{ic("give", 20)}</span>'
                    f'<span class="lm-wt"><b>My serving</b><span>{_e(", ".join(t["name"] for t in serving["teams"][:3]))}</span>'
                    f'</span>{ic("chevron", 18)}</a>')
    ask = data.get("asks") or []
    if "life_event" in ask:
        rows.append(f'<a class="cx-st cx-k-teal" href="/my/ask/life"><span class="cx-sti">{ic("drop", 20)}</span>'
                    f'<span class="lm-wt"><b>Get baptized</b><span>Ask the church to plan it with you</span></span>{ic("chevron", 18)}</a>')
    if "visit" in ask or "help" in ask:
        rows.append(f'<a class="cx-st cx-k-coral" href="/my/ask"><span class="cx-sti">{ic("chat", 20)}</span>'
                    f'<span class="lm-wt"><b>Ask for a visit or help</b><span>It goes straight to the people who care for members</span>'
                    f'</span>{ic("chevron", 18)}</a>')
    if not rows and not new_card:
        return ""
    return (f'<section aria-labelledby="cx-next-h">{lm.section("Next steps", hid="cx-next-h")}'
            f'{f"<div class=lm-newslot>{new_card}</div>" if new_card else ""}'
            f'{f"<div class=cx-steps>{chr(10).join(rows)}</div>" if rows else ""}</section>')


# ─── Connect ─────────────────────────────────────────────────────────

def connect_body(biz: Dict[str, Any], site, request, me: Dict[str, Any], data: Dict[str, Any], now: datetime,
                 *, new_card: str = "", directory: bool = False) -> str:
    import member_app_photos as photos
    import member_lumen_connect as lc
    import member_portal_church as mpc
    church = (biz.get("name") or "").strip() or "your church"
    pool = photos.photos(biz, site)
    used: set = set()
    groups = data.get("groups")
    mine = (groups or {}).get("mine") or []
    unread = data.get("unread") or {}
    week_html = week(data, now)
    parts = [lc.sub(church), mpc._flash(request, data.get("occasions")), week_html]
    if groups is None:
        parts.append('<p class="mp-err" role="alert" style="margin-top:24px">Your groups couldn\'t load just now. '
                     'Please try again in a moment.</p>')
    elif not mine:
        parts.append(to_join(biz, groups.get("open") or [], pool, used, alone=True))
    else:
        parts.append(shelf(biz, mine, unread, pool, used, now))
    if mine:
        parts.append(prayer(data.get("prayers"), str(me.get("id") or ""), mine))
    if groups is not None and mine:
        parts.append(to_join(biz, groups.get("open") or [], pool, used, alone=False))
    serving = data.get("serving") or {}
    end = now.date() + timedelta(days=WEEK_DAYS)
    ask_in_week = any((_local((c.get("service") or {}).get("at"), now.tzinfo) or now).date() < end
                      for c in serving.get("asks") or [])
    parts.append(next_steps(data, new_card=new_card, in_week=ask_in_week))
    if not mine:
        parts.append(prayer(data.get("prayers"), str(me.get("id") or ""), mine))
    parts.append(lc.more_rows(biz, pastor=data.get("pastor"), events=not week_html, directory=directory,
                              documents=data.get("documents")))
    return f'<div class="lm-cx cx">{"".join(p for p in parts if p)}</div>'


# ─── Find a group ────────────────────────────────────────────────────

def _card(biz: Dict[str, Any], g: Dict[str, Any], pool: List[str], used: set) -> str:
    gid = _e(g["id"])
    hid = f"gf-n-{gid}"
    n = int(g.get("count") or 0)
    leaders = [str(x) for x in g.get("leaders") or [] if x]          # first names, as groups_for hands them
    import member_lumen_connect as lc
    meta = []
    when = when_regular(g)
    if when:
        meta.append(f'<li>{ic("calendar", 16)}<span>{_e(when)}</span></li>')
    if g.get("location"):
        meta.append(f'<li>{ic("mappin", 16)}<span>{_e(g["location"])}</span></li>')
    who = " · ".join(x for x in (f"Led by {lc._and(leaders)}" if leaders else "",
                                 f"{n} {'person' if n == 1 else 'people'}" if n else "") if x)
    if who:
        meta.append(f'<li>{ic("users", 16)}<span>{_e(who)}</span></li>')
    text = " ".join(str(x or "") for x in (g.get("name"), g.get("about"), g.get("kind"), g.get("location"), " ".join(leaders)))
    days = ",".join(str(d) for d in group_days(g))
    fam = kind_of(g)[0]
    hint = "" if g.get("asked") or g.get("mode") == "open" else '<span class="gf-hint">A leader says yes</span>'
    about = f'<p class="gf-a">{_e(g["about"])}</p>' if g.get("about") else ""
    meta_html = f'<ul class="gf-m">{"".join(meta)}</ul>' if meta else ""
    return (f'<article class="gf-card" data-kind="{_e(kind_key(g))}" data-days="{days}" data-text="{_e(text.lower())}">'
            f'<a class="gf-cov" href="/my/groups/{gid}" tabindex="-1" aria-hidden="true">{crest(biz, g, pool, used, "lg")}'
            f'<span class="gf-kind cx-k-{fam}">{_e(g.get("kind") or "Group")}</span></a>'
            f'<div class="gf-b"><h3 class="gf-n"><a href="/my/groups/{gid}" id="{hid}">{_e(g.get("name"))}</a>{_sample(g)}</h3>'
            f'{about}{meta_html}<div class="gf-act">{join_button(g, hid, "")}{hint}</div></div></article>')


def finder(biz: Dict[str, Any], site, data: Dict[str, List[Dict[str, Any]]], now: datetime, *,
           unread: Optional[Dict[str, int]] = None, room: bool = False, serving: bool = False) -> str:
    """Find your people: search, kinds, days, your groups, every group open
    to join. `room`: the All group leaders room has a door here; `serving`:
    My serving does."""
    import member_app_photos as photos
    import member_lumen_ui as lm
    pool = photos.photos(biz, site)
    used: set = set()
    church = (biz.get("name") or "").strip() or "your church"
    mine, open_ = data.get("mine") or [], data.get("open") or []
    head = (f'<div class="gf-head"><h1 class="gf-t">Find your people</h1>'
            f'<p class="gf-sub">{_e(len(open_))} {"group" if len(open_) == 1 else "groups"} at {_e(church)} '
            f'{"is" if len(open_) == 1 else "are"} open to join.</p></div>')
    doors = []
    if serving:
        doors.append(lm.row("/my/serving", lm.round_icon("give", "var(--lm-violet)"), "My serving",
                            "Your Sundays, away dates and swaps", cls="lm-wrow"))
    if room:
        doors.append(lm.row("/my/groups/leaders", lm.round_icon("users", "var(--lm-teal)"), "All group leaders",
                            "Every group leader and your pastors, in one chat", cls="lm-wrow"))
    doors_html = f'<div class="gf-doors lm-list">{"".join(doors)}</div>' if doors else ""
    mine_html = (shelf(biz, mine, unread or {}, pool, used, now, find=False, hid="gf-mine-h", link=("", ""))
                 if mine else "")
    if not open_:
        return (f'{head}{mine_html}{doors_html}<section class="gf-none-open"><p class="cx-quiet">No groups are taking new people '
                f'right now.</p>{_interest()}</section>')
    kinds: Dict[str, Tuple[str, str, int]] = {}
    for g in open_:
        k = kind_key(g)
        label = str(g.get("kind") or "Group")
        fam = kind_of(g)[0]
        kinds[k] = (label, fam, kinds.get(k, (label, fam, 0))[2] + 1)
    chips = [f'<button type="button" class="gf-chip" aria-pressed="true" data-kind="">All <span>{len(open_)}</span></button>']
    for k, (label, fam, n) in sorted(kinds.items(), key=lambda kv: -kv[1][2]):
        chips.append(f'<button type="button" class="gf-chip" aria-pressed="false" data-kind="{_e(k)}">'
                     f'<i class="cx-k-{fam}"></i>{_e(label)} <span>{n}</span></button>')
    known = [set(group_days(g)) for g in open_]
    day_btns = []
    for i, name in enumerate(DAY_NAMES):
        has = any(i in s for s in known)
        day_btns.append(f'<button type="button" class="gf-day" aria-pressed="false" data-day="{i}" aria-label="{name}"'
                        f'{"" if has else " disabled"}>{name[:2]}</button>')
    days_html = ""
    if sum(1 for s in known if s) >= 2:
        days_html = (f'<div class="gf-days"><span class="gf-dl" id="gf-dl">When are you free?</span>'
                     f'<div class="gf-dbtns" role="group" aria-labelledby="gf-dl">{"".join(day_btns)}</div></div>')
    tools = (f'<div class="gf-tools" hidden><label class="gf-q">{ic("search", 18)}<span class="mp-sr">Search groups</span>'
             f'<input id="gf-q" type="search" placeholder="Search groups" autocomplete="off" enterkeyhint="search"></label>'
             f'{f"<div class=gf-chips role=group aria-label=Kinds>{chr(10).join(chips)}</div>" if len(kinds) > 1 else ""}'
             f'{days_html}</div>')
    cards = "".join(_card(biz, g, pool, used) for g in open_)
    results = (f'<section class="gf-res" aria-labelledby="gf-res-h"><div class="lm-sec"><h2 class="lm-h2" id="gf-res-h">Open to join</h2>'
               f'<span class="gf-count" id="gf-n" aria-live="polite">{len(open_)} {"group" if len(open_) == 1 else "groups"}</span></div>'
               f'<div class="gf-grid">{cards}</div>'
               f'<div class="gf-empty" id="gf-none" hidden><p>No group matches that yet.</p>'
               f'<button type="button" class="lm-cpill sm" id="gf-reset">Show every group</button></div></section>')
    foot = (f'<section class="gf-foot"><h2 class="gf-ft">Don\'t see one that fits?</h2>'
            f'<p>Tell the office what you\'re looking for. They can reach out when a group starts.</p>{_interest()}</section>')
    return f'<div class="gf" id="gf">{head}{tools}{mine_html}{doors_html}{results}{foot}</div>{JS}'


# ─── Coming up (All events) ──────────────────────────────────────────

def _when_line(o: Dict[str, Any], t: Optional[time]) -> str:
    """'Sunday, December 13 · 9:00 AM · Fellowship Hall' for the calendar sheet."""
    clock = " ".join(_clock(datetime.combine(date(2000, 1, 1), t))) if t else "All day"
    return " · ".join(x for x in (o.get("date_label") or "", clock, o.get("location") or "") if x)


def google_calendar(biz: Dict[str, Any], o: Dict[str, Any], zone: str) -> str:
    """Google Calendar's own add-an-event link for this occasion (for phones
    whose calendar is Google's, where a calendar file doesn't open): on the
    church's clock, an hour from its start (an event keeps no end time), or
    the whole day. '' without a date."""
    try:
        d = date.fromisoformat(str(o.get("date"))[:10])
    except ValueError:
        return ""
    t = _hm(o.get("time"))
    if t:
        start = datetime.combine(d, t)
        dates = f"{start:%Y%m%dT%H%M%S}/{start + timedelta(hours=1):%Y%m%dT%H%M%S}"
    else:
        dates = f"{d:%Y%m%d}/{d + timedelta(days=1):%Y%m%d}"
    church = (biz.get("name") or "").strip()
    title = " · ".join(x for x in (str(o.get("title") or "Event"), church) if x)
    q = {"action": "TEMPLATE", "text": title, "dates": dates, "ctz": zone}
    if o.get("location"):
        q["location"] = str(o["location"])
    return "https://calendar.google.com/calendar/render?" + urlencode(q)


def event_ics(biz: Dict[str, Any], o: Dict[str, Any], zone: str, now: Optional[datetime] = None) -> str:
    """One occasion as a calendar file (GET /my/events/<id>.ics), the way
    member_lumen_watch writes the weekly service: on the church's clock with
    its zone's rules, an hour from its start (an event keeps no end time),
    or the whole day when it has no time."""
    import member_lumen_watch as lw
    now = now or datetime.now(timezone.utc)
    d = date.fromisoformat(str(o.get("date"))[:10])
    t = _hm(o.get("time"))
    church = (biz.get("name") or "").strip()
    title = " · ".join(x for x in (str(o.get("title") or "Event"), church) if x)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Solutionist//Member app//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH"]
    if t:
        lines += lw.vtimezone(zone, d.year)
    lines += ["BEGIN:VEVENT", f"UID:event-{o.get('entry_id')}-{d:%Y%m%d}@mysolutionist.app",
              f"DTSTAMP:{now.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}"]
    if t:
        lines += [f"DTSTART;TZID={zone}:{d:%Y%m%d}T{t:%H%M}00", "DURATION:PT1H"]
    else:
        lines += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}"]
    lines.append(f"SUMMARY:{lw._ics_text(title)}")
    if o.get("location"):
        lines.append(f"LOCATION:{lw._ics_text(o['location'])}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lw._fold(x) for x in lines) + "\r\n"


_EID = re.compile(r"[0-9A-Za-z_-]{1,80}")


def ics_response(biz: Dict[str, Any], occasions: Optional[List[Dict[str, Any]]], eid: str, headers: Dict[str, str]):
    """GET /my/events/<id>.ics: the calendar file for an occasion this person
    can see (upcoming_for already holds only those), or None (the caller
    sends them back to Coming up)."""
    if not _EID.fullmatch(eid or ""):
        return None
    o = next((x for x in occasions or [] if str(x.get("entry_id")) == eid), None)
    try:
        date.fromisoformat(str((o or {}).get("date"))[:10])
    except ValueError:
        return None
    import church_checkin as cc
    from fastapi.responses import Response
    name = re.sub(r"[^A-Za-z0-9]+", "-", str(o.get("title") or "event")).strip("-").lower()[:60] or "event"
    return Response(event_ics(biz, o, cc.church_zone_name(biz)), media_type="text/calendar; charset=utf-8",
                    headers={**headers, "Content-Disposition": f'inline; filename="{name}.ics"',
                             "Cache-Control": "private, no-store"})


def _event_item(biz: Dict[str, Any], site, o: Dict[str, Any], t: Optional[time], zone: str) -> str:
    """One event on Coming up, the old card's flyer with the new time and line
    (Kevin, 2026-12-09: "the original design size flyer look ... but have the
    hybrid look of how you have the date time and the line"): its time in
    the margin, the flyer at its own size (a tap opens it large, with Add to
    calendar), what and where, its Share, the same answers as today's card
    (member_portal_church.lumen_occasion_parts), then Add to calendar and
    Sign up to serve (opening beneath, so nothing moves)."""
    import member_portal_church as mpc
    p = mpc.lumen_occasion_parts(o, "/my/events")
    share = mpc._lumen_share(biz, site, o)
    if t:
        hm, ap = _clock(datetime.combine(date(2000, 1, 1), t))
        when = f'<span class="cx-time"><b>{hm}</b><small>{ap}</small></span>'
    else:
        when = '<span class="cx-time"><b>All</b><small>day</small></span>'
    fly = ""
    f = o.get("flyer")
    if isinstance(f, dict) and f.get("thumb"):
        full = f.get("url") or f["thumb"]
        try:
            dims = f' width="480" height="{max(1, round(480 * int(f["h"]) / int(f["w"])))}"'
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            dims = ""
        fly = (f'<a class="ev-fly" href="{_e(full)}" data-fly="{_e(full)}" '
               f'aria-label="The flyer for {p["title"]}: see it larger, or add it to your calendar">'
               f'<img src="{_e(f["thumb"])}" alt=""{dims} loading="lazy" decoding="async"></a>')
    g = google_calendar(biz, o, zone)
    cal = (f'<a class="ev-cal" href="/my/events/{p["eid"]}.ics" data-cal aria-describedby="{p["title_id"]}">'
           f'{ic("calendar", 17)}Add to calendar</a>') if g else ""
    more = f'<div class="ev-more">{cal}{p["serve"]}</div>' if p["serve"] or cal else ""
    data = (f' data-ics="/my/events/{p["eid"]}.ics" data-g="{_e(g)}" data-title="{p["title"]}" '
            f'data-when="{_e(_when_line(o, t))}"') if g else ""
    return (f'<article class="ev-it cx-k-acc{" has-share" if share else ""}" aria-labelledby="{p["title_id"]}"{data}>'
            f'{when}<div class="ev-main">{fly}<div class="ev-th"><h4 id="{p["title_id"]}">{p["title"]}{p["sample"]}</h4>'
            f'{share}</div>{p["line"]}{p["said"]}{p["signup"]}{p["row"]}{more}{p["kids"]}</div></article>')


def events_page(biz: Dict[str, Any], site, occasions: List[Dict[str, Any]], now: datetime, *, flash: str = "") -> str:
    """Coming up, redesigned (Kevin, 2026-12-09: "once someone goes to all
    events, make sure that layout is nice and updated as well"): the title,
    a strip of the days with something on (a jump to each, the month marked
    where it turns), then the months and days going down, as on Connect's
    This week, each event with its time, its flyer and its answers."""
    import church_event_signups
    import member_app_samples as samples
    import member_app_ui as ui
    import church_checkin as cc
    today = now.date()
    zone = cc.church_zone_name(biz)
    rows = []
    for o in occasions or []:
        try:
            d = date.fromisoformat(str(o.get("date"))[:10])
        except ValueError:
            continue
        rows.append((d, _hm(o.get("time")), o))
    rows.sort(key=lambda r: (r[0], r[1] or time(23, 59)))
    by_day: Dict[date, List[Tuple[Optional[time], Dict[str, Any]]]] = {}
    for d, t, o in rows:
        by_day.setdefault(d, []).append((t, o))
    cells, parts, month = [], [], None
    for d in sorted(by_day):
        n = len(by_day[d])
        if month is not None and (d.year, d.month) != month:
            cells.append(f'<span class="ev-mon" aria-hidden="true">{d.strftime("%b")}</span>')
        if (d.year, d.month) != month:
            year = f" {d.year}" if d.year != today.year else ""
            parts.append(f'<h2 class="ev-mh">{d.strftime("%B")}{year}</h2>')
        month = (d.year, d.month)
        label = f"{_day_label(d, today)}, {_short(d)}: {n} {'event' if n == 1 else 'events'}"
        dots = "".join('<i class="cx-k-acc"></i>' for _ in range(min(n, 3)))
        cells.append(f'<a class="cx-sd has{" is-today" if d == today else ""}" href="#ev-d-{d.isoformat()}" '
                     f'aria-label="{_e(label)}"><small>{"Today" if d == today else d.strftime("%a")}</small>'
                     f'<b>{d.day}</b><span class="cx-dots" aria-hidden="true">{dots}</span></a>')
        items = "".join(_event_item(biz, site, o, t, zone) for t, o in by_day[d])
        parts.append(f'<div class="cx-day ev-day" id="ev-d-{d.isoformat()}"><h3 class="cx-dh">{_e(_day_label(d, today))}'
                     f'<small>{_e(_short(d))}</small></h3>{items}</div>')
    head = ('<div class="gf-head"><h1 class="gf-t">Coming up</h1>'
            '<p class="gf-sub">Let the church know you\'re coming, or sign up to serve.</p></div>')
    hint = ui.sample_hint(samples.WHERE["events"]) if any(samples.is_sample(o) for _, _, o in rows) else ""
    strip = f'<nav class="ev-strip" aria-label="Days with something on">{"".join(cells)}</nav>' if len(by_day) > 1 else ""
    css = church_event_signups.MEMBER_CSS if any(o.get("signup") for _, _, o in rows) else ""
    viewer = (f'<dialog class="ev-dlg" id="ev-dlg" aria-labelledby="ev-dlg-t"><form method="dialog">'
              f'<button class="ev-x" type="submit" aria-label="Close">{ic("x", 20)}</button></form>'
              f'<img id="ev-dlg-img" alt="" hidden><div class="ev-dp"><h2 id="ev-dlg-t"></h2><p id="ev-dlg-w"></p>'
              f'<div class="ev-dbtns"><a class="lm-btn" id="ev-dlg-ics" href="/my/events">{ic("calendar", 18)}Add to calendar</a>'
              f'<a class="lm-btn ghost" id="ev-dlg-g" href="/my/events" target="_blank" rel="noopener">Google Calendar</a>'
              f'</div></div></dialog>{EV_JS}') if rows else ""
    return f'{css}<div class="ev" id="ev">{head}{flash}{hint}{strip}{"".join(parts)}</div>{viewer}'


# A tap on a flyer, or on Add to calendar, opens one sheet over the page (a
# native <dialog>): the flyer large when there is one, the event's day and
# time, Add to calendar (the calendar file: iPhone, Outlook, most phones)
# and Google Calendar (first on Android, where Google's calendar doesn't
# open a calendar file). Without the script, or without <dialog>, the
# flyer link opens the flyer and Add to calendar the file.
EV_JS = """<script>(function(){var d=document.getElementById('ev-dlg');if(!d||!d.showModal)return;
var im=document.getElementById('ev-dlg-img'),t=document.getElementById('ev-dlg-t'),w=document.getElementById('ev-dlg-w'),
a=document.getElementById('ev-dlg-ics'),g=document.getElementById('ev-dlg-g');
if(/Android/i.test(navigator.userAgent)){a.parentNode.insertBefore(g,a);g.className='lm-btn';a.className='lm-btn ghost';}
document.addEventListener('click',function(e){var el=e.target.closest&&e.target.closest('a[data-fly],a[data-cal]');
var it=el&&el.closest('[data-ics]');if(!it)return;e.preventDefault();var f=el.getAttribute('data-fly');
if(f){im.src=f;im.alt='The flyer for '+it.getAttribute('data-title');im.hidden=false;}else{im.hidden=true;im.removeAttribute('src');}
t.textContent=it.getAttribute('data-title');w.textContent=it.getAttribute('data-when');
a.href=it.getAttribute('data-ics');g.href=it.getAttribute('data-g');d.showModal();});
d.addEventListener('click',function(e){if(e.target===d)d.close();});
d.addEventListener('close',function(){im.removeAttribute('src');});})();</script>"""


def _interest() -> str:
    return ('<form method="post" action="/my/groups/interest"><button class="lm-cpill sm" type="submit">'
            'Tell the office you\'d like a group</button></form>')


JS = r"""<script>(function(){
var f=document.getElementById('gf');if(!f)return;var tools=f.querySelector('.gf-tools');if(!tools)return;
tools.hidden=false;f.classList.add('js');
var q=document.getElementById('gf-q'),cards=[].slice.call(f.querySelectorAll('.gf-card')),n=document.getElementById('gf-n'),
none=document.getElementById('gf-none'),kind='',days={};
function run(){var t=(q.value||'').toLowerCase().trim(),shown=0,want=Object.keys(days);
cards.forEach(function(c){var ok=(!kind||c.getAttribute('data-kind')===kind)&&(!t||c.getAttribute('data-text').indexOf(t)>-1);
if(ok&&want.length){var d=(c.getAttribute('data-days')||'').split(',');ok=want.some(function(x){return d.indexOf(x)>-1;});}
c.hidden=!ok;if(ok)shown++;});
n.textContent=shown+(shown===1?' group':' groups');none.hidden=shown>0;}
q.addEventListener('input',run);
[].forEach.call(f.querySelectorAll('.gf-chip'),function(b){b.addEventListener('click',function(){kind=b.getAttribute('data-kind');
[].forEach.call(f.querySelectorAll('.gf-chip'),function(o){o.setAttribute('aria-pressed',o===b?'true':'false');});run();});});
[].forEach.call(f.querySelectorAll('.gf-day'),function(b){b.addEventListener('click',function(){var d=b.getAttribute('data-day');
if(days[d]){delete days[d];b.setAttribute('aria-pressed','false');}else{days[d]=1;b.setAttribute('aria-pressed','true');}run();});});
var r=document.getElementById('gf-reset');if(r)r.addEventListener('click',function(){q.value='';kind='';days={};
[].forEach.call(f.querySelectorAll('.gf-chip'),function(o){o.setAttribute('aria-pressed',o.getAttribute('data-kind')?'false':'true');});
[].forEach.call(f.querySelectorAll('.gf-day'),function(o){o.setAttribute('aria-pressed','false');});run();q.focus();});
})();</script>"""


CSS = Template("""
/* Connect and Find a group, redesigned (member_connect_look) */
.lm .cx-k-teal{--cx-h:var(--lm-teal);--cx-b:var(--teal);}
.lm .cx-k-violet{--cx-h:var(--lm-violet);--cx-b:var(--violet);}
.lm .cx-k-gold{--cx-h:var(--lm-gold);--cx-b:var(--gold);}
.lm .cx-k-coral{--cx-h:var(--lm-coral);--cx-b:var(--coral);}
.lm .cx-k-acc{--cx-h:var(--acc);--cx-b:var(--acc-fill);}

/* the crest */
.lm .cx-crest{position:relative;display:block;overflow:hidden;border-radius:18px;color:var(--cx-h);background:var(--s1);isolation:isolate;}
@supports (background:color-mix(in srgb,red 50%,blue)){.lm .cx-crest{background:color-mix(in srgb,var(--cx-b) 18%,var(--bg));}}
.lm .cx-crest .cx-pat{position:absolute;inset:0;width:100%;height:100%;opacity:.38;}
.lm .cx-crest b{position:absolute;right:10%;bottom:-.24em;font:italic 500 92px/1 var(--mb-serif);letter-spacing:-.04em;color:var(--cx-h);}
.lm .cx-crest.has-ph .mb-ph{position:absolute;inset:0;width:100%;height:100%;border-radius:0;}
.lm .cx-crest.has-ph img{display:block;width:100%;height:100%;object-fit:cover;}
.lm .cx-crest.sm{width:52px;height:52px;flex:none;border-radius:14px;}
.lm .cx-crest.sm b{right:6px;bottom:-.2em;font-size:40px;}
.lm .cx-crest.sm .cx-pat{opacity:.32;}
.lm .cx-crest.lg{height:124px;border-radius:0;}
.lm .cx-crest.lg b{font-size:116px;right:22px;}
/* a group's page: the crest as its cover (member_lumen_connect.cover) */
.lm .lm-gcov .cx-crest.cov{position:absolute;inset:0;border-radius:0;}
.lm .lm-gcov .cx-crest.cov b{right:28px;font-size:168px;}

/* This week */
.lm .cx-week .lm-sec{margin-bottom:12px;}
.lm .cx-strip{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px;margin:0 0 6px;}
.lm .cx-sd{display:flex;flex-direction:column;align-items:center;gap:3px;padding:8px 0 7px;border-radius:14px;color:var(--fg3);text-decoration:none;}
.lm .cx-sd small{font:600 11px/1 var(--mb-ui);}
.lm .cx-sd b{display:grid;place-items:center;width:32px;height:32px;border-radius:50%;font:500 18px/1 var(--mb-serif);color:var(--fg3);}
.lm .cx-sd.has{color:var(--fg2);}
.lm .cx-sd.has b{color:var(--fg);}
.lm .cx-sd.is-today small{color:var(--acc);font-weight:700;}
.lm .cx-sd.is-today b{background:var(--acc-fill);color:var(--on-acc);}
.lm a.cx-sd:active{background:var(--s1);}
.lm a.cx-sd:focus-visible{outline:2px solid var(--acc);outline-offset:1px;}
.lm .cx-dots{display:flex;gap:3px;height:5px;}
.lm .cx-dots i{width:5px;height:5px;border-radius:50%;background:var(--cx-h);}
.lm .cx-day{scroll-margin-top:72px;}
.lm .cx-dh{display:flex;align-items:baseline;gap:8px;margin:18px 0 4px;font:700 15px/1.2 var(--mb-ui);color:var(--fg);}
.lm .cx-dh small{font:400 13px/1 var(--mb-ui);color:var(--fg3);}
.lm .cx-it{position:relative;display:flex;align-items:center;gap:12px;padding:11px 0 11px 14px;border-bottom:1px solid var(--lm-line);}
.lm .cx-it::before{content:"";position:absolute;left:0;top:13px;bottom:13px;width:3px;border-radius:2px;background:var(--cx-h);}
.lm .cx-day .cx-it:last-child{border-bottom:0;}
.lm .cx-time{width:46px;flex:none;display:flex;flex-direction:column;}
.lm .cx-time b{font:600 15px/1.1 var(--mb-ui);font-variant-numeric:tabular-nums;color:var(--fg);}
.lm .cx-time small{margin-top:2px;font:500 11.5px/1 var(--mb-ui);color:var(--fg3);}
.lm .cx-time.is-live b{color:var(--lm-live);}
.lm .cx-itl{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;color:var(--fg);text-decoration:none;}
.lm .cx-itl b{font:650 15.5px/1.3 var(--mb-ui);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;}
.lm .cx-itl>span{font:400 13px/1.35 var(--mb-ui);color:var(--fg2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.lm .cx-itl:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:8px;}
.lm .cx-it form,.lm .cx-it>.lm-cpill,.lm .cx-it>.lm-evfull{flex:none;}
.lm .cx-new{flex:none;min-width:24px;height:24px;padding:0 7px;border-radius:12px;background:var(--acc-fill);color:var(--on-acc);
  font:700 12px/24px var(--mb-ui);text-align:center;text-decoration:none;}
.lm .cx-later{padding-left:0;}
.lm .cx-later::before{display:none;}
.lm .cx-later .lm-cleaf{width:44px;}
.lm .cx-quiet{margin:10px 0 0;font:400 14.5px/1.45 var(--mb-ui);color:var(--fg2);}

/* Your groups: the shelf */
.lm .cx-shelf{display:flex;gap:12px;margin:0 -20px;padding:2px 20px 6px;overflow-x:auto;scroll-snap-type:x mandatory;scroll-padding:0 20px;
  scrollbar-width:none;}
.lm .cx-shelf::-webkit-scrollbar{display:none;}
.lm .cx-gc{width:150px;flex:none;scroll-snap-align:start;color:var(--fg);text-decoration:none;}
.lm .cx-gcart{position:relative;display:block;}
.lm .cx-gc .cx-crest{height:112px;}
.lm .cx-gcn{display:-webkit-box;margin-top:9px;font:650 15px/1.25 var(--mb-ui);-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;}
.lm .cx-gcw{display:block;margin-top:2px;font:400 13px/1.3 var(--mb-ui);color:var(--fg2);}
.lm .cx-lead{display:inline-block;margin-top:5px;font:600 12px/1 var(--mb-ui);color:var(--acc);}
.lm .cx-badge{position:absolute;top:8px;right:8px;min-width:24px;height:24px;padding:0 7px;border-radius:12px;background:var(--acc-fill);
  color:var(--on-acc);font:700 12px/24px var(--mb-ui);text-align:center;box-shadow:0 0 0 2px var(--bg);}
.lm .cx-livedot{position:absolute;left:8px;top:8px;display:inline-flex;align-items:center;gap:5px;padding:5px 9px;border-radius:12px;
  background:var(--bg);color:var(--lm-live);font:700 11.5px/1 var(--mb-ui);}
.lm .cx-livedot::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor;}
.lm .cx-gfind .cx-gcart{height:112px;border-radius:18px;box-shadow:inset 0 0 0 1.5px var(--lm-line);display:grid;place-items:center;}
.lm .cx-plus{display:grid;place-items:center;width:44px;height:44px;border-radius:50%;background:var(--lm-tint-10);color:var(--acc);}
.lm .cx-gc:focus-visible{outline:2px solid var(--acc);outline-offset:3px;border-radius:18px;}

/* Prayer */
.lm .cx-pray{padding:18px;border-radius:20px;background:var(--s1);}
.lm .cx-pr{display:flex;gap:12px;}
.lm .cx-pr+.cx-pr{margin-top:16px;}
.lm .cx-pav{width:36px;height:36px;flex:none;border-radius:50%;display:grid;place-items:center;background:var(--bg);color:var(--acc);
  font:italic 500 18px/1 var(--mb-serif);}
.lm .cx-prt{min-width:0;}
.lm .cx-prt b{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;font:650 14px/1.3 var(--mb-ui);color:var(--fg);}
.lm .cx-prt b small{font:400 12.5px/1.3 var(--mb-ui);color:var(--fg3);}
.lm .cx-prt>span{display:-webkit-box;margin-top:3px;font:400 17px/1.45 var(--lm-read,var(--mb-serif));color:var(--fg);
  -webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;text-wrap:pretty;}
.lm .cx-pn{margin:12px 0 0;font:400 13.5px/1.4 var(--mb-ui);color:var(--fg2);}
.lm .cx-pray .lm-cpills{margin-top:16px;}
.lm .cx-pray .lm-cpill:not(.pri){background:var(--bg);}
.lm .cx-pray.is-ask .cx-pq{margin:0;font:400 21px/1.3 var(--mb-serif);color:var(--fg);}
.lm .cx-pray.is-ask .cx-pn{margin:6px 0 14px;}

/* Groups to join (Connect) */
.lm .cx-jlist{display:flex;flex-direction:column;}
.lm .cx-jr{display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--lm-line);}
.lm .cx-jr:last-child{border-bottom:0;}
.lm .cx-jl{flex:1;min-width:0;display:flex;align-items:center;gap:13px;color:var(--fg);text-decoration:none;}
.lm .cx-jl .lm-wt b{font-size:15.5px;font-weight:650;}
.lm .cx-jl .lm-wt>span{font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.lm .cx-jr form{flex:none;}

/* Next steps */
.lm .cx-steps{border-radius:18px;box-shadow:inset 0 0 0 1px var(--lm-line);overflow:hidden;}
.lm .lm-newslot+.cx-steps{margin-top:8px;}
.lm .cx-st{display:flex;align-items:center;gap:13px;padding:13px 14px;color:var(--fg);text-decoration:none;}
.lm .cx-st+.cx-st{border-top:1px solid var(--lm-line);}
.lm .cx-st>.lm-ic{flex:none;color:var(--fg3);}
.lm .cx-sti{width:42px;height:42px;flex:none;border-radius:13px;display:grid;place-items:center;color:var(--cx-h);background:var(--s1);}
@supports (background:color-mix(in srgb,red 50%,blue)){.lm .cx-sti{background:color-mix(in srgb,var(--cx-b) 14%,var(--bg));}}
.lm .cx-st .lm-wt b{font-size:15px;font-weight:650;}
.lm .cx-st .lm-wt>span{font-size:13px;}
.lm .cx-st form{flex:none;}
.lm .cx-bar{display:block;height:4px;margin-top:8px;border-radius:2px;background:var(--s2);overflow:hidden;}
.lm .cx-bar i{display:block;height:100%;border-radius:2px;background:var(--cx-h);}
.lm .cx-st:focus-visible{outline:2px solid var(--acc);outline-offset:2px;}

/* Find a group */
.lm .gf-head{padding-top:6px;}
.lm .gf-t{margin:8px 0 0;font-family:var(--mb-serif);font-size:36px;line-height:1.05;font-weight:var(--lm-dw,400);letter-spacing:var(--lm-dtr,-.02em);color:var(--fg);}
.lm .gf-sub{margin:8px 0 0;font:400 15px/1.45 var(--mb-ui);color:var(--fg2);}
.lm .gf-tools{margin-top:18px;}
.lm .gf-q{display:flex;align-items:center;gap:10px;height:46px;padding:0 16px;border-radius:23px;background:var(--s1);color:var(--fg3);}
.lm .gf-q:focus-within{box-shadow:0 0 0 2px var(--acc);}
.lm .gf-q input{flex:1;min-width:0;height:100%;border:0;background:none;color:var(--fg);font:400 16px/1 var(--mb-ui);outline:0;}
.lm .gf-q input::placeholder{color:var(--fg3);}
.lm .gf-chips{display:flex;gap:8px;margin:12px -20px 0;padding:0 20px;overflow-x:auto;scrollbar-width:none;}
.lm .gf-chips::-webkit-scrollbar{display:none;}
.lm .gf-chip{display:inline-flex;align-items:center;gap:7px;flex:none;height:38px;padding:0 14px;border:0;border-radius:19px;background:none;
  box-shadow:inset 0 0 0 1.5px var(--lm-line);color:var(--fg);font:600 14px/1 var(--mb-ui);cursor:pointer;}
.lm .gf-chip span{color:var(--fg3);font-weight:500;}
.lm .gf-chip i{width:8px;height:8px;border-radius:50%;background:var(--cx-h);}
.lm .gf-chip[aria-pressed="true"]{background:var(--fg);box-shadow:none;color:var(--bg);}
.lm .gf-chip[aria-pressed="true"] span{color:inherit;opacity:.7;}
.lm .gf-days{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:14px;flex-wrap:wrap;}
.lm .gf-dl{font:600 14px/1.2 var(--mb-ui);color:var(--fg2);}
.lm .gf-dbtns{display:flex;gap:5px;}
.lm .gf-day{width:36px;height:36px;padding:0;border:0;border-radius:50%;background:var(--s1);color:var(--fg);font:600 13px/1 var(--mb-ui);cursor:pointer;}
.lm .gf-day[aria-pressed="true"]{background:var(--acc-fill);color:var(--on-acc);}
.lm .gf-day:disabled{background:none;color:var(--fg3);opacity:.45;cursor:default;}
.lm .gf-chip:focus-visible,.lm .gf-day:focus-visible{outline:2px solid var(--acc);outline-offset:2px;}
.lm .gf-doors{margin-top:12px;}
.lm .gf-res .lm-sec{align-items:baseline;}
.lm .gf-count{font:500 13.5px/1 var(--mb-ui);color:var(--fg3);}
.lm .gf-grid{display:grid;grid-template-columns:1fr;gap:16px;}
.lm .gf-card{display:flex;flex-direction:column;border-radius:22px;overflow:hidden;box-shadow:inset 0 0 0 1px var(--lm-line);background:var(--bg);}
.lm .gf-card[hidden]{display:none;}
.lm .gf-cov{position:relative;display:block;}
.lm .gf-kind{position:absolute;left:14px;top:14px;padding:6px 10px;border-radius:12px;background:var(--bg);color:var(--cx-h);font:650 12px/1 var(--mb-ui);}
.lm .gf-b{display:flex;flex-direction:column;flex:1;padding:16px 18px 18px;}
.lm .gf-n{margin:0;font-family:var(--mb-serif);font-size:23px;line-height:1.15;font-weight:var(--lm-dw,400);letter-spacing:-.01em;}
.lm .gf-n a{color:var(--fg);text-decoration:none;}
.lm .gf-n a:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:6px;}
.lm .gf-a{margin:6px 0 0;font:400 14.5px/1.45 var(--mb-ui);color:var(--fg2);text-wrap:pretty;}
.lm .gf-m{display:flex;flex-direction:column;gap:7px;margin:14px 0 0;padding:0;list-style:none;}
.lm .gf-m li{display:flex;align-items:flex-start;gap:9px;font:400 13.5px/1.35 var(--mb-ui);color:var(--fg);}
.lm .gf-m .lm-ic{flex:none;margin-top:1px;color:var(--fg3);}
.lm .gf-act{display:flex;align-items:center;gap:12px;margin-top:auto;padding-top:16px;}
.lm .gf-act form{display:flex;}
.lm .gf-act .lm-cpill{width:auto;height:40px;padding:0 20px;}
.lm .gf-hint{font:400 12.5px/1.3 var(--mb-ui);color:var(--fg3);}
.lm .gf-empty{padding:28px 0 8px;text-align:center;}
.lm .gf-empty p{margin:0 0 12px;font:400 15px/1.4 var(--mb-ui);color:var(--fg2);}
.lm .gf-foot{margin-top:36px;padding:22px 20px;border-radius:22px;background:var(--s1);}
.lm .gf-ft{margin:0;font:400 21px/1.25 var(--mb-serif);color:var(--fg);}
.lm .gf-foot p{margin:6px 0 14px;font:400 14px/1.45 var(--mb-ui);color:var(--fg2);}
.lm .gf-foot .lm-cpill{background:var(--bg);}
.lm .gf-none-open{margin-top:24px;}
.lm .gf-none-open .cx-quiet{margin-bottom:12px;}
/* Connect's week: a tiny flyer beside an event's time; Show N more */
.lm .cx-fly{flex:none;display:block;width:36px;height:46px;border-radius:7px;overflow:hidden;background:var(--s1);box-shadow:0 0 0 1px var(--lm-line);}
.lm .cx-fly img{display:block;width:100%;height:100%;object-fit:cover;}
.lm .cx-wkmore>summary{display:inline-flex;align-items:center;gap:6px;min-height:44px;margin-top:2px;padding:0 2px;list-style:none;cursor:pointer;
  color:var(--acc);font:600 15px/1 var(--mb-ui);}
.lm .cx-wkmore>summary::-webkit-details-marker{display:none;}
.lm .cx-wkmore>summary .lm-ic{transform:rotate(90deg);}
.lm .cx-wkmore[open]>summary .lm-ic{transform:rotate(-90deg);}
.lm .cx-wkmore .cx-le,.lm .cx-wkmore[open] .cx-mo{display:none;}
.lm .cx-wkmore[open] .cx-le{display:inline;}
.lm .cx-wkmore>summary:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:8px;}

/* Coming up (All events) */
.lm .ev-strip{display:flex;gap:4px;margin:18px -20px 0;padding:0 20px 4px;overflow-x:auto;scroll-snap-type:x proximity;scroll-padding:0 20px;
  scrollbar-width:none;}
.lm .ev-strip::-webkit-scrollbar{display:none;}
.lm .ev-strip .cx-sd{flex:none;width:48px;scroll-snap-align:start;}
.lm .ev-mon{flex:none;display:flex;align-items:center;margin:8px 4px;padding-left:8px;border-left:1px solid var(--lm-line);
  font:600 12px/1 var(--mb-ui);color:var(--fg2);}
.lm .ev-mh{margin:30px 0 0;font:400 28px/1.1 var(--mb-serif);letter-spacing:-.01em;color:var(--fg);}
.lm .ev-day{scroll-margin-top:72px;}
.lm .ev-it{position:relative;display:grid;grid-template-columns:auto minmax(0,1fr);gap:12px;align-items:start;
  padding:16px 0 16px 14px;border-bottom:1px solid var(--lm-line);}
.lm .ev-it::before{content:"";position:absolute;left:0;top:18px;bottom:18px;width:3px;border-radius:2px;background:var(--cx-h);}
.lm .ev-day .ev-it:last-child{border-bottom:0;}
.lm .ev-it .cx-time{padding-top:2px;}
.lm .ev-main{min-width:0;}
/* three quarters of the old card's flyer (Kevin, 2026-12-09: a quarter smaller) */
.lm .ev-fly{display:block;width:75%;max-width:315px;margin:2px 0 12px;border-radius:14px;overflow:hidden;background:var(--s1);
  box-shadow:0 0 0 1px var(--lm-line);}
.lm .ev-fly img{display:block;width:100%;height:auto;}
.lm .ev-fly:focus-visible{outline:2px solid var(--acc);outline-offset:2px;}
.lm .ev-th{position:relative;}
.lm .ev-th h4{margin:0;font:650 16.5px/1.3 var(--mb-ui);color:var(--fg);text-wrap:pretty;}
.lm .ev-it.has-share .ev-th{padding-right:36px;}
.lm .ev-th .lm-evshare{top:-11px;right:-10px;}
.lm .ev-main .lm-evp{margin-top:3px;}
.lm .ev-main .lm-evrow{margin-top:12px;}
.lm .ev-main .mpe{margin-top:12px;}
.lm .ev-main .lm-evst{margin-top:8px;}
.lm .ev-more{display:flex;flex-wrap:wrap;align-items:center;gap:2px 20px;margin-top:8px;}
.lm .ev-more .lm-serve{margin:0;}
.lm .ev-more .lm-serve[open]{flex-basis:100%;}
.lm .ev-cal{display:inline-flex;align-items:center;gap:6px;min-height:40px;font:650 13.5px/1 var(--mb-ui);color:var(--fg2);
  text-decoration:none;}
.lm .ev-cal:hover{color:var(--fg);}
.lm .ev-cal:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:6px;}
.lm .ev-dlg{width:min(92vw,440px);max-height:94vh;padding:0;border:0;border-radius:20px;background:var(--bg);color:var(--fg);
  overflow:visible;}
/* the dim behind the sheet is dark in every look, as a photo viewer's is */
.lm .ev-dlg::backdrop{background:color-mix(in srgb,black 64%,transparent);}
.lm .ev-dlg img{display:block;width:100%;height:auto;max-height:min(62vh,560px);object-fit:contain;background:var(--s1);
  border-radius:20px 20px 0 0;}
.lm .ev-dlg img[hidden]{display:none;}
.lm .ev-dp{padding:18px 20px 20px;}
.lm .ev-dp h2{margin:0;padding-right:28px;font:400 24px/1.15 var(--mb-serif);color:var(--fg);text-wrap:pretty;}
.lm .ev-dp p{margin:6px 0 0;font:500 14px/1.4 var(--mb-ui);color:var(--fg2);}
.lm .ev-dbtns{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px;}
.lm .ev-dbtns .lm-btn{flex:1 1 160px;}
.lm .ev-dbtns .lm-btn:focus-visible{outline:2px solid var(--acc);outline-offset:2px;}
.lm .ev-x{position:absolute;top:-14px;right:-14px;width:44px;height:44px;border:0;border-radius:50%;display:grid;place-items:center;
  background:var(--bg);color:var(--fg);box-shadow:0 0 0 1px var(--lm-line);cursor:pointer;}
.lm .ev-x:focus-visible{outline:2px solid var(--acc);outline-offset:2px;}
@media (max-width:420px){.lm .ev-x{top:8px;right:8px;}}
@media (prefers-reduced-motion:no-preference){.lm .cx-wkmore>summary .lm-ic{transition:transform .2s ease;}}
@media (min-width:560px){.lm .gf-grid{grid-template-columns:1fr 1fr;gap:14px;}.lm .gf-n{font-size:21px;}}
@media (max-width:350px){.lm .gf-dbtns{gap:3px;}.lm .gf-day{width:32px;height:32px;}.lm .cx-time{width:40px;}.lm .cx-gc{width:136px;}
  .lm .gf-t{font-size:32px;}}
@media (prefers-reduced-motion:no-preference){.lm .cx-gc .cx-crest,.lm .gf-cov .cx-crest{transition:transform .2s ease;}
  .lm .cx-gc:active .cx-crest{transform:scale(.97);}.lm .gf-chip,.lm .gf-day{transition:background-color .15s,color .15s;}}
""")
