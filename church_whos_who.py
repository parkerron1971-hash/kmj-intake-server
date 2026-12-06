"""church_whos_who.py — one who's-who for a church, assembled from what it already keeps (mission M-15).

Kevin, 2026-12-01: Chief must truly know each church's PEOPLE, ROLES and RESPONSIBILITIES, so it can
teach roles and do work reliably, at every church. The M-15 audit (kai/reviews/M-15-chief-people-roles.md)
found about a dozen partial pictures of who does what over nine overlapping records, five private name
matchers ("Greeters" and "Kids" failed on calls), and no one answer to "who do I answer to?".

This is the one picture. It stores nothing: it reads the records that already exist, through the readers
that already combine them, and keeps the result two minutes a church.

    the office ........ church_job_descriptions.Jobs(...).everyone(): the owner, each office login, each
                        role holder and department leader or overseer, with their duties, lanes, the
                        departments they lead, oversee or help, and the one person they answer to (the
                        leaders map's chain: church_over / church_map)
    everyone who leads  church_leaders_all.everyone(): role holders, each group's lead and co-leaders (M-8,
                        the group's own leader row is the record), the Worship part, class teachers, Kids
                        check-in leaders, the groups with no leader yet
    serving places .... serve_positions on each Sunday team, and who is trained in each (serve_trained)
    Sunday parts ...... worship_team's booth, media and planner parts (the Sunday hub's rule)

and answers four questions, each sized to fit one lookup result (never cut by the tool loop):

    thing  .... "who leads the greeters?", "who does the van?": who holds it, how, and who they answer to
    person .... "what does Dana do?": their roles, duties, teams and who they answer to
    me ........ "what am I responsible for?", "who do I answer to?": the same for the one asking
    go_to ..... "who do I go to about a broken door?": the people whose role, duty or team covers it

One resolver reads a name or an everyday word for people and things alike (`resolve`): "greeters" is the
Greeter place on the Welcome team, "kids" the Kids check-in and the kids groups, "the screens" media and tech.

The walls. Everything here is the directory a church already shows inside it (Leaders & roles, the Lead
tab, THE OFFICE): names, titles, what each leads, duty labels, who answers to whom. No phone, email, care
words, giving, kids' details or background checks are ever read into it. A Member or Viewer login (a leader
or volunteer, not office staff) gets who leads what and who answers to whom, and who handles an office duty when
it asks about that duty, by name and role, like a directory (Kevin's D1, 2026-12-04): never that person's other
duties or tasks. It sees who serves on a team only for its own teams, the ones it leads or serves on, the kids
team's volunteers above all (Kevin's D2); the office seats see every team. Anyone gets their own in full. `seen()`
and `_thing_text` apply that before anything reaches Chief.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.parse import quote

import sb_clients

logger = logging.getLogger(__name__)

KEEP_SECONDS = 120          # a church's picture, kept per replica (THE OFFICE roster's rhythm)
KEEP_MAX = 200
RESULT_MAX = 3500           # every answer fits under the tool loop's 6,000-character cap with room to spare
SHOW_NAMES = 8              # names in one line before "and N more"
UNREAD = "The church's who's who couldn't be read just now."

OFFICE_SEATS = frozenset({"owner", "admin", "manager"})
DIRECTORY_SEATS = frozenset({"member", "viewer"})


# ─── Words ────────────────────────────────────────────────────────────

# Everyday words, each group one meaning. A word in a group matches a thing whose name, kind or work says
# any word of the same group. Every church's words, not one church's: a church's own names match as written.
SYNONYMS: Tuple[Tuple[str, ...], ...] = (
    ("greet", "greeter", "welcome", "hospitality", "host", "front door"),
    ("usher",),
    ("kid", "child", "children", "childrens", "nursery", "toddler", "preschool", "sunday school"),
    ("youth", "teen", "teenager", "student", "young people", "middle school", "high school"),
    ("worship", "praise", "band", "music", "choir", "singer", "vocal", "musician"),
    ("media", "screen", "slide", "projector", "projection", "stream", "livestream", "sound", "audio", "video",
     "booth", "tech", "camera", "light", "lighting", "production"),
    ("parking", "park", "lot", "traffic"),
    ("prayer", "pray", "intercessor", "intercession"),
    ("care", "visit", "hospital", "grief", "grieving", "meal", "bereavement", "sick", "shut in"),
    ("money", "giving", "offering", "count", "counting", "deposit", "book", "bookkeeping", "treasurer",
     "finance", "bill", "budget", "tithe", "pay"),
    ("building", "facility", "facilities", "maintenance", "repair", "broken", "door", "van", "bus", "safety",
     "security", "janitor", "custodian", "cleaning", "key", "fire", "extinguisher"),
    ("office", "desk", "admin", "administration", "front desk"),
    ("class", "teach", "teacher", "course", "study", "bible study"),
    ("group", "small group", "life group", "cell", "connect group"),
    ("elder",), ("deacon",),
    ("outreach", "mission", "evangelism", "community"),
    ("announcement", "news", "newsletter", "bulletin", "weekly text", "email"),
    ("calendar", "event", "room", "booking", "sign up"),
    ("guest", "visitor", "newcomer", "first time", "new here", "follow up"),
    ("member", "membership", "directory", "record"),
    ("wedding", "baptism", "funeral", "dedication"),
    ("shepherd", "shepherding", "drifting"),
    ("background check", "check", "clearance"),
)
# Words that ask, not name: "who leads the greeters?" is "greeters".
STOP = frozenset((
    "who", "whos", "whose", "what", "which", "does", "do", "did", "is", "are", "was", "the", "a", "an", "our",
    "my", "me", "i", "we", "us", "of", "for", "on", "in", "at", "to", "and", "or", "with", "about", "over",
    "lead", "leads", "leader", "leaders", "leading", "run", "runs", "running", "handle", "handles", "charge",
    "job", "jobs", "go", "ask", "this", "that", "it", "can", "should", "need", "needs", "help", "team", "teams",
    "ministry", "ministries", "person", "people", "someone", "somebody", "there", "here", "now", "today",
    "sunday", "sundays", "church", "please", "tell", "know", "doing", "in charge", "responsible",
))


def _plain(v: Any) -> str:
    return " ".join(str(v or "").split())


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _stem(w: str) -> str:
    w = w.lower().replace("’", "'")
    if w.endswith("'s"):
        w = w[:-2]
    w = w.strip("'")
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def words(text: Any) -> List[str]:
    """The stems of a phrase, lower case, punctuation gone."""
    return [_stem(w) for w in re.findall(r"[a-z0-9']+", _plain(text).lower().replace("’", "'")) if w.strip("'")]


def _build_groups() -> Dict[str, int]:
    out: Dict[str, int] = {}
    for i, group in enumerate(SYNONYMS):
        for phrase in group:
            out.setdefault(" ".join(words(phrase)), i)
    return out


_GROUP_OF = _build_groups()
_STOP = frozenset(" ".join(words(w)) for w in STOP)


def meanings(text: Any) -> Set[int]:
    """The synonym groups a phrase says, single words and two-word phrases alike."""
    ws = words(text)
    out = {_GROUP_OF[w] for w in ws if w in _GROUP_OF}
    out |= {_GROUP_OF[f"{a} {b}"] for a, b in zip(ws, ws[1:]) if f"{a} {b}" in _GROUP_OF}
    return out


def asked_words(text: Any) -> List[str]:
    """The words of a question that name something (the asking words dropped)."""
    return [w for w in words(text) if w not in _STOP]


# ─── The picture ──────────────────────────────────────────────────────

def _thing(kind: str, name: str, *, of: str = "", does: str = "", where: str = "") -> Dict[str, Any]:
    return {"kind": kind, "name": _plain(name), "of": _plain(of), "does": _plain(does), "where": where,
            "holders": [], "answers_to": None}


def _hold(thing: Dict[str, Any], who: Dict[str, Any], how: str) -> None:
    if not who or not who.get("name"):
        return
    key = (who.get("key") or who.get("name"), how)
    if any((h.get("key") or h.get("name"), h["how"]) == key for h in thing["holders"]):
        return
    thing["holders"].append({"key": who.get("key") or "", "name": who["name"], "how": how})


class Picture:
    """One church's who's who: people by key, things in an index, and how to find either."""

    def __init__(self, church: str):
        self.church = church
        self.people: Dict[str, Dict[str, Any]] = {}
        self.by_contact: Dict[str, str] = {}
        self.by_login: Dict[str, str] = {}
        self.things: List[Dict[str, Any]] = []
        self.owner_key: str = ""

    # people
    def person(self, *, contact_id: Any = None, user_id: Any = None, name: str = "",
               seat: Optional[str] = None) -> Dict[str, Any]:
        cid, uid = str(contact_id or ""), str(user_id or "")
        key = (self.by_contact.get(cid) if cid else None) or (self.by_login.get(uid) if uid else None)
        if not key:
            key = f"person:{cid}" if cid else f"login:{uid}" if uid else f"name:{_plain(name).lower()}"
            self.people[key] = {"key": key, "name": _plain(name) or "Someone", "contact_id": cid, "user_id": uid,
                                "seat": seat, "title": "", "roles": [], "duties": [], "covers": False,
                                "answers_to": None, "answers_why": ""}
        p = self.people[key]
        if cid:
            self.by_contact.setdefault(cid, key)
            p["contact_id"] = p["contact_id"] or cid
        if uid:
            self.by_login.setdefault(uid, key)
            p["user_id"] = p["user_id"] or uid
        if seat and not p.get("seat"):
            p["seat"] = seat
        if name and p["name"] == "Someone":
            p["name"] = _plain(name)
        return p

    def role(self, p: Dict[str, Any], kind: str, what: str, *, how: str = "", asked: bool = False,
             team: str = "") -> None:
        line = {"kind": kind, "what": _plain(what), "how": how, "asked": asked}
        if team:
            line["team"] = team                         # a serving place's team: who may see it (seen())
        if line not in p["roles"]:
            p["roles"].append(line)

    def find_thing(self, kind: str, name: str) -> Optional[Dict[str, Any]]:
        n = _plain(name).lower()
        return next((t for t in self.things if t["kind"] == kind and t["name"].lower() == n), None)

    def thing(self, kind: str, name: str, **kw: Any) -> Dict[str, Any]:
        t = self.find_thing(kind, name)
        if t is None:
            t = _thing(kind, name, **kw)
            self.things.append(t)
        return t


def _who_ref(p: Dict[str, Any]) -> Dict[str, Any]:
    return {"key": p["key"], "name": p["name"]}


def _office(pic: Picture, business: Dict[str, Any]) -> Any:
    """The owner, the office and every role holder and department leader, from the readers THE OFFICE uses. Returns
    the church (church_over.Church), its reads kept, for _logins."""
    import church_duties as cd
    import church_job_descriptions as cjd
    import church_map
    import church_over as co
    ch = co.Church(business)
    with church_map.once():
        J = cjd.Jobs(ch)
        J._memo["rows"] = []        # descriptions aren't part of the directory: job_of reads one person's
        entries = J.everyone()
        for e in entries:
            seat = e.get("seat") or ("owner" if e.get("user_id") and e["user_id"] == ch.owner else None)
            p = pic.person(contact_id=e.get("contact_id"), user_id=e.get("user_id"), name=e.get("name") or "",
                           seat=seat)
            if e.get("user_id") and e["user_id"] == ch.owner:
                pic.owner_key = p["key"]
            try:
                p["title"] = p["title"] or _plain(cjd.system_title(ch, e))
            except Exception:  # noqa: BLE001 — a title is a nicety; the rest stands
                pass
            p["covers"] = bool(e.get("covers"))
            for k in e.get("own") or []:
                d = cd.CATALOG.get(k)
                if not d:
                    continue
                if d["label"] not in p["duties"]:
                    p["duties"].append(d["label"])
                if seat not in co.KEEPS_ALL:        # the owner and Admins do every duty: no index line each
                    _hold(pic.thing("duty", d["label"], does=d["does"], where="; ".join(d.get("opens") or [])),
                          _who_ref(p), "does it")
            for name in e.get("leads") or []:
                pic.role(p, "department", name, how="leads")
                _hold(pic.thing("department", name), _who_ref(p), "leads it")
            for name in e.get("oversees") or []:
                pic.role(p, "department", name, how="oversees")
                _hold(pic.thing("department", name), _who_ref(p), "oversees it")
            for h in e.get("helps") or []:
                pic.role(p, "department", h["name"], how=f"helps, as {h['duty']}")
            if e.get("answers_to_name") and not p["answers_to"]:
                p["answers_to"], p["answers_why"] = e["answers_to_name"], "the leaders map"
        # A department's leader answers to its overseer when nothing nearer says otherwise (church_over's rule).
        for t in pic.things:
            if t["kind"] != "department":
                continue
            over = next((h for h in t["holders"] if h["how"] == "oversees it"), None)
            for h in t["holders"]:
                p = pic.people.get(h["key"])
                if over and h["how"] == "leads it" and p and not p["answers_to"] and over["key"] != p["key"]:
                    p["answers_to"], p["answers_why"] = over["name"], f"oversees the {t['name']} department"
        m = ch.map or None
        if m:
            for d in m.active():
                t = pic.thing("department", d.get("name") or "A department")
                if not d.get("leader_contact_id") and not any(h["how"] == "leads it" for h in t["holders"]):
                    t["gap"] = f"{t['name']} has no leader on the leaders map yet."
    return ch


def _logins(pic: Picture, ch: Any) -> None:
    """Every active seat joined to its person (church_over.Church.login_person: its tied record, else the one
    person its sign-in email names), once everyone is in. The office's list holds only office seats and role
    holders, so a Member seat that leads a group or serves on a team, with no role row, was a stranger to itself:
    told its login "isn't tied", named in the third person, never offered the lesson (the M-15 review's M3). A seat
    that names no one stays unknown; nobody is guessed. A read that fails leaves the join out, never the picture."""
    try:
        seats = ch.seats
        for uid, cid in ch.login_person.items():
            if uid == ch.owner or uid not in seats or uid in pic.by_login:
                continue                                # the owner is _office's (owner_key); the office's own wins
            pic.person(contact_id=cid, user_id=uid, name=_plain(seats[uid].get("name")), seat=ch.role(uid))
    except Exception as e:  # noqa: BLE001
        print(f"[church_whos_who] the logins weren't joined: {type(e).__name__}", flush=True)


def _leaders(pic: Picture, business: Dict[str, Any]) -> None:
    """Everyone who leads (M-8): role holders, group leads, the Worship part, teachers, Kids check-in."""
    import church_leaders_all as cla
    got = cla.everyone(business)
    for r in got.get("rows") or []:
        who = r.get("who") or {}
        if not who.get("name"):
            continue
        p = pic.person(contact_id=who.get("contact_id"), name=who["name"])
        asked = r.get("status") == "invited"
        kind = r.get("kind")
        if kind == "role":
            pic.role(p, "role", r.get("leads") or "", asked=asked)
            t = pic.thing("role", (r.get("thing") or {}).get("name") or r.get("leads") or "")
            _hold(t, _who_ref(p), "asked, hasn't said yes" if asked else "holds it")
        elif kind == "group":
            word = cla.KIND_WORD.get(r.get("group_kind") or "", "Group").lower()
            how = "co-leads" if r.get("co_leader") else "leads"
            pic.role(p, "group", r.get("leads") or "", how=f"{how} ({word})")
            t = pic.thing("group", r.get("leads") or "", of=word)
            _hold(t, _who_ref(p), "co-leader" if r.get("co_leader") else "leader")
            if r.get("teaches"):
                pic.role(p, "teacher", (r["teaches"] or {}).get("title") or "", how="teaches")
        elif kind == "worship":
            pic.role(p, "sunday", f"Worship on {r.get('leads') or 'the worship team'}", how="leads worship")
            _hold(pic.thing("group", r.get("leads") or "the worship team", of="serve team"), _who_ref(p),
                  "leads worship (the Worship part)")
        elif kind == "teacher":
            pic.role(p, "teacher", r.get("leads") or "", how="teaches")
            _hold(pic.thing("class", r.get("leads") or "A class", of="class"), _who_ref(p), "teacher")
        elif kind == "kids":
            pic.role(p, "kids", "Kids check-in", how="leads")
            _hold(pic.thing("kids", "Kids check-in", of="kids rooms"), _who_ref(p), "leader")
        to = r.get("answers_to") or {}
        if to.get("name") and not p["answers_to"]:
            p["answers_to"], p["answers_why"] = to["name"], f"for {r.get('leads') or 'what they lead'}"
        elif not p["answers_to"] and r.get("fallback") and not p.get("answers_fallback"):
            p["answers_fallback"] = r["fallback"]
    for g in got.get("gaps") or []:
        if g.get("kind") == "no_leader":
            name = (g.get("text") or "").replace(" has no leader yet.", "")
            t = pic.find_thing("group", name) or pic.thing("group", name, of="group")
            t["gap"] = g.get("text")


def _need(path: str) -> List[Dict[str, Any]]:
    rows = sb_clients.sb_get_as_service(path)
    if not isinstance(rows, list):
        raise LookupError(path.split("?", 1)[0])
    return rows


def _maybe(path: str) -> List[Dict[str, Any]]:
    """A table a church may not have yet (Sunday planning): none is none, not a failed read."""
    rows = sb_clients.sb_get_as_service(path)
    return rows if isinstance(rows, list) else []


def _serving(pic: Picture, business: Dict[str, Any]) -> None:
    """Each Sunday team's places ("Greeter" on Welcome) with the team's leaders and who is trained in it."""
    b = str(business["id"])
    places = _maybe(f"/serve_positions?business_id=eq.{_q(b)}&active=eq.true&select=id,group_id,name&order=sort.asc"
                    "&limit=300")
    if not places:
        return
    teams = {str(g["id"]): _plain(g.get("name")) for g in _maybe(
        f"/groups?business_id=eq.{_q(b)}&id=in.({','.join(_q(p['group_id']) for p in places)})&select=id,name")}
    trained = _maybe(f"/serve_trained?business_id=eq.{_q(b)}&position_id=in.({','.join(_q(p['id']) for p in places)})"
                     "&select=position_id,contact_id,level&limit=2000")
    names = _names(b, [t["contact_id"] for t in trained if not pic.by_contact.get(str(t["contact_id"]))])
    for pl in places:
        team = teams.get(str(pl["group_id"])) or "a Sunday team"
        t = pic.thing("place", pl.get("name") or "A place", of=f"a place on {team}")
        t["team"] = team
        led = pic.find_thing("group", team)
        for h in (led or {}).get("holders") or []:
            _hold(t, {"key": h["key"], "name": h["name"]}, f"leads {team}")
        for row in trained:
            if str(row["position_id"]) != str(pl["id"]):
                continue
            cid = str(row["contact_id"])
            key = pic.by_contact.get(cid)
            p = pic.people.get(key) if key else pic.person(contact_id=cid, name=names.get(cid, ""))
            how = "learning it" if row.get("level") == "learning" else "serves in it"
            pic.role(p, "serving", f"{pl.get('name')} on {team}", how=how, team=team)
            _hold(t, _who_ref(p), how)


def _sunday_parts(pic: Picture, business: Dict[str, Any]) -> None:
    """The Sunday hub's media and tech and planner parts, from the Sunday team list (worship_team)."""
    import church_leaders_all as cla
    b = str(business["id"])
    rows = _maybe(f"/worship_team?business_id=eq.{_q(b)}&status=eq.active&select=name,email,roles&order=name.asc"
                  "&limit=300")
    if not rows:
        return
    ids = cla._by_email(b, [r.get("email") or "" for r in rows])
    for r in rows:
        parts = set(r.get("roles") or [])
        what = []
        if parts & {"booth", "media"}:
            what.append(("Media and tech", "/".join(x.title() for x in ("booth", "media") if x in parts),
                         "the screens, sound and the stream on Sunday"))
        if parts & {"planner", "admin"}:
            what.append(("Sunday planner", "", "plans the order of service"))
        if not what:
            continue
        cid = ids.get(str(r.get("email") or "").strip().lower())
        p = pic.person(contact_id=cid, name=_plain(r.get("name")))
        for label, detail, does in what:
            pic.role(p, "sunday", label + (f" ({detail})" if detail else ""), how="Sunday role")
            _hold(pic.thing("sunday", label, of="a Sunday role", does=does), _who_ref(p), detail or "holds it")


def _names(b: str, cids: Iterable[Any]) -> Dict[str, str]:
    ids = sorted({str(c) for c in cids if c})
    if not ids:
        return {}
    rows = _maybe(f"/contacts?business_id=eq.{_q(b)}&id=in.({','.join(_q(i) for i in ids)})&select=id,name")
    return {str(r["id"]): _plain(r.get("name")) for r in rows}


_KEPT: Dict[str, Tuple[float, Picture]] = {}
_LOCK = threading.Lock()


def forget(business_id: Any = None) -> None:
    """Drop the kept picture (a test, or a people change just made)."""
    with _LOCK:
        if business_id is None:
            _KEPT.clear()
        else:
            _KEPT.pop(str(business_id), None)


def picture(business: Dict[str, Any]) -> Picture:
    """The church's who's who, kept two minutes a replica. A read that fails raises LookupError (the
    lookup says it couldn't be read; never a short picture called whole)."""
    from fastapi import HTTPException
    b = str(business["id"])
    with _LOCK:
        hit = _KEPT.get(b)
    if hit and time.monotonic() - hit[0] < KEEP_SECONDS:
        return hit[1]
    pic = Picture(_plain(business.get("name")) or "the church")
    try:
        ch = _office(pic, business)
        _leaders(pic, business)
        _serving(pic, business)
        _sunday_parts(pic, business)
        _logins(pic, ch)
    except HTTPException as e:
        raise LookupError(str(e.detail)) from e
    with _LOCK:
        if len(_KEPT) >= KEEP_MAX:
            _KEPT.clear()
        _KEPT[b] = (time.monotonic(), pic)
    return pic


# ─── Finding ──────────────────────────────────────────────────────────

_KIND_ORDER = {"group": 0, "department": 1, "role": 2, "place": 3, "sunday": 4, "kids": 5, "class": 6, "duty": 7}
_KIND_WORDS = {"group": "", "department": "department", "role": "role", "place": "", "sunday": "sunday",
               "kids": "kid", "class": "class", "duty": ""}


def _score(asked: Sequence[str], asked_meant: Set[int], phrase: str, t: Dict[str, Any], *, deep: bool) -> int:
    name_words = set(words(t["name"])) | set(words(t.get("of") or ""))
    meant = meanings(t["name"]) | meanings(t.get("of") or "") | meanings(_KIND_WORDS.get(t["kind"], ""))
    s = 0
    for w in asked:
        if w in name_words:
            s += 4
    s += 3 * len(asked_meant & meant)
    if deep:            # "who do I go to about…": the work's own words count too
        does = set(words(t.get("does") or ""))
        s += sum(1 for w in asked if w in does)
        s += len(asked_meant & meanings(t.get("does") or ""))
    if phrase and phrase == " ".join(words(t["name"])):
        s += 6
    return s


def find_things(pic: Picture, text: str, *, deep: bool = False, top: int = 4) -> List[Dict[str, Any]]:
    asked = asked_words(text)
    meant = meanings(" ".join(asked))
    phrase = " ".join(asked)
    scored = [(_score(asked, meant, phrase, t, deep=deep), t) for t in pic.things]
    scored = [(s, t) for s, t in scored if s > 0]
    scored.sort(key=lambda st: (-st[0], _KIND_ORDER.get(st[1]["kind"], 9), st[1]["name"].lower()))
    if not scored:
        return []
    best = scored[0][0]
    return [t for s, t in scored if s >= max(3, best - 3)][:top]


def find_people(pic: Picture, text: str) -> List[Dict[str, Any]]:
    """People by name: the whole name, else a first or last name only one person has, else every match."""
    asked = [w for w in words(text) if w not in ("pastor", "minister", "deacon", "elder", "sister", "brother",
                                                  "mr", "mrs", "ms", "dr", "rev", "who", "what", "doe", "do")]
    if not asked:
        return []
    phrase = " ".join(asked)
    people = list(pic.people.values())
    whole = [p for p in people if " ".join(words(p["name"])) == phrase]
    if whole:
        return whole
    hits = [p for p in people if set(asked) <= set(words(p["name"]))]
    return hits


def resolve(pic: Picture, text: str) -> Dict[str, Any]:
    """{people, things} a name or everyday word could mean: the one resolver every question goes through."""
    return {"people": find_people(pic, text), "things": find_things(pic, text)}


# ─── Who's asking ─────────────────────────────────────────────────────

def asker(pic: Picture, *, user_id: Any, seat: Optional[str]) -> Dict[str, Any]:
    """{key, seat, office}: who is asking, as the picture knows them. The owner's turn has no login row."""
    key = pic.by_login.get(str(user_id or "")) or ""
    if not key and (seat in (None, "owner")):
        key = pic.owner_key
    seat = seat or "owner"
    return {"key": key, "seat": seat, "office": seat in OFFICE_SEATS}


SERVES = ("serves in it", "learning it")
MEMBER_TAIL = ("(A Member login hears who handles what, like a directory: a name and a role, never another person's "
               "other duties or tasks; who serves on a team is shared with that team and the office.)")
TEAM_ONLY = "Who serves in it is shared with its own team and the office."


def own_teams(pic: Picture, me: Any) -> Set[str]:
    """The Sunday teams the asker leads or serves on (a place's team, or the team's own group): a Member or Viewer
    login sees who serves only on these (Kevin's D2, 2026-12-04)."""
    key = me.get("key") if isinstance(me, dict) else me
    out: Set[str] = set()
    if not key:
        return out
    for t in pic.things:
        if not any(h.get("key") == key for h in t["holders"]):
            continue
        if t["kind"] == "place" and t.get("team"):
            out.add(t["team"])
        elif t["kind"] == "group":
            out.add(t["name"])
    return out


def _sees_team(pic: Picture, me: Any, team: Any) -> bool:
    if not isinstance(me, dict) or me.get("office"):
        return True                                     # the office, and the block with no asker (no servers there)
    return bool(team) and team in own_teams(pic, me)


def seen(pic: Picture, p: Dict[str, Any], me: Dict[str, Any]) -> Dict[str, Any]:
    """Another person as this asker may see them. The office sees all, and anyone sees themselves in full. A Member
    or Viewer login never sees another's office duties (who handles a duty is said on the duty itself, by name and
    role: D1), nor where they serve on a team that isn't the asker's own (D2). `hidden` counts what was left out."""
    if me.get("office") or _is_me(p.get("key"), me):
        return p
    own = own_teams(pic, me)
    roles = [r for r in p["roles"] if r["kind"] != "serving" or r.get("team") in own]
    return {**p, "duties": [], "covers": False, "roles": roles, "hidden": len(p["roles"]) - len(roles)}


def _may_see_duties(me: Dict[str, Any], p: Dict[str, Any]) -> bool:
    """Another person's office duties: the office's own (THE OFFICE shows them to everyone on its team);
    a Member or Viewer login sees its own only."""
    return me["office"] or p["key"] == me["key"]


# ─── Answers ──────────────────────────────────────────────────────────

# The person asking, wherever an answer names them. Kevin's tenth test call (2026-12-02) heard "Pastor KMJ is
# the only one on the Greeter team" about himself: the reads named his own record by name, so Chief spoke of
# him in the third person. An answer about the asker says "you" (kai/reviews/chief-progress.md, call 10).
YOU = "you (the person asking)"


def _is_me(key: Any, me: Any) -> bool:
    mine = me.get("key") if isinstance(me, dict) else me
    return bool(mine) and bool(key) and key == mine


def _who(h: Dict[str, Any], me: Any = None) -> str:
    return YOU if _is_me(h.get("key"), me) else h["name"]


def _up(pic: Picture, name: Any, me: Any) -> str:
    """Who someone answers to, as said to the asker: "you" when it's the asker by name."""
    mine = me.get("key") if isinstance(me, dict) else me
    p = pic.people.get(mine) if mine else None
    return "you" if p and name and str(name).strip() == str(p.get("name") or "").strip() else str(name or "")


def _names_line(holders: List[Dict[str, Any]], me: Any = None) -> str:
    by_how: Dict[str, List[str]] = {}
    for h in holders:
        by_how.setdefault(h["how"], []).append(_who(h, me))
    parts = []
    for how, names in by_how.items():
        shown = names[:SHOW_NAMES]
        more = f" and {len(names) - len(shown)} more" if len(names) > len(shown) else ""
        parts.append(f"{', '.join(shown)}{more} ({how})")
    return "; ".join(parts)


def _thing_text(pic: Picture, t: Dict[str, Any], me: Any = None) -> str:
    label = t["name"] + (f" ({t['of']})" if t.get("of") else "")
    holders = t["holders"]
    hidden = False
    if t["kind"] == "place" and not _sees_team(pic, me, t.get("team")):
        holders = [h for h in holders if h["how"] not in SERVES]        # D2: the team's own and the office's
        hidden = len(holders) < len(t["holders"])
    if t["kind"] == "duty":
        label = f"the office duty “{t['name']}”"
        # D1: who handles it, by name and role, like a directory; their other duties stay out (seen()).
        holders = [{**h, "name": h["name"] + (f", {pic.people[h['key']]['title']}"
                                              if h.get("key") in pic.people and pic.people[h["key"]].get("title")
                                              and pic.people[h["key"]]["title"] != h["name"] else "")}
                   for h in holders]
    lines = []
    if holders:
        lines.append(f"{label}: {_names_line(holders, me)}.")
        ups = []
        for h in holders:
            p = pic.people.get(h["key"]) if h.get("key") else None
            if p and p.get("answers_to") and h["how"] in ("leader", "leads it", "holds it", "does it"):
                ups.append(f"you answer to {_up(pic, p['answers_to'], me)}" if _is_me(p["key"], me)
                           else f"{p['name']} answers to {_up(pic, p['answers_to'], me)}")
        if ups:
            lines.append("; ".join(dict.fromkeys(ups)) + ".")
    elif t["kind"] == "duty":
        lines.append(f"{label}: no one is named for it, so it follows the lanes: the owner and the Admins do "
                     "every duty.")
    elif not hidden:
        lines.append(f"{label}: nobody is recorded for it yet" + (f" ({t['gap']})" if t.get("gap") else "") + ".")
    if hidden:
        lines.append((f"{label}: " if not holders else "") + TEAM_ONLY)
    if t.get("does"):
        lines.append(f"What it is: {t['does']}")
    return " ".join(lines)


def _person_text(pic: Picture, p: Dict[str, Any], me: Dict[str, Any], *, full: bool) -> str:
    p = seen(pic, p, me)
    seat_word = {"owner": "the owner (the pastor's login)", "admin": "an Admin login", "manager": "a Manager login",
                 "member": "a Member login", "viewer": "a Viewer login"}.get(p.get("seat") or "", "")
    head = p["name"] + (f", {p['title']}" if p.get("title") and p["title"] != p["name"] else "")
    out = [head + (f" ({seat_word})" if seat_word else "") + "."]
    roles = [r for r in p["roles"]]
    if roles:
        bits = []
        for r in roles:
            what = r["what"]
            if r["kind"] == "group":
                bits.append(f"{r['how']}: {what}")
            elif r["kind"] == "department" and r["how"].startswith("helps, as "):
                bits.append(f"helps the {what} department as its office help (“{r['how'][len('helps, as '):]}”)")
            elif r["kind"] == "department":
                bits.append(f"{r['how']} the {what} department")
            elif r["kind"] == "role":
                bits.append(f"{what}" + (" (asked; hasn't said yes yet)" if r.get("asked") else ""))
            elif r["kind"] == "serving":
                bits.append(f"{r['how']}: {what}")
            else:
                bits.append(f"{r['how']}: {what}" if r["how"] and r["how"] != "Sunday role" else what)
        out.append("Roles: " + "; ".join(bits) + ".")
    if p.get("seat") in ("owner", "admin"):
        out.append("Office duties: every duty, money ones too (the owner and Admins do them all).")
    elif p["duties"] and _may_see_duties(me, p):
        shown = p["duties"][:12 if full else 6]
        more = f" and {len(p['duties']) - len(shown)} more" if len(p["duties"]) > len(shown) else ""
        out.append("Office duties: " + "; ".join(shown) + more + ".")
        if p.get("covers"):
            out.append("They also cover any lane's work for the office.")
    if p.get("answers_to"):
        out.append(f"Answers to: {_up(pic, p['answers_to'], me)}"
                   + (f" ({p['answers_why']})" if p.get("answers_why") else "") + ".")
    elif p.get("answers_fallback"):
        out.append(f"Answers to: no one by name; {p['answers_fallback']}.")
    elif p.get("seat") != "owner":
        out.append("Answers to: not recorded yet (the leaders map or the group's answers-to sets it).")
    if p.get("hidden"):
        out.append("Where they serve on a team that isn't yours is shared with that team and the office.")
    elif not roles and not p["duties"] and p.get("seat") not in ("owner", "admin"):
        out.append("Nothing they lead or hold is recorded yet.")
    return " ".join(out)


def _mine_first(p: Dict[str, Any], me: Any) -> str:
    """Asked about by name, the asker is told it's them."""
    return "You (the person asking): " if _is_me(p.get("key"), me) else ""


def _fit(lines: List[str], tail: str = "") -> str:
    out: List[str] = []
    used = len(tail)
    for i, line in enumerate(lines):
        if used + len(line) + 1 > RESULT_MAX:
            out.append(f"…and {len(lines) - i} more; ask about one by name.")
            break
        out.append(line)
        used += len(line) + 1
    return "\n".join(out + ([tail] if tail else []))


def answer(pic: Picture, me: Dict[str, Any], *, thing: str = "", person: str = "", mine: bool = False,
           topic: str = "") -> Dict[str, Any]:
    """{text, found, gaps}: one of the four questions, as this asker may see it, sized to fit."""
    lines: List[str] = []
    gaps: List[str] = []
    found = 0
    if mine:
        p = pic.people.get(me["key"]) if me.get("key") else None
        if not p:
            return {"text": "Your login isn't tied to a person on the church's roll yet, so nothing you lead or "
                            "hold is recorded. The owner or an Admin can link it in Logins & areas.",
                    "found": 0, "gaps": ["the asker's login has no person"]}
        lines.append("You: " + _person_text(pic, p, me, full=True))
        found = 1
    elif person:
        hits = find_people(pic, person)
        if not hits:
            gaps.append(f"no one named {person}")
            lines.append(f"No one named “{_plain(person)}” is in the church's who's who (the office, its leaders, "
                         "its teams and Sunday roles). They may be on the roll without a role yet.")
        elif len(hits) > 4:
            lines.append(f"{len(hits)} people match “{_plain(person)}”: "
                         + ", ".join(h["name"] for h in hits[:SHOW_NAMES]) + ". Ask with their whole name.")
        for p in hits[:4]:
            lines.append(_mine_first(p, me) + _person_text(pic, p, me, full=len(hits) == 1))
            found += 1
    else:
        said = thing or topic
        hits = find_things(pic, said, deep=bool(topic))
        people = [] if hits or topic else find_people(pic, said)
        if people:
            for p in people[:3]:
                lines.append(_mine_first(p, me) + _person_text(pic, p, me, full=False))
                found += 1
        elif not hits:
            gaps.append(f"nothing recorded for {said}")
            lines.append(f"Nothing in the church's records says who handles “{_plain(said)}”: no group, place, role, "
                         "department, Sunday role or office duty by that name. That's a gap to fill, not a "
                         "failure: the owner or an Admin can name someone on Leaders & roles or the group's page.")
        for t in hits:
            lines.append(_thing_text(pic, t, me))
            found += 1
            if not t["holders"] and t["kind"] != "duty":
                gaps.append(f"nobody holds {t['name']}")
    tail = ""
    if not me["office"]:
        tail = MEMBER_TAIL
    return {"text": _fit(lines, tail), "found": found, "gaps": gaps}


def directory(pic: Picture, *, max_chars: int = 1800, me: Any = None) -> str:
    """Who leads what, one line a thing, for a church's short WHO'S WHO block (directory level only).
    The asker (`me`: their key) is "you"."""
    lines = []
    for t in sorted(pic.things, key=lambda t: (_KIND_ORDER.get(t["kind"], 9), t["name"].lower())):
        if t["kind"] in ("duty", "place"):
            continue
        leaders = [h for h in t["holders"] if h["how"] not in ("serves in it", "learning it")]
        name = t["name"] + (" (department)" if t["kind"] == "department" else "")
        if leaders:
            lines.append(f"{name}: " + ", ".join(dict.fromkeys(_who(h, me) for h in leaders[:4])))
        elif t.get("gap"):
            lines.append(f"{name}: nobody yet")
    out, used = [], 0
    for i, line in enumerate(lines):
        if used + len(line) + 2 > max_chars:
            out.append(f"…{len(lines) - i} more (whos_who reads them)")
            break
        out.append(line)
        used += len(line) + 2
    return "; ".join(out)
