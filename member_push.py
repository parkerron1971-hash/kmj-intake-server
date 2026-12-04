"""
member_push.py — notifications on members' phones (the installed member app).

Subsplash exit plan, open decision 1. Kevin, 2026-10-14: yes. The plan's
rule: "Members can turn each kind off, and nothing goes out on the
church's behalf without the church's switch."

Three layers decide whether a note reaches a phone:
  1. The church's switch, per kind:
     settings.member_portal.notifications = {kind: true}. Every kind is
     off until the church turns it on (Settings → Member page). Staff
     push keeps its own settings.notifications namespace.
  2. The member's own choice, per kind (member_push_prefs.off), on
     /my/notifications.
  3. A device the member turned on (member_push_subscriptions). Web
     Push needs a tap: requestPermission only runs from a button. On an
     iPhone it only works once the app is on the home screen.

Kept apart from the staff table push_subscriptions, so a staff send
(morning brief, send_to_business) can never reach a member. The VAPID
keys and the sending code are shared (push_notifications._send_one).

Quiet hours (Kevin, 2026-10-20: phone alerts for group news, "and allow
for group to send message with an (after hours alert) ... just incase they
might have a prayer time outside of the hours"): from 9 PM to 7 AM in the
church's own time, group news and messages (QUIET_KINDS) wait until
morning for a member who keeps quiet hours on, the default. They wait in
member_push_held, one note per chat or group, and the 15-minute sweep
delivers them after 7 AM. An after-hours alert (a message or a leader's
post sent as one) still rings for members who let it.
MEMBER_QUIET_HOURS=off turns the waiting off.

What goes on a lock screen is chosen here, never by the caller's raw
text. A message or a prayer note says that something happened, not
what was written: a teen's phone, a shared tablet.

Church threads (church_threads.py, CHURCH_THREADS, Kevin 2026-11-17): a
note of a kind the inbox keeps is also recorded in the member's inbox
(/my/inbox), and its lock screen reads like a text from the church (or
the group) and opens that conversation.

Endpoints (member side; the session decides who, never the body):
  POST /my/push/subscribe     {subscription}   this device, on
  POST /my/push/unsubscribe   {endpoint}       this device, off
  POST /my/notifications      form             my kinds on/off
  GET  /my/notifications                       (member_portal.serve)
Staff side:
  POST /member-portal/{business_id}/announce {title, body, url?}
       manager+, needs the church's "announcements" switch, at most
       DAILY_ANNOUNCEMENTS a day, logged in member_push_sends.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Set
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

import sb_clients
from auth_supabase import AuthedUser, require_user

logger = logging.getLogger("member_push")
router = APIRouter(tags=["member-portal"])

# (key, what the church switches on, what a member sees next to the box)
KINDS = (
    ("announcements", "News from the church", "Notes the church sends to everyone"),
    ("live", "Live now", "When the service starts streaming"),
    ("messages", "New messages", "When someone writes to you or a group you're in"),
    ("sermons", "New sermons", "When a new message is posted"),
    ("events", "Event reminders", "The day before something you said you'd come to"),
    # Class nights (academy_reminders.py): a few hours before a live class
    # the member is in; the evening before for a morning one.
    ("classes", "Class nights", "A few hours before a class you're in meets"),
    # And, for the prayer team, when a request is handed to them to pray
    # over (church_prayer, 2026-12-04).
    ("prayer", "Prayer", "When the church prays for your request, and when one is handed to you"),
    # A group's own page (member_portal_groups, Kevin 2026-10-20: "recieve
    # announcements from group leader"): its Board, and asking to join.
    ("groups", "Your groups", "When a leader of your group posts, and news about joining a group"),
    # Youth and Kids (member_spaces, Kevin 2026-10-15): only the people each
    # is for see its box (visible_kinds) — teens and youth leaders; parents.
    ("youth", "Youth", "When a youth leader posts"),
    ("kids", "Kids check-in", "When your child is checked in or picked up, and their weekly lesson"),
    # The church's News (news_alerts, the approved canvas "Church News &
    # Celebrations"): what each member chose (Important, Everything or Off),
    # birthdays in their groups, replies to their comments. Its own
    # choices live on Me → Celebrations.
    ("news", "News & celebrations", "Posts your pastors mark important, birthdays in your groups, and replies to your comments"),
    # ChurchSavvy Planning (sunday_serving_alerts): an ask to serve, a nudge,
    # a cover, and the reminders before a Sunday someone said yes to. Its box
    # lives on My serving → How I hear, for the people who serve.
    ("serving", "Serving", "When you're asked to serve, and reminders before your Sunday"),
)
SPACE_KINDS = ("youth", "kids")
OWN_PAGE_KINDS = ("serving",)         # chosen on their own page, not on Notifications
KIND_KEYS = tuple(k for k, _, _ in KINDS)
DAILY_ANNOUNCEMENTS = 3                # shared with News posts that ring (news_alerts)
QUIET_KINDS = ("groups", "messages", "news")
QUIET_FROM, QUIET_TO = 21, 7          # 9 PM to 7 AM, the church's own clock
HELD_MAX_HOURS = 36                   # a note older than this isn't news any more
TITLE_MAX, BODY_MAX = 60, 180
_TABLE = "member_push_subscriptions"


# ─── the church's switch ─────────────────────────────────────────────

# Every church starts with the main kinds on (Kevin, 2026-11-24: "make sure
# every person has the ability to turn on notification in the app"); a
# church turns one off by saving it False, and each member unchecks what they
# don't want. Before DEFAULT_ON_FROM a kind was on only where the church
# switched it on. Planned for Thursday 11-26; Kevin brought it forward the
# same day ("make sure every church can have access now").
DEFAULT_ON = ("announcements", "news", "messages", "prayer", "groups")
DEFAULT_ON_FROM = date(2026, 11, 24)


def _today() -> date:
    return datetime.now(timezone.utc).date()


def defaults_live() -> bool:
    """MEMBER_ALERTS_DEFAULTS: "on" always, "off" never (unit tests run off
    unless a test turns it on: __tests__/conftest.py); unset, from
    DEFAULT_ON_FROM."""
    import os
    mode = (os.environ.get("MEMBER_ALERTS_DEFAULTS") or "").strip().lower()
    if mode in ("on", "off"):
        return mode == "on"
    return _today() >= DEFAULT_ON_FROM


def church_kinds(settings: Optional[Dict[str, Any]]) -> Set[str]:
    cfg = ((settings or {}).get("member_portal") or {}).get("notifications") or {}
    if not isinstance(cfg, dict):
        cfg = {}
    defaults = DEFAULT_ON if defaults_live() else ()
    return {k for k in KIND_KEYS if cfg.get(k) is True or (k in defaults and cfg.get(k) is None)}


def visible_kinds(ctx: Optional[Dict[str, Any]]) -> Set[str]:
    """The kinds a member has a box for: everything, except Youth for
    anyone who isn't a teen or a youth leader, and Kids for anyone who
    isn't a parent of a child on record (member_spaces.resolve's ctx).
    Serving is chosen on My serving (OWN_PAGE_KINDS)."""
    ctx = ctx or {}
    out = set(KIND_KEYS) - set(SPACE_KINDS) - set(OWN_PAGE_KINDS)
    if ctx.get("youth") or "youth" in (ctx.get("leader") or {}):
        out.add("youth")
    if ctx.get("kids_parent"):
        out.add("kids")
    return out


def clean_switches(raw: Any) -> Dict[str, bool]:
    """The owner's PATCH: {kind: bool}, known kinds only."""
    if not isinstance(raw, dict):
        raise HTTPException(400, "notifications must be {kind: true/false}")
    out: Dict[str, bool] = {}
    for k, v in raw.items():
        if k not in KIND_KEYS:
            raise HTTPException(400, f"Unknown notification kind: {k}")
        if not isinstance(v, bool):
            raise HTTPException(400, f"{k} must be true or false")
        out[k] = v
    return out


def is_quiet_hour(hour: int, business: Optional[Dict[str, Any]] = None) -> bool:
    """Inside quiet hours: the church's own (texting_hours, Text → Texting
    hours) when the church is known, else 9 PM to 7 AM."""
    if business is not None:
        import texting_hours
        return texting_hours.is_quiet(business, hour)
    return hour >= QUIET_FROM or hour < QUIET_TO


def quiet_hour(business: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    """Is it quiet hours at this church right now? False whenever it can't
    be told: a note is never held back by a clock nobody could read."""
    if os.environ.get("MEMBER_QUIET_HOURS", "on").strip().lower() == "off":
        return False
    import business_marketing
    row = business
    if "owner_id" not in row:
        # The member app's church row has no owner; the zone may be theirs.
        got = sb_clients.sb_get_as_service(
            f"/businesses?id=eq.{quote(str(business.get('id') or ''), safe='')}&select=id,settings,owner_id&limit=1")
        if isinstance(got, list) and got:
            row = {**business, **got[0]}
    try:
        zone = business_marketing.business_tz(row)
    except Exception:
        return False
    return is_quiet_hour((now or datetime.now(timezone.utc)).astimezone(zone).hour, row)


def ready() -> bool:
    import push_notifications
    return push_notifications.push_enabled()


def vapid_public() -> str:
    import push_notifications
    return push_notifications.VAPID_PUBLIC_KEY if ready() else ""


# ─── a member's devices and choices ──────────────────────────────────

_ENDPOINT_RE = re.compile(r"^https://[^\s]{10,2000}$")


def valid_subscription(sub: Any) -> Optional[Dict[str, Any]]:
    """The PushSubscription JSON a browser hands over, or None."""
    if not isinstance(sub, dict):
        return None
    endpoint = sub.get("endpoint")
    keys = sub.get("keys")
    if not isinstance(endpoint, str) or not _ENDPOINT_RE.match(endpoint):
        return None
    if not isinstance(keys, dict) or not all(
            isinstance(keys.get(k), str) and 10 <= len(keys[k]) <= 200 for k in ("p256dh", "auth")):
        return None
    return {"endpoint": endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}}


def subscribe(business_id: str, contact_id: str, sub: Dict[str, Any], user_agent: str = "") -> bool:
    rows = sb_clients.sb_post_as_service(
        f"/{_TABLE}?on_conflict=endpoint",
        {"business_id": business_id, "contact_id": contact_id, "endpoint": sub["endpoint"],
         "subscription": sub, "user_agent": (user_agent or "")[:300]},
        prefer="resolution=merge-duplicates,return=representation")
    return bool(rows)


def unsubscribe(business_id: str, endpoint: str) -> None:
    if endpoint:
        sb_clients.sb_delete_as_service(
            f"/{_TABLE}?business_id=eq.{business_id}&endpoint=eq.{quote(endpoint, safe='')}")


def turned_off(business_id: str, contact_id: str) -> Optional[Set[str]]:
    rows = sb_clients.sb_get_as_service(
        f"/member_push_prefs?business_id=eq.{business_id}&contact_id=eq.{contact_id}&select=off&limit=1")
    if rows is None:
        return None
    return set((rows[0].get("off") or []) if rows else [])


def save_turned_off(business_id: str, contact_id: str, off: Iterable[str]) -> bool:
    rows = sb_clients.sb_post_as_service(
        "/member_push_prefs?on_conflict=business_id,contact_id",
        {"business_id": business_id, "contact_id": contact_id,
         "off": sorted(k for k in set(off) if k in KIND_KEYS),
         "updated_at": datetime.now(timezone.utc).isoformat()},
        prefer="resolution=merge-duplicates,return=representation")
    return bool(rows)


def quiet_prefs(business_id: str, contact_id: str) -> Optional[Dict[str, bool]]:
    """{'quiet', 'after_hours', 'email_missed'}: quiet hours and after-hours
    alerts on unless the member turned them off; the email follow-up
    (group_email) off unless they turned it on."""
    rows = sb_clients.sb_get_as_service(
        f"/member_push_prefs?business_id=eq.{business_id}&contact_id=eq.{contact_id}"
        f"&select=quiet,after_hours,email_missed&limit=1")
    if rows is None:
        return None
    r = rows[0] if rows else {}
    return {"quiet": r.get("quiet") is not False, "after_hours": r.get("after_hours") is not False,
            "email_missed": r.get("email_missed") is True}


def save_quiet(business_id: str, contact_id: str, quiet: bool, after_hours: bool,
               email_missed: Optional[bool] = None) -> bool:
    rows = sb_clients.sb_post_as_service(
        "/member_push_prefs?on_conflict=business_id,contact_id",
        {"business_id": business_id, "contact_id": contact_id, "quiet": bool(quiet), "after_hours": bool(after_hours),
         **({} if email_missed is None else {"email_missed": bool(email_missed)}),
         "updated_at": datetime.now(timezone.utc).isoformat()},
        prefer="resolution=merge-duplicates,return=representation")
    return bool(rows)


def device_count(business_id: str, contact_id: Optional[str] = None) -> int:
    q = f"/{_TABLE}?business_id=eq.{business_id}&select=id&limit=5000"
    if contact_id:
        q += f"&contact_id=eq.{contact_id}"
    return len(sb_clients.sb_get_as_service(q) or [])


# ─── sending ─────────────────────────────────────────────────────────

def _safe_url(url: Optional[str]) -> str:
    u = str(url or "/my")
    return u if re.match(r"^/my(?:[/?#][^\s]*)?$", u) else "/my"


def send(business: Dict[str, Any], kind: str, *, title: str, body: str = "", ring: bool = False,
         url: str = "/my", contact_ids: Optional[Iterable[str]] = None,
         ref_id: Optional[str] = None, sent_by: Optional[str] = None,
         tag: Optional[str] = None, wait: bool = False) -> int:
    """Send one note of `kind` to the church's members (or to
    `contact_ids`). Returns how many phones it reached. Quietly 0 when
    push isn't set up, the church hasn't switched this kind on, or `ref_id`
    was already sent. Never raises: a notification is never worth failing
    the thing it's about. In quiet hours a QUIET_KINDS note waits for the
    morning unless it's an after-hours alert (`ring`) and the member lets
    those ring. `wait`: this one note waits out quiet hours the same way,
    whatever its kind (a team's leader told of a department leader's asks,
    sunday_leading); every other note of its kind goes as before."""
    try:
        return _send(business, kind, title=title, body=body, url=url,
                     contact_ids=contact_ids, ref_id=ref_id, sent_by=sent_by, tag=tag, ring=ring, wait=wait)
    except Exception:
        logger.warning("member push send failed", exc_info=True)
        return 0


def _send(business, kind, *, title, body, url, contact_ids, ref_id, sent_by, tag=None, ring=False,
          wait=False) -> int:
    import push_notifications as pn
    import sample_church
    biz_id = str(business.get("id") or "")
    if kind not in KIND_KEYS or not biz_id or not ready():
        return 0
    # A sample church's members are made up: nothing is ever sent, held or
    # logged for one (sample_church.py, BE-3).
    if sample_church.skip(business):
        return 0
    if kind not in church_kinds(business.get("settings")):
        return 0
    title = " ".join(str(title or "").split())[:TITLE_MAX] or (business.get("name") or "Your church")
    body = " ".join(str(body or "").split())[:BODY_MAX]
    url = _safe_url(url)
    log_id = None
    if ref_id:
        # Claim first: a second sweep or a double press sends nothing.
        claimed = sb_clients.sb_post_as_service(
            "/member_push_sends?on_conflict=business_id,kind,ref_id",
            {"business_id": biz_id, "kind": kind, "ref_id": str(ref_id)[:200], "title": title,
             "body": body, "url": url, "sent_by": sent_by},
            prefer="resolution=ignore-duplicates,return=representation")
        if not claimed:
            return 0
        log_id = claimed[0].get("id")
    if contact_ids is not None:
        contact_ids = [str(c) for c in contact_ids]     # read twice below: never a spent iterator
    # Church threads (church_threads.py): the note also lands in the
    # member's inbox, in the church's conversation or its group's, for
    # everyone it's for (not only those with a phone). Never raises.
    import church_threads
    thread = None
    if kind in church_threads.THREAD_KINDS:
        thread = church_threads.record(business, kind, title=title, body=body, url=url,
                                       contact_ids=contact_ids, ref_id=ref_id)
    q = f"/{_TABLE}?business_id=eq.{biz_id}&select=id,contact_id,endpoint,subscription&limit=5000"
    subs = sb_clients.sb_get_as_service(q) or []
    if contact_ids is not None:
        wanted = {str(c) for c in contact_ids}
        subs = [s for s in subs if str(s.get("contact_id")) in wanted]
    if not subs:
        return _logged(log_id, 0)
    people = sorted({str(s["contact_id"]) for s in subs})
    off_rows = []
    for i in range(0, len(people), 150):
        off_rows += sb_clients.sb_get_as_service(
            f"/member_push_prefs?business_id=eq.{biz_id}&contact_id=in.({','.join(people[i:i + 150])})"
            f"&select=contact_id,off,quiet,after_hours") or []
    muted = {str(r["contact_id"]) for r in off_rows if kind in (r.get("off") or [])}
    # One tag per chat (or per thing): a busy chat replaces its own note
    # on the lock screen instead of stacking twenty.
    payload = {"title": title, "body": body, "url": url,
               "tag": (tag or f"{kind}-{ref_id or ''}")[:60]}
    if thread:
        # Reads like a text: the church's name and what it said, opening the
        # conversation (a group's keeps its name, and opens the group's).
        payload.update(church_threads.lock_screen(business, thread, title, body))
    held: Set[str] = set()
    if (kind in QUIET_KINDS or wait) and quiet_hour(business):
        prefs = {str(r["contact_id"]): r for r in off_rows}
        for c in people:
            p = prefs.get(c) or {}
            if c not in muted and p.get("quiet") is not False and not (ring and p.get("after_hours") is not False):
                held.add(c)
        if ring:
            payload["title"] = f"After-hours alert · {payload['title']}"[:TITLE_MAX]
        _hold(biz_id, kind, held, payload)
    reached = 0
    for s in subs:
        if str(s["contact_id"]) in muted or str(s["contact_id"]) in held:
            continue
        if pn._send_one(s, payload, table=_TABLE):
            reached += 1
    return _logged(log_id, reached)


def _hold(biz_id: str, kind: str, contact_ids: Iterable[str], payload: Dict[str, Any]) -> None:
    """Quiet hours: the note waits for the morning, one per person per tag
    (a busy chat waits as its newest note)."""
    now = datetime.now(timezone.utc).isoformat()
    rows = [{"business_id": biz_id, "contact_id": c, "kind": kind, "title": payload["title"], "body": payload["body"],
             "url": payload["url"], "tag": payload["tag"], "created_at": now} for c in sorted(contact_ids)]
    for i in range(0, len(rows), 200):
        sb_clients.sb_post_as_service("/member_push_held?on_conflict=business_id,contact_id,tag", rows[i:i + 200],
                                      prefer="resolution=merge-duplicates,return=minimal")


def sweep_held(now: Optional[datetime] = None) -> int:
    """After 7 AM at each church: what waited through quiet hours, one
    note per person (a summary when several waited). Stale notes and the
    ones whose kind was switched off overnight are dropped. Phones reached."""
    import push_notifications as pn
    now = now or datetime.now(timezone.utc)
    rows = sb_clients.sb_get_as_service(
        "/member_push_held?select=id,business_id,contact_id,kind,title,body,url,tag,created_at&order=created_at.asc&limit=5000")
    if not isinstance(rows, list) or not rows:
        return 0
    by_biz: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by_biz.setdefault(str(r["business_id"]), []).append(r)
    bizs = sb_clients.sb_get_as_service(
        f"/businesses?id=in.({','.join(sorted(by_biz))})&select=id,name,settings,owner_id&limit=500")
    if not isinstance(bizs, list):
        return 0
    stale = (now - timedelta(hours=HELD_MAX_HOURS)).isoformat()
    reached = 0
    import sample_church
    for biz in sample_church.drop_samples(bizs, "id"):
        bid = str(biz["id"])
        if quiet_hour(biz, now):
            continue
        kinds = church_kinds(biz.get("settings"))
        by_person: Dict[str, List[Dict[str, Any]]] = {}
        for r in by_biz.get(bid, []):
            by_person.setdefault(str(r["contact_id"]), []).append(r)
        for cid, notes in by_person.items():
            prefs = sb_clients.sb_get_as_service(
                f"/member_push_prefs?business_id=eq.{bid}&contact_id=eq.{cid}&select=off&limit=1")
            off = set(((prefs or [{}])[0] if prefs else {}).get("off") or [])
            fresh = [n for n in notes if str(n.get("created_at") or "") >= stale and n["kind"] in kinds and n["kind"] not in off]
            if fresh and ready():
                if len(fresh) == 1:
                    n = fresh[0]
                    payload = {"title": n["title"], "body": n["body"], "url": _safe_url(n["url"]), "tag": n["tag"]}
                else:
                    urls = {_safe_url(n["url"]) for n in fresh}
                    names = []
                    for n in reversed(fresh):
                        if n["title"] not in names:
                            names.append(n["title"])
                    # Notes kept for the church's conversation and the
                    # groups' notes (church_threads) open Messages; any
                    # other mix opens Groups, as it always did.
                    many = "/my/messages" if all(u.startswith("/my/inbox") for u in urls) else "/my/groups"
                    payload = {"title": "While you were resting",
                               "body": " · ".join(names)[:BODY_MAX],
                               "url": urls.pop() if len(urls) == 1 else many, "tag": "quiet-morning"}
                subs = sb_clients.sb_get_as_service(
                    f"/{_TABLE}?business_id=eq.{bid}&contact_id=eq.{cid}&select=id,contact_id,endpoint,subscription&limit=20") or []
                for s in subs:
                    if pn._send_one(s, payload, table=_TABLE):
                        reached += 1
            ids = ",".join(str(n["id"]) for n in notes)
            sb_clients.sb_delete_as_service(f"/member_push_held?business_id=eq.{bid}&id=in.({ids})")
    return reached


def _logged(log_id: Optional[str], reached: int) -> int:
    if log_id:
        sb_clients.sb_patch_as_service(f"/member_push_sends?id=eq.{log_id}", {"recipients": reached})
    return reached


# ─── member endpoints ────────────────────────────────────────────────

async def _member(request: Request):
    from member_portal_church import _signed_in, _allowed
    church, me, unavailable = await _signed_in(request)
    if unavailable == "preview":
        return church, None, JSONResponse({"ok": False, "error": "preview"}, status_code=403)
    if unavailable:
        return church, None, JSONResponse({"ok": False, "error": "unavailable"}, status_code=503)
    if not me:
        return church, None, JSONResponse({"ok": False, "error": "signed_out"}, status_code=401)
    if not _allowed(church, me):
        return church, None, JSONResponse({"ok": False, "error": "slow"}, status_code=429)
    return church, me, None


@router.post("/my/push/subscribe", include_in_schema=False)
async def my_push_subscribe(request: Request):
    import asyncio
    church, me, err = await _member(request)
    if err:
        return err
    if not ready() or not church_kinds(church["business"].get("settings")):
        return JSONResponse({"ok": False, "error": "off"}, status_code=409)
    try:
        body = await request.json()
    except Exception:
        body = {}
    sub = valid_subscription((body or {}).get("subscription"))
    if not sub:
        return JSONResponse({"ok": False, "error": "bad_subscription"}, status_code=400)
    ok = await asyncio.to_thread(subscribe, church["business"]["id"], me["id"], sub,
                                 request.headers.get("user-agent") or "")
    return JSONResponse({"ok": ok}, status_code=200 if ok else 503)


@router.post("/my/push/unsubscribe", include_in_schema=False)
async def my_push_unsubscribe(request: Request):
    import asyncio
    church, me, err = await _member(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    endpoint = str((body or {}).get("endpoint") or "")
    if not _ENDPOINT_RE.match(endpoint):
        return JSONResponse({"ok": False, "error": "bad_endpoint"}, status_code=400)
    await asyncio.to_thread(unsubscribe, church["business"]["id"], endpoint)
    return JSONResponse({"ok": True})


@router.post("/my/notifications", include_in_schema=False)
async def my_notifications_save(request: Request):
    import asyncio
    from member_portal_church import _back, _signed_in, _allowed
    church, me, unavailable = await _signed_in(request)
    if unavailable:
        return _back("/my/notifications", err="preview" if unavailable == "preview" else "error")
    if not me:
        return _back("/my")
    if not _allowed(church, me):
        return _back("/my/notifications", err="slow")
    form = await request.form()
    import member_spaces as msp
    biz_id = church["business"]["id"]
    ctx = await asyncio.to_thread(msp.resolve, biz_id, me, "")
    shown = church_kinds(church["business"].get("settings")) & visible_kinds(ctx)
    before = await asyncio.to_thread(turned_off, biz_id, me["id"])
    if before is None:
        return _back("/my/notifications", err="error")
    # A box this person wasn't shown keeps its old choice (a member who
    # becomes a parent later still hears about their child).
    off = (before - shown) | {k for k in shown if str(form.get(f"k_{k}") or "") != "on"}
    ok = await asyncio.to_thread(save_turned_off, biz_id, me["id"], off)
    if ok and str(form.get("quiet_shown") or "") == "1":
        ok = await asyncio.to_thread(save_quiet, biz_id, me["id"], str(form.get("q_quiet") or "") == "on",
                                     str(form.get("q_after") or "") == "on",
                                     (str(form.get("q_email") or "") == "on") if form.get("email_shown") else None)
    return _back("/my/notifications", **({"done": "notifications"} if ok else {"err": "error"}))


def render_page(biz: Dict[str, Any], site: Optional[Dict[str, Any]], request: Request,
                me: Dict[str, Any], off: Optional[Set[str]], quiet: Optional[Dict[str, bool]] = None,
                chats: Optional[List[Dict[str, Any]]] = None, recent: Optional[str] = None) -> str:
    """The Notifications page. `recent` (member_alerts, while the redesign
    shows it): the page becomes "Your alerts", that Recent section on top
    ('' when the list couldn't load: the page shows without it), then these
    settings under "What reaches this phone". None: the settings page as
    it always was."""
    from html import escape
    from member_portal import _shell
    import member_spaces as msp
    mine = visible_kinds(msp.CURRENT.get() or {})
    offered = [k for k in KINDS if k[0] in church_kinds(biz.get("settings")) and k[0] in mine]
    flash = ""
    q = request.query_params
    if q.get("done") == "notifications":
        flash = '<p class="mp-ok" role="status">Saved.</p>'
    elif q.get("err"):
        flash = '<p class="mp-err" role="alert">That didn&#x27;t save. Please try again.</p>'
    import member_lumen
    if member_lumen.page():
        return _lumen_page(biz, site, request, me, off, quiet, chats, recent, offered, flash)
    title, top = "Notifications", ""
    if recent is not None:
        title = "Your alerts"
        top = (f'<div class="mb-lt"><h1>Your <em>alerts</em></h1></div>{recent}'
               '<h2 class="mp-sect al-next">What reaches this phone</h2>')
    if not offered or not ready():
        body = (f'{top}<section class="mp-card"><p>Your church hasn&#x27;t turned on notifications yet.</p>'
                '<p><a href="/my/me">Back to Me</a></p></section>')
        return _shell(biz, site, title, body, tab="me", who=me)
    off = off or set()
    boxes = "".join(
        f'<label class="mp-check" style="display:flex;gap:10px;align-items:flex-start;min-height:44px;margin:8px 0">'
        f'<input type="checkbox" name="k_{k}" {"" if k in off else "checked"} style="width:22px;height:22px;margin-top:2px;flex:none">'
        f'<span><strong>{escape(label)}</strong><br><span class="mp-muted">{escape(hint)}</span></span></label>'
        for k, label, hint in offered)
    # Quiet hours, where group news or messages can reach this phone.
    if any(k in QUIET_KINDS for k, _, _ in offered):
        q = quiet or {"quiet": True, "after_hours": True, "email_missed": False}
        row = ('<label class="mp-check" style="display:flex;gap:10px;align-items:flex-start;min-height:44px;margin:8px 0">'
               '<input type="checkbox" name="{n}" {c} style="width:22px;height:22px;margin-top:2px;flex:none">'
               '<span><strong>{t}</strong><br><span class="mp-muted">{h}</span></span></label>')
        boxes += ('<h3 class="mp-sect" style="margin:18px 0 0;font-size:15px">At night</h3><input type="hidden" name="quiet_shown" value="1">'
                  + row.format(n="q_quiet", c="checked" if q["quiet"] else "", t="Quiet hours",
                               h="9 PM to 7 AM. Group news and messages wait until morning.")
                  + row.format(n="q_after", c="checked" if q["after_hours"] else "", t="Let after-hours alerts ring",
                               h="When someone in your group sends one during quiet hours, like a late prayer call."))
        if any(k == "groups" for k, _, _ in offered):
            boxes += ('<h3 class="mp-sect" style="margin:18px 0 0;font-size:15px">By email</h3><input type="hidden" name="email_shown" value="1">'
                      + row.format(n="q_email", c="checked" if q.get("email_missed") else "",
                                   t="Email me if my phone misses a leader’s post",
                                   h="If you haven’t opened it an hour after it went up."))
    key = escape(vapid_public(), quote=True)
    # Each group chat: Every message / Evening summary / Off (group_chat_notify).
    import group_chat_notify as gcn
    chat_section = gcn.notifications_section(chats, escape) if any(k == "messages" for k, _, _ in offered) else ""
    return _shell(biz, site, title, f"""
{flash}
{top}
<section class="mp-card" aria-labelledby="np-dev">
  <h2 id="np-dev" class="mp-sect" style="margin-top:0">This phone</h2>
  <p class="mp-muted" id="np-state">Checking…</p>
  <p class="mp-muted" id="np-ios" hidden>On an iPhone, first put the app on your home screen
  (Share, then Add to Home Screen), open it from there, then come back here.</p>
  <button class="mp-go" type="button" id="np-on" hidden>Turn on notifications</button>
  <button class="mp-link" type="button" id="np-off" hidden>Turn off on this phone</button>
</section>
<form class="mp-card" method="post" action="/my/notifications" aria-labelledby="np-kinds">
  <h2 id="np-kinds" class="mp-sect" style="margin-top:0">What to tell me about</h2>
  {boxes}
  <button class="mp-go" type="submit">Save</button>
</form>
{chat_section}
<p><a href="/my/me">Back to Me</a></p>
<script>(function(){{
  var KEY='{key}', st=document.getElementById('np-state'), on=document.getElementById('np-on'),
      off=document.getElementById('np-off'), ios=document.getElementById('np-ios');
  var standalone=window.matchMedia('(display-mode: standalone)').matches||window.navigator.standalone===true;
  var iphone=/iphone|ipad|ipod/i.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
  function b64(s){{s=s.replace(/-/g,'+').replace(/_/g,'/');while(s.length%4)s+='=';var r=atob(s),a=new Uint8Array(r.length);for(var i=0;i<r.length;i++)a[i]=r.charCodeAt(i);return a;}}
  function post(u,d){{return fetch(u,{{method:'POST',headers:{{'Content-Type':'application/json'}},credentials:'same-origin',body:JSON.stringify(d)}});}}
  if(!('serviceWorker' in navigator)||!('PushManager' in window)||!('Notification' in window)){{
    if(iphone&&!standalone){{st.textContent='';ios.hidden=false;return;}}
    st.textContent='This browser can\\'t show notifications.'; return;
  }}
  navigator.serviceWorker.register('/my/sw.js',{{scope:'/my'}}).then(function(){{return navigator.serviceWorker.ready;}}).then(function(reg){{
    function show(sub){{
      if(sub){{st.textContent='Notifications are on for this phone.';on.hidden=true;off.hidden=false;}}
      else if(Notification.permission==='denied'){{st.textContent='Notifications are blocked for this site in your phone\\'s settings.';on.hidden=true;off.hidden=true;}}
      else{{st.textContent='Notifications are off on this phone.';on.hidden=false;off.hidden=true;}}
    }}
    reg.pushManager.getSubscription().then(show);
    on.addEventListener('click',function(){{
      on.disabled=true;
      Notification.requestPermission().then(function(p){{
        if(p!=='granted'){{on.disabled=false;return show(null);}}
        return reg.pushManager.subscribe({{userVisibleOnly:true,applicationServerKey:b64(KEY)}}).then(function(sub){{
          return post('/my/push/subscribe',{{subscription:sub.toJSON()}}).then(function(r){{
            on.disabled=false; if(!r.ok){{st.textContent='That didn\\'t work. Please try again.';return;}} show(sub);}});
        }});
      }}).catch(function(){{on.disabled=false;st.textContent='That didn\\'t work. Please try again.';}});
    }});
    off.addEventListener('click',function(){{
      reg.pushManager.getSubscription().then(function(sub){{
        if(!sub) return show(null);
        var ep=sub.endpoint; return sub.unsubscribe().then(function(){{return post('/my/push/unsubscribe',{{endpoint:ep}});}}).then(function(){{show(null);}});
      }});
    }});
  }}).catch(function(){{st.textContent='This browser can\\'t show notifications.';}});
}})();</script>""", tab="me", who=me)


def _lumen_page(biz: Dict[str, Any], site: Optional[Dict[str, Any]], request: Request, me: Dict[str, Any],
                off: Optional[Set[str]], quiet: Optional[Dict[str, bool]], chats: Optional[List[Dict[str, Any]]],
                recent: Optional[str], offered: List[Tuple[str, str, str]], flash: str) -> str:
    """The Notifications page in the new look (member_lumen_people): "Your
    alerts" in the serif with the church's name over it, the Recent list as
    member_alerts draws it, then "What reaches this phone": this phone
    (the same state line and buttons the page's script drives), each kind
    the church has on as a row with a switch (the same checkboxes, the same
    form and Save), quiet hours and email the same way, the group chats,
    and the lock screen's promise. Same reads, same posts."""
    from html import escape
    from member_portal import _shell
    import member_lumen_ui as lm
    church = (biz.get("name") or "").strip() or "Your church"
    title = "Your alerts" if recent is not None else "Notifications"
    head = lm.mast(church, "Your <em>alerts</em>" if recent is not None else "<em>Notifications</em>")
    reach = '<div class="lm-sec"><h2 class="lm-h2">What reaches this phone</h2></div>'
    if not offered or not ready():
        body = (f'{head}{flash}{recent or ""}{reach}'
                '<p class="lm-cnote">Your church hasn&#x27;t turned on notifications yet.</p>')
        return _shell(biz, site, title, body, tab="me", who=me)
    off = off or set()

    def switch(name: str, on: bool, label: str, hint: str) -> str:
        return (f'<label class="lm-krow"><span class="lm-ktx"><b>{escape(label)}</b><span>{escape(hint)}</span></span>'
                f'<input class="lm-sw" type="checkbox" name="{name}" {"checked" if on else ""}></label>')
    rows = "".join(switch(f"k_{k}", k not in off, label, hint) for k, label, hint in offered)
    if any(k in QUIET_KINDS for k, _, _ in offered):
        q = quiet or {"quiet": True, "after_hours": True, "email_missed": False}
        rows += ('<h3 class="lm-ksub">At night</h3><input type="hidden" name="quiet_shown" value="1">'
                 + switch("q_quiet", bool(q["quiet"]), "Quiet hours", "9 PM to 7 AM. Group news and messages wait until morning.")
                 + switch("q_after", bool(q["after_hours"]), "Let after-hours alerts ring",
                          "When someone in your group sends one during quiet hours, like a late prayer call."))
        if any(k == "groups" for k, _, _ in offered):
            rows += ('<h3 class="lm-ksub">By email</h3><input type="hidden" name="email_shown" value="1">'
                     + switch("q_email", bool(q.get("email_missed")), "Email me if my phone misses a leader’s post",
                              "If you haven’t opened it an hour after it went up."))
    key = escape(vapid_public(), quote=True)
    import group_chat_notify as gcn
    chat_section = gcn.notifications_section(chats, escape) if any(k == "messages" for k, _, _ in offered) else ""
    phone = ('<section class="lm-phone" aria-labelledby="np-dev"><p><b id="np-dev">Alerts on this phone</b>'
             '<span id="np-state">Checking…</span>'
             '<span id="np-ios" hidden>On an iPhone, first put the app on your home screen (Share, then Add to Home Screen), '
             'open it from there, then come back here.</span></p>'
             '<button class="lm-btn sm" type="button" id="np-on" hidden>Turn on</button>'
             '<button class="lm-txtbtn" type="button" id="np-off" hidden>Turn off</button></section>')
    form = (f'<form class="lm-kinds" method="post" action="/my/notifications" aria-label="What to tell me about">{rows}'
            '<button class="lm-btn block" type="submit">Save</button></form>')
    fine = ('<p class="lm-cnote">Only the kinds your church has switched on show here. A message on your lock screen says '
            'something arrived, never what was written.</p>')
    body = f"{head}{flash}{recent or ''}{reach}{phone}{form}{chat_section}{fine}"
    return _shell(biz, site, title, body + PHONE_JS.replace("__KEY__", key), tab="me", who=me)


# The page's phone part: the state line and the two buttons, in the new look
# (_lumen_page). The same steps as render_page's script.
PHONE_JS = r"""<script>(function(){
  var KEY='__KEY__', st=document.getElementById('np-state'), on=document.getElementById('np-on'),
      off=document.getElementById('np-off'), ios=document.getElementById('np-ios');
  var standalone=window.matchMedia('(display-mode: standalone)').matches||window.navigator.standalone===true;
  var iphone=/iphone|ipad|ipod/i.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
  function b64(s){s=s.replace(/-/g,'+').replace(/_/g,'/');while(s.length%4)s+='=';var r=atob(s),a=new Uint8Array(r.length);for(var i=0;i<r.length;i++)a[i]=r.charCodeAt(i);return a;}
  function post(u,d){return fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',body:JSON.stringify(d)});}
  if(!('serviceWorker' in navigator)||!('PushManager' in window)||!('Notification' in window)){
    if(iphone&&!standalone){st.textContent='';ios.hidden=false;return;}
    st.textContent='This browser can\'t show notifications.'; return;
  }
  navigator.serviceWorker.register('/my/sw.js',{scope:'/my'}).then(function(){return navigator.serviceWorker.ready;}).then(function(reg){
    function show(sub){
      if(sub){st.textContent='On for this phone.';on.hidden=true;off.hidden=false;}
      else if(Notification.permission==='denied'){st.textContent='Blocked for this site in your phone\'s settings.';on.hidden=true;off.hidden=true;}
      else{st.textContent='Off on this phone.';on.hidden=false;off.hidden=true;}
    }
    reg.pushManager.getSubscription().then(show);
    on.addEventListener('click',function(){
      on.disabled=true;
      Notification.requestPermission().then(function(p){
        if(p!=='granted'){on.disabled=false;return show(null);}
        return reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:b64(KEY)}).then(function(sub){
          return post('/my/push/subscribe',{subscription:sub.toJSON()}).then(function(r){
            on.disabled=false; if(!r.ok){st.textContent='That didn\'t work. Please try again.';return;} show(sub);});
        });
      }).catch(function(){on.disabled=false;st.textContent='That didn\'t work. Please try again.';});
    });
    off.addEventListener('click',function(){
      reg.pushManager.getSubscription().then(function(sub){
        if(!sub) return show(null);
        var ep=sub.endpoint; return sub.unsubscribe().then(function(){return post('/my/push/unsubscribe',{endpoint:ep});}).then(function(){show(null);});
      });
    });
  }).catch(function(){st.textContent='This browser can\'t show notifications.';});
})();</script>"""


def home_card(biz: Dict[str, Any]) -> str:
    """Home's nudge: shown only where it can work and isn't on yet."""
    if not ready() or not church_kinds(biz.get("settings")):
        return ""
    return """
<section class="mp-card" id="np-card" hidden>
  <h2 class="mp-sect" style="margin-top:0">Get notified</h2>
  <p class="mp-muted">Hear when the service goes live and when the church sends news.</p>
  <a class="mp-go" href="/my/notifications">Turn on notifications</a>
  <button class="mp-link" type="button" id="np-card-no">Not now</button>
</section>
<script>(function(){
  var c=document.getElementById('np-card'); if(!c) return;
  var no=false; try{no=localStorage.getItem('np-card-no')==='1';}catch(e){}
  if(no||!('Notification' in window)||!('PushManager' in window)||Notification.permission!=='default') return;
  c.hidden=false;
  document.getElementById('np-card-no').addEventListener('click',function(){
    c.hidden=true; try{localStorage.setItem('np-card-no','1');}catch(e){}
  });
})();</script>"""


def lumen_home_card(biz: Dict[str, Any]) -> str:
    """Home's Turn on notifications, in the new look (the canvas "Posts and
    Alerts", board 1): a row like the desk strip's, shown only on a phone
    that can take notifications and hasn't been asked yet, until Not now."""
    if not ready() or not church_kinds(biz.get("settings")) - set(OWN_PAGE_KINDS):
        return ""
    return """<section class="lm-desk lm-npc" id="lm-npc" aria-labelledby="lm-npc-h" hidden>
<div class="lm-dk"><div class="lm-dkt"><b id="lm-npc-h">Turn on notifications</b>
<p>Hear about church news, messages and prayer on this phone.</p></div>
<a class="lm-dkb" href="/my/notifications">Turn on</a></div>
<button type="button" id="lm-npc-no" style="display:block;min-height:44px;padding:0 16px 6px;border:0;background:none;color:var(--fg2);font:inherit;font-size:14px;cursor:pointer">Not now</button>
</section>
<script>(function(){
  var c=document.getElementById('lm-npc'); if(!c) return;
  var no=false; try{no=localStorage.getItem('np-card-no')==='1';}catch(e){}
  if(no||!('Notification' in window)||!('PushManager' in window)||Notification.permission!=='default') return;
  c.hidden=false;
  document.getElementById('lm-npc-no').addEventListener('click',function(){
    c.hidden=true; try{localStorage.setItem('np-card-no','1');}catch(e){}
  });
})();</script>"""


# ─── staff: an announcement ──────────────────────────────────────────

@router.post("/member-portal/{business_id}/announce")
def announce(business_id: str, body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    """Manager and up. Body: { title, body, url? }. Returns { ok, reached }."""
    import business_access
    business_access.assert_access(business_id, user, "manager")
    body = body or {}
    title = " ".join(str(body.get("title") or "").split())
    text = " ".join(str(body.get("body") or "").split())
    if not title:
        raise HTTPException(400, "Give the note a title.")
    if len(title) > TITLE_MAX or len(text) > BODY_MAX:
        raise HTTPException(400, f"Keep it short: a title up to {TITLE_MAX} characters, "
                                 f"a line up to {BODY_MAX}.")
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{business_id}&select=id,name,type,settings&limit=1")
    if not rows:
        raise HTTPException(404, "business not found")
    biz = rows[0]
    if not ready():
        raise HTTPException(503, "Notifications aren't set up on this server yet.")
    if "announcements" not in church_kinds(biz.get("settings")):
        raise HTTPException(409, "Turn on News from the church in Settings, Member page, first.")
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    recent = sb_clients.sb_get_as_service(
        f"/member_push_sends?business_id=eq.{business_id}&kind=eq.announcements"
        f"&created_at=gte.{quote(since, safe='')}&select=id&limit=10")
    if recent is None:
        raise HTTPException(503, "Couldn't check today's notes. Please try again.")
    import texting_hours
    cap = texting_hours.alerts_per_day(biz)        # the church's own, 3 unless it picked another
    if len(recent) >= cap:
        raise HTTPException(429, f"That's {cap} notes in a day. Try again tomorrow.")
    import uuid
    reached = send(biz, "announcements", title=title, body=text, url=_safe_url(body.get("url")),
                   ref_id=str(uuid.uuid4()), sent_by=str(user.id))
    return {"ok": True, "reached": reached}


# ─── automatic notes ─────────────────────────────────────────────────
# Each runs off the request that caused it (a thread) or on the sweep, and
# says THAT something happened, never what was written: a lock screen is
# not private (a teen's phone, a shared tablet).

def _later(fn, *args, **kwargs) -> None:
    import threading

    def run():
        try:
            fn(*args, **kwargs)
        except Exception:
            logger.warning("member push hook failed", exc_info=True)

    threading.Thread(target=run, daemon=True).start()


def chat_recipients(t: Dict[str, Any], acc: Dict[str, Any], sender_id: str,
                    parts: Optional[List[Dict[str, Any]]], *, ring: bool = False,
                    everyone: bool = False) -> List[str]:
    """Who hears about a new message: the other side of a direct chat, or
    the group's members with messaging on. Never the sender, never someone
    who declined the chat or muted it, and in a group's chat only those who
    chose a note for every message (group_chat_notify), unless it's an
    after-hours alert (`ring`) or the caller wants `everyone` who could."""
    sender_id = str(sender_id)
    state = {str(p.get("contact_id")): p for p in (parts or [])}
    folks = acc.get("people") or {}
    if t.get("kind") == "direct":
        other = acc.get("other") or {}
        ids = [str(other["id"])] if other.get("id") else []
    else:
        ids = [i for i in folks if folks[i].get("enabled")]
    out = []
    for i in ids:
        p = state.get(i) or {}
        if i == sender_id or p.get("muted") or p.get("state") == "declined":
            continue
        if not everyone:
            import group_chat_notify as gcn
            if not gcn.hears_each(t, p, ring):
                continue
        out.append(i)
    return out


def tell_chat(business: Dict[str, Any], t: Dict[str, Any], acc: Dict[str, Any],
              sender_id: str, ring: bool = False, replied_to: Optional[str] = None) -> None:
    """After a delivered message (member_portal_messaging.send). `ring`:
    sent as an after-hours alert. `replied_to`: the message it answers, so
    its writer hears even when they chose replies only."""
    if "messages" not in church_kinds(business.get("settings")):
        return
    _later(_tell_chat, business, t, acc, sender_id, ring, replied_to)


def _tell_chat(business, t, acc, sender_id, ring=False, replied_to=None) -> None:
    import group_chat_notify as gcn
    import member_portal_messaging as mpm
    parts = mpm.participants(business["id"], t["id"])
    who = chat_recipients(t, acc, sender_id, parts, ring=ring)
    title = "New message"
    if t.get("kind") == "leaders":
        import member_portal_messaging as mpm2
        title = f"New message in {mpm2.LEADERS_ROOM}"
    elif t.get("kind") != "direct" and t.get("group_id"):
        g = sb_clients.sb_get_as_service(
            f"/groups?id=eq.{t['group_id']}&business_id=eq.{business['id']}&select=name&limit=1") or []
        if g and g[0].get("name"):
            title = f"New message in {g[0]['name']}"
    # A group's chat lives inside the group (member_portal_groups).
    url = (f"/my/groups/{t['group_id']}/chat" if t.get("kind") == "group" and t.get("group_id")
           else "/my/groups/leaders" if t.get("kind") == "leaders" else f"/my/messages/{t['id']}")
    if who:
        send(business, "messages", title=title, body="Open the app to read it.",
             url=url, contact_ids=who, tag=f"chat-{t['id']}", ring=ring)
    if replied_to and not ring:
        gcn.reply_note(business, t, acc, sender_id, replied_to, parts, title, url)


def tell_prayed(business_id: str, contact_id: Optional[str], request_id: str) -> None:
    """A request was marked prayed (private_care.update_request). Only the
    person who asked hears, and only that it happened."""
    if not contact_id:
        return

    def run():
        rows = sb_clients.sb_get_as_service(
            f"/businesses?id=eq.{business_id}&select=id,name,settings&limit=1") or []
        if rows:
            send(rows[0], "prayer", title="Someone prayed for you",
                 body=f"{rows[0].get('name') or 'Your church'} prayed for your request.",
                 url="/my/prayer", contact_ids=[str(contact_id)], ref_id=f"prayed:{request_id}",
                 tag="prayer")

    _later(run)


# ─── Youth and Kids (member_spaces) ──────────────────────────────────
# Kevin, 2026-10-15. A youth leader's post reaches teens and youth
# leaders. A child checked in, a child picked up (and by whom), and a
# room's weekly lesson reach the child's household adults. The pickup
# code never goes on a lock screen: it's in the app's Kids side, and in
# the text kids_checkin sends.

def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _business(business_id: str) -> Optional[Dict[str, Any]]:
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{_q(business_id)}&select=id,name,settings&limit=1")
    return rows[0] if rows else None


def _names(first_names: List[str]) -> str:
    n = [x for x in first_names if x] or ["Your child"]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + f" and {n[-1]}"


def household_adults(business_id: str, household_ids: Iterable[str]) -> List[str]:
    ids = sorted({str(h) for h in household_ids if h})
    if not ids:
        return []
    rows = sb_clients.sb_get_as_service(
        f"/household_adults?business_id=eq.{_q(business_id)}&household_id=in.({','.join(_q(i) for i in ids)})"
        f"&select=contact_id") or []
    return sorted({str(r["contact_id"]) for r in rows})


def tell_youth_post(business: Dict[str, Any], post_id: str, author: Dict[str, Any]) -> None:
    """After a leader's post to Youth (member_spaces.youth_post)."""
    if "youth" not in church_kinds(business.get("settings")):
        return
    _later(_tell_youth_post, business, post_id, author)


def _tell_youth_post(business, post_id, author) -> None:
    import member_spaces as msp
    biz_id = str(business["id"])
    me = str((author or {}).get("id") or "")
    subs = sb_clients.sb_get_as_service(f"/{_TABLE}?business_id=eq.{_q(biz_id)}&select=contact_id&limit=5000") or []
    ids = sorted({str(s["contact_id"]) for s in subs} - {me})
    if not ids:
        return
    teens: Set[str] = set()
    for i in range(0, len(ids), 150):
        rows = sb_clients.sb_get_as_service(
            f"/contacts?business_id=eq.{_q(biz_id)}&id=in.({','.join(ids[i:i + 150])})&select=id,birthdate") or []
        teens |= {str(r["id"]) for r in rows if msp.is_youth(r)}
    leaders = sb_clients.sb_get_as_service(
        f"/space_leaders?business_id=eq.{_q(biz_id)}&space=eq.youth&select=contact_id") or []
    who = (teens | ({str(l["contact_id"]) for l in leaders} & set(ids))) - {me}
    if not who:
        return
    first = str((author or {}).get("name") or "").split(" ")[0] or "A youth leader"
    send(business, "youth", title="Youth", body=f"New post from {first}. Open the app to see it.",
         url="/my/space?to=youth", contact_ids=sorted(who), ref_id=f"youth-post:{post_id}", tag="youth")


def tell_group_post(business: Dict[str, Any], group: Dict[str, Any], post_id: str,
                    author: Dict[str, Any], title: str = "", ring: bool = False) -> None:
    """After a leader posts to their group's Board (member_portal_groups):
    everyone else in the group. The post's title, never its words."""
    if "groups" not in church_kinds(business.get("settings")):
        return
    _later(_tell_group_post, business, group, post_id, author, title, ring)


def _tell_group_post(business, group, post_id, author, title, ring=False) -> None:
    gid = str(group.get("id") or "")
    me = str((author or {}).get("id") or "")
    rows = sb_clients.sb_get_as_service(
        f"/group_members?group_id=eq.{_q(gid)}&business_id=eq.{_q(business['id'])}&select=contact_id&limit=5000") or []
    who = sorted({str(r["contact_id"]) for r in rows} - {me})
    if not who:
        return
    first = str((author or {}).get("name") or "").split(" ")[0] or "A leader"
    body = f"{first} posted: {title}" if title else f"New post from {first}. Open the group to see it."
    send(business, "groups", title=str(group.get("name") or "Your group"), body=body,
         url=f"/my/groups/{gid}/board", contact_ids=who, ref_id=f"group-post:{post_id}", tag=f"group-{gid}", ring=ring)


def tell_group_prayer(business: Dict[str, Any], group: Dict[str, Any], prayer_id: str, asker: Dict[str, Any]) -> None:
    """A request on a group's prayer wall (group_prayer): everyone else in
    the group. That someone asked, by first name; never the words."""
    if "groups" not in church_kinds(business.get("settings")):
        return
    _later(_tell_group_prayer, business, group, prayer_id, asker)


def _tell_group_prayer(business, group, prayer_id, asker) -> None:
    gid = str(group.get("id") or "")
    me = str((asker or {}).get("id") or "")
    rows = sb_clients.sb_get_as_service(
        f"/group_members?group_id=eq.{_q(gid)}&business_id=eq.{_q(business['id'])}&select=contact_id&limit=5000") or []
    who = sorted({str(r["contact_id"]) for r in rows} - {me})
    if not who:
        return
    first = str((asker or {}).get("name") or "").split(" ")[0] or "Someone"
    send(business, "groups", title=str(group.get("name") or "Your group"), body=f"{first} asked the group to pray",
         url=f"/my/groups/{gid}/prayer", contact_ids=who, ref_id=f"group-prayer:{prayer_id}", tag=f"group-prayer-{gid}")


def tell_group_praying(business: Dict[str, Any], group_id: str, prayer_id: str, asker_id: str) -> None:
    """Someone pressed "I'm praying" on a request: its asker, at most once a
    day for each request."""
    if not asker_id or "prayer" not in church_kinds(business.get("settings")):
        return
    _later(send, business, "prayer", title="Your group is praying with you",
           body="Someone in your group is praying for your request.", url=f"/my/groups/{group_id}/prayer",
           contact_ids=[asker_id], ref_id=f"group-praying:{prayer_id}:{datetime.now(timezone.utc):%Y%m%d}",
           tag=f"group-praying-{prayer_id}")


def tell_join_request(business: Dict[str, Any], group: Dict[str, Any], asker: Dict[str, Any]) -> None:
    """Someone asked to join (member_portal_groups.ask): the group's leaders."""
    if "groups" not in church_kinds(business.get("settings")):
        return
    _later(_tell_join_request, business, group, asker)


def _tell_join_request(business, group, asker) -> None:
    gid = str(group.get("id") or "")
    rows = sb_clients.sb_get_as_service(
        f"/group_members?group_id=eq.{_q(gid)}&business_id=eq.{_q(business['id'])}&role=eq.leader"
        f"&select=contact_id&limit=50") or []
    leaders = sorted({str(r["contact_id"]) for r in rows} - {str((asker or {}).get("id") or "")})
    if not leaders:
        return
    first = str((asker or {}).get("name") or "").split(" ")[0] or "Someone"
    send(business, "groups", title=str(group.get("name") or "Your group"),
         body=f"{first} asked to join. Open the group to say yes.", url=f"/my/groups/{gid}",
         contact_ids=leaders, ref_id=f"group-ask:{gid}:{(asker or {}).get('id')}:{datetime.now(timezone.utc):%Y%m%d}",
         tag=f"group-ask-{gid}")


def tell_join_yes(business: Dict[str, Any], group_id: str, contact_id: str) -> None:
    """A leader said yes: the person who asked."""
    if "groups" not in church_kinds(business.get("settings")):
        return
    _later(_tell_join_yes, business, group_id, contact_id)


def _tell_join_yes(business, group_id, contact_id) -> None:
    rows = sb_clients.sb_get_as_service(
        f"/groups?id=eq.{_q(group_id)}&business_id=eq.{_q(business['id'])}&select=name&limit=1") or []
    name = str((rows[0] if rows else {}).get("name") or "the group")
    send(business, "groups", title=name, body=f"You're in {name}. Open the group to say hello.",
         url=f"/my/groups/{group_id}", contact_ids=[str(contact_id)], ref_id=f"group-yes:{group_id}:{contact_id}",
         tag=f"group-{group_id}")


def tell_kids_in(business_id: str, household_id: str, entry_id: str,
                 kids: List[Dict[str, Any]]) -> None:
    """After children are checked in (kids_checkin.do_checkin, every way:
    team, station, kiosk). kids: [{child_id, first_name, room}]."""
    if not kids:
        return
    _later(_tell_kids_in, business_id, household_id, entry_id, kids)


def _tell_kids_in(business_id, household_id, entry_id, kids) -> None:
    business = _business(business_id)
    if not business or "kids" not in church_kinds(business.get("settings")):
        return
    who = household_adults(business_id, [household_id])
    if not who:
        return
    many = len(kids) > 1
    rooms = sorted({str(k.get("room") or "").strip() for k in kids if str(k.get("room") or "").strip()})
    where = (" and ".join(rooms) + ". ") if rooms else ""
    send(business, "kids", title=f"{_names([k.get('first_name') for k in kids])} {'are' if many else 'is'} checked in",
         body=f"{where}Your pickup code is in the app.", url="/my/space?to=kids", contact_ids=who,
         ref_id=f"kids-in:{entry_id}:{','.join(sorted(str(k['child_id']) for k in kids))}",
         tag=f"kids-{household_id}")


def tell_kids_out(business_id: str, household_id: str, first_names: List[str], released_to: str,
                  checkin_ids: List[str]) -> None:
    """After children are released (kids_checkin.do_release): who took
    them home, so a parent knows at once if it wasn't them."""
    if not checkin_ids:
        return
    _later(_tell_kids_out, business_id, household_id, first_names, released_to, checkin_ids)


def _tell_kids_out(business_id, household_id, first_names, released_to, checkin_ids) -> None:
    business = _business(business_id)
    if not business or "kids" not in church_kinds(business.get("settings")):
        return
    who = household_adults(business_id, [household_id])
    if not who:
        return
    import member_spaces_kids as mk
    mk.set_zone(business)
    at = mk._hm(datetime.now(timezone.utc).isoformat())
    many = len(first_names) > 1
    send(business, "kids", title=f"{_names(first_names)} {'were' if many else 'was'} picked up",
         body=f"By {released_to} at {at}." if released_to else f"At {at}.", url="/my/space?to=kids",
         contact_ids=who, ref_id=f"kids-out:{','.join(sorted(str(i) for i in checkin_ids))}",
         tag=f"kids-{household_id}")


def tell_kids_lesson(business: Dict[str, Any], post_id: str, room: str, title: str) -> None:
    """After a Kids leader posts a lesson (member_spaces_kids.lesson_post):
    the parents of children in that room ('' = every room)."""
    if "kids" not in church_kinds(business.get("settings")):
        return
    _later(_tell_kids_lesson, business, post_id, room, title)


def _tell_kids_lesson(business, post_id, room, title) -> None:
    biz_id = str(business["id"])
    kids = sb_clients.sb_get_as_service(
        f"/children?business_id=eq.{_q(biz_id)}&active=eq.true&select=household_id,room&limit=5000") or []
    want = str(room or "").strip().casefold()
    homes = {str(k["household_id"]) for k in kids
             if not want or str(k.get("room") or "").strip().casefold() == want}
    who = household_adults(biz_id, homes)
    if not who:
        return
    send(business, "kids", title=f"This week in {room}" if room else "This week in Kids",
         body=f"{title}. See what they learned.", url="/my/space?to=kids", contact_ids=who,
         ref_id=f"kids-lesson:{post_id}", tag="kids-lesson")


# ─── the sweep: new sermons, tomorrow's events ───────────────────────

SERMON_WINDOW_HOURS = 36
SERMON_RECENT_DAYS = 14
REMIND_HOURS = range(16, 20)    # the afternoon before, on the church's clock


def sweep_tick() -> Dict[str, int]:
    """Every 15 minutes (kmj_intake_automation, leader-locked)."""
    out = {"sermons": 0, "events": 0, "held": 0}
    if not ready():
        return out
    rows = sb_clients.sb_get_as_service(
        "/businesses?or=(settings->member_portal->notifications->>sermons.eq.true,"
        "settings->member_portal->notifications->>events.eq.true,"
        "settings->member_portal->notifications->>groups.eq.true,"
        "settings->member_portal->notifications->>messages.eq.true)"
        "&select=id,name,settings,owner_id&limit=500") or []
    import sample_church
    rows = sample_church.drop_samples(rows, "id")   # a sample's members are made up (BE-3)
    for biz in rows:
        kinds = church_kinds(biz.get("settings"))
        try:
            if "sermons" in kinds:
                out["sermons"] += _sweep_sermons(biz)
            if "events" in kinds:
                out["events"] += _sweep_events(biz)
            if "groups" in kinds:
                # A group's gathering, at 5 PM (group_gatherings).
                import group_gatherings
                out["gatherings"] = out.get("gatherings", 0) + group_gatherings.reminders(biz)
            if "messages" in kinds:
                # The evening note about a group's chat, at 7 PM (group_chat_notify).
                import group_chat_notify
                out["chat_evening"] = out.get("chat_evening", 0) + group_chat_notify.evening(biz)
        except Exception:
            logger.warning("member push sweep failed for one church", exc_info=True)
    # What waited through quiet hours, after 7 AM at each church.
    try:
        out["held"] = sweep_held()
    except Exception:
        logger.warning("member push morning delivery failed", exc_info=True)
    return out


def _sweep_sermons(biz: Dict[str, Any], now: Optional[datetime] = None) -> int:
    """The newest published sermon, once, if it is new. Only the newest:
    a library imported in one go is not 400 notifications."""
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(hours=SERMON_WINDOW_HOURS)).isoformat()
    rows = sb_clients.sb_get_as_service(
        f"/sermons?business_id=eq.{biz['id']}&published=is.true&created_at=gte.{quote(since, safe='')}"
        f"&select=id,title,speaker,preached_on,created_at&order=created_at.desc&limit=1") or []
    if not rows:
        return 0
    s = rows[0]
    day = str(s.get("preached_on") or "")[:10]
    if day:
        try:
            if (now.date() - datetime.fromisoformat(day).date()).days > SERMON_RECENT_DAYS:
                return 0           # an old message added late, not a new one
        except ValueError:
            pass
    title = " ".join(str(s.get("title") or "A new message").split())
    return send(biz, "sermons", title=f"New: {title}", body=str(s.get("speaker") or ""),
                url=f"/my/sermons/{s['id']}", ref_id=f"sermon:{s['id']}")


def _sweep_events(biz: Dict[str, Any], now: Optional[datetime] = None) -> int:
    """The afternoon before: everyone who said yes to something tomorrow."""
    import business_marketing
    import events_rsvp_router as er
    import member_portal_church as mpc
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(business_marketing.business_tz(biz))
    if local.hour not in REMIND_HOURS:
        return 0
    tomorrow = (local.date() + timedelta(days=1)).isoformat()
    mods = mpc._roster_modules(biz["id"])
    if not mods:
        return 0
    by_mod: Dict[str, List[Dict[str, Any]]] = {}
    entries: Dict[str, Dict[str, Any]] = {}
    for m in mods:
        rows = sb_clients.sb_get_as_service(
            f"/module_entries?module_id=eq.{m['id']}&business_id=eq.{biz['id']}&status=eq.active"
            f"&select=id,module_id,data&order=created_at.desc&limit=200") or []
        by_mod[str(m["id"])] = rows
        entries.update({str(r["id"]): r for r in rows})
    fields = {str(m["id"]): er.resolve_fields(m.get("archetype_params")) for m in mods}
    sent = 0
    for o in er.build_occasions(mods, by_mod, today=local.date(), include=lambda d, f: True):
        if o.get("date") != tomorrow:
            continue
        f = fields.get(str(o.get("module_id")))
        entry = entries.get(str(o.get("entry_id"))) or {}
        signups = er.read_signups(entry.get("data") or {}, f["signups_field"]) if f else []
        ids = [str(x["contact_id"]) for x in signups
               if x.get("contact_id") and (x.get("status") or "yes") == "yes"]
        if ids:
            sent += send(biz, "events", title=f"Tomorrow: {o.get('title') or 'an event'}",
                         body="You said you're coming. See you there.", url="/my/events",
                         contact_ids=ids, ref_id=f"event:{o.get('entry_id')}:{tomorrow}")
    return sent
