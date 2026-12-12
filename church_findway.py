"""church_findway.py — Chief knows where everything is on a church's menu.

Kevin, 2026-11-16, after loading his first church: "major navigation issues
such as where everything is." The app answers "where is" and "how do I" in
three places that must agree: its search, its Help Center and Chief. The
first two read the map of a church's app in the frontend
(src/core/components/church/findway). This is Chief's copy.

A pastor in his first week needs to pay a deacon back for paint. In the
app that is a check request: Office, Money out, Check requests. Before
this, Chief's directions listed the business rooms only, so he was told
about invoices. Now Chief has the church's menu door by door, and when the
question matches one of the Help Center's answers, that answer is handed to
it for the turn with the page to open.

    church_findway.json ... the frontend's export
                            (scripts/export-church-map.mjs there): the
                            doors, each page's name, tab and sub, who sees
                            it, the words people type for it, and its card
                            (what you do there, the "how do I" answers).
                            NEVER edit it by hand: change the frontend and
                            export again
    menu_block() .......... the whole church's menu, for the per-business
                            part of the prompt (the same for every login
                            of a church, so it caches). Each page carries
                            who sees it; the THIS LOGIN block (chief_areas)
                            already says which areas a login has
    turn_block() .......... for this message only: the answers and pages it
                            matches, cut to what the login's areas show.
                            Nothing when nothing matches, so a turn that
                            isn't a "where" or a "how" pays nothing
    the matcher ........... the frontend's (findway/churchMap.ts
                            matchAnswers), line for line, so Chief and the
                            Help Center pick the same answer

Switched by CHIEF_FINDWAY: on (the default) | off.

Reach, redesigned (M-18, reach_social.REACH_SOCIAL): where that switch is
open for this login at this church, the app draws Social media as one page
(Create, Posts and Build's Social Media become its tabs), Outreach on the
Messages door, and Video studio and Clips as rows of Media. Chief reads the
map the same way:

    church_findway_reach.json ... what the switch changes, made from the
                                  app's export with the switch off and on
                                  (scripts/reach_social_map.py): the doors it
                                  lays out again and the pages it changes.
                                  Laid over this file's map, never written
                                  into it, so with the switch off nothing moves
    REACH ....................... this turn's answer, a context variable, so
                                  one church or login being switched on never
                                  changes another's. chief_chat and the
                                  guidebook's routes bind it (bind_reach);
                                  everywhere else it is False: today's map

The combined menu (church_parts.CHURCH_MENU; Kevin, 2026-12-11: "the combine
setup 60 you did is great and I agree to that"): where that switch is open for
this login at this church, pages that do one job between them share a row and
are its tabs. Every page keeps its address and who sees it; what moved is
where it is and what it is called there:

    church_findway_menu.json .... the app's combined menu (export-church-map
                                  --menu there): each door's rows, each row's
                                  tabs, and every page's card. It is drawn with
                                  the Reach redesign, the Sunday hub, the
                                  Library and Church documents on, as they are
                                  for every church. NEVER edit it by hand
    MENU ........................ this turn's answer, bound beside REACH
    a page opened from inside ... (a switch retired it, or it is another page's
                                  tab) is on no menu: it has a place when it is
                                  opened, and its answers are not offered, as in
                                  the app's Help Center
"""
from __future__ import annotations

import contextvars
import json
import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("church_findway")

_FILE = Path(__file__).with_name("church_findway.json")
_REACH_FILE = Path(__file__).with_name("church_findway_reach.json")
_MENU_FILE = Path(__file__).with_name("church_findway_menu.json")

# Pages the map has a card for that today's menu does not list: the
# marketing desk is open for every business, and it took their place
# (Posts opens Marketing; Video studio and Video Clips are tabs of Create).
# Visitor flow's room (operate:guests, the Welcome Path's) opens from the
# menu's one Visitor flow row (Kevin, 2026-11-21, "One Visitor flow room").
TAKEN_BY = {"grow:content": "grow:marketing", "grow:video-studio": "grow:create", "grow:video-clips": "grow:create",
            "operate:guests": "grow:funnel"}
NOT_ON_THE_MENU = set(TAKEN_BY)
# With the Reach redesign on (REACH, below), Create, Posts and Build's Social
# Media are tabs of Social media (the app's marketing-desk/lib/reachRoutes
# lands their old addresses there), and Video studio and Clips are rows of
# Media again.
TAKEN_BY_REACH = {"grow:content": "grow:marketing", "grow:create": "grow:marketing",
                  "build:social-media": "grow:marketing", "operate:guests": "grow:funnel"}
# With the combined menu on: the Reach redesign's, and the one Notes page (Tasks & notes).
TAKEN_BY_MENU = {**TAKEN_BY_REACH, "grow:notes": "operate:notes"}
# A page opened from inside whose own row is empty for that reason: the row it is opened from.
INSIDE_OF = {"operate:worship-media": "This Sunday"}

# Whether this turn reads the map with the Reach redesign on. Bound per turn
# and per request (bind_reach), never for the whole process.
REACH: contextvars.ContextVar[bool] = contextvars.ContextVar("church_findway_reach", default=False)


def reach_for(user: Any, business_id: Any) -> bool:
    """reach_social.open_for, for this login at this business: what the app's
    menu follows. Can't tell is no: today's map."""
    try:
        import reach_social
        return bool(reach_social.open_for(user, business_id))
    except Exception:  # noqa: BLE001
        return False


def bind_reach(user: Any, business_id: Any) -> contextvars.Token:
    """Read the map as this login at this business sees it, until the token is reset."""
    return REACH.set(reach_for(user, business_id))


# Whether this turn reads the combined menu. Bound where REACH is, never for the whole process.
MENU: contextvars.ContextVar[bool] = contextvars.ContextVar("church_findway_menu", default=False)

# How a map is drawn: False (today's), True (the Reach redesign) or COMBINED. What the cached readers below are
# asked for, so one church's menu is never another's.
COMBINED = "menu"


def menu_for(user: Any, business_id: Any) -> bool:
    """church_parts.menu_open, for this login at this business: what the app's
    menu follows. Can't tell is no: the menu as it was."""
    try:
        import church_parts
        return bool(church_parts.menu_open(user, business_id))
    except Exception:  # noqa: BLE001
        return False


def bind_menu(user: Any, business_id: Any) -> contextvars.Token:
    """Read the combined menu where this login at this business has it, until the token is reset."""
    return MENU.set(menu_for(user, business_id))


def _reach() -> bool:
    """Whether Social media is one page here: the redesign is on, or the combined menu, which is drawn with it."""
    return bool(REACH.get()) or _combined()


def _combined() -> bool:
    return bool(MENU.get()) and bool(_menu_map()["doors"])


def _drawn() -> Any:
    """How this turn's map is drawn: COMBINED, or whether the Reach redesign is on."""
    return COMBINED if _combined() else bool(REACH.get())


def _taken_by(drawn: Any) -> Dict[str, str]:
    return TAKEN_BY_MENU if drawn == COMBINED else TAKEN_BY_REACH if drawn else TAKEN_BY

# An area's short name, for the tag after a page.
AREA_TAG = {
    "worship_media": "sunday", "kids_youth": "kids", "people_care": "people", "groups_classes": "groups",
    "office": "office", "website_outreach": "media", "messages_safety": "safety",
}


def mode() -> str:
    m = (os.environ.get("CHIEF_FINDWAY") or "on").strip().lower()
    return m if m in ("off", "on") else "on"


@lru_cache(maxsize=1)
def _map() -> Dict[str, Any]:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — no map means today's Chief, never a failed turn
        logger.warning("church findway: the map could not be read")
        return {"doors": []}


def apply_reach(base: Dict[str, Any], change: Dict[str, Any]) -> Dict[str, Any]:
    """A map with the Reach redesign's change laid over it: a door the change
    lays out again ({door id: [{caption, pages: [keys]}]}) takes that layout,
    and a page the change carries replaces the map's own, wherever it sits.
    A key that neither has is left out (the test holds there are none)."""
    by_key = {p.get("key"): p for d in base.get("doors") or [] for g in d.get("groups") or []
              for p in g.get("pages") or []}
    by_key.update(change.get("pages") or {})
    layout = change.get("doors") or {}
    doors = []
    for door in base.get("doors") or []:
        if door.get("id") in layout:
            groups = [{"caption": g.get("caption") or "", "pages": [by_key[k] for k in g.get("pages") or [] if k in by_key]}
                      for g in layout[door["id"]]]
        else:
            groups = [{**g, "pages": [by_key.get(p.get("key"), p) for p in g.get("pages") or []]}
                      for g in door.get("groups") or []]
        doors.append({**door, "groups": [g for g in groups if g["pages"]]})
    return {**base, "doors": doors}


@lru_cache(maxsize=1)
def reach_change() -> Dict[str, Any]:
    """church_findway_reach.json. Unreadable is no change: today's map."""
    try:
        return json.loads(_REACH_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        logger.warning("church findway: the Reach map could not be read")
        return {}


def lay_out(export: Dict[str, Any]) -> Dict[str, Any]:
    """The combined menu's export ({doors: [{id, label, rows: [{name, part, tabs}]}], pages}) as a map in this
    file's shape: a row is a group. Pages that share a row go under its name, each by its tab's; a row that is one
    page is that page, by the row's name. A page also carries:
        label ... what it goes by in the app's search: a row's first page by the row's name, the others by their
                  tab's
        was ..... the name it had before, where the row and the tab don't already say it
        called .. the names that ask for it: its label and the name it had. A tab's name that is one everyday word
                  ("The week", "Setup", "Yours") asks for no page on its own
        part .... the part of the church that takes it off the menu (church_parts.PARTS), if one does
        inside .. it is opened from inside another page, and is on no menu"""
    cards = export.get("pages") or {}
    doors = []
    for door in export.get("doors") or []:
        groups = []
        for row in door.get("rows") or []:
            tabs = [t for t in row.get("tabs") or [] if t.get("key") in cards]
            shown = [t for t in tabs if not t.get("inside")]
            alone = len(shown) == 1 and len(tabs) == 1
            laid = []
            for t in tabs:
                card, tab = cards[t["key"]], t.get("tab") or row.get("name") or ""
                first = bool(shown) and t is shown[0]
                name = row.get("name") if first and len(shown) == 1 else tab
                label = row.get("name") if first else tab
                was = card.get("name") or ""
                said = set(key_words(f"{row.get('name')} {name}"))
                laid.append({**card, "name": name, "label": label,
                             "called": ([label] if first or len(key_words(label)) > 1 else []) + [was],
                             **({"was": was} if not set(key_words(was)) <= said else {}),
                             **({"part": row["part"]} if row.get("part") else {}),
                             **({"inside": True} if t.get("inside") else {})})
            if laid:
                caption = "" if alone and shown else INSIDE_OF.get(laid[0].get("key"), row.get("name")) or ""
                groups.append({"caption": caption, "pages": laid})
        doors.append({"id": door.get("id"), "label": door.get("label"), "groups": groups})
    return {"doors": doors}


@lru_cache(maxsize=1)
def _menu_map() -> Dict[str, Any]:
    """church_findway_menu.json, laid out. Unreadable is no combined menu: Chief reads the map as it was."""
    try:
        return lay_out(json.loads(_MENU_FILE.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        logger.warning("church findway: the combined menu's map could not be read")
        return {"doors": []}


@lru_cache(maxsize=3)
def _map_for(drawn: Any) -> Dict[str, Any]:
    if drawn == COMBINED:
        return _menu_map()
    return apply_reach(_map(), reach_change()) if drawn else _map()


def pages() -> List[Dict[str, Any]]:
    """Every page on the menu, each with its door and its place:
    {key, tab, sub, name, sees, what, words, answers, door, where}. This
    turn's map (REACH, MENU)."""
    return _pages(_drawn())


@lru_cache(maxsize=3)
def _pages(drawn: Any = False) -> List[Dict[str, Any]]:
    return [p for p in _placed(drawn) if not p.get("inside")]


@lru_cache(maxsize=3)
def _placed(drawn: Any = False) -> List[Dict[str, Any]]:
    """_pages, and the pages opened from inside another (the combined menu's `inside`), each with its place."""
    out: List[Dict[str, Any]] = []
    hidden = set(_taken_by(drawn))
    for door in _map_for(drawn).get("doors") or []:
        for group in door.get("groups") or []:
            for page in group.get("pages") or []:
                if page.get("key") in hidden:
                    continue
                where = [door.get("label") or ""] + ([group["caption"]] if group.get("caption") else [])
                out.append({**page, "door": door.get("label") or "", "where": " › ".join(where + [page.get("name") or ""])})
    return out


def page(tab: Optional[str], sub: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """A page on the menu by its key ("operate:spaces") or its tab and sub,
    in the menu's words (its `where`). A page the marketing desk replaced is
    the page it sits in now (TAKEN_BY). None when the map hasn't it. This
    turn's map (REACH, MENU)."""
    drawn = _drawn()
    key = str(tab or "") if sub is None else f"{tab}:{sub}"
    key = _taken_by(drawn).get(key, key)
    return next((p for p in _placed(drawn) if p.get("key") == key), None)


def _is_church(biz: Optional[Dict[str, Any]]) -> bool:
    try:
        import church_follow_up
        return bool(biz) and church_follow_up.is_church(biz or {})
    except Exception:  # noqa: BLE001
        return False


# ─── Who sees a page ──────────────────────────────────────────────────

def shown_to(page: Dict[str, Any], scope: Optional[Dict[str, Any]], duties: Any = None) -> bool:
    """Whether a login kept to its areas (chief_areas.scope_for) has the
    page. No scope is the whole church: the owner, an admin. Money pages
    are never a lane's (the menu's own rule, churchStructure MONEY). A
    page a duty opens (its `duties`: churchStructure DUTY_OF, ASKED_BY) is
    on the menu of whoever does that duty, whatever their areas."""
    if scope is None:
        return True
    sees = page.get("sees")
    if sees == "every":
        return True
    if sees == "money" or not isinstance(sees, list):
        return False
    if duties and any(d in duties for d in page.get("duties") or []):
        return True
    mine = scope.get("areas") or []
    return any(a in mine for a in sees)


def _duty_labels(keys: List[str]) -> List[str]:
    try:
        import church_duties
        return [church_duties.CATALOG[k]["label"] for k in keys if k in church_duties.CATALOG]
    except Exception:  # noqa: BLE001 — no labels means the tag says areas only
        return []


def _tag(page: Dict[str, Any]) -> str:
    sees = page.get("sees")
    if sees == "every":
        return ""
    if sees == "money":
        return " [money]"
    tag = ", ".join(AREA_TAG.get(a, a) for a in sees) if sees else "owner"
    duties = _duty_labels(page.get("duties") or [])
    if duties:
        tag += "; +" + " / ".join(duties)
    return f" [{tag}]"


def _path(page: Dict[str, Any]) -> str:
    """How navigate opens it: operate and grow pages by sub, build pages
    by page."""
    if page.get("sub") == "@roster":
        return "a module page: open it by its module id"
    return f"{page.get('tab')}/{page.get('sub')}"


def place_of(biz: Optional[Dict[str, Any]], tab: Optional[str], leaf: Optional[str]) -> Optional[str]:
    """Where a page sits on a church's menu, in the menu's words: "Office ›
    Money out › Check requests". None for a business that isn't a church,
    a page the map does not have, or the switch off. handle_navigate labels
    what it opened with this, and Chief repeats the label."""
    if mode() == "off" or not _is_church(biz):
        return None
    tab = (tab or "").lower().strip()
    if tab == "home":
        return "Home"
    drawn = _drawn()
    for page in _placed(drawn):
        if page.get("tab") == tab and page.get("sub") == leaf:
            return page["where"]
    gathered = REACH_TABS.get(f"{tab}:{leaf}") if drawn else None
    if gathered:
        home = next((p for p in _pages(drawn) if p.get("key") == "grow:marketing"), None)
        return f"{home['where']} › {gathered}" if home else None
    if drawn == COMBINED:
        # An address the combined menu has under another page's (grow/notes is Office › Tasks & notes › Notes).
        moved = TAKEN_BY_MENU.get(f"{tab}:{leaf}")
        home = next((p for p in _pages(drawn) if p.get("key") == moved), None) if moved else None
        return home["where"] if home else None
    return None


# With the Reach redesign on, the tab of Social media each old address opens
# (the app's marketing-desk/lib/reachRoutes LANDS, in the tabs' own names).
REACH_TABS = {"grow:create": "Create", "grow:content": "Calendar", "build:social-media": "Accounts"}
# Said under the menu with the Reach redesign on: its tabs are where the old pages went.
REACH_LINE = (
    "  Social media (grow/marketing) is one page with five tabs: This week, Create, Calendar, Results and Accounts. "
    "Create, Posts and Social Media are not pages of their own here: a post or a flyer is made on its Create tab, "
    "the accounts are connected on its Accounts tab, and Outreach (email and texts to the church's own people) is "
    "on the Messages door. For a post, a flyer or the accounts, open Social media; never send anyone to Create or "
    "Social Media as a page of its own.\n")


# ─── The menu, for the per-business part of the prompt ────────────────

def menu_block(biz: Optional[Dict[str, Any]]) -> str:
    """The church's menu, door by door. Empty for a business that isn't a
    church, or with the switch off. The same text for every login of a
    church that reads the same map (REACH, MENU): who sees a page is said by
    its tag."""
    if mode() == "off" or not _is_church(biz):
        return ""
    return _menu_text(_drawn())


@lru_cache(maxsize=3)
def _menu_text(drawn: Any = False) -> str:
    lines: List[str] = []
    hidden = set(_taken_by(drawn))
    for door in _map_for(drawn).get("doors") or []:
        parts: List[str] = []
        for group in door.get("groups") or []:
            shown = [p for p in group.get("pages") or [] if p.get("key") not in hidden and not p.get("inside")]
            if not shown:
                continue
            row = "; ".join(f"{p['name']} ({_path(p)}{'; was ' + p['was'] if p.get('was') else ''}){_tag(p)}" for p in shown)
            # A combined row with one page left on the menu is that page, by the row's name.
            alone = drawn == COMBINED and len(shown) == 1
            parts.append((group["caption"] + ": " if group.get("caption") and not alone else "") + row)
        if parts:
            lead = "Home (home); " if door.get("id") == "home" else ""
            lines.append(f"  {door.get('label')} — {lead}" + " | ".join(parts))
    if not lines:
        return ""
    combined = drawn == COMBINED
    how_listed = (
        "Each door lists its rows, parted by | here. A row with more than one page shows them as tabs across the top of "
        "the page. This is every page, as Row (tab/sub), or Row: Tab (tab/sub); Tab (tab/sub). \"was\" is the name a "
        "page had before the rows were combined: people still say it, so know it, and answer with the name it has now:\n"
        if combined else
        "Each door lists its pages, some under a small heading. This is every page, as Name (tab/sub):\n")
    how_said = (
        "say the door, the row, and the tab when the row has tabs, by the names above (\"That is a check request. It is "
        "in Giving, under Money out, on the Check requests tab.\")"
        if combined else
        "say the door, the heading if "
        "there is one, and the page by the names above (\"That is a check request. It is in Office, under Money out, "
        "Check requests.\")")
    money_out = ("Check requests, under Money out in Giving" if combined else "Check requests in Office, never Giving")
    opened = "Giving › Money out › Check requests" if combined else "Office › Money out › Check requests"
    return (
        "THIS CHURCH'S MENU — a church does not see Operate, Grow and Build. Its menu is eleven doors down the side: "
        "Home, Sunday, People, Giving, Messages, Office, Media, Reach, Web, then Settings and Help at the foot. "
        + how_listed
        + "\n".join(lines) + "\n"
        "  How to use it: when someone asks where something is or how to do something, " + how_said + ", then offer to take them there and open it with navigate (tab and sub as written; a "
        "build page goes in \"page\"). These names replace the business names in the destination map and SURFACE "
        "NAMES above: a church has no Contacts, Lead Flow, Today, Invoices or Services & Products on its menu. Their "
        "people are Members, Bills are what the church sends, Gifts is where giving is recorded, and money going "
        "out (paying someone back, a ministry's budget) is " + money_out + ". In an email or a "
        "text you write TO the person who was sent one (a reminder, a thank-you), call it a bill, never an invoice: "
        "that is the word on what they received. A tag says who "
        "has the page: [money] is the owner, admins and the treasurer only; [owner] the owner and admins; any other "
        "tag names the areas whose logins have it; no tag is every login; a +Duty after them (\"+Rooms\") is a duty in "
        "THE OFFICE whose holder has the page too, whatever their areas. For a login kept to a lane, never point "
        "to a page its areas or its duties do not give it: say who handles it. The places on this menu, the ones THE "
        "OFFICE gives beside each duty and those in a HELP CENTER ANSWERS block are confirmed: give them as written, "
        "door first, and never say you have no confirmed path or won't guess the way. The steps inside a page are the Help Center's "
        "(operate/help-center has every written answer): when a HELP CENTER ANSWERS block is in this turn, give its "
        "steps; without one, give the place and the button THE OFFICE names, and offer to open it. When you open a page, the action "
        "comes back saying where it is (\"Opened " + opened + "\"): say the place in those "
        "words, door first, and never as Operate, Grow or Build.\n"
        + ("  A page of a part that is off (PARTS OF THIS CHURCH, when it is in this prompt) is not on their menu until "
           "the part is on. It opens all the same: take them there, and say which part it is in.\n" if combined else "")
        + (REACH_LINE if drawn else "")
    )


# ─── Matching what was asked (the frontend's matcher, line for line) ──

_STOP = {
    "a", "an", "the", "to", "of", "in", "on", "for", "at", "by", "with", "and", "or", "my", "our", "i", "we", "me",
    "us", "is", "are", "it", "do", "does", "can", "how", "where", "what", "who", "when", "which", "this", "that",
    "there", "need", "want", "would", "like", "should", "please", "get", "go", "find", "some", "someone",
    "something", "up", "out", "from", "into", "so", "be", "have", "has", "did", "was", "were", "will", "am", "work",
}


def _stem(w: str) -> str:
    if w == "paid":
        return "pay"
    if w == "gave":
        return "give"
    if w == "sent":
        return "send"
    if len(w) > 5 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("ed"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def key_words(text: str) -> List[str]:
    words = re.split(r"[^a-z0-9]+", re.sub(r"[’']", "", (text or "").lower()))
    stems = [_stem(w) for w in words if w and w not in _STOP]
    return [w for w in stems if w not in _STOP]


def _fit(asked: List[str], phrase: List[str]) -> float:
    if not asked or not phrase:
        return 0.0
    last = len(asked) - 1
    for i, w in enumerate(asked):
        hit = w in phrase or (i == last and len(w) >= 3 and any(p.startswith(w) for p in phrase))
        if not hit:
            return 0.0
    exact = 1.0 if asked[last] in phrase else 0.9
    return exact * (0.7 + 0.3 * (len(asked) / max(len(asked), len(phrase))))


def _label(page: Dict[str, Any]) -> str:
    """What a page is called when it is asked for: on the combined menu a row's first page goes by the row's name."""
    return page.get("label") or page.get("name") or ""


def match_answers(message: str, scope: Optional[Dict[str, Any]] = None, limit: int = 2,
                  duties: Any = None, off: Any = ()) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """(answer, page) for the answers a message asks for, best first, cut
    to the pages the login's areas and duties show. `off`: the parts this
    church has off its menu, whose answers come after the menu's own."""
    asked = key_words(message)
    if not asked or len((message or "").strip()) < 2:
        return []
    mine = [p for p in pages() if shown_to(p, scope, duties)]
    mine.sort(key=lambda p: bool(off) and p.get("part") in off)      # stable: the menu's order, then the parts off it
    pool: List[Tuple[Dict[str, Any], Dict[str, Any]]] = [(a, p) for p in mine for a in p.get("answers") or []]
    scored: List[Tuple[float, int, Tuple[Dict[str, Any], Dict[str, Any]]]] = []
    last = len(asked) - 1
    for i, (a, p) in enumerate(pool):
        s = _fit(asked, key_words(a.get("q") or "")) * 4
        for w in a.get("words") or []:
            s = max(s, _fit(asked, key_words(w)) * 2.6)
        if not s:
            wide = key_words(" ".join([a.get("q") or "", *(a.get("words") or []), _label(p), *(p.get("words") or [])]))
            if all(w in wide or (k == last and len(w) >= 3 and any(x.startswith(w) for x in wide)) for k, w in enumerate(asked)):
                s = 1.0
        if s:
            scored.append((s, i, (a, p)))
    if not scored and len(asked) >= 3:
        # Nothing holds every word, which is usual when the question carries
        # a name ("pay Deacon Ray back"). An answer that holds at least two
        # of its words, and half of them, one of them in the task itself, is
        # still worth offering: most words first, then most in the task.
        for i, (a, p) in enumerate(pool):
            task = key_words(a.get("q") or "")
            own = key_words(" ".join([a.get("q") or "", *(a.get("words") or []), _label(p), *(p.get("words") or [])]))
            hits = sum(1 for w in asked if w in own)
            in_task = sum(1 for w in asked if w in task)
            if hits >= 2 and hits * 2 >= len(asked) and in_task:
                scored.append((hits / len(asked) + in_task / 100, i, (a, p)))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [row for _, _, row in scored[:limit]]


def _plain(text: str) -> str:
    """Lower case, letters and numbers only, a space at each end, so
    " follow up board " is found in " what is the follow up board for "."""
    return " " + " ".join(re.findall(r"[a-z0-9]+", (text or "").lower().replace("’", "").replace("'", ""))) + " "


def match_pages(message: str, scope: Optional[Dict[str, Any]] = None, limit: int = 3,
                duties: Any = None) -> List[Dict[str, Any]]:
    """The pages a message names: by the menu's name for them, or a word
    of two letters or more people type for them said whole."""
    text = _plain(message)
    out: List[Tuple[int, int, Dict[str, Any]]] = []
    for i, p in enumerate(pages()):
        if not shown_to(p, scope, duties):
            continue
        s = 2 if any(len(n) > 2 and n in text for n in map(_plain, p.get("called") or [p.get("name") or ""])) else 0
        if not s:
            # One of its words said whole: a phrase, or a single word long
            # enough not to be everyday speech ("give", "text", "help").
            for w in p.get("words") or []:
                if (" " in w or len(w) >= 7) and _plain(w) in text:
                    s = 1
                    break
        if s:
            out.append((s, i, p))
    out.sort(key=lambda x: (-x[0], x[1]))
    return [p for _, _, p in out[:limit]]


# ─── This turn ────────────────────────────────────────────────────────

PAGE_ANSWERS = 2             # a named page's own answers a turn is given

# A message that asks where something is or how to do it. A question about
# the church's own numbers ("what did we take in last Sunday") is not one,
# and neither is an order ("text the deacons"): the menu block covers
# opening a page by name.
_ASKS = re.compile(
    r"\b(where|how (do|can|would|should|to)\b|can'?t find|cannot find|can not find|looking for|take me to|"
    r"which (page|door|tab)|what (page|door|tab)|is there (a|any) (way|page|place)|what is .{0,40} for\b|"
    r"what does .{0,40} do\b|walk me through|show me how|how does)", re.I)


def page_answers(message: str, page: Dict[str, Any], limit: int = PAGE_ANSWERS) -> List[Dict[str, Any]]:
    """A named page's own answers, the ones sharing most of the message's
    words first (the app's search lists a page's answers under it): a long
    question that names its page ("add it to Services & Events with
    volunteer spots") holds too many words for any one answer to match."""
    asked = set(key_words(message))
    rows = [(len(asked & set(key_words(" ".join([a.get("q") or "", *(a.get("words") or [])])))), i, a)
            for i, a in enumerate(page.get("answers") or [])]
    rows.sort(key=lambda x: (-x[0], x[1]))
    return [a for hits, _, a in rows[:limit] if hits]


def asks(message: str) -> bool:
    """Whether a message reads like a "where" or a "how" (turn_block's gate)."""
    return bool(message) and bool(_ASKS.search(message))


def duties_of(biz: Optional[Dict[str, Any]], user_id: Any) -> Optional[frozenset]:
    """The duties a church login does (church_duties.standing, kept a
    minute), for the pages a duty opens. None when it can't be read: the
    login's areas alone decide then, as before."""
    try:
        import church_duties
        if not _is_church(biz) or not user_id:
            return None
        return frozenset(church_duties.standing(str((biz or {}).get("id") or ""), str(user_id)).get("duties") or ())
    except Exception:  # noqa: BLE001 — unread duties add no page
        return None


def off_here(biz: Optional[Dict[str, Any]]) -> Tuple[str, ...]:
    """The parts of this church that are off its menu (church_parts), where
    this turn reads the combined menu. Asked of the church, not the login, as
    PARTS OF THIS CHURCH is (church_parts.chief_block), so the two never say
    different things. Can't tell is none: an answer is given the same either
    way, without the line that its page is off the menu."""
    if not _combined():
        return ()
    try:
        import church_parts
        off = church_parts.off_parts(biz)
        return tuple(off) if off and church_parts.parts_open((biz or {}).get("id")) else ()
    except Exception:  # noqa: BLE001
        return ()


def _part_name(part: str) -> str:
    import church_parts
    return church_parts.PARTS[part]["name"]


def turn_block(biz: Optional[Dict[str, Any]], message: str, scope: Optional[Dict[str, Any]] = None,
               duties: Any = None) -> str:
    """The Help Center's answers and the pages this message matches, for
    the turn's tail. Empty unless the business is a church, the switch is
    on, and the message reads like a "where" or a "how". `duties`: the
    login's (church_duties.standing), for the pages a duty opens."""
    if mode() == "off" or not _is_church(biz) or not asks(message):
        return ""
    try:
        off = off_here(biz)
        answers = match_answers(message, scope, 2, duties, off)
        # A page is named only when no answer was: an answer already says its page.
        named = [] if answers else match_pages(message, scope, 2, duties)
        # A named page brings the answers of its own the message shares words with.
        answers += [(a, p) for p in named for a in page_answers(message, p)]
    except Exception:  # noqa: BLE001 — a failed match adds nothing
        logger.warning("church findway: matching failed")
        return ""
    if not answers and not named:
        return ""

    def put_away(p: Dict[str, Any]) -> str:
        return f" (off their menu: it is in {_part_name(p['part'])}, a part that is off here)" if p.get("part") in off else ""
    lines = ["HELP CENTER ANSWERS — written from the pages themselves, the same words the app's Help Center shows. "
             "If one fits what they asked, give it in your own words, keep the button and tab names as written, say "
             "the place, and offer to take them there. If none fits, do not force it."]
    for a, p in answers:
        opens = ("open with navigate build/settings" if a.get("settings")
                 else f"open with navigate {_path(p)}")
        lines.append(f"  • {a.get('q')} — {p['where']} ({opens}){put_away(p)}: {a.get('a')}")
    for p in named:
        lines.append(f"  • The page {p['where']} ({_path(p)}){put_away(p)}: {p.get('what')}")
    return "\n".join(lines) + "\n"
