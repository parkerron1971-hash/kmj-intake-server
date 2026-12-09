"""
member_messages_look.py — Messages, redesigned (Kevin, 2026-12-09).

Kevin: "make the message area look top tier. keep the message someone and
have it be a search for chats that they already have and have the circle
plus icon use to start new converations at the bottom right ... the
directory shouldn't be seen like this ... only when someone is wanting to
start a conversation." Round two of the show page; "love the upgrades",
and yes to the directory page (and its phone, email and household choices)
going away.

THE INBOX (/my/messages)
  · Search your chats: the chats you already have, by name, as you type
    (?q= without the script). Its last line looks for that name among
    people at church instead (New message, the name already typed).
  · All · People · Groups · Requests (?show=): a person who wrote to you
    from outside your groups waits under Requests, and a strip says so.
  · The church's conversation pinned as its own card (church threads).
  · People as round faces (their photo by member_photos' rule, else their
    initials in one of five steady tints); a group as its Connect cover
    (member_connect_look.crest: its kind's colour, pattern and initial).
    Something new is bold, its time in the church's colour, with a count;
    a muted chat shows the bell-off.
  · The round + at the bottom right starts a conversation.

NEW MESSAGE (/my/messages/new): where the church directory lives now.
  Search people, the people from your groups as faces across the top, then
  everyone A to Z with a letter rail. Everyone = the church's directory
  (member_directory.findable: listed unless they took themselves out,
  adults with a birthdate, members, never a child, a teen or a guest, and
  only someone who can message), plus the people the messaging rules let
  you write to already (member_portal_messaging.startable: your groups,
  your family). Tapping a person opens /my/messages/to/<id>: the same
  rules as ever (outside your groups, a request first). The directory page
  (/my/directory) and its row on Connect go away; an old link opens this.

THE CONVERSATION (/my/messages/<thread>, a private chat)
  Their face, name and the group you share in the bar, with a menu (the
  ⋯: Mute, Block; a plain :target sheet, no script needed). Messages in a
  run from one person hug together (member_portal_groups._runs), a line
  for each day (member_lumen_people.days_script). Press and hold (or tap) a
  message: Love, Praying, Amen, Reply and Report, the group chat's own
  forms (member_portal_groups._chat_item's), so Report no longer sits under
  every message. Replies quote what they answer (msg_messages.reply_to).

THE SWITCH. MSG_LOOK = off | preview | owner | on, on when unset or blank
(every church since 2026-12-09, Kevin: "turn new message on for everyone";
preview, the platform owner alone at Love City, earlier that day). preview,
owner or off rolls it back, set on both services:
  preview .. only the platform owner, at a church they own: their "Preview
             as a member" session or their own member sign-in there
             (member_lumen's own rule, as member_connect_look).
  owner .... every member at the platform owner's own church.
  on ....... every church.
Only in the new look (member_lumen.page()). Decided once per page
(decide, from member_portal.serve). A message sent from the redesigned
chat carries look=mx, so its bubble comes back drawn the same way.

CSS joins /my/lumen.<hash>.css (member_lumen_ui.templates), every rule
under .lm and this file's mx- classes, tokens only: Light, Dark and Same as
my phone all draw it. Movement only with reduced motion off.
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import re
from html import escape
from string import Template
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, urlencode

logger = logging.getLogger(__name__)

MODES = ("off", "preview", "owner", "on")
CURRENT: contextvars.ContextVar[bool] = contextvars.ContextVar("member_messages_look", default=False)

QUERY_MAX = 60
SHOWS = ("all", "people", "groups", "requests")
RAIL_MAX = 12            # faces across the top of New message
NEW_MAX = 2000           # people New message draws (member_directory.LIST_MAX reads)
TINTS = ("teal", "violet", "gold", "coral", "acc")


# ─── the switch ──────────────────────────────────────────────────────

def mode() -> str:
    m = (os.environ.get("MSG_LOOK") or "on").strip().lower() or "on"
    return m if m in MODES else "off"


def everyone_at(biz: Optional[Dict[str, Any]]) -> bool:
    """Whether every member at this church has Messages, redesigned (on, or
    owner at the platform owner's own church, with the new look there too),
    so its directory lists them unless they said no: the office's view of
    the directory (member_directory.office_view) says so. preview is the
    platform owner's alone, so the church's members aren't listed by it."""
    import member_lumen as ml
    bid = (biz or {}).get("id")
    m, look = mode(), ml.mode()
    if not bid or m not in ("owner", "on") or look not in ("owner", "on"):
        return False
    if m == "on" and look == "on":
        return True
    return ml._platform_church(bid)


def visible(ctx: Optional[Dict[str, Any]]) -> bool:
    """ctx = {"business": the church's row, "session": the member session}."""
    import member_lumen as ml
    m = mode()
    if m == "off":
        return False
    if m == "on":
        return True
    biz = dict((ctx or {}).get("business") or {})
    session = (ctx or {}).get("session")
    if not biz.get("id"):
        return False
    if m == "owner":
        return ml._platform_church(biz["id"])
    if not session or session.get("unavailable") or not session.get("me"):
        return False
    if session.get("preview") or ml.is_platform_owner(session):
        return ml._platform_church(biz["id"])
    return False


def _needs_lookup(ctx: Optional[Dict[str, Any]]) -> bool:
    import member_lumen as ml
    m = mode()
    if m in ("off", "on"):
        return False
    if m == "owner":
        return True
    session = (ctx or {}).get("session")
    return bool(session and (session.get("preview") or ml.is_platform_owner(session)))


async def decide(ctx: Optional[Dict[str, Any]]) -> bool:
    """visible(), kept for the page being drawn (here())."""
    yes = (await asyncio.to_thread(visible, ctx)) if _needs_lookup(ctx) else visible(ctx)
    CURRENT.set(bool(yes))
    return bool(yes)


def here() -> bool:
    """The page being drawn wears the redesign: the switch said yes for this
    page, and the page wears the new look (member_lumen.page)."""
    import member_lumen as ml
    return bool(CURRENT.get()) and ml.page()


# ─── small pieces ────────────────────────────────────────────────────

def _e(s: Any) -> str:
    return escape(str(s if s is not None else ""), quote=True)


# Lucide's shapes, drawn here so the pages need nothing more.
_PATHS = {
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "user-plus": ('<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>'
                  '<path d="M19 8v6"/><path d="M22 11h-6"/>'),
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "chev": '<path d="m9 18 6-6-6-6"/>',
    "bell-off": ('<path d="M8.7 3A6 6 0 0 1 18 8a21.3 21.3 0 0 0 .6 5"/><path d="M17 17H3s3-2 3-9a4.67 4.67 0 0 1 .3-1.7"/>'
                 '<path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/><path d="m2 2 20 20"/>'),
    "bell": ('<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>'),
    "more": '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "ban": '<circle cx="12" cy="12" r="10"/><path d="m4.9 4.9 14.2 14.2"/>',
    "flag": '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><path d="M4 22v-7"/>',
    "reply": '<path d="M9 17 4 12l5-5"/><path d="M20 18v-2a4 4 0 0 0-4-4H4"/>',
    "heart": ('<path d="M19 14c1.5-1.5 3-3.2 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.8 0-3 .5-4.5 2-1.5-1.5-2.7-2-4.5-2A5.5 '
              '5.5 0 0 0 2 8.5c0 2.3 1.5 4 3 5.5l7 7Z"/>'),
    "pray": ('<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/><path d="M15.8 9.2a2.5 2.5 0 0 0-3.5 0l-.3.4-.35-.3a2.42 2.42 '
             '0 1 0-3.2 3.6l3.6 3.5 3.6-3.5c1.2-1.2 1.1-2.7.2-3.7"/>'),
    "church": ('<path d="M10 9h4"/><path d="M12 7v5"/><path d="M14 22v-4a2 2 0 0 0-4 0v4"/>'
               '<path d="M18 22V5.6a1 1 0 0 0-.5-.9L12 2 6.5 4.7a1 1 0 0 0-.5.9V22"/>'
               '<path d="m18 7 3.6 2a1 1 0 0 1 .4.8V20a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9.8a1 1 0 0 1 .4-.8L6 7"/>'),
}


def ic(name: str, size: int = 20, sw: float = 2) -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
            f'focusable="false">{_PATHS[name]}</svg>')


def tint(key: Any) -> str:
    """One of five steady tints for a person, the same every time."""
    s = str(key or "")
    return TINTS[sum(map(ord, s)) % len(TINTS)] if s else "acc"


def face(key: Any, name: Any, photo: str = "", cls: str = "") -> str:
    """A person: their photo when the page may show it, else their initials
    in their tint. Decorative: the row around it carries the name."""
    import member_lumen_people as lp
    inner = f'<img src="{_e(photo)}" alt="" loading="lazy">' if photo else _e(lp._initials(name))
    return (f'<span class="mx-face t-{tint(key)}{" has-img" if photo else ""}{" " + cls if cls else ""}" '
            f'aria-hidden="true">{inner}</span>')


def crest(biz: Dict[str, Any], g: Dict[str, Any]) -> str:
    """A group's cover, as Connect draws it (member_connect_look.crest)."""
    import member_connect_look as mcx
    return mcx.crest(biz, {"id": g.get("id") or "", "name": g.get("name") or "Group", "kind": g.get("kind") or ""},
                     [], set(), cls="mx-cr")


def clean_q(raw: Any) -> str:
    return re.sub(r"\s+", " ", str(raw or "")).strip()[:QUERY_MAX]


def marked(name: str, q: str) -> str:
    """The name, escaped, with the first match of `q` marked."""
    if not q:
        return _e(name)
    i = name.lower().find(q.lower())
    if i < 0:
        return _e(name)
    return f'{_e(name[:i])}<mark class="mx-hl">{_e(name[i:i + len(q)])}</mark>{_e(name[i + len(q):])}'


def _first(name: Any) -> str:
    import member_portal_messaging as mpm
    return mpm.first_and_initial(name)


# ─── the inbox ───────────────────────────────────────────────────────

def _kind_of(entry: Dict[str, Any]) -> str:
    k = entry.get("kind")
    return "people" if k == "direct" else "requests" if k == "request" else "church" if k == "church" else "groups"


def _row(biz: Dict[str, Any], e: Dict[str, Any], q: str, hide: bool) -> str:
    kind = e.get("kind")
    if kind in ("group", "leaders"):
        av = crest(biz, e.get("group") or {"id": e.get("id"), "name": e.get("title")})
    else:
        av = face(e.get("person_id") or e.get("id"), e.get("title"), e.get("photo") or "")
    n = int(e.get("unread") or 0)
    line = str(e.get("line") or "")
    you = '<em>You:</em> ' if e.get("mine") and line else ""
    tail = (f'<span class="mx-n" aria-label="{n} new">{n if n < 100 else "99+"}</span>' if n else "")
    tail += (f'<span class="mx-mute" title="Muted">{ic("bell-off", 15)}<span class="mp-sr">Muted</span></span>'
             if e.get("muted") else "")
    when = f'<time>{_e(e.get("when"))}</time>' if e.get("when") else ""
    title = str(e.get("title") or "")
    return (f'<li data-kind="{_kind_of(e)}" data-name="{_e(title.lower())}"{" hidden" if hide else ""}>'
            f'<a class="mx-row{" is-new" if n else ""}" href="{_e(e.get("href"))}">{av}<span class="mx-t">'
            f'<span class="mx-top"><b class="mx-nm" data-n="{_e(title)}">{marked(title, q)}</b>{when}</span>'
            f'<span class="mx-bot"><span class="mx-pv">{you}{_e(line)}</span>{tail}</span></span></a></li>')


def _shown(kind: str, show: str, q: str, title: str) -> bool:
    if q:
        return q.lower() in title.lower()
    if show == "all":
        return kind not in ("requests",)
    return kind == show


def inbox_page(biz: Dict[str, Any], site, request, me: Dict[str, Any], *, church: Optional[Dict[str, Any]],
               entries: List[Dict[str, Any]], requests: List[Dict[str, Any]], gate: Optional[str] = None,
               family: Optional[List[Dict[str, Any]]] = None) -> str:
    """Messages, redesigned. `church` = the pinned church conversation
    {href, title, line, when, unread, logo} (church threads) or None;
    `entries` = the chats newest first, each {kind: group|leaders|direct,
    id, href, title, line, when, unread, mine, muted, photo, person_id,
    group}; `requests` = chat requests ({id, title, photo, person_id});
    `gate` = why chats aren't open to this member (member_portal_threads
    .GATE_WORDS), when they aren't; `family` = their linked teens."""
    import member_portal_church as mpc
    import member_portal_threads as mpt
    from member_portal import _shell
    q = clean_q(request.query_params.get("q"))
    show = str(request.query_params.get("show") or "all")
    show = show if show in SHOWS else "all"
    can_start = gate is None
    reqs = [{"kind": "request", "id": r["id"], "href": f"/my/messages/{r['id']}", "title": r.get("title") or "Someone",
             "line": "Wants to message you", "photo": r.get("photo") or "", "person_id": r.get("person_id") or r["id"]}
            for r in (requests or [])]
    body = ['<div class="mx' + (" is-q" if q else "") + '" id="mx-inbox">',
            '<header class="mx-head"><h1 class="lm-disp"><em>Messages</em></h1></header>',
            mpc._flash(request)]
    if gate and gate != "off":
        words = mpt.GATE_WORDS.get(gate, "Chats aren't open to you right now.")
        go = ('<a class="lm-btn sm" href="/my/messages?join=1">Read the guidelines</a>' if gate == "guidelines" else "")
        body.append(f'<div class="mx-gate"><p>{_e(words)}</p>{go}</div>')
    body.append(f'<form class="mx-findf" role="search" method="get" action="/my/messages">'
                f'<label class="mx-find">{ic("search", 18)}<span class="mp-sr">Search your chats</span>'
                f'<input type="search" name="q" id="mx-q" value="{_e(q)}" placeholder="Search your chats" '
                f'autocomplete="off" enterkeyhint="search">'
                f'<a class="mx-clear" href="/my/messages" aria-label="Clear the search"{"" if q else " hidden"}>{ic("x", 14)}</a>'
                f'</label></form>')
    counts = {"requests": len(reqs)}
    chips = []
    for key, label in (("all", "All"), ("people", "People"), ("groups", "Groups"), ("requests", "Requests")):
        if key == "requests" and not reqs:
            continue
        n = f' <i>{counts["requests"]}</i>' if key == "requests" else ""
        href = "/my/messages" + ("" if key == "all" else f"?show={key}")
        chips.append(f'<a class="mx-chip" href="{href}" data-show="{key}"'
                     f'{" aria-current=\"true\"" if key == show else ""}>{label}{n}</a>')
    body.append(f'<nav class="mx-chips" aria-label="Show">{"".join(chips)}</nav>')
    if reqs and show == "all":
        names = [r["title"] for r in reqs]
        who = (names[0] if len(names) == 1 else f"{names[0]} and {names[1]}" if len(names) == 2
               else f"{names[0]}, {names[1]} and {len(names) - 2} more")
        said = "1 person wants to message you" if len(reqs) == 1 else f"{len(reqs)} people want to message you"
        stack = "".join(face(r["person_id"], r["title"], r["photo"]) for r in reqs[:2])
        body.append(f'<a class="mx-req" href="/my/messages?show=requests" data-show="requests">'
                    f'<span class="mx-stack">{stack}</span><b>{_e(said)}<small>{_e(who)}</small></b>{ic("chev", 18)}</a>')
    rows: List[Tuple[str, bool]] = []
    if church:
        n = int(church.get("unread") or 0)
        mark = (f'<span class="mx-mark has-img" aria-hidden="true"><img src="{_e(church["logo"])}" alt=""></span>'
                if church.get("logo") else f'<span class="mx-mark" aria-hidden="true">{ic("church", 24)}</span>')
        title = str(church.get("title") or "Your church")
        hide = not _shown("church", show if show == "all" else "church-off", q, title)
        rows.append((f'<li class="mx-pinli" data-kind="church" data-name="{_e(title.lower())}"{" hidden" if hide else ""}>'
                    f'<a class="mx-pin{" is-new" if n else ""}" href="{_e(church.get("href"))}">{mark}<span class="mx-t">'
                    f'<span class="mx-top"><b class="mx-nm" data-n="{_e(title)}">{marked(title, q)}</b>'
                    + (f'<time>{_e(church.get("when"))}</time>' if church.get("when") else "")
                    + f'</span><span class="mx-bot"><span class="mx-pv">{_e(church.get("line") or "")}</span>'
                    + (f'<span class="mx-n" aria-label="{n} new">{n}</span>' if n else "")
                    + '</span></span></a></li>', not hide))
    for e in list(entries) + reqs:
        title = str(e.get("title") or "")
        hide = not _shown(_kind_of(e), show, q, title)
        rows.append((_row(biz, e, q, hide), not hide))
    body.append('<p class="mx-sh mx-qonly">Chats</p>')
    body.append(f'<ul class="mx-list" id="mx-list" role="list">{"".join(h for h, _ in rows)}</ul>')
    any_shown = any(yes for _, yes in rows)
    empty_words = ("No chats yet. Tap + to start one." if can_start else "No chats yet.") if not rows else (
        "No chats match." if q else "Nothing here yet.")
    body.append(f'<p class="mx-empty" id="mx-empty"{"" if not any_shown else " hidden"}>{_e(empty_words)}</p>')
    if can_start:
        href = "/my/messages/new" + (f"?{urlencode({'q': q})}" if q else "")
        body.append(f'<a class="mx-bridge mx-qonly" id="mx-bridge" href="{_e(href)}"><span class="mx-ic">{ic("search", 20)}</span>'
                    f'<span>Find “<span id="mx-bq">{_e(q)}</span>” among people at church</span></a>')
    if family:
        import member_photos as ph
        body.append('<h2 class="mx-sh">Your teens</h2><ul class="mx-list" role="list">' + "".join(
            f'<li><a class="mx-row" href="/my/messages/family/{_e(t["id"])}">{face(t["id"], t.get("name"), ph.src(t))}'
            f'<span class="mx-t"><span class="mx-top"><b>{_e(t.get("name"))}</b></span>'
            f'<span class="mx-bot"><span class="mx-pv">Read their chats</span></span></span></a></li>'
            for t in family) + '</ul>')
    body.append("</div>")
    if can_start:
        body.append(f'<a class="mx-fab" href="/my/messages/new" aria-label="New message">{ic("plus", 28, 2.2)}</a>')
    return _shell(biz, site, "Messages", "".join(body), tab="messages", who=me, script=INBOX_JS)


INBOX_JS = """<script>(function(){var d=document,box=d.getElementById('mx-inbox'),q=d.getElementById('mx-q'),
list=d.getElementById('mx-list');if(!box||!q||!list)return;
var empty=d.getElementById('mx-empty'),bq=d.getElementById('mx-bq'),br=d.getElementById('mx-bridge'),
clr=box.querySelector('.mx-clear'),show=(new URLSearchParams(location.search)).get('show')||'all';
function esc(s){return s.replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function paint(){var v=q.value.replace(/\\s+/g,' ').trim(),lv=v.toLowerCase(),n=0;
  box.classList.toggle('is-q',!!v);if(clr)clr.hidden=!v;
  [].forEach.call(list.children,function(li){var k=li.getAttribute('data-kind'),nm=li.getAttribute('data-name')||'',
    ok=v?nm.indexOf(lv)>=0:(show==='all'?k!=='requests':k===show);li.hidden=!ok;if(ok)n++;
    var b=li.querySelector('.mx-nm');if(b){var t=b.getAttribute('data-n')||'',i=v?t.toLowerCase().indexOf(lv):-1;
      b.innerHTML=i<0?esc(t):esc(t.slice(0,i))+'<mark class="mx-hl">'+esc(t.slice(i,i+v.length))+'</mark>'+esc(t.slice(i+v.length));}});
  if(empty){empty.hidden=n>0;if(!n)empty.textContent=v?'No chats match.':(list.children.length?'Nothing here yet.':empty.textContent);}
  if(bq)bq.textContent=v;if(br)br.href='/my/messages/new'+(v?'?q='+encodeURIComponent(v):'');}
q.addEventListener('input',paint);
box.addEventListener('click',function(e){var a=e.target.closest('[data-show]');if(!a)return;e.preventDefault();
  show=a.getAttribute('data-show');q.value='';
  [].forEach.call(box.querySelectorAll('.mx-chip'),function(c){if(c.getAttribute('data-show')===show)c.setAttribute('aria-current','true');
    else c.removeAttribute('aria-current');});
  var r=box.querySelector('.mx-req');if(r)r.hidden=show!=='all';
  if(history.replaceState)history.replaceState(null,'',location.pathname+(show==='all'?'':'?show='+show));paint();});
if(clr)clr.addEventListener('click',function(e){e.preventDefault();q.value='';paint();q.focus();
  if(history.replaceState)history.replaceState(null,'',location.pathname);});
})();</script>"""


def entries_from_rows(rows: List[Dict[str, Any]], zone=None, groups: Optional[Dict[str, Dict[str, Any]]] = None
                      ) -> List[Dict[str, Any]]:
    """The inbox's rows (member_portal_messaging.inbox_rows) as entries,
    for a church without church threads."""
    import member_portal_messaging as mpm
    import member_portal_threads as mpt
    out = []
    for r in rows:
        kind = r.get("kind")
        at = mpt._at(r.get("at"), zone) if r.get("at") and zone is not None else None
        when = mpt.when_short(at.isoformat(), zone) if at else ""
        if kind == "group":
            gid = str(r.get("group_id") or "")
            g = (groups or {}).get(gid.lower()) or {"id": gid, "name": r.get("title"), "kind": r.get("group_kind") or ""}
            href = f"/my/groups/{gid}/chat"
        elif kind == "leaders":
            g = {"id": "leaders", "name": mpm.LEADERS_ROOM}
            href = "/my/groups/leaders"
        else:
            g = None
            href = f"/my/messages/{r['id']}"
        out.append({"kind": kind, "id": r["id"], "href": href, "title": r.get("title") or "", "group": g,
                    "line": r.get("preview") or "", "when": when, "unread": int(r.get("unread") or 0),
                    "mine": bool(r.get("mine")), "muted": bool(r.get("muted")), "photo": r.get("photo") or "",
                    "person_id": r.get("other_id") or r["id"]})
    return out


# ─── New message: the directory ──────────────────────────────────────

def _letter(name: str) -> str:
    c = (name.strip()[:1] or "#").upper()
    return c if "A" <= c <= "Z" else "#"


def new_page(biz: Dict[str, Any], site, request, me: Dict[str, Any], *, near: List[Dict[str, Any]],
             everyone: Optional[List[Dict[str, Any]]]) -> str:
    """New message. `near` = the people the rules let this member write to
    already (member_portal_messaging.startable: {id, name, why, photo});
    `everyone` = the church's directory for them (member_directory.findable's
    people: {id, name, photo}), or None when they don't see it (the church
    has it off, or they're a teen, a guest or taken out)."""
    from member_portal import _shell
    church = (biz.get("name") or "").strip() or "your church"
    q = clean_q(request.query_params.get("q"))
    why = {str(p["id"]): str(p.get("why") or "") for p in near}
    people: Dict[str, Dict[str, Any]] = {}
    for p in list(everyone or []) + list(near):
        pid = str(p["id"])
        if pid not in people:
            people[pid] = {"id": pid, "name": re.sub(r"\s+", " ", str(p.get("name") or "")).strip() or "A member",
                           "photo": p.get("photo") or "", "why": why.get(pid, "")}
        elif not people[pid]["photo"] and p.get("photo"):
            people[pid]["photo"] = p["photo"]
    ordered = sorted(people.values(), key=lambda p: p["name"].lower())[:NEW_MAX]
    search_label = f"Search people at {church}" if everyone is not None else "Search people in your groups"

    def hit(p: Dict[str, Any]) -> bool:
        return not q or q.lower() in p["name"].lower()

    def prow(p: Dict[str, Any]) -> str:
        small = f'<small>{_e(p["why"])}</small>' if p["why"] else ""
        return (f'<li data-name="{_e(p["name"].lower())}"{"" if hit(p) else " hidden"}><a class="mx-prow" href="/my/messages/to/{_e(p["id"])}">'
                f'{face(p["id"], p["name"], p["photo"], "sm")}<span><b class="mx-nm" data-n="{_e(p["name"])}">'
                f'{marked(p["name"], q)}</b>{small}</span></a></li>')
    body = [f'<div class="mx-new{" is-q" if q else ""}" id="mx-new"><div class="mx-grab" aria-hidden="true"></div>',
            '<header class="mx-sbar"><a class="mx-cancel" href="/my/messages">Cancel</a>'
            '<h1 id="mx-new-h">New message</h1><span></span></header>',
            '<div class="mx-to">'
            f'<form role="search" method="get" action="/my/messages/new"><label class="mx-find">{ic("search", 18)}'
            f'<span class="mp-sr">{_e(search_label)}</span><input type="search" name="q" id="mx-pq" value="{_e(q)}" '
            f'placeholder="Search people" autocomplete="off" enterkeyhint="search">'
            f'<a class="mx-clear" href="/my/messages/new" aria-label="Clear the search"{"" if q else " hidden"}>{ic("x", 14)}</a>'
            f'</label></form>'
            + (f'<p class="mx-safe">{ic("lock", 14)}<span>People outside your groups get a request first.</span></p>'
               if everyone is not None else "")
            + '</div>']
    if not ordered:
        body.append('<div class="mx-none"><p>No one to message yet. Join a group, and its people show here.</p>'
                    '<a class="lm-btn sm" href="/my/groups">Find a group</a></div></div>')
        return _shell(biz, site, "New message", "".join(body), tab="messages", who=me, bar=False,
                      back=("/my/messages", "Messages"))
    rail = [p for p in near if p.get("why")][:RAIL_MAX]
    body.append('<div class="mx-browse">')
    if rail:
        body.append('<h2 class="mx-sh">From your groups</h2><div class="mx-rail">' + "".join(
            f'<a href="/my/messages/to/{_e(p["id"])}">{face(p["id"], p.get("name"), p.get("photo") or "", "lg")}'
            f'<span>{_e(str(p.get("name") or "").split(" ")[0])}</span></a>' for p in rail) + '</div>')
    body.append(f'<h2 class="mx-sh">{_e("Everyone at " + church if everyone is not None else "People in your groups")}</h2>')
    body.append('</div>')
    groups: List[Tuple[str, List[str], int]] = []
    for p in ordered:
        L = _letter(p["name"])
        if not groups or groups[-1][0] != L:
            groups.append((L, [], 0))
        groups[-1][1].append(prow(p))
        if hit(p):
            groups[-1] = (L, groups[-1][1], groups[-1][2] + 1)
    lists = []
    for L, items, n in groups:
        lists.append(f'<li class="mx-lgrp" data-letter="{L}"{"" if n else " hidden"}><p class="mx-letter" id="mx-l-{L}">{L}</p>'
                     f'<ul class="mx-plist" role="list">{"".join(items)}</ul></li>')
    body.append('<h2 class="mx-sh mx-qonly">People</h2>')
    body.append(f'<ul class="mx-az-list" id="mx-people" role="list">{"".join(lists)}</ul>')
    found = sum(n for _, _, n in groups)
    body.append(f'<p class="mx-empty" id="mx-pempty"{"" if not found else " hidden"}>No one by that name. Someone who took themselves out '
                'of the directory doesn’t show here.</p>')
    if len(groups) > 3:
        body.append('<nav class="mx-az" aria-label="Jump to a letter">' + "".join(
            f'<a href="#mx-l-{L}">{L}</a>' for L, _, _ in groups) + '</nav>')
    body.append('</div>')
    script = NEW_JS
    return _shell(biz, site, "New message", "".join(body), tab="messages", who=me, bar=False,
                  back=("/my/messages", "Messages"), script=script)


NEW_JS = """<script>(function(){var d=document,box=d.getElementById('mx-new'),q=d.getElementById('mx-pq'),
list=d.getElementById('mx-people');if(!box||!q||!list)return;var empty=d.getElementById('mx-pempty'),clr=box.querySelector('.mx-clear');
function esc(s){return s.replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function paint(){var v=q.value.replace(/\\s+/g,' ').trim(),lv=v.toLowerCase(),n=0;box.classList.toggle('is-q',!!v);if(clr)clr.hidden=!v;
  [].forEach.call(list.children,function(g){var m=0;[].forEach.call(g.querySelectorAll('li[data-name]'),function(li){
    var ok=!v||li.getAttribute('data-name').indexOf(lv)>=0;li.hidden=!ok;if(ok)m++;
    var b=li.querySelector('.mx-nm'),t=b.getAttribute('data-n')||'',i=v?t.toLowerCase().indexOf(lv):-1;
    b.innerHTML=i<0?esc(t):esc(t.slice(0,i))+'<mark class="mx-hl">'+esc(t.slice(i,i+v.length))+'</mark>'+esc(t.slice(i+v.length));});
    g.hidden=!m;n+=m;});
  if(empty)empty.hidden=n>0;}
q.addEventListener('input',paint);
q.closest('form').addEventListener('submit',function(e){e.preventDefault();q.blur();});
if(clr)clr.addEventListener('click',function(e){e.preventDefault();q.value='';paint();q.focus();
  if(history.replaceState)history.replaceState(null,'',location.pathname);});
})();</script>"""


# ─── the conversation ────────────────────────────────────────────────

def bubble(m: Dict[str, Any], *, me_id: str, by_id: Dict[str, Dict[str, Any]], rx: Dict[str, Dict[str, Any]],
           tid: str, other_name: str = "", run: str = "", reportable: bool = True, acts: bool = True) -> str:
    """One message in a private chat, redesigned: what it answers (a reply),
    the bubble, and, pressed (or tapped), Love / Praying / Amen, Reply and
    Report, each the group chat's own form. Its reactions sit on it. The
    chat page draws every message with it, and a message just sent comes
    back drawn by it (member_portal_messaging.sent_json, look=mx)."""
    import member_portal_groups as mpg
    mid = str(m.get("id") or "")
    mine = str(m.get("sender_contact_id") or "") == str(me_id)
    here = f"/my/messages/{tid}"
    quote_html = ""
    if m.get("reply_to"):
        qm = by_id.get(str(m["reply_to"]))
        if qm and qm.get("status") == "delivered":
            qn = "You" if str(qm.get("sender_contact_id") or "") == str(me_id) else (other_name or "Them")
            quote_html = (f'<span class="mx-q"><b>{_e(qn)}</b><span>{_e(str(qm.get("body") or "")[:120])}</span></span>')
    body = _e(m.get("body") or "")
    held = ('<span class="mx-held">Held for review. Only you can see it.</span>' if m.get("status") == "held" else "")
    r = rx.get(mid) or {}
    chips, picks = [], []
    delivered = m.get("status") == "delivered"
    if delivered and acts:
        for kind, icon, label in mpg.RX_NAMES:
            n = int(r.get(kind) or 0)
            on = kind in (r.get("mine") or set())
            shape = ic("heart", 18) if kind == "love" else ic("pray", 18) if kind == "pray" else ""
            small = ic("heart", 13) if kind == "love" else ic("pray", 13) if kind == "pray" else ""

            def form(cls: str, inner: str, said: str) -> str:
                return (f'<form method="post" action="/my/messages/{_e(tid)}/react">'
                        f'<input type="hidden" name="message_id" value="{_e(mid)}"><input type="hidden" name="kind" value="{kind}">'
                        f'<input type="hidden" name="back" value="{_e(here)}">'
                        f'<button class="{cls}{" on" if on else ""}" type="submit" aria-pressed="{"true" if on else "false"}" '
                        f'aria-label="{_e(said)}">{inner}</button></form>')
            picks.append(form("mx-rk", f"{shape}<span>{label}</span>", label))
            if n or on:
                chips.append(form("mx-chipr", (small or f"<span>{label}</span>") + f"<span>{n}</span>", f"{label}, {n}"))
        tools = [f'<a class="mx-act" href="{_e(here)}?reply={_e(mid)}#mb-compose">Reply {ic("reply", 18)}</a>']
        if reportable and not mine:
            tools.append(f'<form method="post" action="/my/messages/report"><input type="hidden" name="message_id" value="{_e(mid)}">'
                         f'<input type="hidden" name="back" value="{_e(here)}">'
                         f'<button class="mx-act warn" type="submit">Report {ic("flag", 18)}</button></form>')
        shown = (f'<details class="mx-d"><summary class="mx-b">{body}</summary><div class="mx-pick">'
                 f'<div class="mx-rx" role="group" aria-label="React">{"".join(picks)}</div>'
                 f'<div class="mx-tools">{"".join(tools)}</div></div></details>')
    else:
        shown = f'<p class="mx-b">{body}</p>'
    chips_html = f'<div class="mx-chips-r">{"".join(chips)}</div>' if chips else ""
    stamp = f' data-at="{_e(m.get("created_at"))}"' if m.get("created_at") else ""
    return (f'<li class="mx-m{" mine" if mine else ""}{" " + run if run else ""}" id="m-{_e(mid)}"{stamp}>'
            f'{quote_html}{shown}{held}{chips_html}</li>')


def chat_page(biz: Dict[str, Any], site, request, me: Dict[str, Any], t: Dict[str, Any], acc: Dict[str, Any],
              msgs: List[Dict[str, Any]], looks: List[Dict[str, Any]], rx: Dict[str, Dict[str, Any]], *,
              title: str, viewing_as: str = "", shared: str = "", muted: bool = False) -> str:
    """A private chat, redesigned. Same notices, rules, forms and ids as
    member_portal_messaging._lumen_chat (instant send keeps working); the
    bar carries the face, name and the group you share, with the ⋯ menu."""
    import member_lumen_people as lp
    import member_messaging_rules as rules
    import member_photos as ph
    import member_portal_church as mpc
    import member_portal_groups as mpg
    import member_portal_messaging as mpm
    import member_portal_threads as mpt
    from datetime import datetime, timezone
    from member_portal import _shell
    tid = str(t["id"])
    me_id = str(me["id"])
    folks = acc["people"]
    parent = acc["role"] == "parent"
    other = acc.get("other") or {}
    first = _first(other.get("name")) if other else title
    notices = []
    if parent:
        notices.append(f"You're reading {_e(viewing_as)}'s chat as their parent. You can't post here.")
    elif rules.is_teen(folks.get(me_id, {})):
        notices.append("Your linked parents can read this chat.")
    elif acc.get("teen_in_chat"):
        notices.append("A teen is in this chat; their linked parents can read it.")
    if looks:
        notices.append("A church safety officer reviewed this chat on " + mpm._days(x["created_at"] for x in looks) + ".")
    top = f'<div class="lm-tnotes mx-notes">{"".join(f"<p>{n}</p>" for n in notices)}</div>' if notices else ""
    by_id = {str(m["id"]): m for m in msgs}
    now = datetime.now(timezone.utc)
    runs = mpg._runs([("m", str(m.get("sender_contact_id") or ""), mpt._at(m.get("created_at"), timezone.utc) or now)
                      for m in msgs])
    items = "".join(bubble(m, me_id=me_id, by_id=by_id, rx=rx, tid=tid, other_name=first,
                           run=" ".join({"lm-c1": "c1", "lm-c2": "c2"}[c] for c in run.split()),
                           reportable=not parent, acts=not parent) for m, run in zip(msgs, runs))
    items = items or '<li class="mb-chat-empty mx-empty">No messages yet. Say hello.</li>'
    compose = ""
    if not parent:
        if acc.get("me_state") == "requested":
            compose = (f'<div class="lm-cmp"><div class="mb-request"><p>{_e(title)} wants to message you.</p>'
                       f'<form method="post" action="/my/messages/{_e(tid)}/accept"><button class="lm-btn sm" type="submit">Accept</button></form>'
                       f'<form method="post" action="/my/messages/{_e(tid)}/decline"><button class="lm-txtbtn" type="submit">Ignore</button></form>'
                       f'</div></div>')
        elif acc["can_send"]:
            reply_id = str(request.query_params.get("reply") or "")
            replying = by_id.get(reply_id) if mpm.UUID.match(reply_id) else None
            bar = hidden = ""
            if replying and replying.get("status") == "delivered":
                rn = "yourself" if str(replying.get("sender_contact_id") or "") == me_id else first
                bar = (f'<div class="gc-reply mx-reply">{ic("reply", 15)}<span>Replying to <b>{_e(rn)}</b>: '
                       f'{_e(str(replying.get("body") or "")[:80])}</span>'
                       f'<a href="/my/messages/{_e(tid)}#mb-compose" aria-label="Cancel the reply">{ic("x", 16)}</a></div>')
                hidden = f'<input type="hidden" name="reply_to" value="{_e(replying["id"])}">'
            compose = (f'<form class="lm-cmp" method="post" action="/my/messages/{_e(tid)}/send" id="mb-compose">'
                       f'{bar}{hidden}<input type="hidden" name="look" value="mx">'
                       f'<input type="hidden" name="back" value="/my/messages/{_e(tid)}">'
                       '<label class="mp-sr" for="mb-say">Message</label>'
                       f'<span class="lm-cbox"><span class="lm-cfield"><input id="mb-say" name="body" maxlength="{mpm.BODY_MAX}" '
                       f'autocomplete="off" placeholder="Message {_e(first)}" required'
                       f' value="{_e(str(request.query_params.get("say") or "")[:mpm.BODY_MAX])}">{lp.send_button()}</span></span>'
                       '<p class="mb-chat-err mp-err" id="mb-chat-err" role="alert" hidden></p></form>')
        else:
            compose = f'<div class="lm-cmp">{lp.note(mpm.CANT_SEND.get(acc["why"], "You can’t post here right now."))}</div>'
    av = face(other.get("id") or title, title, ph.src(other) if other and ph.shown_to_members(other) else "")
    sub = "Read only" if parent else shared
    head = lp.thead(av, title, sub)
    more = menu = ""
    if not parent and t.get("kind") == "direct" and other:
        more = f'<a class="mx-more" href="#mx-menu" aria-label="Mute or block {_e(first)}">{ic("more", 22)}</a>'
        mute = (f'<form method="post" action="/my/messages/{_e(tid)}/mute"><input type="hidden" name="muted" value="0">'
                f'<button type="submit">{ic("bell", 20)}<span>Turn alerts back on<small>For this chat</small></span></button></form>'
                if muted else
                f'<form method="post" action="/my/messages/{_e(tid)}/mute"><input type="hidden" name="muted" value="1">'
                f'<button type="submit">{ic("bell-off", 20)}<span>Mute this chat<small>No alerts; it still shows in Messages</small>'
                f'</span></button></form>')
        menu = (f'<div class="mx-menu" id="mx-menu" role="dialog" aria-modal="true" aria-label="{_e(title)}">'
                f'<a class="mx-scrim" href="#" aria-label="Close" tabindex="-1"></a><div class="mx-sheetm">'
                f'<ul role="list"><li>{mute}</li>'
                f'<li><form method="post" action="/my/messages/{_e(tid)}/block"><button class="warn" type="submit">'
                f'{ic("ban", 20)}<span>Block {_e(first)}<small>They can’t message you, and aren’t told</small></span>'
                f'</button></form></li></ul>'
                f'<p class="mx-tip">To report a message, press and hold it.</p>'
                f'<a class="mx-done" href="#">Cancel</a></div></div>')
    script = (mpm.chat_script(tid, msgs) if not parent else "") + lp.days_script("mb-chat", "mb-compose") + CHAT_JS
    return _shell(biz, site, title, f"""<div class="mb-thread mx-thread">{mpc._flash(request)}{top}
<ul class="mb-chat mx-chat" id="mb-chat" aria-live="polite" aria-label="Messages">{items}</ul>
{compose}</div>{menu}""", tab="messages", who=me, script=script, bar=False, back=("/my/messages", "Messages"),
                  lumen_head=head, lumen_bar=("", more))


# Press and hold a message (or tap it) for its picker; one open at a time;
# Escape or a tap outside closes it.
CHAT_JS = """<script>(function(){var d=document,l=d.getElementById('mb-chat');if(!l)return;var t=null,held=null;
function shut(x){[].forEach.call(l.querySelectorAll('details.mx-d[open]'),function(o){if(o!==x)o.open=false;});}
l.addEventListener('toggle',function(e){var x=e.target;if(x.open){shut(x);d.body.classList.add('mx-holding');}
  else if(!l.querySelector('details.mx-d[open]'))d.body.classList.remove('mx-holding');},true);
l.addEventListener('touchstart',function(e){var s=e.target.closest('summary.mx-b');if(!s)return;
  t=setTimeout(function(){held=s;s.parentNode.open=true;if(navigator.vibrate)try{navigator.vibrate(8);}catch(_){}},420);},{passive:true});
['touchend','touchmove','touchcancel'].forEach(function(k){l.addEventListener(k,function(){clearTimeout(t);},{passive:true});});
l.addEventListener('click',function(e){var s=e.target.closest('summary.mx-b');if(s&&held===s){e.preventDefault();held=null;}},true);
l.addEventListener('contextmenu',function(e){var s=e.target.closest('summary.mx-b');if(s){e.preventDefault();s.parentNode.open=true;}});
d.addEventListener('keydown',function(e){if(e.key==='Escape')shut(null);});
d.addEventListener('click',function(e){var x=e.target.closest('details.mx-d');if(!x)shut(null);else if(e.target===x)x.open=false;});
})();</script>"""


# ─── the directory's note on Home, and its part of My details ────────

def home_note(biz: Dict[str, Any], me: Dict[str, Any]) -> str:
    """Home's one-time note: "You're in the church directory", for a member
    the directory lists by default and who hasn't said Got it (Kevin: list
    them, with a note). '' for anyone else, or when a read fails."""
    import member_directory as mdir
    import member_portal_messaging as mpm
    if not mdir.church_on(biz) or not mpm.turned_on(biz):
        return ""
    b = str(biz["id"])
    row = mdir.person(b, str(me["id"]))
    if not row:
        return ""
    p = mdir.prefs(row, default=True)
    if p.get("noted") or not p["listed"] or not mdir.is_member(row) or not mdir.known_adult(row):
        return ""
    fl = mdir.flagged(b, [str(me["id"])])
    if fl is None or mdir.is_minor(row, fl):
        return ""
    church = (biz.get("name") or "").strip() or "your church"
    return (f'<section class="lm-desk mx-dnote" aria-labelledby="mx-dnote-h"><div class="lm-dk"><div class="lm-dkt">'
            f'<b id="mx-dnote-h">You’re in the church directory</b>'
            f'<p>People at {_e(church)} can now find you and send you a message. They see your name and photo, '
            f'never your phone or email. You can take yourself out any time in My details.</p></div></div>'
            f'<div class="mx-dnote-acts"><a class="lm-txtbtn" href="/my/details#directory">Change</a>'
            f'<form method="post" action="/my/directory/noted"><button class="lm-btn sm" type="submit">Got it</button>'
            f'</form></div></section>')


def home_notes(biz: Dict[str, Any], me: Dict[str, Any]) -> str:
    """Home's notes under the redesign: "You're in <group>" for each group a
    leader added them to (group_add), then the directory's one-time note."""
    import group_add
    try:
        added = group_add.home_cards(biz, me)
    except Exception:
        logger.warning("messages look: Home's group cards didn't draw", exc_info=True)
        added = ""
    return added + home_note(biz, me)


def details_block(biz: Dict[str, Any], me_row: Dict[str, Any]) -> str:
    """The directory's part of My details, redesigned: one choice, in or out
    (listed unless they said no). Never a child: the caller has checked."""
    import member_directory as mdir
    p = mdir.prefs(me_row, default=True)
    church = (biz.get("name") or "").strip() or "the church"
    head = ('<h2 id="directory" style="margin:32px 0 4px">Church directory</h2>'
            f'<p class="mb-sub" style="margin-bottom:12px">People at {_e(church)} find each other here when they start '
            f'a message. They see your name and photo, never your phone or email. Children and teens are never in it.</p>')
    if p["removed"]:
        reason = p["removed"]["reason"]
        said = f' They said: “{_e(reason)}”' if reason else ""
        return (f'{head}<p class="mp-flash" style="margin:0">The church office took you out of the directory.{said} '
                f'Ask the office if you\'d like to be back in.</p>')
    if not mdir.is_member(me_row):
        return ""
    if not mdir.known_adult(me_row):
        return (f'{head}<p class="mp-flash" style="margin:0">To list you, the church office needs your birthdate on '
                f'your record, so the directory never lists a child. Ask the office to add it.</p>')
    on = " checked" if p["listed"] else ""
    return (f'{head}<form class="mp-form" method="post" action="/my/directory/me">'
            f'<input type="hidden" name="back" value="/my/details">'
            f'<label class="mp-check"><input type="checkbox" name="listed" value="yes"{on}> '
            f'Show me in the church directory</label>'
            f'<button class="mp-go mp-go-2" type="submit" style="margin-top:8px">Save</button></form>')


# ─── the sheet ───────────────────────────────────────────────────────

CSS = Template("""
/* Messages, redesigned (member_messages_look) */
.lm .mx{padding-bottom:132px;}
.lm .mx-head{margin:6px 0 14px;}
.lm .mx-head .lm-disp{margin:0;font-size:44px;}
.lm .mx-find{display:flex;align-items:center;gap:10px;height:46px;padding:0 6px 0 14px;border-radius:23px;background:var(--s1);
  color:var(--fg3);box-shadow:inset 0 0 0 1px var(--lm-line);}
.lm .mx-find:focus-within{box-shadow:inset 0 0 0 2px var(--acc);}
.lm .mx-find input{flex:1;min-width:0;height:44px;border:0;background:none;color:var(--fg);font:500 16px/1 var(--mb-ui);outline:none;
  -webkit-appearance:none;appearance:none;}
.lm .mx-find input::-webkit-search-cancel-button{display:none;}
.lm .mx-find input::placeholder{color:var(--fg3);}
.lm .mx-clear{width:32px;height:32px;flex:none;border-radius:50%;background:var(--s3);color:var(--fg);display:grid;place-items:center;}
.lm .mx-clear[hidden]{display:none;}
.lm .mx-chips{display:flex;gap:8px;margin:14px -20px 4px;padding:0 20px;overflow-x:auto;scrollbar-width:none;}
.lm .mx-chips::-webkit-scrollbar{display:none;}
.lm .mx-chip{flex:none;display:inline-flex;align-items:center;gap:7px;height:38px;padding:0 16px;border-radius:19px;background:var(--s1);
  color:var(--fg2);font:600 14px/1 var(--mb-ui);text-decoration:none;}
.lm .mx-chip[aria-current=true]{background:var(--fg);color:var(--bg);}
.lm .mx-chip i{font-style:normal;min-width:20px;height:20px;padding:0 6px;border-radius:10px;background:var(--acc-fill);color:var(--on-acc);
  font-size:12px;display:inline-grid;place-items:center;}
.lm .mx.is-q .mx-chips,.lm .mx.is-q .mx-req{display:none;}
.lm .mx-qonly{display:none;}
.lm .mx.is-q .mx-qonly,.lm .mx-new.is-q .mx-qonly{display:flex;}
.lm .mx-new.is-q .mx-browse,.lm .mx-new.is-q .mx-letter,.lm .mx-new.is-q .mx-az{display:none;}
.lm p.mx-qonly,.lm h2.mx-qonly{display:none;}
.lm .mx.is-q p.mx-qonly,.lm .mx-new.is-q h2.mx-qonly{display:block;}
.lm .mx-req{display:flex;align-items:center;gap:12px;margin:12px 0 2px;padding:12px 14px;border-radius:18px;background:var(--acc-soft);
  color:var(--fg);text-decoration:none;}
.lm .mx-req[hidden]{display:none;}
.lm .mx-stack{display:flex;flex:none;}
.lm .mx-stack .mx-face{width:34px;height:34px;font-size:12.5px;box-shadow:0 0 0 2.5px var(--bg);}
.lm .mx-stack .mx-face+.mx-face{margin-left:-10px;}
.lm .mx-stack .mx-face:first-child{position:relative;z-index:1;}
.lm .mx-req b{flex:1;min-width:0;font:650 15px/1.25 var(--mb-ui);}
.lm .mx-req b small{display:block;margin-top:2px;font-weight:500;font-size:13px;color:var(--fg2);}
.lm .mx-req svg{flex:none;color:var(--fg2);}
.lm .mx-gate{margin:0 0 14px;padding:14px 16px;border-radius:18px;background:var(--s1);}
.lm .mx-gate p{margin:0 0 10px;color:var(--fg2);font:500 15px/1.4 var(--mb-ui);}
.lm .mx-list{list-style:none;margin:6px 0 0;padding:0;}
.lm .mx-list>li[hidden]{display:none;}
.lm .mx-list>li+li:not(.mx-pinli+li) .mx-row{box-shadow:0 -1px 0 var(--lm-line);}
.lm .mx-row{display:grid;grid-template-columns:56px minmax(0,1fr);gap:14px;align-items:center;min-height:78px;padding:11px 0;
  color:var(--fg);text-decoration:none;}
.lm .mx-pin{display:grid;grid-template-columns:56px minmax(0,1fr);gap:14px;align-items:center;margin:10px 0 8px;padding:14px;
  border-radius:22px;background:var(--s1);color:var(--fg);text-decoration:none;box-shadow:inset 0 0 0 1px var(--lm-line);}
.lm .mx-mark{width:56px;height:56px;border-radius:18px;display:grid;place-items:center;background:var(--acc-fill);color:var(--on-acc);overflow:hidden;}
.lm .mx-mark.has-img{background:var(--s2);}
.lm .mx-mark img{width:100%;height:100%;object-fit:cover;}
.lm .mx-t{display:flex;flex-direction:column;gap:4px;min-width:0;}
.lm .mx-top{display:flex;align-items:baseline;gap:10px;}
.lm .mx-top b{flex:1;min-width:0;font:600 16.5px/1.2 var(--mb-ui);letter-spacing:-.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.lm .mx-top time{flex:none;font:500 13px/1 var(--mb-ui);color:var(--fg3);}
.lm .mx-bot{display:flex;align-items:center;gap:10px;}
.lm .mx-pv{flex:1;min-width:0;font:400 14.5px/1.35 var(--mb-ui);color:var(--fg2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.lm .mx-pv em{font-style:normal;font-weight:600;color:var(--fg);}
.lm .mx-n{flex:none;min-width:22px;height:22px;padding:0 7px;border-radius:11px;background:var(--acc-fill);color:var(--on-acc);
  font:700 12.5px/22px var(--mb-ui);text-align:center;}
.lm .mx-mute{flex:none;display:inline-flex;color:var(--fg3);}
.lm .is-new .mx-top b{font-weight:750;}
.lm .is-new .mx-top time{color:var(--acc);font-weight:650;}
.lm .is-new .mx-pv{color:var(--fg);}
.lm .mx-face{width:56px;height:56px;flex:none;border-radius:50%;display:grid;place-items:center;overflow:hidden;
  font:650 18px/1 var(--mb-ui);letter-spacing:.01em;background:var(--mx-b,var(--s2));color:var(--mx-i,var(--fg));}
.lm .mx-face img{width:100%;height:100%;object-fit:cover;}
.lm .mx-face.sm{width:44px;height:44px;font-size:15px;}
.lm .mx-face.lg{width:60px;height:60px;font-size:19px;}
.lm .t-teal{--mx-b:var(--teal-deep);--mx-i:var(--teal-ink);}
.lm .t-violet{--mx-b:var(--violet-deep);--mx-i:var(--violet-ink);}
.lm .t-gold{--mx-b:var(--gold-deep);--mx-i:var(--gold-ink);}
.lm .t-coral{--mx-b:var(--coral-deep);--mx-i:var(--coral-ink);}
.lm .t-acc{--mx-b:var(--acc-soft);--mx-i:var(--acc);}
.lm .cx-crest.mx-cr{width:56px;height:56px;flex:none;border-radius:18px;}
.lm .cx-crest.mx-cr b{left:0;right:0;bottom:auto;top:50%;transform:translateY(-54%);text-align:center;font-size:34px;}
.lm .cx-crest.mx-cr .cx-pat{opacity:.4;}
.lm .mx-hl{background:var(--acc-soft);color:var(--fg);border-radius:4px;padding:0 1px;}
.lm .mx-sh{margin:22px 0 4px;font:650 13px/1.2 var(--mb-ui);color:var(--fg3);letter-spacing:.01em;}
.lm .mx-empty{margin:18px 0;color:var(--fg2);font:500 15px/1.4 var(--mb-ui);}
.lm .mx-empty[hidden]{display:none;}
.lm .mx-bridge{align-items:center;gap:14px;padding:12px 0;color:var(--acc);text-decoration:none;font:600 15.5px/1.3 var(--mb-ui);}
.lm .mx-bridge .mx-ic{width:56px;height:56px;flex:none;border-radius:50%;display:grid;place-items:center;background:var(--acc-soft);}
.lm .mx-fab{position:fixed;right:max(18px,calc(50vw - 282px));bottom:calc(env(safe-area-inset-bottom,0px) + 86px);z-index:30;
  width:62px;height:62px;border-radius:50%;display:grid;place-items:center;background:var(--acc-fill);color:var(--on-acc);
  text-decoration:none;box-shadow:0 12px 28px -8px var(--acc-fill),0 2px 8px var(--lm-shadow);}
.lm .mx-fab:focus-visible,.lm .mx-row:focus-visible,.lm .mx-prow:focus-visible{outline:2px solid var(--acc);outline-offset:3px;}
@media (min-width:1024px){.lm .mx-fab{bottom:32px;}}

/* New message: the church's people */
.lm .mx-new{position:relative;margin:0 -20px;padding:0 20px 80px;}
.lm .mx-grab{width:40px;height:5px;border-radius:3px;background:var(--s3);margin:2px auto 4px;}
.lm .mx-sbar{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;min-height:48px;}
.lm .mx-sbar h1{margin:0;font:700 17px/1.2 var(--mb-ui);color:var(--fg);}
.lm .mx-cancel{justify-self:start;display:inline-flex;align-items:center;min-height:44px;color:var(--acc);font:600 16px/1 var(--mb-ui);text-decoration:none;}
.lm .mx-to{position:sticky;top:0;z-index:3;margin:0 -20px;padding:6px 20px 8px;background:var(--bg);}
.lm .mx-safe{display:flex;align-items:center;gap:7px;margin:10px 2px 0;font:500 13px/1.35 var(--mb-ui);color:var(--fg3);}
.lm .mx-safe svg{flex:none;}
.lm .mx-rail{display:flex;gap:14px;margin:8px -20px 0;padding:6px 20px 4px;overflow-x:auto;scrollbar-width:none;}
.lm .mx-rail::-webkit-scrollbar{display:none;}
.lm .mx-rail a{flex:none;width:64px;display:flex;flex-direction:column;align-items:center;gap:7px;color:var(--fg);text-decoration:none;
  font:550 13px/1.2 var(--mb-ui);text-align:center;}
.lm .mx-rail a span{max-width:64px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.lm .mx-az-list,.lm .mx-plist{list-style:none;margin:0;padding:0;}
.lm .mx-az-list>li[hidden],.lm .mx-plist>li[hidden]{display:none;}
.lm .mx-letter{position:sticky;top:60px;z-index:2;margin:0 -20px;padding:10px 20px 4px;background:var(--bg);
  font:italic 500 22px/1 var(--mb-serif);color:var(--acc);}
.lm .mx-prow{display:grid;grid-template-columns:44px minmax(0,1fr);gap:12px;align-items:center;min-height:62px;padding:8px 34px 8px 0;
  color:var(--fg);text-decoration:none;}
.lm .mx-prow b{display:block;font:600 16px/1.25 var(--mb-ui);}
.lm .mx-prow small{display:block;margin-top:1px;font:450 13.5px/1.3 var(--mb-ui);color:var(--fg2);}
.lm .mx-az{position:fixed;right:max(2px,calc(50vw - 300px));top:250px;bottom:20px;z-index:4;display:flex;flex-direction:column;
  justify-content:center;align-items:center;padding:6px 2px;}
.lm .mx-az a{display:block;min-width:20px;padding:1px 4px;text-align:center;font:700 10.5px/1.35 var(--mb-ui);color:var(--acc);text-decoration:none;}
.lm .mx-none{margin:28px 0;color:var(--fg2);font:500 15px/1.45 var(--mb-ui);}
.lm .mx-none p{margin:0 0 12px;}
@media (max-height:560px){.lm .mx-az{display:none;}}

/* the conversation */
.lm .lm-thead .mx-face{width:36px;height:36px;font-size:13px;}
.lm .mx-more{width:44px;height:44px;display:grid;place-items:center;border-radius:50%;color:var(--acc);}
.lm .mx-chat{list-style:none;}
.lm .mx-m{display:flex;flex-direction:column;align-items:flex-start;margin-top:10px;}
.lm .mx-m.c1{margin-top:2px;}
.lm .mx-m.mine{align-items:flex-end;}
.lm .mx-d{max-width:80%;position:relative;}
.lm .mx-d>summary{list-style:none;}
.lm .mx-d>summary::-webkit-details-marker{display:none;}
.lm .mx-b{display:block;margin:0;max-width:80%;padding:9px 14px 10px;border-radius:20px;background:var(--s2);color:var(--fg);
  font:400 16px/1.38 var(--mb-ui);overflow-wrap:anywhere;white-space:pre-wrap;cursor:pointer;-webkit-user-select:none;user-select:none;
  -webkit-touch-callout:none;}
.lm .mx-d .mx-b{max-width:none;}
.lm .mx-m.mine .mx-b{background:var(--acc-fill);color:var(--on-acc);}
.lm .mx-m.c2:not(.mine) .mx-b{border-bottom-left-radius:6px;}
.lm .mx-m.c1:not(.mine) .mx-b{border-top-left-radius:6px;}
.lm .mx-m.mine.c2 .mx-b{border-bottom-right-radius:6px;}
.lm .mx-m.mine.c1 .mx-b{border-top-right-radius:6px;}
.lm .mx-q{display:flex;flex-direction:column;gap:1px;max-width:76%;margin:0 0 -6px;padding:7px 12px 12px;border-radius:14px 14px 4px 14px;
  background:var(--s1);color:var(--fg2);font:450 13.5px/1.3 var(--mb-ui);box-shadow:inset 3px 0 0 var(--acc);}
.lm .mx-q b{font-weight:650;color:var(--fg);}
.lm .mx-q span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.lm .mx-held{margin:4px 6px 0;font:500 12.5px/1.3 var(--mb-ui);color:var(--fg3);}
.lm .mx-chips-r{display:flex;gap:6px;margin:-8px 8px 0;position:relative;z-index:1;}
.lm .mx-chips-r form{margin:0;}
.lm .mx-chipr{display:inline-flex;align-items:center;gap:4px;height:26px;padding:0 9px;border:0;border-radius:13px;background:var(--s3);
  color:var(--fg);font:650 12px/1 var(--mb-ui);box-shadow:0 0 0 2px var(--bg);cursor:pointer;}
.lm .mx-chipr svg{color:var(--coral-ink);}
.lm .mx-chipr.on{background:var(--acc-soft);}
.lm .mx-pick{position:absolute;z-index:61;top:calc(100% + 8px);left:0;display:flex;flex-direction:column;align-items:flex-start;gap:8px;min-width:250px;}
.lm .mx-m.mine .mx-pick{left:auto;right:0;align-items:flex-end;}
.lm .mx-rx{display:flex;gap:4px;padding:5px;border-radius:28px;background:var(--s1);box-shadow:0 14px 34px var(--lm-shadow);}
.lm .mx-rx form,.lm .mx-tools form{margin:0;}
.lm .mx-rk{display:inline-flex;align-items:center;gap:7px;height:44px;padding:0 14px;border:0;border-radius:22px;background:none;color:var(--fg);
  font:650 14.5px/1 var(--mb-ui);cursor:pointer;}
.lm .mx-rk.on{background:var(--acc-soft);}
.lm .mx-rk:first-child svg{color:var(--coral-ink);}
.lm .mx-tools{display:flex;flex-direction:column;min-width:220px;border-radius:16px;background:var(--s1);overflow:hidden;
  box-shadow:0 14px 34px var(--lm-shadow);}
.lm .mx-tools>*+*{box-shadow:0 -1px 0 var(--lm-line);}
.lm .mx-act{display:flex;align-items:center;justify-content:space-between;gap:14px;width:100%;min-height:50px;padding:0 16px;border:0;
  background:none;color:var(--fg);font:550 16px/1 var(--mb-ui);text-decoration:none;cursor:pointer;}
.lm .mx-act svg{color:var(--fg2);}
.lm .mx-act.warn,.lm .mx-act.warn svg{color:var(--coral-ink);}
.lm .mx-d[open]{z-index:61;}
.lm .mx-d[open]::before{content:"";position:fixed;inset:0;z-index:-1;cursor:default;
  background:color-mix(in srgb,var(--bg) 70%,transparent);-webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px);}
body.lm.mx-holding .lm-cmp{z-index:5;}
.lm .mx-reply{display:flex;align-items:center;gap:8px;padding:8px 6px 2px 12px;color:var(--fg2);font:500 13.5px/1.3 var(--mb-ui);}
.lm .mx-reply span{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.lm .mx-reply b{color:var(--fg);}
.lm .mx-reply a{width:36px;height:36px;display:grid;place-items:center;border-radius:50%;color:var(--fg2);}
.lm .mx-menu{display:none;}
.lm .mx-menu:target{display:block;position:fixed;inset:0;z-index:70;}
.lm .mx-scrim{position:absolute;inset:0;background:color-mix(in srgb,var(--bg) 60%,transparent);}
.lm .mx-sheetm{position:absolute;left:10px;right:10px;bottom:calc(env(safe-area-inset-bottom,0px) + 10px);display:flex;flex-direction:column;gap:8px;}
.lm .mx-sheetm ul{list-style:none;margin:0;padding:0;border-radius:18px;background:var(--s1);overflow:hidden;box-shadow:0 18px 40px var(--lm-shadow);}
.lm .mx-sheetm li+li{box-shadow:0 -1px 0 var(--lm-line);}
.lm .mx-sheetm form{margin:0;}
.lm .mx-sheetm button{display:flex;align-items:center;gap:14px;width:100%;min-height:60px;padding:8px 18px;border:0;background:none;
  color:var(--fg);font:550 16.5px/1.2 var(--mb-ui);text-align:left;cursor:pointer;}
.lm .mx-sheetm button svg{flex:none;color:var(--fg2);}
.lm .mx-sheetm button small{display:block;margin-top:2px;font:450 13px/1.3 var(--mb-ui);color:var(--fg3);}
.lm .mx-sheetm .warn,.lm .mx-sheetm .warn svg{color:var(--coral-ink);}
.lm .mx-tip{margin:0;padding:2px 0;text-align:center;font:500 13px/1.3 var(--mb-ui);color:var(--fg2);}
.lm .mx-done{display:flex;align-items:center;justify-content:center;min-height:56px;border-radius:18px;background:var(--s1);color:var(--fg);
  font:700 16.5px/1 var(--mb-ui);text-decoration:none;box-shadow:0 18px 40px var(--lm-shadow);}
.lm .mx-dnote-acts{display:flex;align-items:center;justify-content:flex-end;gap:10px;padding:0 14px 14px;}
.lm .mx-dnote-acts form{margin:0;}
.lm .mx-dnote+.mx-dnote{margin-top:10px;}
/* Add someone (group_add): New message's sheet, a person's row with Add */
.lm .mx-to-g{margin:-2px 0 6px;text-align:center;font:500 13.5px/1.3 var(--mb-ui);color:var(--fg2);}
.lm .mx-to-g b{font-weight:650;color:var(--fg);}
.lm .mx-arow{grid-template-columns:44px minmax(0,1fr) auto;padding-right:30px;}
.lm .mx-arow form{margin:0;}
.lm .mx-addb{min-height:38px;min-width:64px;padding:0 16px;border-radius:19px;border:0;background:var(--acc-fill);color:var(--on-acc);
  font:650 14px/1 var(--mb-ui);cursor:pointer;}
.lm .mx-addb:focus-visible{outline:2px solid var(--acc);outline-offset:3px;}
.lm .mx-added{display:inline-flex;align-items:center;gap:5px;min-height:38px;padding:0 6px;color:var(--fg2);font:600 14px/1 var(--mb-ui);}
.lm .mx-added svg{color:var(--acc);}
@media (min-width:700px){
  .lm .mx-sheetm{left:50%;right:auto;width:400px;transform:translateX(-50%);bottom:32px;}
  .lm .mx-new{max-width:560px;margin:0 auto;padding:0 0 80px;}
  .lm .mx-new .mx-grab{display:none;}
  .lm .mx-to{margin:0;padding:6px 0 8px;}
  .lm .mx-letter{margin:0;padding:10px 0 4px;}
  .lm .mx-rail{margin:8px 0 0;padding:6px 0 4px;}
}
@media (prefers-reduced-motion:no-preference){
  .lm .mx-pick{animation:mx-pop .16s ease-out;}
  .lm .mx-menu:target .mx-sheetm{animation:mx-up .2s ease-out;}
  .lm .mx-fab{transition:transform .15s ease;}.lm .mx-fab:active{transform:scale(.94);}
}
@keyframes mx-pop{from{opacity:0;transform:translateY(-4px) scale(.98);}to{opacity:1;transform:none;}}
@keyframes mx-up{from{opacity:0;transform:translateY(16px);}to{opacity:1;transform:none;}}
@media (min-width:700px) and (prefers-reduced-motion:no-preference){
  .lm .mx-menu:target .mx-sheetm{animation:none;}
}
""")
