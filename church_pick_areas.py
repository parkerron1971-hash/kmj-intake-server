"""church_pick_areas.py — every office login has areas its church picked (M-23 step 2, the server's part).

Before a church's office keeps to its areas, each office login needs areas the church picked. The app asks on
Logins & areas, under Office logins, and on Church Home (#1837). This is the server's part:

    CHIEF ASKS ...... the owner or an Admin, at most once a week each (turn_line): the active office logins with
                      no areas picked, which see the whole church today, and the ones that see only the areas
                      Chief guessed for them. A login with no areas gets a picker on its row; a guessed one is
                      confirmed or changed on its sheet. One line for each, in the app's words.
    AN INVITE ....... an office login invited at a church carries its areas: a lane, or areas picked on the
                      invite (invite_areas). An Admin sees the whole church and needs none.

Switched by PICK_AREAS: off | owner | on (on by default, every church, since 2026-12-09; owner is the platform owner's
own churches). Off, Chief doesn't ask and an invite may go without areas, as before. Areas picked on an invite are
kept whatever the switch says.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

logger = logging.getLogger("church_pick_areas")

# The weekly ask's limit: one a week for each business and login (rate_limit._LIMITS, kept a week).
BUCKET = "pick_areas_ask"
# The map is read at most this often for one church on one replica: it reads about a dozen tables.
MAP_SECONDS = 3600
_MAP: Dict[str, Tuple[float, Optional[Tuple[List[str], List[str]]]]] = {}
# Said here this week: skips the map read on this replica until the week is up.
WEEK = 7 * 86400
_SAID: Dict[Tuple[str, str], float] = {}


def mode() -> str:
    """on when unset or blank; a value it doesn't know is off."""
    m = (os.environ.get("PICK_AREAS") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def open_for(business_id: Any) -> bool:
    """Off: no. owner: the platform owner's own businesses. on: a church, and still the platform owner's own. It
    reads (kept ten minutes by reach_social and member_asks): call it off the event loop. A read that fails is a
    no."""
    m = mode()
    if m == "off" or not business_id:
        return False
    try:
        if m == "on":
            import reach_social
            if reach_social.church_here(business_id):
                return True
        import member_asks
        return bool(member_asks.platform_church(str(business_id)))
    except Exception:  # noqa: BLE001 — can't tell: closed
        return False


def business_open(business_id: Any) -> bool:
    """open_for, by the name What's New asks a feature with."""
    return open_for(business_id)


def _applies(business: Dict[str, Any]) -> bool:
    """The church keeps its office to areas, and this switch is open for it."""
    import church_areas
    import church_follow_up
    return (church_areas.mode() == "on" and church_follow_up.is_church(business)
            and open_for((business or {}).get("id")))


# ─── The invite ───────────────────────────────────────────────────────

def invite_areas(business: Dict[str, Any], *, role: str, lane: Optional[Dict[str, Any]],
                 areas: Any) -> Optional[List[str]]:
    """The areas an invite keeps, or a 400 before anyone is invited. A lane brings its own areas (and wins, as on
    Logins & areas); areas picked on the invite are cleaned as Logins & areas cleans them (never Giving). Where
    this switch is open, an office login invited at a church needs one or the other, unless it's an Admin."""
    import church_areas
    picked: Optional[List[str]] = None
    if areas is not None and not lane:
        import church_follow_up
        if not church_follow_up.is_church(business):
            raise HTTPException(400, "Areas are for a church's office")
        if role in church_areas.KEEPS_ALL:
            raise HTTPException(400, "Admins see the whole church")
        picked = church_areas.clean_login_areas(areas)
    if lane or picked or role in church_areas.KEEPS_ALL:
        return picked
    if _applies(business):
        raise HTTPException(400, "Pick at least one area for this login, or give them a lane. Without one they "
                                 "would see the whole church. An Admin sees the whole church and needs none.")
    return None


# ─── Chief asks ───────────────────────────────────────────────────────

_COUNT = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine",
          10: "Ten"}


def _names(names: List[str]) -> str:
    """Up to three names, then how many more, as the app's Home card says them."""
    if len(names) > 3:
        return f"{', '.join(names[:3])} and {len(names) - 3} more"
    if len(names) > 1:
        return f"{', '.join(names[:-1])} and {names[-1]}"
    return names[0] if names else ""


def _logins(n: int) -> str:
    return f"{_COUNT.get(n, str(n))} office login" + ("s" if n != 1 else "")


def none_line(names: List[str]) -> str:
    """The logins with no areas picked."""
    n = len(names)
    return (f"{_logins(n)} still {'sees' if n == 1 else 'see'} the whole church because no areas are picked for "
            f"them: {_names(names)}. Want to pick their areas? It's one step on Logins & areas, under Office "
            f"logins, and nothing else about their logins changes.")


def guess_line(names: List[str]) -> str:
    """The logins that see only the areas Chief guessed."""
    n = len(names)
    return (f"{_logins(n)} {'sees' if n == 1 else 'see'} only the areas Chief guessed for them: {_names(names)}. "
            f"Want to confirm or change them? It's their sheet on Logins & areas, under Office logins, and nothing "
            f"else about their logins changes.")


def needing(business: Dict[str, Any]) -> Optional[Tuple[List[str], List[str]]]:
    """(the logins with no areas picked, the ones with only Chief's guess), by name, else email, as Logins &
    areas lists them. None when the map couldn't be read. Kept an hour for a church on this replica."""
    bid = str((business or {}).get("id") or "")
    hit = _MAP.get(bid)
    if hit and time.monotonic() - hit[0] < MAP_SECONDS:
        return hit[1]
    import church_areas
    try:
        logins = church_areas.build(business).get("logins") or []
    except Exception as e:  # noqa: BLE001 — the map couldn't be read: nothing to say this time
        logger.warning("pick areas: map read failed (business %s): %s", bid[:8], type(e).__name__)
        return None
    shown = lambda l: str(l.get("name") or l.get("email") or "").strip()  # noqa: E731
    none = [shown(l) for l in logins if l.get("by") == "none" and l.get("role") not in church_areas.KEEPS_ALL
            and shown(l)]
    guess = [shown(l) for l in logins if l.get("by") == "guess" and shown(l)]
    out = (none, guess)
    _MAP[bid] = (time.monotonic(), out)
    return out


def turn_line(business: Dict[str, Any], user_id: Any, who: Optional[Dict[str, Any]] = None) -> str:
    """For the owner or an Admin at a church where this is open, once a week at most: the logins to place, as a
    block for this turn's tail. who is the turn's chief_areas.WHO (its role, for anyone but the owner), so the turn's
    role isn't read again. '' otherwise, and on any read that fails. Blocking: call it off the event loop."""
    try:
        return _turn_line(business or {}, str(user_id or ""), who)
    except Exception as e:  # noqa: BLE001 — a nudge never costs a turn
        logger.warning("pick areas: turn line failed: %s", type(e).__name__)
        return ""


def _turn_line(business: Dict[str, Any], uid: str, who: Optional[Dict[str, Any]]) -> str:
    bid = str(business.get("id") or "")
    if not bid or not uid or not _applies(business):
        return ""
    said = _SAID.get((bid, uid))
    if said and time.monotonic() - said < WEEK:
        return ""
    if uid != str(business.get("owner_id") or "") and (who or {}).get("role") != "admin":
        return ""
    got = needing(business)
    if not got or not (got[0] or got[1]):
        return ""
    import rate_limit
    if not rate_limit.allow_strict(BUCKET, f"{bid}:{uid}"):
        _SAID[(bid, uid)] = time.monotonic()
        return ""
    _SAID[(bid, uid)] = time.monotonic()
    lines = ([none_line(got[0])] if got[0] else []) + ([guess_line(got[1])] if got[1] else [])
    return ("OFFICE LOGINS TO PLACE (once this week, for the owner or an Admin): after you've answered what they "
            "asked, end your reply with these words, as they are, and nothing more about it: "
            + " ".join(lines) + "\n")
