"""
sermon_pictures.py — a cover for a series, a picture for a message.

Kevin, 2026-11-30: "Under the Sermons tab there's no way to place an image
for a sermon series or the sermon itself. There should be a way to do it in
the system." Then, on the mock (mission M-13,
https://claude.ai/artifact/UXrcSaTLLbduKbfSC8hVaL): "This mock is good.
Let's build it."

A series has a cover; a message has a picture. A message with none wears
its series' cover, then a moment from its video, then the church's own
picture for messages, then the church's colour (the order every screen
follows is sermon_art's, the read side). This module is the write side:
the one place a cover or a picture is placed, from the office's Sermons
page, from the Media volunteer's Sermons in ChurchSavvy, and from Chief.

    GET  /sermons/{biz}/pictures            what is set, what each message
                                            would fall back to, the photos to
                                            pick from, and whether this login
                                            may change them. ?probe=1 answers
                                            only {on, can}: the menu and the
                                            Library ask it on every load
    POST /sermons/{biz}/picture             place one (multipart: kind =
                                            series | sermon, id, has_title,
                                            wide and square = "x,y,w,h" of the
                                            picture as fractions, and ONE of
                                            photo = a file | pick = a library
                                            photo's address | pick = "video")
    POST /sermons/{biz}/picture/remove      {kind, id}: take it off (the
                                            message falls back down the order)
    PUT  /sermons/{biz}/series/{id}/current {on}: "this is our current series"

Who may: the people who can change a sermon today, and nobody else. A
writing seat (owner, admin, manager, member: the tables' own rule,
APPLY-2026-09-30-sermons.sql), or a ChurchSavvy team part that changes
sermons (worship_team.CAN["sermons"]: Media, Admin) for a volunteer with no
seat. A viewer seat reads. Everyone else: the same 404 a stranger gets.

One picture, two shapes. The wide one (16:9, at most 1600 x 900, JPEG so
every link preview can read it) goes on the website, the player and shared
links; the square one (at most 1080, WebP) on the app's tiles, the lock
screen and alerts. Each is cut from the box the page sent, or from the
middle when it sent none, and the box is trimmed to the shape here, so a
wrong box can't stretch a picture.

Made safe before it is kept, as the app's own pictures are
(member_app_pictures): upright, the camera and location data gone, a small
model's check for an upload (the same policy: children will see it). A
library photo and a message's own YouTube picture are the church's already
and aren't sent to the check, as in Settings → Member page → Pictures.

Kept in the church's folder of the public pictures bucket: a published
sermon's picture is on a public page and in every link preview, so it has
to be readable by anyone. Only addresses in that folder are ever written
(place() makes them itself), and the two tables refuse these columns from
the app's own logins (APPLY-2026-11-30-sermon-pictures.sql), so no login
can point a public page at an address of its choosing.

Behind SERMON_PICTURES = off | owner | on (default on since 2026-12-01;
owner: the platform owner's own churches). Off, or before the SQL file is applied, the routes
answer 404 and GET says {"on": false}; nothing else reads these columns.
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request

import sb_clients
from auth_supabase import AuthedUser, require_user

logger = logging.getLogger("sermon_pictures")
router = APIRouter(tags=["sermons"])

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
KINDS = ("series", "sermon")
TABLE = {"series": "sermon_series", "sermon": "sermons"}
SERIES_COLS = "cover_url,cover_square_url,cover_has_title,is_current"
SERMON_COLS = "picture_url,picture_square_url,picture_has_title"
# kind -> (wide column, square column, has-title column)
FIELDS = {"series": ("cover_url", "cover_square_url", "cover_has_title"),
          "sermon": ("picture_url", "picture_square_url", "picture_has_title")}
WIDE = (1600, 900)
SQUARE = (1080, 1080)
# Smaller than this across, a picture is a blur on the website's top card.
MIN_WIDE = 640
MIN_SQUARE = 360
MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 40_000_000
LIBRARY_MAX = 200

DONE = {"series": "Saved. The cover shows on the series and on every message in it without its own picture.",
        "sermon": "Saved. This message has its own picture now."}
GONE = {"series": "The cover is off. Its messages show what they showed before.",
        "sermon": "Its own picture is off. It wears its series cover again."}
ERRORS = {
    "error": "That didn't save. Please try again.",
    "bad": "That file isn't a picture we can use. Choose a JPG, PNG or WebP under 12 MB.",
    "small": "That picture is too small to look sharp. Choose one at least 640 pixels wide (1920 × 1080 is best).",
    "no": "That picture can't go on your sermons. Choose another.",
    "busy": "Pictures can't be checked just now, so nothing was saved. Please try again in a minute.",
    "pick": "Choose a photo from your library, upload one, or use the video's picture.",
    "video": "This message has no YouTube video to take a picture from. Upload one, or choose from your library.",
    "unread": "That photo couldn't be read just now. Choose another.",
    "slow": "That's a lot at once. Please wait a minute.",
}
STATUS = {"slow": 429, "busy": 503, "error": 503, "unread": 503}
READ_ONLY = "Your login can see sermons. Someone who can edit them places the pictures."
SAMPLE = "This is the sample church. Pictures are placed in your own church."


def _q(v: Any) -> str:
    return quote(str(v), safe="")


# ─── the switch ──────────────────────────────────────────────────────


def mode() -> str:
    m = (os.environ.get("SERMON_PICTURES") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(business_id: Any) -> bool:
    """Whether sermon pictures are switched on for this church. `owner` is
    the platform owner's own churches (member_asks.platform_church: the
    public pages and the member app have no signed-in login to ask)."""
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        import member_asks
        return member_asks.platform_church(business_id)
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
    ok = (isinstance(sb_clients.sb_get_as_service(f"/sermon_series?select={SERIES_COLS}&limit=1"), list)
          and isinstance(sb_clients.sb_get_as_service(f"/sermons?select={SERMON_COLS}&limit=1"), list))
    if ok:
        _READY["yes"] = True
    else:
        _READY["no_at"] = time.monotonic()
    return ok


def open_for(business_id: Any) -> bool:
    return church_open(business_id) and ready()


# ─── who may ─────────────────────────────────────────────────────────


def _church(business_id: str) -> Dict[str, Any]:
    if not UUID_RE.fullmatch(str(business_id or "").lower()):
        raise HTTPException(404, "business not found")
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{_q(business_id)}&select=id,name,type,owner_id,settings,is_sample&limit=1")
    if not isinstance(rows, list):
        raise HTTPException(503, "Sermons couldn't load just now. Please try again.")
    if not rows:
        raise HTTPException(404, "business not found")
    return rows[0]


def standing(business_id: str, user: AuthedUser) -> Tuple[Dict[str, Any], str]:
    """(the church, what this login may do: "write" | "read"), or the 404 a
    stranger gets. Write is a writing seat (the tables' own rule) or the
    team's sermons part; read is any other seat or team part."""
    import business_access
    import worship_team
    from business_users_router import role_of
    biz = _church(business_id)
    try:
        business_access.assert_access(business_id, user, "member")
        return biz, "write"
    except HTTPException as e:
        if e.status_code != 404:
            raise
    if worship_team.team_can(business_id, user, "sermons"):
        # A team part opens what /worship/sermons opens, under the same plan
        # check (402 for a church on ChurchSavvy alone without the screens in
        # its plan; nothing while CHURCHSAVVY_BILLING is off).
        import churchsavvy_billing
        churchsavvy_billing.require_part(business_id, "screens", user)
        return biz, "write"
    try:
        seat = role_of(business_id, str(user.id))
    except Exception:
        raise HTTPException(503, "Sermons couldn't load just now. Please try again.")
    if seat or worship_team.parts_of(business_id, user.id):
        return biz, "read"
    raise HTTPException(404, "business not found")


def _writer(business_id: str, user: AuthedUser) -> Dict[str, Any]:
    biz, may = standing(business_id, user)
    if not open_for(business_id):
        raise HTTPException(404, "Not Found")
    if may != "write":
        raise HTTPException(403, READ_ONLY)
    if biz.get("is_sample") is True:
        raise HTTPException(409, SAMPLE)
    return biz


def _require_business_reader(business_id: str, user: AuthedUser = Depends(require_user)) -> Tuple[Dict[str, Any], str]:
    """The route's own gate, as a dependency: anyone who can see this
    church's sermons, with what they may do. A plain function, so FastAPI
    runs its reads off the event loop."""
    return standing(business_id, user)


def _require_business_writer(business_id: str, user: AuthedUser = Depends(require_user)) -> Tuple[Dict[str, Any], AuthedUser]:
    """The writes' gate: only someone who can change this church's sermons
    (and only with the switch on) gets past it."""
    return _writer(business_id, user), user


def _site(business_id: str) -> Optional[Dict[str, Any]]:
    from business_sites_helpers import get_business_site
    return get_business_site(_q(business_id))


# ─── the picture, cut twice ──────────────────────────────────────────


class PictureError(Exception):
    """A picture we can't use; .key is the ERRORS line that says why."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def box(raw: Any) -> Optional[Tuple[float, float, float, float]]:
    """"x,y,w,h" as fractions of the picture (0..1) → the box; None for
    anything else, which means the middle of the picture."""
    try:
        x, y, w, h = (float(p) for p in str(raw or "").split(","))
    except (TypeError, ValueError):
        return None
    if not all(v == v and abs(v) != float("inf") for v in (x, y, w, h)):
        return None
    x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
    w, h = min(max(w, 0.0), 1.0 - x), min(max(h, 0.0), 1.0 - y)
    if w < 0.02 or h < 0.02:
        return None
    return x, y, w, h


def _upright(raw: bytes):
    """Bytes → an upright RGB picture with no camera or location data.
    The same doors as member_app_pictures.prepare."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    if not raw:
        raise PictureError("bad")
    if len(raw) > MAX_BYTES:
        raise PictureError("bad")
    try:
        im = Image.open(io.BytesIO(raw))
        if im.format not in ("JPEG", "PNG", "WEBP", "MPO") or im.width * im.height > MAX_PIXELS:
            raise PictureError("bad")
        im.load()
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            flat = Image.new("RGB", im.size, (255, 255, 255))
            flat.paste(im, mask=im.getchannel("A"))
            return flat
        return im.convert("RGB")
    except PictureError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise PictureError("bad")


def _region(size: Tuple[int, int], at: Optional[Tuple[float, float, float, float]],
            shape: Tuple[int, int]) -> Tuple[int, int, int, int]:
    """The pixels to keep: the page's box (or the whole picture), trimmed
    around its own middle to exactly `shape`'s proportions."""
    w, h = size
    x0, y0, bw, bh = (0.0, 0.0, float(w), float(h)) if at is None else (at[0] * w, at[1] * h, at[2] * w, at[3] * h)
    want = shape[0] / shape[1]
    if bw / bh > want:
        nw = bh * want
        x0, bw = x0 + (bw - nw) / 2, nw
    else:
        nh = bw / want
        y0, bh = y0 + (bh - nh) / 2, nh
    left, top = int(round(x0)), int(round(y0))
    right, bottom = min(w, int(round(x0 + bw))), min(h, int(round(y0 + bh)))
    return left, top, max(right, left + 1), max(bottom, top + 1)


def _cut(im, at: Optional[Tuple[float, float, float, float]], shape: Tuple[int, int], least: int):
    from PIL import Image
    part = im.crop(_region(im.size, at, shape))
    if part.width < least:
        raise PictureError("small")
    if part.width > shape[0]:
        part = part.resize(shape, Image.LANCZOS)
    return part


def prepare(raw: bytes, wide_at: Any = None, square_at: Any = None) -> Dict[str, bytes]:
    """{"wide": JPEG, "square": WebP, "check": a small WebP of the whole
    picture for the picture check}. Raises PictureError."""
    from PIL import Image
    im = _upright(raw)
    wide = _cut(im, box(wide_at), WIDE, MIN_WIDE)
    square = _cut(im, box(square_at), SQUARE, MIN_SQUARE)
    out: Dict[str, bytes] = {}
    buf = io.BytesIO()
    wide.save(buf, "JPEG", quality=86, optimize=True, progressive=True)
    out["wide"] = buf.getvalue()
    buf = io.BytesIO()
    square.save(buf, "WEBP", quality=84, method=5)
    out["square"] = buf.getvalue()
    small = im.copy()
    small.thumbnail((1024, 1024), Image.LANCZOS)
    buf = io.BytesIO()
    small.save(buf, "WEBP", quality=80, method=4)
    out["check"] = buf.getvalue()
    return out


def store(business_id: str, kind: str, cut: Dict[str, bytes]) -> Optional[Tuple[str, str]]:
    """Both shapes in the church's folder of the public pictures bucket:
    (wide address, square address), or None when either didn't save."""
    import brand_engine
    import storage_links
    stem = f"sermon-{'cover' if kind == 'series' else 'picture'}-{secrets.token_hex(8)}"
    urls = []
    for shape, ext, ctype in (("wide", "jpg", "image/jpeg"), ("square", "webp", "image/webp")):
        try:
            key = storage_links.business_object_key(business_id, f"{stem}-{shape}.{ext}", prefix="brand/")
        except ValueError:
            return None
        url, _why = brand_engine._storage_upload(key, cut[shape], ctype)
        if not url:
            return None
        urls.append(url)
    return urls[0], urls[1]


def ours(url: Any, business_id: Any) -> bool:
    """An address this module could have written: this church's folder of
    our own public storage. The read side draws nothing else."""
    import member_lumen_share as msl
    return isinstance(url, str) and bool(url) and len(url) <= 600 and msl._storage_ok(url, str(business_id))


# ─── the rows ────────────────────────────────────────────────────────


def _row(business_id: str, kind: str, row_id: str) -> Dict[str, Any]:
    if kind not in KINDS or not UUID_RE.fullmatch(str(row_id or "").lower()):
        raise HTTPException(400, ERRORS["error"])
    cols = "id,title," + (SERIES_COLS if kind == "series" else "series_id,video_url,published," + SERMON_COLS)
    rows = sb_clients.sb_get_as_service(
        f"/{TABLE[kind]}?id=eq.{_q(row_id)}&business_id=eq.{_q(business_id)}&select={cols}&limit=1")
    if not isinstance(rows, list):
        raise HTTPException(503, "Sermons couldn't load just now. Please try again.")
    if not rows:
        raise HTTPException(404, "That series isn't here." if kind == "series" else "That message isn't here.")
    return rows[0]


def _save(business_id: str, kind: str, row_id: str, change: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    cols = "id,title," + (SERIES_COLS if kind == "series" else SERMON_COLS)
    # updated_at is NOT touched. The office's page saves a message's words
    # only where updated_at is still what it opened with ("someone else just
    # changed this"), and the design has people place the picture first and
    # publish after: stamping it here made that save match nothing and lose
    # what they had typed (the M-13 cross-review's must-fix 1). The picture
    # columns never overlap the words the page writes, so nothing is hidden.
    rows = sb_clients.sb_patch_as_service(
        f"/{TABLE[kind]}?id=eq.{_q(row_id)}&business_id=eq.{_q(business_id)}&select={cols}", change)
    return rows[0] if isinstance(rows, list) and rows else None


def _into_library(business_id: str, url: str, label: str, kind: str) -> None:
    """An upload joins the church's photo library, off the website, so it
    can be picked again. Never fails the save: the picture is already on."""
    try:
        import business_settings
        rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{_q(business_id)}&select=settings&limit=1")
        if not isinstance(rows, list) or not rows:
            return
        had = ((rows[0].get("settings") or {}).get("media_library") or {}).get("gallery")
        gallery = [g for g in had if isinstance(g, dict)] if isinstance(had, list) else []
        top = max([int(g.get("sort_order") or 0) for g in gallery] or [0])
        gallery.append({"id": f"sermon-{secrets.token_hex(6)}", "url": url, "alt": str(label or "")[:120],
                        "caption": "Series cover" if kind == "series" else "Sermon picture",
                        "show_on_website": False, "sort_order": top + 1,
                        "uploaded_at": datetime.now(timezone.utc).isoformat()})
        business_settings.merge(business_id, set={"gallery": gallery}, under=["media_library"])
    except Exception:  # noqa: BLE001
        print(f"[sermon_pictures] the library couldn't take a new picture for {str(business_id)[:8]}", flush=True)


def library(biz: Dict[str, Any], site) -> List[str]:
    """The photos a cover can be picked from: the church's media library
    and its hand-built site's photos (member_app_pictures.library), the ones
    in our own storage or the site's own files only."""
    import member_app_pictures as mapic
    import member_lumen_share as msl
    out = []
    for u in mapic.library(biz, site):
        if u.startswith("/public/site-assets/") or msl._storage_ok(u, str(biz["id"])):
            out.append(u)
        if len(out) >= LIBRARY_MAX:
            break
    return out


# ─── placing one ─────────────────────────────────────────────────────


async def place(biz: Dict[str, Any], kind: str, row: Dict[str, Any], *, who: str, raw: bytes = b"",
                pick: str = "", wide_at: Any = None, square_at: Any = None,
                has_title: Optional[bool] = None) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Put a picture on one series or one message. ONE of: `raw` (an upload:
    made safe, checked by the small model, kept, added to the library),
    pick = a library photo's address, pick = "video" (a message's own
    YouTube picture). ('', the saved row) or (the ERRORS key, None).
    `who` is who is doing it, for the rate limit and the log."""
    import rate_limit
    business_id = str(biz["id"])
    if not rate_limit.allow_strict("member_action", f"{business_id}|sermon-pictures|{who}"):
        return "slow", None
    uploaded = False
    if raw:
        source = raw
        uploaded = True
    elif pick == "video":
        if kind != "sermon":
            return "pick", None
        import member_yt_pictures as myp
        from sermons_public import youtube_id
        vid = youtube_id(str(row.get("video_url") or ""))
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid or ""):
            return "video", None
        got = await asyncio.to_thread(myp.get, vid, True)
        if not got:
            return "video" if got == b"" else "unread", None
        source = got
    elif pick:
        site = await asyncio.to_thread(_site, business_id)
        if pick not in await asyncio.to_thread(library, biz, site):
            return "pick", None
        import member_lumen_share as msl
        got = await asyncio.to_thread(msl.picture_bytes, pick, business_id)
        if not got:
            return "unread", None
        source = got
    else:
        return "pick", None
    try:
        cut = await asyncio.to_thread(prepare, source, wide_at, square_at)
    except PictureError as e:
        return e.key, None
    if uploaded:
        import member_app_pictures as mapic
        import member_photos as ph
        try:
            verdict = await ph.screen(business_id, cut["check"], policy=mapic.POLICY,
                                      question="Is this picture ok for the church's sermons?",
                                      task="sermon_picture_screen")
        except ph.ScreenUnavailable:
            return "busy", None
        if verdict != "ok":
            return "no", None
    urls = await asyncio.to_thread(store, business_id, kind, cut)
    if not urls:
        return "error", None
    wide_col, square_col, title_col = FIELDS[kind]
    # A photo is a photo: the screens set the name over it. An upload is
    # taken as finished artwork unless the page says otherwise.
    carries = uploaded if has_title is None else bool(has_title)
    saved = await asyncio.to_thread(_save, business_id, kind, str(row["id"]),
                                    {wide_col: urls[0], square_col: urls[1], title_col: carries})
    if not saved:
        return "error", None
    if uploaded:
        await asyncio.to_thread(_into_library, business_id, urls[0], str(row.get("title") or ""), kind)
    _forget(business_id)
    print(f"[sermon_pictures] {kind} picture placed for {business_id[:8]} by {who.split(':')[0]}", flush=True)
    return "", saved


async def remove(biz: Dict[str, Any], kind: str, row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Take a cover or a picture off. The file stays in the library."""
    wide_col, square_col, title_col = FIELDS[kind]
    saved = await asyncio.to_thread(_save, str(biz["id"]), kind, str(row["id"]),
                                    {wide_col: "", square_col: "", title_col: True})
    if saved:
        _forget(str(biz["id"]))
    return saved


def set_current(business_id: str, series_id: str, on: bool) -> Optional[Dict[str, Any]]:
    """"This is our current series": at most one a church. The one that had
    it loses it first (the table allows only one)."""
    if on:
        cleared = sb_clients.sb_patch_as_service(
            f"/sermon_series?business_id=eq.{_q(business_id)}&is_current=eq.true&id=neq.{_q(series_id)}&select=id",
            {"is_current": False})
        if not isinstance(cleared, list):
            return None
    saved = _save(business_id, "series", series_id, {"is_current": bool(on)})
    if saved:
        _forget(business_id)
    return saved


def _forget(business_id: str) -> None:
    """The member app keeps a church's pages for a minute; show the change now."""
    try:
        import member_cache
        member_cache.forget_church(business_id)
    except Exception:  # noqa: BLE001
        pass


# ─── what is where ───────────────────────────────────────────────────


def listing(biz: Dict[str, Any], site, may: str) -> Dict[str, Any]:
    """Everything the Sermons page needs to draw each picture and say where
    it comes from: what is set (both editors read it here, so neither needs
    its own query changed), and the automatic pictures under it."""
    import member_app_photos as photos
    import member_yt_pictures as myp
    business_id = str(biz["id"])
    series = sb_clients.sb_get_as_service(
        f"/sermon_series?business_id=eq.{_q(business_id)}&select=id,title,{SERIES_COLS}&limit=300")
    sermons = sb_clients.sb_get_as_service(
        f"/sermons?business_id=eq.{_q(business_id)}&select=id,series_id,title,video_url,{SERMON_COLS}"
        f"&order=preached_on.desc,created_at.desc&limit=1000")
    if not isinstance(series, list) or not isinstance(sermons, list):
        raise HTTPException(503, "Sermons couldn't load just now. Please try again.")
    pool = photos.photos(biz, site, limit=None)
    covers: Dict[str, Any] = {}
    for s in series:
        title = str(s.get("title") or "")
        covers[str(s["id"])] = {
            "wide": s.get("cover_url") if ours(s.get("cover_url"), business_id) else "",
            "square": s.get("cover_square_url") if ours(s.get("cover_square_url"), business_id) else "",
            "has_title": s.get("cover_has_title") is not False,
            "current": s.get("is_current") is True,
            # What its messages show with no cover, as the member app picks it
            # today: the hand-built site's own series art, then a church photo
            # named for the series.
            "site": photos.series_art(site, title) if title else "",
            "named": photos.by_name(pool, title) if title and pool else "",
        }
    pictures: Dict[str, Any] = {}
    for s in sermons:
        # Signed for every message (a cheap HMAC, nothing read): the office
        # then agrees with the site, the app and Chief about which have one.
        still = myp.picture_url(s.get("video_url"), wide=True)
        pictures[str(s["id"])] = {
            "wide": s.get("picture_url") if ours(s.get("picture_url"), business_id) else "",
            "square": s.get("picture_square_url") if ours(s.get("picture_square_url"), business_id) else "",
            "has_title": s.get("picture_has_title") is not False,
            "video": still,
        }
    default = photos.assigned(biz, "messages")
    return {"on": True, "can": may == "write" and biz.get("is_sample") is not True,
            "series": covers, "sermons": pictures,
            "church": (default or {}).get("url") or "",
            "library": library(biz, site) if may == "write" else []}


# ─── routes ──────────────────────────────────────────────────────────


@router.get("/sermons/{business_id}/pictures")
async def get_pictures(business_id: str, probe: bool = False,
                       seen: Tuple[Dict[str, Any], str] = Depends(_require_business_reader)):
    biz, may = seen
    if not await asyncio.to_thread(open_for, business_id):
        return {"on": False}
    if probe:
        # Only "is it on, and may I": no sermons, series, photos or site read.
        return {"on": True, "can": may == "write" and biz.get("is_sample") is not True}
    site = await asyncio.to_thread(_site, business_id)
    return await asyncio.to_thread(listing, biz, site, may)


def _answer(err: str) -> None:
    if err:
        raise HTTPException(STATUS.get(err, 400), ERRORS.get(err, ERRORS["error"]))


def _flag(v: Any) -> Optional[bool]:
    s = str(v or "").strip().lower()
    return True if s in ("1", "true", "yes", "on") else False if s in ("0", "false", "no", "off") else None


@router.post("/sermons/{business_id}/picture")
async def post_picture(business_id: str, request: Request,
                       gate: Tuple[Dict[str, Any], AuthedUser] = Depends(_require_business_writer)):
    biz, user = gate
    try:
        form = await request.form()
    except Exception:
        raise HTTPException(400, ERRORS["error"])
    kind = str(form.get("kind") or "")
    row = await asyncio.to_thread(_row, business_id, kind, str(form.get("id") or ""))
    upload = form.get("photo")
    raw = b""
    if hasattr(upload, "read"):
        raw = await upload.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            _answer("bad")
    err, saved = await place(biz, kind, row, who=f"login:{user.id}", raw=raw, pick=str(form.get("pick") or ""),
                             wide_at=form.get("wide"), square_at=form.get("square"),
                             has_title=_flag(form.get("has_title")))
    _answer(err)
    return {"ok": True, "message": DONE[kind], "row": saved}


@router.post("/sermons/{business_id}/picture/remove")
async def post_remove(business_id: str, body: Dict[str, Any],
                      gate: Tuple[Dict[str, Any], AuthedUser] = Depends(_require_business_writer)):
    biz, _user = gate
    kind = str((body or {}).get("kind") or "")
    row = await asyncio.to_thread(_row, business_id, kind, str((body or {}).get("id") or ""))
    saved = await remove(biz, kind, row)
    if not saved:
        _answer("error")
    return {"ok": True, "message": GONE[kind], "row": saved}


@router.put("/sermons/{business_id}/series/{series_id}/current")
async def put_current(business_id: str, series_id: str, body: Dict[str, Any],
                      gate: Tuple[Dict[str, Any], AuthedUser] = Depends(_require_business_writer)):
    on = (body or {}).get("on")
    if not isinstance(on, bool):
        raise HTTPException(400, "Say whether this is the current series: on is true or false.")
    row = await asyncio.to_thread(_row, business_id, "series", series_id)
    saved = await asyncio.to_thread(set_current, business_id, str(row["id"]), on)
    if not saved:
        _answer("error")
    return {"ok": True, "row": saved,
            "message": (f"{row.get('title')} is your current series. It leads your Sermons page and the app."
                        if on else f"{row.get('title')} is no longer marked as current.")}
