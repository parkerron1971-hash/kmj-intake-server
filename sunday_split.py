# sunday_split.py — Sunday plans, Church Savvy runs (mission M-16; Kevin's
# yes to all seven suggestions, 2026-12-04; kai/reviews/sunday-plan-vs-booth.md).
#
# The office's Sunday tab plans the Sunday and its people; Church Savvy
# (/churchsavvy, the same sign-in) runs the screens and the stream. One plan,
# worship_services.items, read by both. The server side of the split is
# small: nothing is copied and no role is added (M-7's walls in
# worship_team.roles_of and sunday_hub decide every read and write, as
# before). What it adds:
#   - the switch, which /worship/status says to the app (`sunday_split`), so
#     the app draws the split screens for this login;
#   - `plan_rev` on GET /worship/live?service_id=…: the plan's last change,
#     carried on the booth's 1.5-second poll, so a plan edited in the Sunday
#     tab reaches the booth in about two seconds instead of on its 20-second
#     re-read. The booth applies it at the next item while a service runs.
#
# SUNDAY_SPLIT = off | owner | on (default on: Kevin's "Push for every church",
# 2026-12-05, launched for every church at once like M-7; it was built dark at
# off). Railway is the rollback: owner = the platform owner's own login, off =
# nobody, set on both services. It needs SUNDAY_HUB: with the hub off the app
# draws the old screens, so the split is off too.
from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote

import sb_clients

SWITCH = "SUNDAY_SPLIT"
DEFAULT = "on"
MODES = ("off", "owner", "on")


def mode() -> str:
    m = (os.environ.get(SWITCH) or DEFAULT).strip().lower()
    return m if m in MODES else "off"


def open_to(user: Any) -> bool:
    """Whether the split is on for this login: every church at `on`, the
    platform owner's login alone at `owner`, nobody at `off` (a typo'd value
    reads as off). Never without the one Sunday hub."""
    import sunday_hub
    if not sunday_hub.open_to(user):
        return False
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        owner = (os.environ.get("PLATFORM_OWNER_EMAIL") or "kmjcreativesolution@gmail.com").strip().lower()
        return (getattr(user, "email", None) or "").strip().lower() == owner
    return False


# ─── the plan's revision ─────────────────────────────────────────────
# A booth asks every 1.5 seconds. The row is read at most once every
# REV_SECONDS for one service, whoever asks; a save through this server
# tells the cache at once (note_saved), so the booth that shares this copy
# hears it on its next poll and another copy within REV_SECONDS.

REV_SECONDS = 2.0
_REVS: Dict[Tuple[str, str], Tuple[float, Optional[str]]] = {}
_GUARD = threading.Lock()


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def rev_of(row: Dict[str, Any]) -> Optional[str]:
    """The revision a booth compares: the plan's last save and whether the
    pastor has it open for live changes (a change to either redraws the
    booth's plan). None for a row that has neither (an old row)."""
    saved = str(row.get("updated_at") or "")
    live = str(row.get("live_ok_until") or "")
    if not saved and not live:
        return None
    return f"{saved}|{live}"


def note_saved(biz: str, sid: str, row: Dict[str, Any]) -> None:
    """A save through this server: the next poll carries the new revision
    without reading the row again. A row without the fields learns nothing
    (the next read fills it in)."""
    if not biz or not sid or not isinstance(row, dict):
        return
    if "updated_at" not in row and "live_ok_until" not in row:
        forget(biz, sid)
        return
    with _GUARD:
        cached = _REVS.get((biz, sid))
        merged: Dict[str, Any] = {}
        if cached and cached[1]:
            saved, _, live = cached[1].partition("|")
            merged = {"updated_at": saved, "live_ok_until": live}
        merged.update({k: row.get(k) for k in ("updated_at", "live_ok_until") if k in row})
        _REVS[(biz, sid)] = (time.monotonic(), rev_of(merged))


def forget(biz: str, sid: str) -> None:
    with _GUARD:
        _REVS.pop((biz, sid), None)


def plan_rev(biz: str, sid: str) -> Optional[str]:
    """The plan's revision for one of this church's services: None when it
    isn't the church's, or can't be read just now (the booth then keeps what
    it has and its own 20-second re-read still runs)."""
    now = time.monotonic()
    with _GUARD:
        cached = _REVS.get((biz, sid))
    if cached and now - cached[0] < REV_SECONDS:
        return cached[1]
    rows = sb_clients.sb_get_as_service(
        f"/worship_services?id=eq.{_q(sid)}&business_id=eq.{_q(biz)}&archived_at=is.null"
        "&select=updated_at,live_ok_until&limit=1")
    if rows is None:
        return cached[1] if cached else None
    rev = rev_of(rows[0]) if rows else None
    with _GUARD:
        _REVS[(biz, sid)] = (now, rev)
    return rev
