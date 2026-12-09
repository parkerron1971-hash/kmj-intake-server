"""
group_add.py — a group's leader adds someone to their group from the member
app (Kevin, 2026-12-09: "we need to allow for group leaders to add people
from the group in the church app").

His answers: a leader can add any adult at church (names only; children and
teens are still added by the office); the person goes straight in, and is
told. The approved show page put it on the Lead tab's My group as a fourth
Quick tile, Add someone, opening a name search.

  GET  /my/lead/groups/<id>/add   the search (member_portal_lead.serve)
  POST /my/lead/groups/add        add one person (member_portal_lead)
  POST /my/groups/added/seen      Got it, on Home's "You're in <group>"
                                  (member_portal_groups)

WHO A LEADER CAN ADD (can_add): someone on the church's records as a member
or a guest (status active, vip or lead; never inactive), 18 or older by a
birthdate on file, never a minor by member_directory's rule (the children
table, a teen linked to a parent, a youth or kids tag), never someone either
of them blocked or the office took out of the directory, and not already in
the group. Someone who took themselves out of the directory can still be
added: that choice is about being found to message. The page shows names only,
never a phone, an email or a photo. Not in a youth group (groups.youth):
there the office adds people.

WHO CAN ADD: a leader of the group (group_members.role = leader: the lead
and co-leaders), in a group that is running. Capacity holds
(member_portal_church.add_member). The owner's preview reads and never
writes. The whole thing is behind Messages, redesigned (MSG_LOOK, decided
per page by member_portal.serve and per POST by the route).

TOLD: a note on their phone (member_push, kind groups) when they have the
app, otherwise an email when they have one; and a card on Home, "You're in
<group>", until they press Got it or CARD_DAYS pass, kept as
contacts.metadata.groups_added ([{g, name, by, at}], the newest CARDS_MAX),
written guarded by updated_at like the directory's own record. No SQL.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import sb_clients

logger = logging.getLogger(__name__)

STATUSES = ("active", "vip", "lead")       # members and guests; never inactive
SHOW_MAX = 2000
KEY = "groups_added"
CARDS_MAX = 5
CARD_DAYS = 14
_ID = re.compile(r"^[0-9a-fA-F-]{36}$")


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _e(s: Any) -> str:
    return escape(str(s or ""), quote=True)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _name(p: Dict[str, Any]) -> str:
    return re.sub(r"\s+", " ", str(p.get("name") or "")).strip() or "Someone"


def kind_of(person: Dict[str, Any]) -> str:
    import member_directory as mdir
    return "Member" if mdir.is_member(person) else "Guest"


def can_add(person: Optional[Dict[str, Any]], flags=(), today: Optional[date] = None) -> bool:
    """A member or guest on the records, a known adult, never a minor, and
    not someone the office took out of the directory."""
    import member_directory as mdir
    person = person or {}
    return (str(person.get("status") or "").strip().lower() in STATUSES and mdir.known_adult(person, today)
            and not mdir.is_minor(person, flags, today) and not mdir.prefs(person)["removed"])


def addable(g: Optional[Dict[str, Any]]) -> bool:
    """A group a leader adds people to from the app: running, not youth."""
    return bool(g) and not g.get("youth")


# ─── reads ───────────────────────────────────────────────────────────

def people(biz: Dict[str, Any], gid: str, me_id: str, *, keep: str = "",
           today: Optional[date] = None) -> Optional[List[Dict[str, Any]]]:
    """Who this leader can add to the group, by name: [{id, name, kind,
    added}]; `keep` (the person just added) stays in the list, marked added.
    None when a read failed."""
    import member_directory as mdir
    b = str(biz["id"])
    rows = sb_clients.sb_get_as_service(
        f"/contacts?business_id=eq.{_q(b)}&status=in.({','.join(STATUSES)})"
        f"&select=id,name,birthdate,status,tags,directory:metadata->directory&order=name.asc&limit={SHOW_MAX}")
    inside = sb_clients.sb_get_as_service(
        f"/group_members?business_id=eq.{_q(b)}&group_id=eq.{_q(gid)}&select=contact_id&limit=10001")
    if not isinstance(rows, list) or not isinstance(inside, list):
        return None
    if len(rows) >= SHOW_MAX:
        print(f"[group add] {b}: {len(rows)} people, the most one read returns; some are left out", flush=True)
    have = {str(r["contact_id"]) for r in inside}
    pool = [r for r in rows if str(r["id"]) != str(me_id) and (str(r["id"]) not in have or str(r["id"]) == keep)]
    flags = mdir.flagged(b, [str(r["id"]) for r in pool]) if pool else set()
    blocked = mdir.blocked_with(b, str(me_id))
    if flags is None or blocked is None:
        return None
    return [{"id": str(r["id"]), "name": _name(r), "kind": kind_of(r), "added": str(r["id"]) in have}
            for r in pool if str(r["id"]) not in blocked and can_add(r, flags, today)]


def view(biz: Dict[str, Any], me: Dict[str, Any], gid: str, keep: str = "") -> Optional[Dict[str, Any]]:
    """{'g', 'people'} for a leader of a group people can be added to; {}
    when they can't add here; None when a read failed."""
    import member_portal_groups as mpg
    b, me_id = str(biz["id"]), str(me["id"])
    g = mpg.group_row(b, gid)
    if g is None:
        return None
    if not addable(g):
        return {}
    lead = mpg._is_leader(b, gid, me_id)
    if lead is None:
        return None
    if not lead:
        return {}
    found = people(biz, gid, me_id, keep=keep if _ID.match(keep or "") else "")
    if found is None:
        return None
    return {"g": g, "people": found}


# ─── the write ───────────────────────────────────────────────────────

def add(biz: Dict[str, Any], me: Dict[str, Any], gid: str, cid: str,
        today: Optional[date] = None) -> Tuple[str, Optional[Dict[str, Any]], str]:
    """(code, group, the person's name). code: added, already_in, or why
    not (not_leader, cant_add, youth, group_full, gone, error)."""
    import member_directory as mdir
    import member_portal_church as mpc
    import member_portal_groups as mpg
    b, me_id = str(biz["id"]), str(me["id"])
    g = mpg.group_row(b, gid)
    if g is None:
        return "error", None, ""
    if not g:
        return "gone", None, ""
    if not addable(g):
        return "youth", g, ""
    lead = mpg._is_leader(b, gid, me_id)
    if lead is None:
        return "error", g, ""
    if not lead:
        return "not_leader", g, ""
    person = mdir.person(b, cid)
    if person is None:
        return "error", g, ""
    if not person or cid == me_id:
        return "cant_add", g, ""
    flags = mdir.flagged(b, [cid])
    blocked = mdir.blocked_with(b, me_id)
    if flags is None or blocked is None:
        return "error", g, ""
    if cid in blocked or not can_add(person, flags, today):
        return "cant_add", g, ""
    inside = mpg._is_member(b, gid, cid)
    if inside is None:
        return "error", g, ""
    if inside:
        return "already_in", g, _name(person)
    ok, code = mpc.add_member(b, {"id": cid}, g)
    if not ok:
        return code, g, ""
    by = mpg.display_name(me, g.get("name_display") or "full") or "A leader"
    if not remember(b, cid, {"g": str(g["id"]), "name": str(g.get("name") or "")[:120], "by": by[:80], "at": _now()}):
        logger.warning("group add: Home's card wasn't kept for %s", cid)
    return "added", g, _name(person)


def remember(business_id: str, contact_id: str, entry: Optional[Dict[str, Any]] = None, drop: str = "") -> bool:
    """Keep (entry) or let go of (drop, a group id) one of Home's "You're in"
    cards on the person's record, guarded by updated_at."""
    import member_directory as mdir
    for _ in range(3):
        row = mdir.person(business_id, contact_id)
        if not row:
            return False
        meta = dict(row.get("metadata") or {}) if isinstance(row.get("metadata"), dict) else {}
        cards = [c for c in (meta.get(KEY) if isinstance(meta.get(KEY), list) else []) if isinstance(c, dict)]
        gone = drop or (entry or {}).get("g") or ""
        cards = [c for c in cards if str(c.get("g") or "") != gone]
        if entry:
            cards = (cards + [entry])[-CARDS_MAX:]
        meta[KEY] = cards
        saved = sb_clients.sb_patch_as_service(
            f"/contacts?id=eq.{_q(contact_id)}&business_id=eq.{_q(business_id)}"
            f"&updated_at=eq.{_q(row.get('updated_at') or '')}", {"metadata": meta})
        if isinstance(saved, list) and saved:
            return True
    return False


async def tell(business: Dict[str, Any], g: Dict[str, Any], cid: str, by: str) -> str:
    """'Tasha Williams added you to Sisters in the City': a note to their
    phone when they have the app, otherwise an email when they have one.
    'phone', 'email' or ''. Never raises."""
    try:
        return await _tell(business, g, cid, by)
    except Exception:
        logger.warning("group add: the note didn't go", exc_info=True)
        return ""


def words(g: Dict[str, Any], by: str) -> str:
    return f"{by} added you to {str(g.get('name') or 'a group').strip()}."


async def _tell(business: Dict[str, Any], g: Dict[str, Any], cid: str, by: str) -> str:
    import academy_join
    import email_layout
    import email_sender
    import group_email
    import member_push
    import sample_church
    b, gid = str(business["id"]), str(g["id"])
    said = words(g, by)
    subs = await asyncio.to_thread(
        sb_clients.sb_get_as_service,
        f"/member_push_subscriptions?business_id=eq.{_q(b)}&contact_id=eq.{_q(cid)}&select=contact_id&limit=1")
    if isinstance(subs, list) and subs:
        await asyncio.to_thread(
            member_push.send, business, "groups", title=str(g.get("name") or "Your group")[:80],
            body=f"{said} You can leave any time from the group’s page.", url=f"/my/groups/{gid}",
            contact_ids=[cid], ref_id=f"group-add:{gid}:{cid}:{_now()[:16]}", tag=f"group-{gid}")
        return "phone"
    if sample_church.skip(business):
        return ""
    found = await asyncio.to_thread(group_email._people, b, [cid]) or []
    p = found[0] if found else {}
    email = str(p.get("email") or "").strip()
    if not email or not academy_join.valid_email(email):
        return ""
    church = str(business.get("name") or "").strip() or "Your church"
    gname = str(g.get("name") or "a group").strip()
    settings = business.get("settings") if isinstance(business.get("settings"), dict) else {}
    app = await asyncio.to_thread(group_email.app_url, b)
    msg = (f"{said}\n\nYou’ll see its posts, gatherings and chat in {church}’s app. "
           f"You can leave the group any time from its page.")
    html = email_layout.render_html(
        msg, business_name=church, brand=email_layout.brand_of(settings), sig=None,
        unsubscribe_url=email_sender._unsubscribe_url(email), preheader=said,
        cta=(("Open the group", f"{app}/my/groups/{gid}") if app else None),
        disclaimer=f"You’re getting this because a leader at {church} added you to {gname}.")
    await email_sender.send_via_resend(
        to_email=email, to_name=p.get("name") or None,
        from_email=os.environ.get("RESEND_FROM_EMAIL") or "noreply@mysolutionist.app",
        from_name=church, subject=f"{church}: {said}"[:150], body=html, reply_to=None, business_id=b,
        idempotency_key=f"group-add-{gid}-{cid}-{_now()[:16]}")
    return "email"


# ─── Home's card ─────────────────────────────────────────────────────

def home_cards(biz: Dict[str, Any], me: Dict[str, Any], now: Optional[datetime] = None) -> str:
    """"You're in <group>", one card per group a leader added them to in the
    last CARD_DAYS that they're still in, until Got it. '' when none (or a
    read fails: a card is never worth an error)."""
    import member_directory as mdir
    b, me_id = str(biz["id"]), str(me["id"])
    row = mdir.person(b, me_id)
    if not row:
        return ""
    meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    cards = [c for c in (meta.get(KEY) if isinstance(meta.get(KEY), list) else []) if isinstance(c, dict)]
    since = (now or datetime.now(timezone.utc)) - timedelta(days=CARD_DAYS)
    fresh = []
    for c in cards:
        try:
            at = datetime.fromisoformat(str(c.get("at") or ""))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        if at >= since and _ID.match(str(c.get("g") or "")):
            fresh.append(c)
    if not fresh:
        return ""
    ids = ",".join(_q(c["g"]) for c in fresh)
    inside = sb_clients.sb_get_as_service(
        f"/group_members?business_id=eq.{_q(b)}&contact_id=eq.{_q(me_id)}&group_id=in.({ids})&select=group_id")
    if not isinstance(inside, list):
        return ""
    still = {str(r["group_id"]) for r in inside}
    out = []
    for c in reversed(fresh):
        gid = str(c["g"])
        if gid not in still:
            continue
        name = str(c.get("name") or "").strip() or "a group"
        by = str(c.get("by") or "").strip() or "A leader"
        hid = f"ga-{_e(gid[:8])}"
        out.append(
            f'<section class="lm-desk mx-dnote" aria-labelledby="{hid}"><div class="lm-dk"><div class="lm-dkt">'
            f'<b id="{hid}">You’re in {_e(name)}</b>'
            f'<p>{_e(by)} added you to the group. You’ll see its posts, gatherings and chat. '
            f'You can leave any time from the group’s page.</p></div></div>'
            f'<div class="mx-dnote-acts"><a class="lm-txtbtn" href="/my/groups/{_e(gid)}">Open</a>'
            f'<form method="post" action="/my/groups/added/seen"><input type="hidden" name="group_id" value="{_e(gid)}">'
            f'<button class="lm-btn sm" type="submit">Got it</button></form></div></section>')
    return "".join(out)


# ─── the page ────────────────────────────────────────────────────────

def page(biz: Dict[str, Any], site, request, me: Dict[str, Any], g: Dict[str, Any],
         found: List[Dict[str, Any]], flash: str = "") -> str:
    """Add someone: a name search over the people this leader can add, each
    with Add (or Added, for the one just added). Its search is New
    message's own script (member_messages_look.NEW_JS: the same ids)."""
    import member_messages_look as mml
    from member_portal import _shell
    church = (biz.get("name") or "").strip() or "your church"
    gid = str(g["id"])
    gname = str(g.get("name") or "").strip() or "your group"
    q = mml.clean_q(request.query_params.get("q"))
    # Opened from the group's own page (member_portal_groups.add_href): Cancel
    # and Back go there, and every search and Add keeps it so.
    from_group = request.query_params.get("from") == "group"
    back = f"/my/groups/{gid}/people" if from_group else f"/my/lead/groups/{gid}"
    keep = '<input type="hidden" name="from" value="group">' if from_group else ""
    clear = f"/my/lead/groups/{gid}/add" + ("?from=group" if from_group else "")
    tab = "connect" if from_group else "lead"
    office = "Only adults with a birthday on file show here; the church office can add anyone else."

    def hit(p: Dict[str, Any]) -> bool:
        return not q or q.lower() in p["name"].lower()

    def row(p: Dict[str, Any]) -> str:
        if p["added"]:
            tail = f'<span class="mx-added">{mml.ic("check", 16)}Added</span>'
        else:
            tail = (f'<form method="post" action="/my/lead/groups/add"><input type="hidden" name="group_id" value="{_e(gid)}">'
                    f'<input type="hidden" name="contact_id" value="{_e(p["id"])}"><input type="hidden" name="q" value="{_e(q)}">{keep}'
                    f'<button class="mx-addb" type="submit" aria-label="Add {_e(p["name"])}">Add</button></form>')
        return (f'<li data-name="{_e(p["name"].lower())}"{"" if hit(p) else " hidden"}><div class="mx-prow mx-arow">'
                f'{mml.face(p["id"], p["name"], "", "sm")}<span><b class="mx-nm" data-n="{_e(p["name"])}">'
                f'{mml.marked(p["name"], q)}</b><small>{_e(p["kind"])}</small></span>{tail}</div></li>')
    body = [flash, f'<div class="mx-new{" is-q" if q else ""}" id="mx-new"><div class="mx-grab" aria-hidden="true"></div>',
            f'<header class="mx-sbar"><a class="mx-cancel" href="{_e(back)}">Cancel</a>'
            f'<h1 id="mx-add-h">Add someone</h1><span></span></header>',
            f'<p class="mx-to-g">To <b>{_e(gname)}</b></p>',
            '<div class="mx-to">'
            f'<form role="search" method="get" action="/my/lead/groups/{_e(gid)}/add"><label class="mx-find">{mml.ic("search", 18)}'
            f'<span class="mp-sr">Search people at {_e(church)}</span><input type="search" name="q" id="mx-pq" value="{_e(q)}" '
            f'placeholder="Search by name" autocomplete="off" enterkeyhint="search">{keep}'
            f'<a class="mx-clear" href="{_e(clear)}" aria-label="Clear the search"{"" if q else " hidden"}>'
            f'{mml.ic("x", 14)}</a></label></form>'
            f'<p class="mx-safe">{mml.ic("lock", 14)}<span>Only names show here. The person you add is told, and can '
            f'leave any time. Children and teens are added by the church office.</span></p></div>']
    if not found:
        body.append(f'<div class="mx-none"><p>No one to add right now. {_e(office)}</p>'
                    f'<a class="lm-btn sm" href="{_e(back)}">Back to {_e(gname)}</a></div></div>')
        return _shell(biz, site, "Add someone", "".join(body), tab=tab, who=me, bar=False, back=(back, gname))
    groups: List[Tuple[str, List[str], int]] = []
    for p in found:
        L = mml._letter(p["name"])
        if not groups or groups[-1][0] != L:
            groups.append((L, [], 0))
        groups[-1][1].append(row(p))
        if hit(p):
            groups[-1] = (L, groups[-1][1], groups[-1][2] + 1)
    body.append(f'<div class="mx-browse"><h2 class="mx-sh">People at {_e(church)}</h2></div>')
    body.append('<h2 class="mx-sh mx-qonly">People</h2>')
    body.append('<ul class="mx-az-list" id="mx-people" role="list">' + "".join(
        f'<li class="mx-lgrp" data-letter="{L}"{"" if n else " hidden"}><p class="mx-letter" id="mx-l-{L}">{L}</p>'
        f'<ul class="mx-plist" role="list">{"".join(items)}</ul></li>' for L, items, n in groups) + '</ul>')
    shown = sum(n for _, _, n in groups)
    body.append(f'<p class="mx-empty" id="mx-pempty"{"" if not shown else " hidden"}>No one by that name. {_e(office)}</p>')
    if len(groups) > 3:
        body.append('<nav class="mx-az" aria-label="Jump to a letter">' + "".join(
            f'<a href="#mx-l-{L}">{L}</a>' for L, _, _ in groups) + '</nav>')
    body.append('</div>')
    return _shell(biz, site, "Add someone", "".join(body), tab=tab, who=me, bar=False, back=(back, gname),
                  script=mml.NEW_JS)
