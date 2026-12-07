"""chief_serving_spots.py — Chief fills an open serving spot, through the serving page's own routes.

Kevin, 2026-11-26 (through KAI): "start the serving-spot skill as you proposed": Chief could see an open
spot on the volunteers' week ("the 9:00 sound spot is open") but couldn't ask anyone to take it. The
serving page (Who serves when, sunday_planning) already asks one person, offers a spot to the whole team,
takes an ask back and fills the coming weeks. These are those buttons, from a chat:

    serving_spot .......... {day?, time?, place?}: one service's spots for a place, who holds each, and
                            who on the team could take one, best first (the page's own order: free and not
                            away, trained before learning, fewest Sundays that month). No place: the open
                            spots that day on the teams this login schedules, and the speaker's own spots
                            that day. {me: true, weeks?}: the speaker's own serving in the coming weeks.
                            Changes nothing.
    ask_to_serve .......... {day?, time?, place, person, slot?}: ask one person on the team.
    offer_serving_spot .... {day?, time?, place, slot?}: offer it to everyone on the team who's trained
                            and free; the first yes takes it.
    take_back_serving_ask . {day?, time?, place, person?} | {fill: true}: take an ask back (never a yes),
                            or a fill's asks that haven't gone out yet.
    fill_serving_spots .... {weeks?, team?}: ask people for every open spot in the coming weeks, fairly.
    add_to_serving_team ... {place, person, level?}: put one of the church's people on a place's team
                            (trained, or learning), the page's "who's on this place". Nobody is asked to
                            serve by it. Kevin's seventh test call, 2026-11-30: "Put me on the greeter team
                            for this Sunday" could only be answered "isn't on Welcome, add them on the page".

NEVER A RULE OF ITS OWN. Every write IS the page's route, called as the signed-in login
(sunday_planning.ask, offer, take_back, fill, unfill, set_trained): its switch (_gate), who may schedule which team
(_scheduler, _place_gate: the owner and Admins every team, otherwise the duties that schedule a team's
door), and its checks before anything is written (on the team, not away that Sunday, not on another place
at that hour, the team's Sundays a month, a yes is never overwritten). The read is the page's own board
(_Board.candidates) behind the same gates as the ask, so Chief only suggests where it could ask. Chief adds
one rule that only narrows: it never takes back someone's yes (taking someone off a Sunday they agreed to
is a conversation first, then the page), as a team's own leader can't either (sunday_leading.take_back).

ASKED IS NOT FILLED. An ask goes out on the serving sweep (every 15 minutes, outside the church's quiet
hours), so until then it can be taken back unseen. Every receipt says the spot is asked and waiting for
an answer, never that it is filled.

THE SWITCH. CHIEF_SERVING_SPOTS = off | owner (the default: the platform owner's own church, Love City
first, as church_skills' owner mode) | on. Under it, the page's own SUNDAY_PLANNING. Someone signed in at
the keyboard, never an unattended run or an outside agent (registry chief_only; action tags, never native
write tools). A write on a tainted turn waits for the person to say it again. How to use them rides the
turn's tail only where it is open (turn_line), never a cached segment.

Names are the church's own records (its people and its teams). A spot's note is someone's own words and
is never read here.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

NAV = {"tab": "operate", "sub": "serve-schedule"}
NOT_ON = "Asking people to serve through Chief isn't switched on for this church yet."
PAGE_OFF = "Who serves when isn't switched on here yet."
SEND_WORDS = "It goes out on the next send, within about 15 minutes and outside the church's quiet hours"
WRITES = frozenset({"ask_to_serve", "offer_serving_spot", "take_back_serving_ask", "fill_serving_spots",
                    "add_to_serving_team"})
READS = frozenset({"serving_spot"})
VERBS = tuple(sorted(READS | WRITES))
SHOW_FREE = 8               # people who could take a spot, at most, in a read
SHOW_NOT = 6                # people who can't, at most
FILL_IDS_MAX = 400          # the unfill route's own limit
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m?\.?\s*$", re.I)

TOOL = {
    "name": "serving_spot",
    "description": ("Only where the turn's SERVING SPOTS line shows: one service's serving spots for a place (who "
                    "holds each: open, asked, said yes) and who on the team could take an open one, best first, as "
                    "Who serves when shows them. With no place: the open spots that day, and your own. With me: "
                    "true, the person you are talking with's own serving in the coming weeks: every Sunday they're "
                    "asked for, answered or not, or said yes to, and the places they're on. Changes nothing. For "
                    "\"who could do sound Sunday?\", \"what's still open this Sunday?\", or (me: true) \"when am I "
                    "serving?\" and a role lesson's \"your week\"."),
    "input_schema": {"type": "object", "properties": {
        "day": {"type": "string", "description": "The service's day, YYYY-MM-DD; the coming Sunday unless said"},
        "time": {"type": "string", "description": "The service's time, as 9:00am, when that day has more than one"},
        "place": {"type": "string", "description": "The spot, as Sound or Greeters, or \"Team: Place\""},
        "me": {"type": "boolean", "description": "true: the asker's own serving, from today, instead of one service"},
        "weeks": {"type": "integer", "description": "With me: how many Sundays ahead, 1 to 8; 4 unless said"}}},
}
MY_WEEKS = 4


# ─── Small things ─────────────────────────────────────────────────────

def _sp():
    import sunday_planning
    return sunday_planning


def _plain(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _join(words: List[str]) -> str:
    words = [w for w in words if w]
    if len(words) <= 2:
        return " and ".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def _key(v: Any) -> str:
    from chief_event_volunteers import _key as key
    return key(v)


def _stem(k: str) -> str:
    from chief_event_volunteers import _stem as stem
    return stem(k)


def _first(name: Any) -> str:
    return _plain(name).split(" ")[0] or "them"


def _clock(hhmm: str) -> str:
    """'09:00' → '9:00am', '18:30' → '6:30pm'."""
    try:
        h, m = (int(x) for x in str(hhmm).split(":")[:2])
    except (TypeError, ValueError):
        return str(hhmm or "")
    return f"{(h % 12) or 12}:{m:02d}{'am' if h < 12 else 'pm'}"


def _when(svc: Dict[str, Any]) -> str:
    """'Sunday, Nov 29 at 9:00am (Sunday service)'."""
    try:
        d = date.fromisoformat(svc["day"])
        day = f"{d.strftime('%A')}, {d.strftime('%b')} {d.day}"
    except (KeyError, TypeError, ValueError):
        day = str(svc.get("day") or "that day")
    title = _plain(svc.get("title"))
    return f"{day} at {_clock(svc.get('time') or '')}" + (f" ({title})" if title else "")


_TEAM_WORD = re.compile(r"\bteam$", re.I)


def _arrive(team: Dict[str, Any]) -> str:
    """' The Welcome team arrives by 10:30am.' from the team's own arrive-by time (Volunteers, Teams), else ''.
    Kevin, 2026-12-03: "Love City's service starts at 11:00 AM, and leaders must be there by 10:30 AM"."""
    at = team.get("call_time")
    if not at:
        return ""
    name = _plain(team.get("name")) or "serving"
    who = name if _TEAM_WORD.search(name) else name + " team"
    return f" The {who} arrives by {_clock(at)}."


def _short(svc: Dict[str, Any]) -> str:
    try:
        d = date.fromisoformat(svc["day"])
        return f"{d.strftime('%a')} {d.strftime('%b')} {d.day} {_clock(svc.get('time') or '')}"
    except (KeyError, TypeError, ValueError):
        return str(svc.get("day") or "")


def _fail(atype: str, msg: str) -> Dict[str, Any]:
    said = _plain(msg)
    said = (said[:1].upper() + said[1:]) if said else "That couldn't be done just now."
    return {"type": atype, "result": f"Failed: {said}", "label": said[:120], "failed": True, "nav": NAV}


def _said(e: HTTPException, atype: str) -> str:
    """A refusal in the page's own words; a write adds that nothing changed."""
    words = _plain(e.detail)
    if e.status_code == 404 and words in ("Not Found", "business not found"):
        return PAGE_OFF
    if e.status_code >= 500 or not words:
        return "That couldn't be done just now. Try again in a minute."
    words = words if words[-1:] in ".?!" else words + "."
    return f"{words} Nothing changed." if atype in WRITES else words


# ─── The switch, and who is at the keyboard ───────────────────────────

def mode() -> str:
    m = (os.environ.get("CHIEF_SERVING_SPOTS") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(business_id: Any) -> bool:
    """Off; the platform owner's own church (member_asks.platform_church, kept ten minutes); or every church.
    A read that fails is a no."""
    m = mode()
    if m == "off" or not business_id:
        return False
    if m == "on":
        return True
    try:
        import member_asks
        return bool(member_asks.platform_church(business_id))
    except Exception:  # noqa: BLE001 — can't tell: off
        return False


def _tainted() -> bool:
    try:
        from chief_of_staff import untrusted_taint
        return bool(untrusted_taint())
    except Exception:  # noqa: BLE001 — unread is not a yes
        return True


def _open(atype: str, biz: Any, action: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str, Any]:
    """(a refusal or None, the church's id, the signed-in login as an AuthedUser). Someone signed in, never
    unattended; the switch (off: nothing is read); a church; the switch open for it; the page's own switch
    for this login; and only then a write on a tainted turn held."""
    if action.get("_unattended"):
        return _fail(atype, "serving spots are asked for only when someone at the church asks."), "", None
    import chief_church_assignments as cca
    uid = cca._turn_user()
    if not uid:
        return _fail(atype, "serving spots are for someone signed in to the church's office."), "", None
    if mode() == "off":
        return _fail(atype, NOT_ON), "", None
    import sb_clients
    bid = str((biz or {}).get("id") or "")
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{_sp()._q(bid)}&select=id,type,settings&limit=1")
    if not isinstance(rows, list):
        return _fail(atype, "the church couldn't be read just now. Try again in a minute."), "", None
    import church_follow_up as cfu
    if not rows or not cfu.is_church(rows[0]):
        return _fail(atype, "serving spots are for churches."), "", None
    if not church_open(bid):
        return _fail(atype, NOT_ON), "", None
    import chief_church_schedule as ccs
    email = ccs._email(uid) if _sp().mode() == "owner" else ""
    if email is None:
        return _fail(atype, "whether Who serves when is on couldn't be checked just now. Try again."), "", None
    from auth_supabase import AuthedUser
    user = AuthedUser(id=uid, email=email or "", role="authenticated")
    if not _sp().open_to(user):
        return _fail(atype, PAGE_OFF), "", None
    if atype in WRITES and _tainted():
        return ({"type": atype, "failed": True, "needs_confirmation": True, "nav": NAV,
                 "result": ("Failed: HELD — something read this turn was someone else's words, so this waits for "
                            "the person. Read back exactly who and which spot, and ask them to say it again; then "
                            "send the same tag. Don't say anyone was asked."),
                 "label": "Before I ask anyone to serve, say it once more. Nobody has been asked yet."}, "", None)
    return None, bid, user


# ─── Naming the service, the spot and the person ─────────────────────

def _coming_sunday(bid: str) -> str:
    sp = _sp()
    today = sp._now().astimezone(sp._zone(bid)).date()
    return sp._sunday_on_or_after(today).isoformat()


def _time_of(raw: Any) -> Optional[str]:
    """'9', '9am', '9:30 pm', '18:00' → 'HH:MM'; None when it isn't a time."""
    s = _plain(raw).lower()
    m = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    m = _TIME.match(s)
    if m:
        h, mins = int(m.group(1)), int(m.group(2) or 0)
        if 1 <= h <= 12 and mins < 60:
            h = (h % 12) + (12 if m.group(3).lower() == "p" else 0)
            return f"{h:02d}:{mins:02d}"
    m = re.match(r"^(\d{1,2})$", s)
    if m and int(m.group(1)) < 24:
        return f"{int(m.group(1)):02d}:00"
    return None


def _service(bid: str, action: Dict[str, Any]):
    """(the page's board for that week, the one service asked for). A day with no service, or more than one
    and no time or title that picks one, is a 400 that names what is there."""
    sp = _sp()
    day = _plain(action.get("day")) or _coming_sunday(bid)
    if not _DAY.match(day):
        raise HTTPException(400, "Say the day as a date, like 2026-11-29")
    try:
        date.fromisoformat(day)
    except ValueError:
        raise HTTPException(400, "Say the day as a date, like 2026-11-29")
    board = sp._Board(bid, day, 1)
    that_day = [s for s in board.services if s["day"] == day]
    if not that_day:
        later = [s for s in board.services if s["day"] > day][:3]
        tail = f" The next {'is' if len(later) == 1 else 'are'} {_join([_when(s) for s in later])}." if later else ""
        raise HTTPException(400, f"Nothing is on Who serves when on {day}.{tail}")
    if len(that_day) == 1:
        return board, that_day[0]
    said = _plain(action.get("time"))
    at = _time_of(said) if said else None
    # "9" or "9:30" may mean the afternoon too; "9am" and "18:00" mean only what they say (Codex review).
    either = bool(at) and not re.search(r"[ap]\.?\s*m?\.?\s*$", said.lower()) and int(at[:2]) < 12 and (
        ":" not in said or int(said.split(":")[0]) < 12)
    hits = [s for s in that_day if at and (s["time"] == at or (either and s["time"] ==
                                                                f"{int(at[:2]) + 12:02d}{at[2:]}"))]
    if not hits and said:
        k = _stem(_key(said))
        hits = [s for s in that_day if k and k in _stem(_key(s.get("title")))]
    if len(hits) == 1:
        return board, hits[0]
    raise HTTPException(400, f"That day has {_join([_when(s) for s in that_day])}: say which time")


def _place(board, svc: Dict[str, Any], raw: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(its team, the place) among the teams serving at this service, by name: any case, singular or plural,
    "Team: Place" or "Place (Team)" when two teams have one, or a team that has one place. Never guessed."""
    sp = _sp()
    said = _plain(raw)
    if not said:
        raise HTTPException(400, "Which spot? Say the place, as Sound or Greeters")
    teams = [t for t in board.teams if sp.serves(svc, t)]
    pairs = [(t, p) for t in teams for p in t["places"]]
    if not pairs:
        raise HTTPException(400, "No serving team has places for that service yet")
    team_said, place_said = "", said
    m = re.match(r"^(.+?)\s*\((.+)\)\s*$", said)
    if m:
        place_said, team_said = m.group(1), m.group(2)
    elif ":" in said:
        team_said, _, place_said = said.partition(":")
    want = _stem(_key(place_said))
    hits = [(t, p) for t, p in pairs if _stem(_key(p["name"])) == want]
    if team_said:
        hits = [(t, p) for t, p in hits if _stem(_key(t["name"])) == _stem(_key(team_said))]
    if not hits:
        whole = [(t, p) for t, p in pairs if _stem(_key(t["name"])) == want]
        if len(whole) == 1:
            hits = whole
    if len(hits) == 1:
        return hits[0]
    if hits:
        both = _join([t["name"] + ": " + p["name"] for t, p in hits])
        raise HTTPException(400, f"“{said[:60]}” could be {both}: say which, as "
                                 f"\"{hits[0][0]['name']}: {hits[0][1]['name']}\"")
    names = _join([f"{p['name']} ({t['name']})" for t, p in pairs][:15])
    raise HTTPException(400, f"“{said[:60]}” isn't a place on the teams serving then. They are: {names}")


def _spots(board, svc: Dict[str, Any], place: Dict[str, Any]) -> List[Tuple[int, Optional[Dict[str, Any]]]]:
    import serve_dates as sd
    return [(slot, board.holder(svc["id"], place["id"], slot)) for slot in range(1, sd.needed(svc, place) + 1)]


def _is_open(row: Optional[Dict[str, Any]]) -> bool:
    """A spot nobody holds: no row, or a no."""
    return row is None or row.get("status") == "no"


def _names(team: Dict[str, Any]) -> Dict[str, str]:
    return {str(p["contact_id"]): p["name"] for p in team.get("people") or []}


def _spot_words(row: Optional[Dict[str, Any]], names: Dict[str, str], me: str = "") -> str:
    """How one spot stands. `me`: the speaker's own record, said as "you" (Kevin's eleventh test call: his own
    unanswered ask read as his name, and Chief told him "You're already on the list")."""
    if row is None:
        return "open"
    status = row.get("status")
    who = names.get(str(row.get("contact_id") or ""), "someone")
    yours = bool(me) and str(row.get("contact_id") or "") == str(me)
    if yours:
        who = f"you ({who})"
    if status == "offered":
        return "offered to the team, nobody has taken it yet"
    if status == "asked":
        return (f"{who}, asked, " + ("waiting for an answer" if row.get("notified_at") else "not sent yet")
                + (": your own ask, so you aren't on it until you say yes, and putting you on makes it your yes"
                   if yours else ""))
    if status == "yes":
        return f"{who}, said yes"
    if status == "no":
        return f"open ({who} said no)"
    return f"{who}, {status or 'on it'}"


def _my_id(bid: str, user: Any) -> str:
    """The speaker's own record's id, or "" when they have none (a read never fails over it)."""
    try:
        return str(_church_person(bid, user, "me").get("id") or "")
    except Exception:  # noqa: BLE001
        return ""


def _person(team: Dict[str, Any], raw: Any, bid: str = "", user: Any = None) -> Dict[str, Any]:
    """One person on the team, by what was said; anyone else is added to it first (add_to_serving_team).
    "me" is the signed-in person's own record, when they are on the team."""
    import chief_church_assignments as cca
    rows = [{"id": str(p["contact_id"]), "name": p["name"], "why": team["name"]} for p in team.get("people") or []]
    if not _plain(raw):
        raise HTTPException(400, "Who should be asked? Say their name")
    import chief_text_me
    if _plain(raw).lower() in chief_text_me.ME and bid and user is not None:
        mine = _church_person(bid, user, raw)
        on_it = next((r for r in rows if r["id"] == mine["id"]), None)
        if on_it:
            return on_it
        raise HTTPException(400, f"{mine['name']} isn't on {team['name']} yet. I can add you to the team first if "
                                 f"you want that")
    if bid and user is not None and not any(_key(r["name"]) == _key(raw) for r in rows):
        # Named by their own name and not found under it: the speaker's record may carry another name.
        try:
            mine = _church_person(bid, user, raw)
        except HTTPException:
            mine = None
        if mine and mine.get("me"):
            on_it = next((r for r in rows if r["id"] == mine["id"]), None)
            if on_it:
                return on_it
    if not rows:
        raise HTTPException(400, f"Nobody is on {team['name']} yet. Add people to the team on Who serves when first")
    try:
        return cca.pick(rows, raw)
    except HTTPException as e:
        if "isn't anyone you can act for" in str(e.detail) or "nobody is under you" in str(e.detail):
            raise HTTPException(400, f"“{_plain(raw)[:60]}” isn't on {team['name']} yet. I can add them to the "
                                     f"team first if you want that, or ask someone who is already on it")
        raise


def _slot(action: Dict[str, Any], spots: List[Tuple[int, Optional[Dict[str, Any]]]], place: Dict[str, Any],
          names: Dict[str, str]) -> int:
    """The spot asked for, else the first open one. None open: a 400 that says who holds each."""
    raw = action.get("slot")
    if raw not in (None, ""):
        if isinstance(raw, bool) or not isinstance(raw, (int, str)) or not str(raw).strip().isdigit():
            raise HTTPException(400, "The spot is a number, as 1 or 2")
        return int(raw)
    free = [slot for slot, row in spots if _is_open(row)]
    if free:
        return free[0]
    held = "; ".join(f"spot {slot}: {_spot_words(row, names)}" for slot, row in spots)
    raise HTTPException(409, f"Every {place['name']} spot then is taken ({held}). To ask someone else, take an "
                             f"ask back first")


# ─── The read ─────────────────────────────────────────────────────────

def _mine_word(row: Dict[str, Any], zone: Any) -> str:
    """How one of the speaker's own spots stands, said to them."""
    status = row.get("status")
    if status == "yes":
        return "you said yes"
    if status == "no":
        return "you said no"
    sent = ""
    try:
        at = datetime.fromisoformat(str(row.get("notified_at")).replace("Z", "+00:00")).astimezone(zone)
        sent = f" (it went to you {at.strftime('%a')}, {at.strftime('%b')} {at.day})"
    except (TypeError, ValueError):
        pass
    if row.get("notified_at"):
        return f"you were asked and haven't answered yet{sent}: you aren't on it until you say yes"
    return "you're asked, and it hasn't gone to you yet: you aren't on it until you say yes"


def _my_serving(bid: str, user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    """The speaker's own serving in the coming weeks: every service they're asked for (answered or not) or said yes
    to, and the places they're on. Their own, so no scheduling duty is needed to read it. Kevin's twelfth test
    call (2026-12-04): "teach me my role", part 2, "your week", listed the church's open spots and never said he
    had been asked to usher that Sunday and hadn't answered, or that he was on Usher the Sunday after."""
    sp = _sp()
    sp._gate(user)
    me = _my_id(bid, user)
    if not me:
        return {"result": ("Your login isn't tied to a person on the church's roll yet, so no serving of yours is "
                           "recorded. The owner or an Admin can link it in Logins & areas."), "label": "Your serving"}
    try:
        weeks = int(action.get("weeks") or MY_WEEKS)
    except (TypeError, ValueError):
        weeks = MY_WEEKS
    weeks = max(1, min(weeks, sp.MAX_WEEKS))
    day = _plain(action.get("day")) or None
    board = sp._Board(bid, day, weeks)
    zone = sp._zone(bid)
    window = {s["id"]: s for s in board.services}
    order = {s["id"]: i for i, s in enumerate(board.services)}
    rows = sorted((r for r in board.rows if str(r.get("contact_id") or "") == me and str(r.get("service_id")) in window
                   and r.get("status") in ("asked", "yes", "no")),
                  key=lambda r: (order[str(r["service_id"])], board.place_name.get(str(r["position_id"]), "")))
    lines = []
    for r in rows:
        svc, team = window[str(r["service_id"])], board.place_team.get(str(r["position_id"])) or {}
        place = board.place_name.get(str(r["position_id"]), "a place")
        lines.append(f"- {place} ({_plain(team.get('name')) or 'a team'}), {_when(svc)}: {_mine_word(r, zone)}."
                     + (_arrive(team) if r.get("status") in ("asked", "yes") else ""))
    span = (f"{_short(board.services[0])} to {_short(board.services[-1])}" if board.services
            else f"the next {weeks} Sunday{'' if weeks == 1 else 's'}")
    head = (f"Your own serving, {span}:" if lines
            else f"Your own serving, {span}: nothing. Nobody has asked you, and you haven't said yes to any of them.")
    on = []
    for t in board.teams:
        for pl in t["places"]:
            mine = next((x for x in pl.get("people") or [] if str(x.get("contact_id")) == me), None)
            if mine:
                level = "still learning it" if mine.get("level") == "learning" else "trained"
                on.append(f"{pl['name']} ({t['name']}, {level})")
    tail = [("Places you're on: " + "; ".join(on) + ".") if on else "You aren't on any serving place yet."]
    return {"result": "\n".join([head] + lines + tail),
            "label": f"Your serving, {len(rows)} Sunday spot{'' if len(rows) == 1 else 's'}"[:80]}


def _yours_that_day(board, svc: Dict[str, Any], me: str) -> List[str]:
    """The speaker's own spots at this service, asked or said yes, on any team: theirs to hear whether or not they
    schedule it, and whether or not the place still has an open spot."""
    sp = _sp()
    out = []
    if not me:
        return out
    for t in board.teams:
        if not sp.serves(svc, t):
            continue
        names = _names(t)
        for p in t["places"]:
            for s, r in _spots(board, svc, p):
                if r and str(r.get("contact_id") or "") == me and r.get("status") in ("asked", "yes"):
                    out.append(f"{p['name']} ({t['name']}), spot {s}: {_spot_words(r, names, me)}")
    return out


def yours_at(bid: str, user: Any, service_id: Any, day: str) -> str:
    """The speaker's own spots at one service, as a line for another read (the Sunday hub's This Sunday): "Yours
    that day: Greeter (Welcome), spot 1: you (Lee Ford), said yes." '' when they have none, and on any failure: a
    read never fails over it. Kevin's thirteenth test call (2026-12-06): the hub read gave Welcome's one yes as a
    count, and Chief said "Only one Welcome volunteer has said yes." It was him."""
    try:
        me = _my_id(bid, user)
        if not me:
            return ""
        board = _sp()._Board(bid, day, 1)
        svc = next((s for s in board.services if str(s.get("id")) == str(service_id)), None)
        yours = _yours_that_day(board, svc, me) if svc else []
        return ("Yours that day: " + "; ".join(yours) + ".") if yours else ""
    except Exception as e:  # noqa: BLE001
        print(f"[chief_serving_spots] whose spots weren't read: {type(e).__name__}", flush=True)
        return ""


def _read_spot(bid: str, user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    if action.get("me") in (True, "true", "yes", 1):
        return _my_serving(bid, user, action)
    sp = _sp()
    sp._gate(user)
    board, svc = _service(bid, action)
    who = sp._scheduler(bid, user)
    when = _when(svc)
    me = _my_id(bid, user)
    if not _plain(action.get("place")):
        mine = [t for t in board.teams if sp.serves(svc, t) and (not who["office"] or t["owner"] in who["owners"])]
        lines, n_open = [], 0
        for t in mine:
            names = _names(t)
            for p in t["places"]:
                spots = _spots(board, svc, p)
                free = sum(1 for _, row in spots if _is_open(row))
                if free:
                    n_open += free
                    lines.append(f"- {p['name']} ({t['name']}): {free} of {len(spots)} open; "
                                 + "; ".join(f"spot {s}: {_spot_words(r, names, me)}" for s, r in spots))
        if not mine:
            raise HTTPException(403, sp._refusal(bid, sp.VOLUNTEERS))
        head = f"Open serving spots, {when}: {n_open}" + ("" if n_open else ", every spot is asked or taken")
        lines += [_arrive(t).strip() for t in mine if t.get("call_time")]
        yours = _yours_that_day(board, svc, me)
        if yours:
            lines.append("Yours that day: " + "; ".join(yours) + ".")
        return {"result": "\n".join([head + "."] + lines), "label": f"{n_open} open, {_short(svc)}"[:80]}
    team, place = _place(board, svc, action.get("place"))
    sp._place_gate(bid, who, team["group_id"])
    names = _names(team)
    spots = _spots(board, svc, place)
    if not spots:
        raise HTTPException(409, f"{place['name']} isn't needed for {svc.get('title') or 'that service'}")
    holding = {str(r.get("contact_id")) for _, r in spots if r and r.get("status") in ("asked", "yes")}
    free, cant = [], []
    for c in board.candidates(svc["id"], place["id"]):
        if c["contact_id"] in holding:
            continue
        if c["ok"]:
            how = {"trained": "trained", "learning": "still learning it"}.get(c["trained"], "not trained for it yet")
            free.append(f"{c['name']} ({how}, {c['load']} Sunday{'' if c['load'] == 1 else 's'} this month)")
        else:
            why = ("away that day" if c["away"] else f"already on {c['clash']} then" if c["clash"]
                   else f"at {c['load']} of {c['at_most']} Sundays this month")
            cant.append(f"{c['name']} ({why})")
    lines = [f"{place['name']} ({team['name']}), {when}: "
             + "; ".join(f"spot {s}: {_spot_words(r, names, me)}" for s, r in spots) + "." + _arrive(team)]
    if free:
        lines.append("Could take it, best first: " + "; ".join(free[:SHOW_FREE])
                     + (f"; and {len(free) - SHOW_FREE} more" if len(free) > SHOW_FREE else "") + ".")
    else:
        lines.append(f"Nobody on {team['name']} is free for it.")
    if cant:
        lines.append("Can't: " + "; ".join(cant[:SHOW_NOT]) + (f"; and {len(cant) - SHOW_NOT} more"
                                                              if len(cant) > SHOW_NOT else "") + ".")
    return {"result": "\n".join(lines), "label": f"{place['name']}, {_short(svc)}"[:80]}


# ─── The writes: the page's own routes ────────────────────────────────

def _mine(bid: str, user: Any, action: Dict[str, Any]):
    """(board, service, team, place), once the page says this login may change that team: its own
    _scheduler and _place_gate, before anything about who holds the spot is said. The route checks again."""
    sp = _sp()
    sp._gate(user)
    board, svc = _service(bid, action)
    who = sp._scheduler(bid, user)
    team, place = _place(board, svc, action.get("place"))
    # The routes' own gate for scheduling one team (ask, offer, take back, fill: schedule=True), so a team's own
    # leader schedules their team here too, as on the page.
    sp._place_gate(bid, who, team["group_id"], schedule=True)
    return board, svc, team, place


def _is_speaker(bid: str, user: Any, person: Dict[str, Any]) -> bool:
    """Is this person the one Chief is talking with (chief_text_me.own_record)? Then the receipt says "you":
    Kevin's tenth test call heard "I've asked Pastor KMJ to serve" and "Added Pastor KMJ", said to Pastor KMJ.
    Can't tell: no (the name is said, as before)."""
    if person.get("me"):
        return True
    try:
        import chief_text_me
        sp = _sp()
        row = (sp._read(f"/businesses?id=eq.{sp._q(bid)}&select=id,name,type,owner_id,settings&limit=1") or [{}])[0]
        cid, _why = chief_text_me.own_record(row, getattr(user, "id", ""))
        return bool(cid) and str(cid) == str(person.get("id"))
    except Exception:  # noqa: BLE001
        return False


def _me_said(bid: str, user: Any, raw: Any) -> Optional[Dict[str, Any]]:
    """The speaker's own record when the person said is them ("me", their record's name, or the church's name
    for this login), else None. Never a search of the church's people (that is for whoever schedules). "me"
    with no record of their own is said ("I can't tell which of the church's people you are")."""
    import chief_text_me
    said = _plain(raw)
    if not said:
        return None
    if said.lower() in chief_text_me.ME:
        return _church_person(bid, user, said)
    try:
        mine = _church_person(bid, user, "me")
    except HTTPException:
        return None
    if _key(said) == _key(mine["name"]):
        return mine
    try:
        import church_over
        sp = _sp()
        row = (sp._read(f"/businesses?id=eq.{sp._q(bid)}&select=id,name,type,owner_id,settings&limit=1") or [{}])[0]
        known_as = church_over.Church(row).login_name(str(getattr(user, "id", "") or ""))
    except Exception:  # noqa: BLE001 — can't tell: not them
        return None
    return mine if known_as not in ("The owner", "An office login") and _key(known_as) == _key(said) else None


def _put_me_on(bid: str, user: Any, action: Dict[str, Any], board, svc: Dict[str, Any], team: Dict[str, Any],
               place: Dict[str, Any], mine: Dict[str, Any]) -> Dict[str, Any]:
    """Kevin, 2026-12-03: someone who may schedule this team (the pastor, an Admin, its scheduler, its own
    leader) and asks to be put on it is put on it on the first yes: one read-back, one yes, done, and no ask
    texted to themselves. Not on the place's team yet: the page's own add first (add_to_serving_team). Away,
    or on another place then: the page says so and nothing changes. An ask of theirs already there becomes
    their yes. The page's ask, with their own yes (sunday_planning.ask, "yes": only for their own record)."""
    sp = _sp()
    added = ""
    if not any(str(p.get("contact_id")) == mine["id"] for p in team.get("people") or []):
        learning = _plain(action.get("level")).lower() == "learning"
        _add(bid, user, {"place": f"{team['name']}: {place['name']}", "person": "me",
                         "level": "learning" if learning else "trained"})
        added = (f"Added you to {place['name']} ({team['name']}), "
                 f"{'still learning it' if learning else 'trained for it'}, and to the {team['name']} team. ")
        board, svc, team, place = _mine(bid, user, action)
    names = _names(team)
    spots = _spots(board, svc, place)
    held = next(((n, r) for n, r in spots if r and str(r.get("contact_id")) == mine["id"]
                 and r.get("status") in ("asked", "yes")), None)
    if held and held[1].get("status") == "yes":
        raise HTTPException(409, f"You are already on {place['name']} then, and said yes")
    slot = held[0] if held else _slot(action, spots, place, names)
    out = sp.ask({"business_id": bid, "service_id": svc["id"], "position_id": place["id"], "contact_id": mine["id"],
                  "slot": slot, "yes": True}, user)
    warn = _plain((out or {}).get("assignment", {}).get("warning"))
    said = (f"{added}You're on {place['name']} ({team['name']}), {_when(svc)}, with your own yes: no ask goes out "
            f"to you.{_arrive(team)}" + (f" Note: {warn}." if warn else ""))
    say = (f"I added you to {place['name']} and put you on it, {_when(svc)}." if added
           else f"You're on {place['name']}, {_when(svc)}.") + _arrive(team)
    # The label keeps the name: it is what the history and the actions panel show.
    return {"result": said, "label": f"Put {_first(mine['name'])} on {place['name']}, {_short(svc)}"[:80],
            "say": say, "to_me": True}


_SEEN: Dict[Tuple[str, str, str, str, str], Tuple[float, Dict[str, Any]]] = {}
SEEN_SECONDS = 120


def _seen_key(uid: str, action: Dict[str, Any]) -> Tuple[str, str, str, str, str]:
    return (uid, _key(action.get("person")), _key(action.get("place")), _plain(action.get("day")),
            _key(action.get("time")))


def for_me(biz: Any, action: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """For a held ask_to_serve whose person is the one speaking, what it will do, for its read-back:
    {"mode": "put" (they schedule that team) | "leader" (they don't), "on_team", "team", "place",
    "leaders": names}. None for anyone else, or when it can't be told (the read-back reads as before). Reads;
    call off the loop."""
    try:
        a = action if isinstance(action, dict) else {}
        if a.get("type") not in (None, "ask_to_serve"):
            return None
        refused, bid, user = _open("ask_to_serve", biz, {})
        if refused or not bid:
            return None
        mine = _me_said(bid, user, a.get("person"))
        if not mine:
            return None
        try:
            board, svc, team, place = _mine(bid, user, a)
            mode = "put"
        except HTTPException as e:
            if e.status_code != 403:
                return None
            board, svc = _service(bid, a)
            team, place = _place(board, svc, a.get("place"))
            mode = "leader"
        people = team.get("people") or []
        out = {"mode": mode, "team": team["name"], "place": place["name"],
               "on_team": any(str(p.get("contact_id")) == mine["id"] for p in people),
               "leaders": [p["name"] for p in people if p.get("leader") and str(p.get("contact_id")) != mine["id"]]}
        _SEEN[_seen_key(str(user.id), a)] = (time.monotonic(), out)
        return out
    except Exception:  # noqa: BLE001 — can't tell: the read-back reads as before
        return None


# ─── One yes to Chief's own offer ─────────────────────────────────────
# Kevin's eleventh test call (2026-12-03): "Put me on the usher's team for Sunday the 13th." Chief looked the spot
# up and asked in its own words ("...I'll put you in that spot with one action. Nothing has been sent or changed
# yet. Should I go ahead?"). His "Yes." wrote the action, which was held and read back again ("Should I put you
# on?"), and only a second "Yes." put him on. A plain yes to that offer is the yes (_put_me_on: one yes, done).
_OFFER = re.compile(r"\b(?:put|add|sign|schedule|place|slot|book)\s+you\b", re.I)
_YES_NO_ASK = re.compile(r"^\W*(?:should|shall|do\s+you\s+want|want|would\s+you\s+like|can|may|ok(?:ay)?|"
                         r"is\s+that|does\s+that|sound|ready|good\s+to|go\s+ahead|all\s+right|alright)\b", re.I)


def offered_me(reply: Any, action: Optional[Dict[str, Any]]) -> bool:
    """Did this reply offer to put the person speaking on this action's place (that day, when the action names
    one), and end on that one yes-or-no question? Words only: an offer with a choice in it ("..., or would you
    rather hand it off?"), another place, another day, or a reply that ends on anything but a question is not."""
    text = re.sub(r"\s+", " ", str(reply or "")).strip()
    a = action if isinstance(action, dict) else {}
    place = _plain(a.get("place")).split(":")[-1].strip()
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if not place or not sentences or not sentences[-1].rstrip().endswith("?"):
        return False
    last = sentences[-1]
    if not _YES_NO_ASK.search(last) or re.search(r"\bor\b", last, re.I) or not _OFFER.search(text):
        return False
    if not re.search(r"(?<![a-z])" + re.escape(place.lower()), text.lower()):
        return False
    day = _plain(a.get("day"))
    if _DAY.match(day):
        try:
            n = date.fromisoformat(day).day
        except ValueError:
            return False
        return bool(re.search(rf"(?<![\d:]){n}(?:st|nd|rd|th)?(?![\d:])", text))
    return not day or day.lower() in text.lower()


def yes_to_my_question(biz: Any, action: Optional[Dict[str, Any]]) -> bool:
    """On a call, is this turn's plain yes the caller's answer to Chief's own offer to put them on this action's
    place? Each of: the action is ask_to_serve for the person speaking (never anyone else); the turn is a plain
    yes, heard clearly and not said over Chief (chief_spoken_yes.clear_plain_yes); it is their very next turn
    after Chief's last reply ended, within chief_spoken_yes.YES_S; and that reply made the offer (offered_me).
    Reads; call off the loop. False whenever it can't tell: the action is read back and asked, as before."""
    try:
        a = action if isinstance(action, dict) else {}
        if a.get("type") != "ask_to_serve" or not _plain(a.get("place")):
            return False
        import chief_holds
        import chief_spoken_yes
        if not chief_spoken_yes.clear_plain_yes():
            return False
        refused, bid, user = _open("ask_to_serve", biz, {})
        if refused or not bid:
            return False
        uid = str(getattr(user, "id", "") or "")
        if not offered_me(chief_holds.last_reply(uid, bid, within_s=chief_spoken_yes.YES_S), a):
            return False
        return bool(_me_said(bid, user, a.get("person")))
    except Exception:  # noqa: BLE001 — can't tell: read back and asked
        return False


def seen_for_me(action: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What for_me said of this action a moment ago (the read-back's question is asked of the action alone)."""
    try:
        import chief_church_assignments as cca
        got = _SEEN.get(_seen_key(str(cca._turn_user() or ""), action or {}))
        return got[1] if got and time.monotonic() - got[0] < SEEN_SECONDS else None
    except Exception:  # noqa: BLE001
        return None


def _tell_who_schedules(church: Dict[str, Any], uid: str, team: Dict[str, Any], place: Dict[str, Any],
                        svc: Dict[str, Any], mine: Dict[str, Any]) -> List[str]:
    """A team with no leader to ask: the office logins that schedule its teams (sunday_planning.OWNER_DUTIES),
    else the pastor, each told in the office app and by email (church_schedule_tell.to_login). Their names,
    or "whoever schedules <team>" when the church's names for them can't be said; [] when nobody was reached."""
    import church_duties as cd
    import church_over as co
    import church_schedule_tell as cst
    sp = _sp()
    uids: List[str] = []
    for duty in sp.OWNER_DUTIES.get(team.get("owner"), ()):
        try:
            uids = [str(u) for u in cd.manager_holders(str(church["id"]), duty) if u and str(u) != uid]
        except Exception:  # noqa: BLE001 — unread: the next duty, then the pastor
            uids = []
        if uids:
            break
    if not uids and church.get("owner_id") and str(church["owner_id"]) != uid:
        uids = [str(church["owner_id"])]
    ch = co.Church(church)
    title = f"{mine['name']} would like to serve {place['name']}"
    body = (f"{mine['name']} asked to be put on {place['name']}, {_when(svc)}, on {team['name']}. Ask them on "
            f"Who serves when if it works.")
    told = []
    for u in uids:
        got = cst.to_login(ch, u, title=title, body=body, subject=title, text=body,
                           ref=f"serve-wants-{svc['id']}-{place['id']}-{mine['id']}-{u}"[:200])
        if got.get("rang") or got.get("mailed"):
            told.append(u)
    if not told:
        return []
    said = [ch.login_name(u) for u in told]
    if all(n and n not in ("The owner", "An office login") for n in said):
        return said
    return [f"whoever schedules {team['name']}"]


def _ask_their_leader(bid: str, user: Any, action: Dict[str, Any], mine: Dict[str, Any]) -> Dict[str, Any]:
    """Kevin, 2026-12-03: someone who doesn't schedule the team and asks to be put on it is never put on it.
    Its own leaders are asked ("I've asked [leader] to add you"), else whoever schedules the team; nothing on
    the schedule changes, and they decide."""
    sp = _sp()
    sp._gate(user)
    board, svc = _service(bid, action)
    team, place = _place(board, svc, action.get("place"))
    names = _names(team)
    for _n, r in _spots(board, svc, place):
        if r and str(r.get("contact_id")) == mine["id"] and r.get("status") in ("asked", "yes"):
            raise HTTPException(409, f"You are already on {place['name']} then: {_spot_words(r, names)}")
    church = (sp._read(f"/businesses?id=eq.{sp._q(bid)}&select=id,name,type,settings,owner_id&limit=1") or [None])[0]
    if not church:
        raise HTTPException(503, "The church couldn't be read just now")
    leaders = [p for p in team.get("people") or [] if p.get("leader") and str(p.get("contact_id")) != mine["id"]]
    told: List[str] = []
    if leaders:
        import sunday_leading as sl
        try:
            if sl.tell(church, {"id": mine["id"], "name": mine["name"]}, {"group_id": team["group_id"],
                                                                          "name": team["name"]}, "wants",
                       {"service_id": svc["id"], "place": place["name"], "at": "",
                        "id": f"{svc['id']}:{place['id']}:{mine['id']}"}):
                told = [p["name"] for p in leaders]
        except Exception:  # noqa: BLE001 — nobody reached that way: whoever schedules the team
            told = []
    if not told:
        told = _tell_who_schedules(church, str(getattr(user, "id", "") or ""), team, place, svc, mine)
    if not told:
        raise HTTPException(503, f"Nobody who schedules {team['name']} could be reached just now")
    whom = _join(told)
    said = (f"Asked {whom} to put you on {place['name']} ({team['name']}), {_when(svc)}. You aren't on it until "
            f"they do: you don't schedule {team['name']} yourself.{_arrive(team)}")
    return {"result": said, "label": f"Asked to serve: {place['name']}, {_short(svc)}"[:80], "to_me": True,
            "say": f"I've asked {whom} to put you on {place['name']}, {_when(svc)}."}


def _ask(bid: str, user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    sp = _sp()
    try:
        board, svc, team, place = _mine(bid, user, action)
    except HTTPException as e:
        mine = _me_said(bid, user, action.get("person")) if e.status_code == 403 else None
        if not mine:
            raise
        return _ask_their_leader(bid, user, action, mine)
    mine = _me_said(bid, user, action.get("person"))
    if mine:
        return _put_me_on(bid, user, action, board, svc, team, place, mine)
    names = _names(team)
    person = _person(team, action.get("person"), bid, user)
    me = _is_speaker(bid, user, person)
    spots = _spots(board, svc, place)
    already = next((s for s, r in spots if r and str(r.get("contact_id")) == person["id"]
                    and r.get("status") in ("asked", "yes")), None)
    if already:
        raise HTTPException(409, f"{'You are' if me else person['name'] + ' is'} already on {place['name']} then: "
                                 f"{_spot_words(dict(spots)[already], names)}")
    slot = _slot(action, spots, place, names)
    out = sp.ask({"business_id": bid, "service_id": svc["id"], "position_id": place["id"], "contact_id": person["id"],
                  "slot": slot}, user)
    warn = _plain((out or {}).get("assignment", {}).get("warning"))
    if me:
        said = (f"Asked you to serve {place['name']} ({team['name']}), {_when(svc)}. {SEND_WORDS}, and until you "
                f"answer it's asked, not filled: you haven't said yes yet.")
    else:
        said = (f"Asked {person['name']} to serve {place['name']} ({team['name']}), {_when(svc)}. {SEND_WORDS}, and "
                f"until they answer it's asked, not filled: they haven't said yes yet.")
    said += _arrive(team)
    if warn:
        said += f" Note: {warn}."
    # The label keeps the name: it is what the history and the actions panel show.
    receipt = {"result": said, "label": f"Asked {_first(person['name'])}: {place['name']}, {_short(svc)}"[:80]}
    if me:
        receipt.update(to_me=True, say=f"I asked you to serve {place['name']}, {_when(svc)}.{_arrive(team)}")
    return receipt


def _offer(bid: str, user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    sp = _sp()
    board, svc, team, place = _mine(bid, user, action)
    names = _names(team)
    slot = _slot(action, _spots(board, svc, place), place, names)
    sp.offer({"business_id": bid, "service_id": svc["id"], "position_id": place["id"], "slot": slot}, user)
    return {"result": (f"Offered {place['name']} ({team['name']}), {_when(svc)}, to everyone on the team who's "
                       f"trained and free. The first yes takes it. {SEND_WORDS}; until someone says yes it's still "
                       f"open.{_arrive(team)}"),
            "label": f"Offered {place['name']}, {_short(svc)}"[:80]}


def _take_back_unless_yes(bid: str, user: Any, aid: str, name: str) -> None:
    """The page's take back (sunday_planning.take_back: its _gate, _scheduler and _asked_gate, then the delete),
    with the delete kept to an ask or an offer still unanswered, so a yes given after Chief looked is never
    removed (Codex review: the route's own delete doesn't look at the status, and a team's leader may never
    take back a yes either). A row still there after the delete said yes in between: a 409, nothing removed."""
    sp = _sp()
    import sb_clients
    sp._gate(user)
    who = sp._scheduler(bid, user)
    sp._asked_gate(bid, who, sp._assignment(bid, aid))
    where = f"/serve_assignments?id=eq.{sp._q(aid)}&business_id=eq.{sp._q(bid)}"
    if not sb_clients.sb_delete_as_service(where + "&status=in.(asked,offered)"):
        raise HTTPException(503, "That didn't save. Try again.")
    if sp._read(where + "&select=status&limit=1"):
        raise HTTPException(409, f"{name or 'They'} just said yes. Talk with them first; taking someone off a Sunday "
                                 f"they agreed to is done on Who serves when")


def _fill_asks(bid: str) -> List[str]:
    """The asks a fill made that haven't gone out yet and nobody answered (the unfill route keeps only those
    on the teams this login schedules)."""
    sp = _sp()
    rows = sp._read(f"/serve_assignments?business_id=eq.{sp._q(bid)}&asked_by=eq.{sp._q(sp.FILLED_BY)}"
                    f"&status=eq.asked&notified_at=is.null&select=id&limit={FILL_IDS_MAX}")
    return [str(r["id"]) for r in rows]


def _take_back(bid: str, user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    sp = _sp()
    sp._gate(user)
    if action.get("fill") is True:
        ids = _fill_asks(bid)
        if not ids:
            return {"result": ("No asks from a fill are waiting to go out. Any that went out already stay, and are "
                               "taken back one at a time."), "label": "Nothing to take back"}
        n = int((sp.unfill({"business_id": bid, "ids": ids}, user) or {}).get("taken_back") or 0)
        return {"result": (f"Took back {n} ask{'' if n == 1 else 's'} from the fill that hadn't gone out yet. "
                           + ("Asks that went out already stay." if n else "None of them were on teams you schedule.")),
                "label": f"Took back {n} fill ask{'' if n == 1 else 's'}"[:80]}
    board, svc, team, place = _mine(bid, user, action)
    names = _names(team)
    rows = [r for _, r in _spots(board, svc, place) if r and r.get("status") in ("asked", "offered", "yes")]
    if _plain(action.get("person")):
        pick = _person(team, action.get("person"), bid, user)
        rows = [r for r in rows if str(r.get("contact_id") or "") == pick["id"]]
        if not rows:
            raise HTTPException(400, f"{pick['name']} isn't asked for {place['name']} then")
    if not rows:
        raise HTTPException(400, f"Nobody is asked for {place['name']} then")
    if len(rows) > 1:
        raise HTTPException(400, f"{place['name']} then has {_join([_spot_words(r, names) for r in rows])}: say whose "
                                 f"ask to take back")
    row = rows[0]
    who = names.get(str(row.get("contact_id") or ""), "")
    if row.get("status") == "yes":
        raise HTTPException(409, f"{who or 'They'} already said yes. Talk with them first; taking someone off a "
                                 f"Sunday they agreed to is done on Who serves when")
    _take_back_unless_yes(bid, user, str(row["id"]), who)
    what = f"the ask to {who}" if row.get("status") == "asked" else "the offer to the team"
    sent = " It had already gone out, so they may have seen it." if row.get("notified_at") else ""
    return {"result": f"Took back {what} for {place['name']} ({team['name']}), {_when(svc)}. The spot is open again.{sent}",
            "label": f"Took back {place['name']}, {_short(svc)}"[:80]}


def _fill(bid: str, user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    sp = _sp()
    sp._gate(user)
    sp._scheduler(bid, user)        # a login that schedules no team hears the page's refusal before any team's name
    raw = action.get("weeks", 4)
    weeks = int(raw) if isinstance(raw, int) and not isinstance(raw, bool) else (
        int(raw) if isinstance(raw, str) and raw.strip().isdigit() else raw)
    body: Dict[str, Any] = {"business_id": bid, "weeks": weeks}
    team_name = ""
    if _plain(action.get("team")):
        teams, _ = sp._teams(bid)
        want = _stem(_key(action["team"]))
        hits = [t for t in teams if _stem(_key(t["name"])) == want]
        if len(hits) != 1:
            raise HTTPException(400, f"“{_plain(action['team'])[:60]}” isn't one of the Sunday teams. They are: "
                                     f"{_join([t['name'] for t in teams][:15])}")
        body["group_id"], team_name = hits[0]["group_id"], hits[0]["name"]
    out = sp.fill(body, user) or {}
    n, left = int(out.get("asked") or 0), int(out.get("still_open") or 0)
    where = f" on {team_name}" if team_name else " on the teams you schedule"
    if not n:
        said = (f"Nobody was asked{where}: no open spot over the next {weeks} weeks has someone trained, free that "
                f"hour, not away and under their Sundays a month." + (f" {left} spot{'' if left == 1 else 's'} "
                                                                       f"still need someone asked by name." if left else ""))
    else:
        said = (f"Asked people for {n} open spot{'' if n == 1 else 's'}{where} over the next {weeks} weeks: only "
                f"people trained for the spot, free that hour and not away, the most rested first. "
                + (f"{left} spot{'' if left == 1 else 's'} still have nobody who fits; those need someone asked by "
                   f"name. " if left else "")
                + f"Nothing goes out until the next send, within about 15 minutes, so the whole fill can still be "
                  f"taken back. Each spot is asked, not filled, until they answer.")
    return {"result": said, "label": f"Asked for {n} spot{'' if n == 1 else 's'}"[:80]}


# ─── On the team: the page's "who's on this place" ────────────────────

def _any_place(bid: str, raw: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(its team, the place) among every Sunday team, by name: the same naming as _place, with no service to
    narrow it. Never guessed."""
    sp = _sp()
    said = _plain(raw)
    if not said:
        raise HTTPException(400, "Which team or place? Say it, as Greeters or Sound")
    teams, _ = sp._teams(bid)
    pairs = [(t, p) for t in teams for p in t["places"]]
    if not pairs:
        raise HTTPException(400, "No Sunday team has places yet. Set one up on Who serves when first")
    team_said, place_said = "", said
    m = re.match(r"^(.+?)\s*\((.+)\)\s*$", said)
    if m:
        place_said, team_said = m.group(1), m.group(2)
    elif ":" in said:
        team_said, _, place_said = said.partition(":")
    want = _stem(_key(place_said))
    hits = [(t, p) for t, p in pairs if _stem(_key(p["name"])) == want]
    if team_said:
        hits = [(t, p) for t, p in hits if _stem(_key(t["name"])) == _stem(_key(team_said))]
    if not hits:
        whole = [(t, p) for t, p in pairs if _stem(_key(t["name"])) == want]
        if len(whole) == 1:
            hits = whole
        elif whole:
            raise HTTPException(400, f"{whole[0][0]['name']} has {_join([p['name'] for _, p in whole])}: say which "
                                     f"place to put them on")
    if len(hits) == 1:
        return hits[0]
    if hits:
        both = _join([t["name"] + ": " + p["name"] for t, p in hits])
        raise HTTPException(400, f"“{said[:60]}” could be {both}: say which, as "
                                 f"\"{hits[0][0]['name']}: {hits[0][1]['name']}\"")
    names = _join([f"{p['name']} ({t['name']})" for t, p in pairs][:15])
    raise HTTPException(400, f"“{said[:60]}” isn't a place on a Sunday team. They are: {names}")


def _church_person(bid: str, user: Any, raw: Any) -> Dict[str, str]:
    """One of the church's people, by what was said: {id, name}. "me" is the signed-in person's own record
    (chief_text_me.own_record: the church's rule for which person a login is). A name goes through the page's
    own finder (sunday_planning.find_people: its switch, and only for whoever schedules), and is never
    guessed between two people."""
    sp = _sp()
    said = _plain(raw)
    if not said:
        raise HTTPException(400, "Who should be added? Say their name")
    import chief_text_me
    row = None
    if said.lower() not in chief_text_me.ME:
        # The person speaking, named by their own name ("put Kevin on Usher", said by Kevin): the church's
        # name for this login (church_over.Church.login_name). Their record may carry another name
        # ("Pastor K"), which a search by the name they said would never find.
        try:
            import church_over
            row = (sp._read(f"/businesses?id=eq.{sp._q(bid)}&select=id,name,type,owner_id,settings&limit=1") or [{}])[0]
            known_as = church_over.Church(row).login_name(str(getattr(user, "id", "") or ""))
            speaker = known_as not in ("The owner", "An office login") and _key(known_as) == _key(said)
        except Exception:  # noqa: BLE001 — can't tell: they are looked up by the name said, as before
            speaker = False
    else:
        speaker = True
    if speaker:
        row = row or (sp._read(f"/businesses?id=eq.{sp._q(bid)}&select=id,name,type,owner_id,settings&limit=1") or [{}])[0]
        cid, why_not = chief_text_me.own_record(row, getattr(user, "id", ""))
        if not cid:
            raise HTTPException(503 if why_not == chief_text_me.UNREAD else 400,
                                "I can't tell which of the church's people you are. Say your name as the church has it")
        who = sp._people(bid, [cid])
        if cid not in who:
            raise HTTPException(400, "Your own record isn't among this church's people. Say your name as the church has it")
        return {"id": cid, "name": who[cid]["name"], "me": True}
    found = (sp.find_people(bid, said, user) or {}).get("people") or []
    exact = [p for p in found if _key(p.get("name")) == _key(said)]
    pick = exact if len(exact) == 1 else found
    if len(pick) == 1:
        return {"id": str(pick[0]["contact_id"]), "name": pick[0]["name"]}
    if not pick:
        raise HTTPException(400, f"“{said[:60]}” isn't among the church's people. Add them on Who serves when "
                                 f"(Add a person) first")
    raise HTTPException(400, f"“{said[:60]}” could be {_join([p['name'] for p in pick[:6]])}: say the full name")


def _add(bid: str, user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    """The page's own save of who's on a place (sunday_planning.set_trained: its _gate, _scheduler and
    _place_gate, each person one of this church's, at most MAX_TRAINED), with the people already there kept
    as they are and this one added. Nobody is taken off, and nobody is asked to serve."""
    sp = _sp()
    sp._gate(user)
    who = sp._scheduler(bid, user)
    team, place = _any_place(bid, action.get("place") or action.get("team"))
    sp._place_gate(bid, who, team["group_id"])
    level = _plain(action.get("level")).lower() or "trained"
    if level not in ("trained", "learning"):
        raise HTTPException(400, "They are added as trained, or as learning")
    person = _church_person(bid, user, action.get("person"))
    me = _is_speaker(bid, user, person)
    have = {str(p["contact_id"]): p.get("level") or "trained" for p in place.get("people") or []}
    if have.get(person["id"]) == level:
        return {"result": (f"{'You are' if me else person['name'] + ' is'} already on {place['name']} "
                           f"({team['name']}), {level}. Nothing changed."), "label": f"Already on {place['name']}"[:80],
                **({"to_me": True} if me else {})}
    was = have.get(person["id"])
    have[person["id"]] = level
    out = sp.set_trained(place["id"], {"business_id": bid, "people": [{"contact_id": c, "level": lv}
                                                                      for c, lv in have.items()]}, user) or {}
    now_on = {str(p.get("contact_id")) for p in (out.get("place") or {}).get("people") or []}
    if person["id"] not in now_on:
        raise HTTPException(503, "That didn't save. Try again.")
    how = "trained for it" if level == "trained" else "still learning it"
    who = "you" if me else person["name"]
    if was:
        said = f"{'You are' if me else person['name'] + ' is'} now marked {how} on {place['name']} ({team['name']})."
        say = f"I marked {who} {how} on {place['name']}."
    else:
        they = "You're" if me else "They're"
        said = (f"Added {who} to {place['name']} ({team['name']}), {how}. {they} on the {team['name']} "
                f"team now and will hear its news. Nobody has been asked to serve: that is a separate ask.")
        say = f"I added {who} to {place['name']}, on the {team['name']} team."
    # `say`: the one plain sentence a call reads out when the receipt itself is spoken (chief_receipts). The
    # label keeps the name: it is what the history and the actions panel show.
    return {"result": said, "label": f"Added {_first(person['name'])}: {place['name']}"[:80], "say": say,
            **({"to_me": True} if me else {})}


BODIES = {"serving_spot": _read_spot, "ask_to_serve": _ask, "offer_serving_spot": _offer,
          "take_back_serving_ask": _take_back, "fill_serving_spots": _fill, "add_to_serving_team": _add}


def _run(atype: str, biz: Any, action: Any) -> Dict[str, Any]:
    action = action if isinstance(action, dict) else {}
    try:
        refused, bid, user = _open(atype, biz, action)
        if refused:
            return refused
        return {"type": atype, "nav": NAV, **BODIES[atype](bid, user, action)}
    except HTTPException as e:
        return _fail(atype, _said(e, atype))
    except Exception as e:  # noqa: BLE001 — a failure is said, never a blank screen
        print(f"[chief_serving_spots] {atype} failed: {type(e).__name__}", flush=True)
        return _fail(atype, "That couldn't be done just now. Try again in a minute."
                     + (" Nothing changed." if atype in WRITES else ""))


def open_here(business_id: Any) -> bool:
    """For a playbook's "Chief can…" and the answer check (chief_truth._switched_off): whether these verbs are on at
    this church, as turn_ready decides it (Chief's switch and the page's), without a read. Can't tell is no, so a
    lesson never sends Chief to a read that refuses (the M-15 review's M2)."""
    try:
        if _sp().mode() == "off":
            return False
        import member_asks
        return member_asks.switch_open_kept(mode(), business_id)
    except Exception:  # noqa: BLE001 — can't tell: off
        return False


def _handler(atype: str):
    async def handle(client, biz, action) -> Dict[str, Any]:
        return await asyncio.to_thread(_run, atype, biz, action or {})
    handle.__name__ = f"handle_{atype}"
    handle.__qualname__ = handle.__name__
    handle.open_here = open_here     # the answer check and the playbooks list the verb only where this says yes
    return handle


HANDLERS = {verb: _handler(verb) for verb in VERBS}
PROGRESS = {
    "serving_spot": "reading the serving spots", "ask_to_serve": "asking them to serve",
    "offer_serving_spot": "offering the spot to the team", "take_back_serving_ask": "taking the ask back",
    "fill_serving_spots": "asking people for the open spots",
    "add_to_serving_team": "adding them to the team",
}


# ─── The turn's block ─────────────────────────────────────────────────

BLOCK = (
    "SERVING SPOTS (on here; page Who serves when). serving_spot (day, time, place) reads who holds each spot at "
    "one service and who on the team could take it, best first; with no place, the open spots that day. "
    "serving_spot with \"me\": true reads the person you are talking with's own serving in the coming weeks: what "
    "they're asked for, answered or not, and said yes to. Tags, for "
    "the signed-in person, only once they have said yes to who and which spot:\n"
    '[ACTION:{"type":"ask_to_serve","day":"2026-11-29","time":"9:00am","place":"Sound","person":"Maria Diaz"}]\n'
    '[ACTION:{"type":"offer_serving_spot","day":"2026-11-29","place":"Greeters"}] — to everyone on the team who\'s '
    "trained and free; the first yes takes it.\n"
    '[ACTION:{"type":"take_back_serving_ask","day":"2026-11-29","place":"Sound","person":"Maria Diaz"}] — or '
    '{"type":"take_back_serving_ask","fill":true} for a fill\'s asks not yet sent. Never a yes.\n'
    '[ACTION:{"type":"fill_serving_spots","weeks":4,"team":"Greeters"}] — only when they ask to fill the coming '
    "weeks.\n"
    '[ACTION:{"type":"add_to_serving_team","place":"Greeters","person":"Maria Diaz"}] — puts one of the '
    "church's people on that place's team, as Who serves when does (\"level\":\"learning\" for someone still "
    "learning it; \"person\":\"me\" is the person you are talking with). Only on their word. Someone must be on the "
    "team before ask_to_serve can ask them: for \"put Maria on Greeters this Sunday\", add first, then ask. Adding "
    "asks nobody to serve.\n"
    "For the person you are talking with (\"put me on Usher this Sunday\"): ONE tag, ask_to_serve with "
    "\"person\":\"me\", never add_to_serving_team first. If they schedule that team it puts them straight on, "
    "adding them to the team when they aren't on it, and nothing is sent to them; if they don't, it asks the "
    "team's leader to. You don't know which ahead of time, so don't guess aloud or explain it: its read-back says "
    "which, and one yes does it.\n"
    "An ask goes out on the next send (about 15 minutes). Say it is asked and waiting for their answer, never that "
    "the spot is filled.\n")


def turn_line(business: Dict[str, Any], user_id: Any) -> str:
    """The block for this turn's tail, only where Chief may ask people to serve for this church and the login
    has an office seat there (the page's own checks decide the rest); '' otherwise and on any failure."""
    try:
        if not user_id or mode() == "off" or _sp().mode() == "off":
            return ""
        import church_follow_up as cfu
        if not cfu.is_church(business or {}) or not church_open((business or {}).get("id")):
            return ""
        import chief_church_assignments as cca
        import church_over as co
        if co.Church(business).role(str(user_id)) not in cca.OFFICE_SEATS:
            return ""
        return BLOCK
    except Exception as e:  # noqa: BLE001 — a read that fails leaves it out, never the turn
        print(f"[chief_serving_spots] the turn's block wasn't read: {type(e).__name__}", flush=True)
        return ""


def turn_ready(business_id: Any) -> bool:
    """For church_skills' needs: whether serving spots are open for this church at all."""
    return mode() != "off" and _sp().mode() != "off" and church_open(business_id)
