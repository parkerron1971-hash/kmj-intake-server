"""
chief_sermon_pictures.py — Chief places a series cover and a sermon's picture.

Kevin, 2026-11-28: "Any changes we do in the system, Chief needs to be
aware of, at all times." Sermon pictures (sermon_pictures.py, mission M-13)
are something the media team does every week, so Chief does it too, by the
same door and under the same rule:

    set_series_cover     {"series": "<name>", "photo": "<words naming a photo
                          in the library>"}            ("remove": true takes it off)
    set_sermon_picture   {"sermon": "<title, or latest>", "from": "video"}
                          its own YouTube picture; "photo": "<words>" a library
                          photo; "from": "series" takes its own picture off,
                          so it wears its series cover again
    set_current_series   {"series": "<name>"}          ("on": false unmarks it)

Who may: the signed-in person asking, when their seat can change a sermon
(owner, admin, manager, member), as on the page. No signed-in turn (an
outside agent, a background run): refused, never guessed. Chief has no
file to upload, so it places a picture the church already has: a photo in
its library, or the message's own video picture. A new picture is uploaded
on the Sermons page, and the result says so.

Each result ends with the published messages that still show the church's
colour only, so Chief can offer the next one without a read of its own.
"""
from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote, unquote

import sb_clients
import sermon_pictures as sp

UPLOAD_HINT = "To use a new picture, upload it in Media → Sermons."
_STOP = {"the", "and", "for", "our", "from", "photo", "picture", "image", "cover", "library", "that", "this", "with",
         "one", "use"}


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _fail(kind: str, msg: str) -> Dict[str, Any]:
    return {"type": kind, "result": f"failed: {msg}", "failed": True, "label": msg[:80], "nav": None}


def _caller() -> str:
    from chief_of_staff import _TURN_USER_ID
    return str(_TURN_USER_ID.get() or "")


def _church(kind: str, biz: Dict[str, Any]) -> Any:
    """(the church's fresh row, who is asking) when this turn may place a
    picture, else the _fail that says why not."""
    from business_users_router import _ROLE_RANK, role_of
    business_id = str((biz or {}).get("id") or "")
    if not business_id:
        return _fail(kind, "no business on record")
    if not sp.open_for(business_id):
        return _fail(kind, "Sermon pictures aren't switched on for this church yet.")
    uid = _caller()
    if not uid:
        return _fail(kind, "I can place a picture only when you're signed in and asking me yourself.")
    try:
        role = role_of(business_id, uid)
    except Exception:
        return _fail(kind, "I couldn't check your login just now. Try again.")
    if _ROLE_RANK.get(role or "", 0) < _ROLE_RANK["member"]:
        return _fail(kind, sp.READ_ONLY)
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{_q(business_id)}&select=id,name,type,owner_id,settings,is_sample&limit=1")
    if not isinstance(rows, list) or not rows:
        return _fail(kind, "I couldn't read your church just now. Try again.")
    if rows[0].get("is_sample") is True:
        return _fail(kind, sp.SAMPLE)
    return rows[0], uid


def _series(business_id: str) -> Optional[List[Dict[str, Any]]]:
    rows = sb_clients.sb_get_as_service(
        f"/sermon_series?business_id=eq.{_q(business_id)}&select=id,title,{sp.SERIES_COLS}&order=title.asc&limit=300")
    return rows if isinstance(rows, list) else None


def _sermons(business_id: str) -> Optional[List[Dict[str, Any]]]:
    rows = sb_clients.sb_get_as_service(
        f"/sermons?business_id=eq.{_q(business_id)}&select=id,series_id,title,video_url,published,preached_on,"
        f"{sp.SERMON_COLS}&order=preached_on.desc,created_at.desc&limit=500")
    return rows if isinstance(rows, list) else None


def _pick(rows: List[Dict[str, Any]], wanted: str, label: str, kind: str) -> Any:
    """The one row the person means, or a _fail naming the choices
    (chief_door_actions._pick's rule)."""
    w = " ".join(str(wanted or "").lower().split())
    exact = [r for r in rows if " ".join(str(r.get("title") or "").lower().split()) == w]
    near = exact or [r for r in rows if w and w in str(r.get("title") or "").lower()]
    if len(near) == 1:
        return near[0]
    names = ", ".join(f"'{r.get('title')}'" for r in (near or rows)[:6])
    if not rows:
        return _fail(kind, f"There are no {label} yet.")
    if not near:
        return _fail(kind, f"I couldn't find one called '{wanted}'. On file: {names}.")
    return _fail(kind, f"More than one matches '{wanted}': {names}. Which one?")


def find_photo(church: Dict[str, Any], site, words: Any) -> Any:
    """The one library photo these words name (its file name, or the words
    saved with it), or a plain sentence saying why none."""
    library = sp.library(church, site)
    if not library:
        return "Your library has no photos yet. " + UPLOAD_HINT
    said = [w for w in re.findall(r"[a-z0-9]{3,}", str(words or "").lower()) if w not in _STOP]
    if not said:
        return "Tell me which photo: a word or two from its name. " + UPLOAD_HINT
    gallery = (((church.get("settings") or {}).get("media_library") or {}).get("gallery") or [])
    noted = {str(g.get("url")): f"{g.get('alt') or ''} {g.get('caption') or ''}".lower()
             for g in gallery if isinstance(g, dict)}
    scored = []
    for url in library:
        text = unquote(url.rsplit("/", 1)[-1]).lower() + " " + noted.get(url, "")
        hits = sum(1 for w in said if w in text)
        if hits:
            scored.append((hits, url))
    if not scored:
        return f"I couldn't find a photo in your library matching '{words}'. " + UPLOAD_HINT
    best = max(h for h, _ in scored)
    top = [u for h, u in scored if h == best]
    if len(top) > 1:
        return (f"{len(top)} photos in your library match '{words}'. Pick the one you mean in Media → Sermons, "
                "or give me another word from its name.")
    return {"url": top[0]}


def still_bare(business_id: str) -> str:
    """One sentence on the published messages that show the church's colour
    only: no picture of their own, no series cover, no video to take one
    from. '' when there are none, or when it can't be read."""
    try:
        from sermons_public import youtube_id
        series, sermons = _series(business_id), _sermons(business_id)
        if series is None or sermons is None:
            return ""
        # Only an address in the church's own folder is ever drawn (sp.ours).
        covered = {str(s["id"]) for s in series if sp.ours(s.get("cover_url"), business_id)}
        bare = [s for s in sermons if s.get("published") and not sp.ours(s.get("picture_url"), business_id)
                and str(s.get("series_id") or "") not in covered and not youtube_id(str(s.get("video_url") or ""))]
        if not bare:
            return ""
        names = ", ".join(f"'{s.get('title')}'" for s in bare[:3])
        more = f" and {len(bare) - 3} more" if len(bare) > 3 else ""
        return f" Still showing your church colour only: {names}{more}."
    except Exception:  # noqa: BLE001
        return ""


def _refused(kind: str, err: str) -> Dict[str, Any]:
    return _fail(kind, sp.ERRORS.get(err, sp.ERRORS["error"]))


async def handle_set_series_cover(client, biz, action) -> Dict[str, Any]:
    kind = "set_series_cover"
    got = await asyncio.to_thread(_church, kind, biz)
    if isinstance(got, dict):
        return got
    church, uid = got
    business_id = str(church["id"])
    rows = await asyncio.to_thread(_series, business_id)
    if rows is None:
        return _fail(kind, "I couldn't read your series just now. Try again.")
    row = _pick(rows, str(action.get("series") or action.get("title") or ""), "series", kind)
    if row.get("failed"):
        return row
    title = row.get("title") or "That series"
    if action.get("remove") is True:
        if not await sp.remove(church, "series", row):
            return _refused(kind, "error")
        return {"type": kind, "label": f"🖼 Cover off {title}", "nav": None,
                "result": f"The cover is off '{title}'. Its messages show what they showed before."}
    site = await asyncio.to_thread(sp._site, business_id)
    photo = await asyncio.to_thread(find_photo, church, site, action.get("photo"))
    if isinstance(photo, str):
        return _fail(kind, photo)
    err, _saved = await sp.place(church, "series", row, who=f"chief:{uid}", pick=photo["url"])
    if err:
        return _refused(kind, err)
    bare = await asyncio.to_thread(still_bare, business_id)
    return {"type": kind, "label": f"🖼 Cover set for {title}", "nav": None,
            "result": (f"'{title}' has its cover. It shows on the series and on every message in it that has no "
                       f"picture of its own.{bare}")}


async def handle_set_sermon_picture(client, biz, action) -> Dict[str, Any]:
    kind = "set_sermon_picture"
    got = await asyncio.to_thread(_church, kind, biz)
    if isinstance(got, dict):
        return got
    church, uid = got
    business_id = str(church["id"])
    rows = await asyncio.to_thread(_sermons, business_id)
    if rows is None:
        return _fail(kind, "I couldn't read your sermons just now. Try again.")
    wanted = str(action.get("sermon") or action.get("title") or "").strip()
    if not wanted or wanted.lower() == "latest":
        if not rows:
            return _fail(kind, "There are no sermons yet.")
        row = rows[0]
    else:
        row = _pick(rows, wanted, "sermons", kind)
        if row.get("failed"):
            return row
    title = row.get("title") or "That message"
    source = str(action.get("from") or "").strip().lower()
    if action.get("remove") is True or source == "series":
        if not await sp.remove(church, "sermon", row):
            return _refused(kind, "error")
        return {"type": kind, "label": f"🖼 Picture off {title}", "nav": None,
                "result": f"'{title}' has no picture of its own now, so it wears its series cover."}
    if source == "video":
        err, _saved = await sp.place(church, "sermon", row, who=f"chief:{uid}", pick="video")
    elif action.get("photo"):
        site = await asyncio.to_thread(sp._site, business_id)
        photo = await asyncio.to_thread(find_photo, church, site, action.get("photo"))
        if isinstance(photo, str):
            return _fail(kind, photo)
        err, _saved = await sp.place(church, "sermon", row, who=f"chief:{uid}", pick=photo["url"])
    else:
        return _fail(kind, "Tell me which picture: the video's own, or a photo in your library. " + UPLOAD_HINT)
    if err:
        return _refused(kind, err)
    bare = await asyncio.to_thread(still_bare, business_id)
    return {"type": kind, "label": f"🖼 Picture set for {title}", "nav": None,
            "result": (f"'{title}' has its own picture now. It shows on your site, in the app and in shared "
                       f"links.{bare}")}


async def handle_set_current_series(client, biz, action) -> Dict[str, Any]:
    kind = "set_current_series"
    got = await asyncio.to_thread(_church, kind, biz)
    if isinstance(got, dict):
        return got
    church, _uid = got
    business_id = str(church["id"])
    rows = await asyncio.to_thread(_series, business_id)
    if rows is None:
        return _fail(kind, "I couldn't read your series just now. Try again.")
    row = _pick(rows, str(action.get("series") or action.get("title") or ""), "series", kind)
    if row.get("failed"):
        return row
    on = action.get("on") is not False
    if not await asyncio.to_thread(sp.set_current, business_id, str(row["id"]), on):
        return _refused(kind, "error")
    title = row.get("title") or "That series"
    return {"type": kind, "nav": None,
            "label": f"📌 Current series: {title}" if on else f"📌 {title} no longer current",
            "result": (f"'{title}' is your current series. It leads your Sermons page and the app."
                       if on else f"'{title}' is no longer marked as your current series.")}
