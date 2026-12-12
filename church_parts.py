"""church_parts.py — Parts of your church, and the smaller church menu.

Kevin, 2026-12-11, on the click-through "Smaller church menu": "the combine
setup 60 you did is great and I agree to that. build this." A church's menu had
grown to 101 pages, and all of them were there on its first day. Two things
change that, each with its own switch:

    CHURCH_MENU ....... the combined menu: 101 rows become 60, because pages
                        that do one job between them share a row and become its
                        tabs (New people: Guests, Follow-up, Next steps). Every
                        page keeps its own address and its own access rule, so
                        links, Chief's directions and who sees what still hold.
                        The app draws it; this file only says whether it's on.
    CHURCH_PARTS ...... Parts of your church: ten parts the owner or an Admin
                        turns on and off (Settings, Parts of your church). An
                        off part leaves the menu, and that is all it does.

Both are off | owner | on, and on when unset since 2026-12-12 (Kevin: "turn the
new menu on for every church"). on is every church; owner is the platform
owner's own login at a church and every login at a church he owns. Never a
business that isn't a church. The code default is the record; Railway is the
rollback: CHURCH_MENU=off puts every church's menu back as it was, and no part
hides anything.

THE RULES (Kevin approved them with the mock)
  · Off hides, and only hides. Nothing is deleted, nothing that is running
    stops, and the page still opens from a link, search or Chief, where the app
    offers to turn the part back on. No route anywhere asks this file whether a
    part is on before it works.
  · A church that was here before keeps everything on: no setting means on.
  · A church made from now on starts with one part on, Care & shepherding
    (Kevin: "that is a part of the first experience"), and the pages every
    church has.
  · The owner and Admins turn parts on and off. Everyone else's menu follows.
    A part never shows a login a page its areas don't.
  · The price doesn't change with the parts.

WHERE IT'S KEPT. businesses.settings.church_parts: {"kids": false, ...}, one key
a part, written one part at a time (business_settings.merge, so two people
turning on two parts at once both keep theirs). A part with no key is on.

    GET /church/parts?business_id=   {menu, parts, off: [...], can_edit}
    PUT /church/parts?business_id=   {part, on}: the owner or an Admin

The GET never says a no it can't stand behind: the app keeps the answer for the
visit, so a read that failed is a 503 it asks again about (reach_social's rule).
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException

import business_access
import sb_clients
from auth_supabase import AuthedUser, UserSession, require_user

logger = logging.getLogger("church_parts")

router = APIRouter(prefix="/church/parts", tags=["church"])

KEY = "church_parts"
MODES = ("off", "owner", "on")
CANT_TELL = "Your menu couldn't be checked just now. Ask again."
NOT_ON = "Parts of your church isn't switched on here yet."
NOT_SAVED = "That didn't save. Nothing was changed. Try again."
WHO = "Only the church's owner or an Admin turns parts on and off."

# The ten parts, in the order the page shows them. `holds` is what a person
# finds in it, in the menu's own words: Chief and the refusals read it.
PARTS: Dict[str, Dict[str, str]] = {
    "kids": {"name": "Kids", "holds": "Kids check-in and its stations"},
    "groups": {"name": "Groups & classes", "holds": "Groups, and Classes & discipleship"},
    "care": {"name": "Care & shepherding", "holds": "Care (prayer and help requests) and Shepherding"},
    "volunteers": {"name": "Volunteers & leaders",
                   "holds": "Volunteers (who serves when, the week, background checks and hours) and Leaders"},
    "worship": {"name": "Worship & live", "holds": "Songs, Sunday setup and Live"},
    "media": {"name": "Sermons & media",
              "holds": "Sermons, Video studio, Clips, the Library, Daily reading and Resources"},
    "web": {"name": "Website & social",
            "holds": "Website, Brand Studio, Social media, Testimonies, Get found and Outreach"},
    "app": {"name": "Member app", "holds": "the Member app, News & celebrations and Member messaging"},
    "office": {"name": "Building & records",
               "holds": "Building (rooms, rentals, supplies), Projects & goals, Bills, Church documents, "
                        "Church records, Board & minutes and Trackers"},
    "money": {"name": "Money out & store",
              "holds": "Money out (check requests, pay staff, contractors), the Store and Find a grant"},
}

# What a new church has on from its first day, beside the pages every church has.
STARTS_WITH = ("care",)


# ─── The switches ─────────────────────────────────────────────────────

def menu_mode() -> str:
    m = (os.environ.get("CHURCH_MENU") or "on").strip().lower()
    return m if m in MODES else "off"


def parts_mode() -> str:
    """Never open wider than the combined menu: a part is rows of that menu,
    so with CHURCH_MENU back at off there is nothing for a part to hide."""
    m = (os.environ.get("CHURCH_PARTS") or "on").strip().lower()
    return min(m if m in MODES else "off", menu_mode(), key=MODES.index)


# What an update that waits on this reads (platform_updates.SWITCHES): the menu's own switch.
mode = menu_mode


def business_open(business_id: Any) -> bool:
    """Whether the combined menu is on for this business, whoever is asking:
    what an update waiting on `church_menu` goes by. Can't tell is no."""
    return menu_open(None, business_id)


def _platform_login(email: Any) -> bool:
    owner = (os.environ.get("PLATFORM_OWNER_EMAIL") or "kmjcreativesolution@gmail.com").strip().lower()
    return bool(email) and str(email).strip().lower() == owner


def answer(mode: str, email: Any, business_id: Any) -> Optional[bool]:
    """Whether a switch at `mode` is open for this login at this business:
    True or False when the server can tell, None when a read failed. A church
    only, whatever the mode."""
    if mode not in ("owner", "on") or not business_id:
        return False
    import reach_social
    church = reach_social.church_answer(business_id)
    if not church:
        return church                          # False: not a church. None: can't tell
    if mode == "on" or _platform_login(email):
        return True
    import member_asks
    if member_asks.platform_church(business_id):
        return True
    return reach_social.owner_answer(business_id)   # the same no, told apart from a failed read


def menu_open(user: Any, business_id: Any) -> bool:
    """The combined menu, for this login here. Can't tell is no: today's menu."""
    try:
        return answer(menu_mode(), getattr(user, "email", ""), business_id) is True
    except Exception:  # noqa: BLE001
        return False


def parts_open(business_id: Any, email: Any = "") -> bool:
    """Parts of your church, here. Can't tell is no."""
    try:
        return answer(parts_mode(), email, business_id) is True
    except Exception:  # noqa: BLE001
        return False


# ─── What's on ────────────────────────────────────────────────────────

def off_parts(business: Optional[Dict[str, Any]]) -> List[str]:
    """Pure: the parts a church has turned off, in the page's order. A part
    with no key is on, and so is anything but a plain false."""
    kept = ((business or {}).get("settings") or {}).get(KEY)
    kept = kept if isinstance(kept, dict) else {}
    return [k for k in PARTS if kept.get(k) is False]


def starting() -> Dict[str, bool]:
    """What settings.church_parts holds for a church on its first day."""
    return {k: k in STARTS_WITH for k in PARTS}


def at_birth(settings: Dict[str, Any], business_type: Any, email: Any) -> Dict[str, Any]:
    """A new business's settings, with the small starting menu when it's a
    church and the switch is open for whoever is making it. What a client sent
    for the key is never kept: the first day is the server's. Never raises; a
    church that can't be told apart starts with everything on, as before."""
    out = {k: v for k, v in (settings or {}).items() if k != KEY}
    try:
        import church_follow_up
        m = parts_mode()
        if church_follow_up.is_church({"type": business_type}) and (m == "on" or (m == "owner" and _platform_login(email))):
            out[KEY] = starting()
    except Exception as e:  # noqa: BLE001 — a signup never fails over its menu
        logger.warning("church parts: the starting menu was left whole (%s)", type(e).__name__)
        out.pop(KEY, None)
    return out


def set_part(business_id: str, part: str, on: bool) -> Optional[List[str]]:
    """Turn one part on or off, and no other. The parts now off, or None when
    nothing was written."""
    import business_settings
    out = business_settings.merge(business_id, set={part: bool(on)}, under=[KEY])
    if not isinstance(out, dict):
        return None
    return off_parts({"settings": out})


def part_named(said: Any) -> Optional[str]:
    """A part by its key or its name, however it was typed ("Kids", "kids
    check-in" isn't one). None when it names none."""
    want = " ".join(str(said or "").replace("&", " and ").lower().split())
    if not want:
        return None
    for key, p in PARTS.items():
        if want in (key, " ".join(p["name"].replace("&", " and ").lower().split())):
            return key
    return None


def named(keys: List[str]) -> str:
    names = [PARTS[k]["name"] for k in keys if k in PARTS]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" and {names[-1]}" if names else ""


# ─── Chief ────────────────────────────────────────────────────────────

def chief_block(biz: Optional[Dict[str, Any]]) -> str:
    """The parts of this church, for the per-church part of Chief's
    instructions (the same for every login, so it caches). '' unless the
    switch is open at this church."""
    if not biz or not parts_open(biz.get("id")):
        return ""
    off = off_parts(biz)
    on = [k for k in PARTS if k not in off]
    if off:
        state = (f"On: {named(on) if on else 'none of them'}. Off: "
                 + "; ".join(f"{PARTS[k]['name']} ({PARTS[k]['holds']})" for k in off) + ".")
    else:
        state = "All ten are on."
    return (
        "PARTS OF THIS CHURCH (on here): the church turns ten parts of its menu on and off in Settings, under Parts "
        "of your church (operate/church-parts). Home, the Sunday basics, Members, New people, giving, email, texts, the "
        "calendar, tasks and Settings are always there. " + state + "\n"
        "  An off part is only off the menu: nothing was deleted, nothing that was running stopped, and you can still "
        "open its pages and do its work. Never say a part that's off doesn't exist, isn't built or isn't in their "
        "plan, and never say turning one off deletes anything; the price is the same either way.\n"
        "  When what someone asks for lives in a part that's off, help with it, say which part it's in, and offer to "
        "put it on their menu. On a yes from the owner or an Admin, set_church_part; for anyone else, say the owner or "
        "an Admin turns it on. Offer a part once, when it's needed, and drop it on a no. Never offer to turn one off; "
        "do it only when the owner or an Admin asks, and say what stays the same.\n"
        "  Right after a part goes on, offer to say what it's for in a sentence or two, to open its first page, or to "
        "do the first one together. One offer, and follow their pick.\n")


# ─── Routes ───────────────────────────────────────────────────────────

_NO = {"menu": False, "parts": False, "off": [], "can_edit": False}


@router.get("")
def parts_status(business_id: str, user: AuthedUser = Depends(require_user)):
    """What this login's menu follows here: the two switches, the parts that
    are off, and whether this login may change them. A login with no seat here
    hears no to all of it, the same as off."""
    failed = sb_clients.failures()
    open_at_all = menu_mode() != "off" or parts_mode() != "off"
    try:
        role = business_access.assert_access(business_id, user, "viewer")
    except HTTPException as e:
        if e.status_code in (403, 404):
            # assert_access answers 404 when one of its own reads fails, too (reach_social.reach_status).
            if open_at_all and sb_clients.failures() != failed:
                raise HTTPException(503, CANT_TELL) from e
            return dict(_NO)
        raise
    if not open_at_all:
        return dict(_NO)
    menu = answer(menu_mode(), user.email, business_id)
    parts = answer(parts_mode(), user.email, business_id)
    if menu is None or parts is None:
        raise HTTPException(503, CANT_TELL)
    if not parts:
        return {**_NO, "menu": menu}
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{business_access._business_path_id(business_id)}&select=settings&limit=1")
    if not isinstance(rows, list) or not rows:
        raise HTTPException(503, CANT_TELL)
    return {"menu": menu, "parts": True, "off": off_parts(rows[0]), "can_edit": role in ("owner", "admin")}


@router.put("")
def parts_save(business_id: str, body: Dict[str, Any] = Body(...),
               session: UserSession = Depends(sb_clients.authed_request),
               biz: Dict[str, Any] = Depends(business_access.business_access("admin"))):
    """Turn one part on or off: {part, on}. The owner or an Admin."""
    if answer(parts_mode(), session.user.email, biz["id"]) is not True:
        raise HTTPException(403, NOT_ON)
    part = str((body or {}).get("part") or "")
    on = (body or {}).get("on")
    if part not in PARTS or not isinstance(on, bool):
        raise HTTPException(400, "Say which part, and on or off.")
    off = set_part(str(biz["id"]), part, on)
    if off is None:
        raise HTTPException(503, NOT_SAVED)
    return {"menu": menu_open(session.user, biz["id"]), "parts": True, "off": off, "can_edit": True}
