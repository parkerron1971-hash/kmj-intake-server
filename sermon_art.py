"""
sermon_art.py — which picture a message shows. One rule, for every screen.

Mission M-13 (Kevin, 2026-11-30, on the mock
https://claude.ai/artifact/UXrcSaTLLbduKbfSC8hVaL: "This mock is good.
Let's build it."). Before this, four places each decided a message's
picture with their own copy of the order (member_portal_sermons._art,
member_lumen_share.message_art, member_pictures_office.automatic,
member_mini.thumb), and the church's public Sermons page drew none.

The order. The first one that exists wins, so nothing is ever blank and
one cover dresses a whole series:

    1. the message's own picture             sermons.picture_url
    2. its series' cover                     sermon_series.cover_url
    2b. as before this: a hand-built site's own series-<name> file, then a
        church photo named for the series (member_app_photos)
    3. a moment from its video               its YouTube picture, read by
                                             our server (member_yt_pictures)
    4. the church's own picture for messages the "messages" spot in
                                             Settings → Member page → Pictures
    5. the church's colour with the title    (the caller draws it)

Rungs 1 and 2 are placed by sermon_pictures.py (the office's Sermons page,
ChurchSavvy's Media part, Chief). This module only reads. It draws an
address only when it is in the church's own folder of our public pictures
bucket (ours()): the tables refuse those columns from the app's logins, and
this is the second lock, so no screen ever loads a picture from anywhere
else on a column's say-so.

Behind SERMON_PICTURES = off | owner | on (default on since 2026-12-01;
owner: the platform owner's own churches), the same switch sermon_pictures reads. Off, or
before supabase/APPLY-2026-11-30-sermon-pictures.sql is applied, nothing
here asks for the new columns and every screen draws exactly what it drew:
series_cols() and sermon_cols() answer '', and every caller's old path runs.
"""
from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Mapping, NamedTuple, Optional

import sb_clients

SERIES_COLS = "cover_url,cover_square_url,cover_has_title,is_current"
SERMON_COLS = "picture_url,picture_square_url,picture_has_title"


class Art(NamedTuple):
    url: str
    source: str          # own | series | site | named | video | church
    has_title: bool      # the picture already carries the name: print none over it


# ─── the switch ──────────────────────────────────────────────────────


def mode() -> str:
    m = (os.environ.get("SERMON_PICTURES") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(business_id: Any) -> bool:
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        try:
            import member_asks
            return bool(member_asks.platform_church(business_id))
        except Exception:  # noqa: BLE001 — a read that fails is a no
            return False
    return False


_READY: Dict[str, Any] = {}
READY_SECONDS = 300


def ready() -> bool:
    """The SQL file's columns answer. A yes is kept; a no is asked again
    after five minutes (Kevin may apply the file any time)."""
    if _READY.get("yes"):
        return True
    at = _READY.get("no_at")
    if at and time.monotonic() - at < READY_SECONDS:
        return False
    try:
        ok = (isinstance(sb_clients.sb_get_as_service(f"/sermon_series?select={SERIES_COLS}&limit=1"), list)
              and isinstance(sb_clients.sb_get_as_service(f"/sermons?select={SERMON_COLS}&limit=1"), list))
    except Exception:  # noqa: BLE001
        ok = False
    if ok:
        _READY["yes"] = True
    else:
        _READY["no_at"] = time.monotonic()
    return ok


def on(business_id: Any) -> bool:
    """Whether this church's screens read the placed pictures. The switch
    first: with it off nothing is asked of the database at all."""
    return bool(business_id) and church_open(business_id) and ready()


def series_cols(business_id: Any) -> str:
    """',cover_url,…' to add to a sermon_series select, or '' while off."""
    return "," + SERIES_COLS if on(business_id) else ""


def sermon_cols(business_id: Any) -> str:
    """',picture_url,…' to add to a sermons select, or '' while off."""
    return "," + SERMON_COLS if on(business_id) else ""


# ─── the rule ────────────────────────────────────────────────────────


def ours(url: Any, business_id: Any) -> bool:
    """An address in this church's own folder of our public storage."""
    if not isinstance(url, str) or not url or len(url) > 600 or not business_id:
        return False
    try:
        import member_lumen_share as msl
        return bool(msl._storage_ok(url, str(business_id)))
    except Exception:  # noqa: BLE001
        return False


def _one(row: Optional[Mapping[str, Any]], wide: str, square: str, title: str, source: str,
         business_id: Any, want_square: bool) -> Optional[Art]:
    if not row:
        return None
    url = row.get(square) if want_square and ours(row.get(square), business_id) else row.get(wide)
    if not ours(url, business_id):
        return None
    return Art(str(url), source, row.get(title) is not False)


def cover(series_row: Optional[Mapping[str, Any]], business_id: Any, *, square: bool = False) -> Optional[Art]:
    """Rung 2 alone: the cover placed on this series, or None."""
    return _one(series_row, "cover_url", "cover_square_url", "cover_has_title", "series", business_id, square)


def placed(sermon: Optional[Mapping[str, Any]], series_row: Optional[Mapping[str, Any]], business_id: Any, *,
           square: bool = False, own: bool = True) -> Optional[Art]:
    """Rungs 1 and 2: the message's own picture, else its series' cover.
    `own=False` is a series' tile, which shows the cover even when its
    newest message has a picture of its own."""
    got = _one(sermon, "picture_url", "picture_square_url", "picture_has_title", "own", business_id, square) if own else None
    return got or cover(series_row, business_id, square=square)


def series_row(series: Any, sermon: Optional[Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    sid = str((sermon or {}).get("series_id") or "")
    if not sid:
        return None
    return next((x for x in series or [] if str(x.get("id")) == sid), None)


def church_picture(biz: Optional[Mapping[str, Any]]) -> str:
    """Rung 4: the picture the church put on its "messages" spot, or ''."""
    try:
        import member_app_photos as photos
        got = photos.assigned(dict(biz or {}), "messages")
        return (got or {}).get("url") or ""
    except Exception:  # noqa: BLE001
        return ""


def church_picture_of(business_id: Any) -> str:
    """church_picture for a caller that holds only the church's id: one
    small read of that one setting. '' when there is none or it can't be
    read (a missing picture is the church's colour, never an error)."""
    try:
        from urllib.parse import quote
        rows = sb_clients.sb_get_as_service(
            f"/businesses?id=eq.{quote(str(business_id), safe='')}"
            "&select=picture:settings->member_portal->pictures->messages&limit=1")
        if not isinstance(rows, list) or not rows:
            return ""
        got = rows[0].get("picture")
        return church_picture({"settings": {"member_portal": {"pictures": {"messages": got}}}}) if isinstance(got, dict) else ""
    except Exception:  # noqa: BLE001
        return ""


def for_message(biz: Mapping[str, Any], site, sermon: Mapping[str, Any], row: Optional[Mapping[str, Any]],
                pool: Optional[List[str]] = None, *, square: bool = False, wide_video: bool = True) -> Optional[Art]:
    """The whole order for one message, as an address: None means the
    church's colour (rung 5), which the caller draws. For a screen that
    needs a picture file (the website, a link preview, the lock screen);
    the member app's pages keep their own markup and call placed()."""
    business_id = (biz or {}).get("id")
    got = placed(sermon, row, business_id, square=square)
    if got:
        return got
    got = for_series(biz, site, row, pool, placed_cover=False) if row else None
    if got:
        return got
    import member_yt_pictures as myp
    still = myp.picture_url(sermon.get("video_url"), wide=wide_video)
    if still:
        return Art(still, "video", False)
    mine = church_picture(biz)
    return Art(mine, "church", False) if mine else None


def for_series(biz: Mapping[str, Any], site, row: Optional[Mapping[str, Any]], pool: Optional[List[str]] = None, *,
               square: bool = False, placed_cover: bool = True) -> Optional[Art]:
    """A series' own picture: its placed cover, then (as before) the
    hand-built site's series file, then a church photo named for it."""
    if not row:
        return None
    if placed_cover:
        got = cover(row, (biz or {}).get("id"), square=square)
        if got:
            return got
    import member_app_photos as photos
    title = str(row.get("title") or "")
    if not title:
        return None
    own = photos.series_art(site, title)
    if own:
        return Art(own, "site", True)
    named = photos.by_name(pool, title) if pool else ""
    return Art(named, "named", False) if named else None


def current_series(series: Any) -> str:
    """The id of the series marked "this is our current series", or ''."""
    return next((str(x.get("id")) for x in series or [] if x.get("is_current") is True), "")


# ─── the public Sermons page ─────────────────────────────────────────


def absolute(url: str, origin: str) -> str:
    """A picture's address as a link preview needs it: whole."""
    return url if url.startswith("https://") else origin.rstrip("/") + url if url.startswith("/") else ""


def for_site(biz: Mapping[str, Any], site, sermons: List[Mapping[str, Any]], series: List[Mapping[str, Any]],
             origin: str) -> Optional[Dict[str, Any]]:
    """Everything sermons_public needs to draw pictures, worked out once per
    page (it does no reading itself): each published message's picture,
    each series' picture, and the current series. None while off, and the
    page is then drawn exactly as it was."""
    business_id = (biz or {}).get("id")
    if not on(business_id):
        return None
    import member_app_photos as photos
    try:
        pool = photos.photos(dict(biz), site, limit=None)
    except Exception:  # noqa: BLE001
        pool = []

    def out(a: Optional[Art]) -> Optional[Dict[str, Any]]:
        if not a:
            return None
        whole = absolute(a.url, origin)
        return {"url": a.url, "whole": whole, "has_title": a.has_title, "source": a.source} if whole else None
    by_id = {str(x.get("id")): x for x in series or []}
    return {
        "sermons": {str(s["id"]): out(for_message(biz, site, s, by_id.get(str(s.get("series_id") or "")), pool))
                    for s in sermons},
        "series": {sid: out(for_series(biz, site, row, pool)) for sid, row in by_id.items()},
        "current": current_series(series),
    }
