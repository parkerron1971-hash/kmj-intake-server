"""member_portal_playbook.py — a member-app leader's or volunteer's role and their team's guided questions (M-15).

Kevin, 2026-12-02 (kai/reviews/M-15-chief-guidebook.md, section 8a): many volunteers and team leaders have only
the member app, no office login. Their playbook and guided questions work there, in the Lumen look and rendered
on the server like the rest of the app. Chief for members stays "later".

    card(biz, me) ................ "Your role: <name>" at the top of the Lead tab and My serving: the playbook
                                   (the same church_playbooks parts the office and Chief read), then "Your
                                   <team>, in your words" while their team's questions are unanswered
    GET  /my/lead/questions ...... every question they may answer, with the answers so far ("Change our answers")
    POST /my/lead/questions ...... save them (church_guide_answers.save, the office's own save and walls)
    POST /my/lead/questions/later  "Not now": the questions card hides on this device for a week

Who answers what is the office's rule (church_guide_answers.targets): a member answers only for a team or group
they lead (group_members, role leader, co-leaders too), checked on the server by their own sign-in every time. A
fact the system keeps (a group's co-leader) is the record's own save: after the answer, the page offers the Lead
tab's own "add a co-leader" (member_portal_lead.co_leaders), which tells the person, as it always has.

Where it's done and what Chief can do (playbook part 4) are office pages and Chief for logins, so the member card
leaves them out.

Switched by CHURCH_APP_PLAYBOOKS: off | owner | on, on for every church since 2026-12-02 (Kevin's "push for
everyone"; owner is Love City only, the rollback). The questions also need CHURCH_GUIDE_ANSWERS open and its
table; without them the card shows the playbook only.
"""
from __future__ import annotations

import asyncio
import html
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

logger = logging.getLogger(__name__)

router = APIRouter()

LATER_COOKIE = "mp_questions_later"
LATER_DAYS = 7
FIELD = re.compile(r"^a\|([a-z0-9-]{1,40})\|([a-z0-9-]{1,40})\|([0-9a-fA-F-]{0,36})$")
PEOPLE_MAX = 200
DONE = {"saved": "Saved. Your answers are in the church's guidebook."}
ERRORS = {"preview": "This is a preview, so nothing was saved.", "error": "That didn't save. Please try again.",
          "slow": "That's a lot at once. Please wait a moment and try again."}

CSS = """
.pb-card{background:var(--s1);border-radius:var(--r-lg);padding:16px 18px;margin:0 0 14px;display:flex;flex-direction:column;gap:10px;}
.pb-eb{margin:0;font-size:11px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--acc);}
.pb-title{margin:0;font-family:var(--mb-serif);font-size:24px;font-weight:500;letter-spacing:-.01em;line-height:1.15;}
.pb-short{margin:0;font-size:15px;line-height:1.45;color:var(--fg2);}
.pb-card details{border-top:.5px solid var(--mb-soft-line);padding-top:8px;}
.pb-card summary{cursor:pointer;font-size:14px;font-weight:650;color:var(--fg);list-style:none;display:flex;justify-content:space-between;}
.pb-card summary::-webkit-details-marker{display:none;}
.pb-card summary::after{content:"+";color:var(--fg3);}
.pb-card details[open] summary::after{content:"\\2212";}
.pb-part{margin:8px 0 0;}
.pb-part h3{margin:10px 0 4px;font-size:12px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--fg3);}
.pb-part ul{margin:0;padding-left:18px;font-size:14.5px;line-height:1.5;}
.pb-links{display:flex;flex-wrap:wrap;gap:8px 16px;font-size:14px;}
.pb-links a{color:var(--acc);font-weight:600;text-decoration:none;}
.pb-q{display:flex;flex-direction:column;gap:6px;padding:10px 0;border-top:.5px solid var(--mb-soft-line);}
.pb-q label,.pb-q legend{font-size:15px;font-weight:650;padding:0;}
.pb-q fieldset{border:0;margin:0;padding:0;display:flex;flex-direction:column;gap:6px;}
.pb-q input[type=text],.pb-q input[type=time],.pb-q input[type=number],.pb-q select{min-height:44px;border-radius:12px;
  border:.5px solid var(--mb-soft-line);background:var(--bg);color:var(--fg);padding:0 12px;font-size:16px;box-sizing:border-box;width:100%;}
.pb-chips{display:flex;flex-wrap:wrap;gap:8px;}
.pb-chips label{display:inline-flex;align-items:center;gap:6px;min-height:40px;padding:0 14px;border-radius:999px;
  border:.5px solid var(--mb-soft-line);font-size:14px;font-weight:600;cursor:pointer;}
.pb-chips input{accent-color:var(--acc);}
.pb-chips label:has(input:checked){background:var(--mb-fill);color:var(--mb-on-fill);border-color:transparent;}
.pb-saves{margin:0;font-size:12.5px;color:var(--fg3);}
.pb-now{margin:0;font-size:13.5px;color:var(--fg2);}
.pb-row{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-top:4px;}
.pb-btn{min-height:44px;padding:0 18px;border-radius:999px;border:0;background:var(--mb-fill);color:var(--mb-on-fill);
  font-size:15px;font-weight:650;cursor:pointer;}
.pb-btn.quiet{background:transparent;color:var(--fg2);border:.5px solid var(--mb-soft-line);}
.pb-then{background:var(--s2);border-radius:var(--r-md);padding:12px 14px;display:flex;flex-direction:column;gap:8px;}
.pb-wide{max-width:760px;display:flex;flex-direction:column;gap:12px;}
"""


def _e(s: Any) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


# ─── The switch ───────────────────────────────────────────────────────

def mode() -> str:
    m = (os.environ.get("CHURCH_APP_PLAYBOOKS") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(biz: Any) -> bool:
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        import member_asks
        return member_asks.platform_church(biz.get("id") if isinstance(biz, dict) else biz)
    return False


def _answers_open(biz: Dict[str, Any]) -> bool:
    import church_guide_answers as cga
    try:
        return cga.mode() != "off" and cga.church_open(str(biz["id"])) and cga.ready()
    except Exception:  # noqa: BLE001 — can't tell: the playbook only
        return False


# ─── Who they are, as the guided questions see them ───────────────────

def login(me: Dict[str, Any]) -> Dict[str, Any]:
    """A member-app person as church_guide_answers sees them: a Member seat with no areas, by their contact."""
    return {"seat": "member", "scope": {"areas": [], "role": "member"}, "duties": None,
            "contact_id": str(me["id"]), "name": str(me.get("name") or "").strip()}


def playbook(biz: Dict[str, Any], me: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Their roles' playbook parts (church_playbooks, the office's and Chief's), office duties and seats left out.
    Empty when nothing they lead or serve in is recorded. LookupError when the who's who can't be read."""
    import church_over as co
    import church_playbooks as pb
    import church_whos_who as ww
    pic = ww.picture(biz)
    key = pic.by_contact.get(str(me["id"]))
    p = pic.people.get(key) if key else None
    if not p:
        return []
    try:
        defs = co.Church(biz).defs or []
    except Exception:  # noqa: BLE001 — without the role library a church role's part is left out
        defs = []
    person = {**p, "seat": None, "duties": []}       # the member app shows their roles, never an office seat
    blocks = pb._person_blocks(pic, person, defs, ww._plain(biz.get("name")) or "the church")
    for b in blocks:
        b["answers"] = list(b.get("answers") or [])
        if p.get("answers_to"):
            b["answers"].insert(0, f"You answer to {p['answers_to']}")
    return blocks


def questions(biz: Dict[str, Any], me: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every guided question they may answer, by chapter, for each team or group they lead, with the answer so
    far: [{chapter, title, q, for_id, for, answer, said, by, options?, people?}]. One read of the answers, the
    groups and what they lead. LookupError when one of them can't be read."""
    import church_guide_answers as cga
    import church_guidebook as gb
    bid = str(biz["id"])
    who = login(me)
    led = cga._led(bid, who["contact_id"])
    if not led:
        return []
    groups = cga._groups(bid)
    rows = cga.read(bid)
    if rows is None:
        raise LookupError("church_guide_answers")
    got = {(r["chapter"], r["question_id"], str(r.get("for_id") or "")): r for r in rows}
    person_ids = [str(r["answer"]) for r in rows if isinstance(r.get("answer"), str)
                  and re.fullmatch(r"[0-9a-fA-F-]{36}", r["answer"])]
    names = cga._names(bid, person_ids)
    out: List[Dict[str, Any]] = []
    for ch in gb.chapters().values():
        for q in ch.get("questions") or []:
            if q["for"] == "church":
                continue
            for t in cga.targets(bid, who, ch, q, groups, led=led):
                r = got.get((ch["id"], q["id"], t["id"]))
                out.append({"chapter": ch["id"], "title": ch["title"], "q": q, "for_id": t["id"], "for": t["name"],
                            "answer": r["answer"] if r else None,
                            "said": cga.said(q, r["answer"], names) if r else "",
                            "by": (r or {}).get("answered_name") or ""})
    return out


def team_people(biz: Dict[str, Any], group_id: str) -> List[Tuple[str, str]]:
    """[(contact id, name)] of a group's people, for a person-type question. A read that fails is none."""
    import church_guide_answers as cga
    import sb_clients
    rows = sb_clients.sb_get_as_service(
        f"/group_members?business_id=eq.{cga._q(biz['id'])}&group_id=eq.{cga._q(group_id)}"
        f"&select=contact_id&limit={PEOPLE_MAX}")
    if not isinstance(rows, list):
        return []
    names = cga._names(str(biz["id"]), [str(r.get("contact_id") or "") for r in rows])
    return sorted(names.items(), key=lambda kv: kv[1].lower())


# ─── Drawing ──────────────────────────────────────────────────────────

def _part(title: str, items: List[str]) -> str:
    items = [i for i in dict.fromkeys(items) if i]
    if not items:
        return ""
    return f'<div class="pb-part"><h3>{_e(title)}</h3><ul>{"".join(f"<li>{_e(i)}</li>" for i in items)}</ul></div>'


def playbook_html(blocks: List[Dict[str, Any]], *, questions_link: bool) -> str:
    """The playbook card: "Your role: <name>", in short, then the parts, each role folded."""
    import church_playbooks as pb
    if not blocks:
        return ""
    first = blocks[0]
    more = f" and {len(blocks) - 1} more" if len(blocks) > 1 else ""
    parts = ""
    for b in blocks:
        inner = (_part("Yours", b.get("owns", [])[:pb.OWNS_MAX]) + _part("Your week", b.get("week", [])[:pb.WEEK_MAX])
                 + _part("Who you answer to, who to go to", b.get("answers", []))
                 + _part("Not yours", b.get("never", [])))
        short = f'<p class="pb-short">{_e(b["short"])}</p>' if b.get("short") and len(blocks) > 1 else ""
        if inner or short:
            parts += f'<details><summary>{_e(b["title"][:1].upper() + b["title"][1:])}</summary>{short}{inner}</details>'
    links = '<a href="/my/lead/questions">Change our answers</a>' if questions_link else ""
    return (f'<section class="pb-card" aria-label="Your role"><p class="pb-eb">Your role</p>'
            f'<h2 class="pb-title">{_e(first["title"][:1].upper() + first["title"][1:])}{_e(more)}</h2>'
            + (f'<p class="pb-short">{_e(first["short"])}</p>' if first.get("short") else "")
            + parts + (f'<div class="pb-links">{links}</div>' if links else "") + "</section>")


def _field(item: Dict[str, Any], people: Optional[List[Tuple[str, str]]] = None) -> str:
    """One question's input, named a|<chapter>|<question>|<for id>."""
    q, name = item["q"], f'a|{item["chapter"]}|{item["q"]["id"]}|{item["for_id"]}'
    now, kind, fid = item.get("answer"), q["kind"], f'q-{item["chapter"]}-{q["id"]}-{item["for_id"][:8]}'
    saves = ('the team\'s record (you\'ll be asked to make it so)' if q.get("saves") != "ours" else "At our church")
    tail = f'<p class="pb-saves">Saves to {_e(saves)}</p>'
    if kind in ("choice", "yesno"):
        opts = q.get("options") or [] if kind == "choice" else ["Yes", "No"]
        cur = (("Yes" if now else "No") if kind == "yesno" and now is not None else str(now or ""))
        chips = "".join(f'<label><input type="radio" name="{_e(name)}" value="{_e(o)}"{" checked" if o == cur else ""}>'
                        f'{_e(o)}</label>' for o in opts)
        return f'<div class="pb-q"><fieldset><legend>{_e(q["ask"])}</legend><div class="pb-chips">{chips}</div></fieldset>{tail}</div>'
    if kind == "person":
        if not people:
            return (f'<div class="pb-q"><label>{_e(q["ask"])}</label><p class="pb-now">'
                    + (f'Now: {_e(item["said"])}. ' if item.get("said") else "")
                    + 'Nobody is on this team yet to pick from; the church office can add them.</p></div>')
        opts = '<option value="">Pick someone</option>' + "".join(
            f'<option value="{_e(c)}"{" selected" if c == now else ""}>{_e(n)}</option>' for c, n in people)
        return (f'<div class="pb-q"><label for="{_e(fid)}">{_e(q["ask"])}</label>'
                f'<select id="{_e(fid)}" name="{_e(name)}">{opts}</select>{tail}</div>')
    if kind == "days":
        import church_guide_answers as cga
        have = set(now or []) if isinstance(now, list) else set()
        chips = "".join(f'<label><input type="checkbox" name="{_e(name)}" value="{d}"{" checked" if d in have else ""}>'
                        f'{d.title()[:3]}</label>' for d in cga.DAYS)
        return f'<div class="pb-q"><fieldset><legend>{_e(q["ask"])}</legend><div class="pb-chips">{chips}</div></fieldset>{tail}</div>'
    typ = {"time": "time", "number": "number"}.get(kind, "text")
    val = "" if now is None else str(now)
    extra = ' maxlength="300" placeholder="Up to 300 characters"' if typ == "text" else ' min="0"' if typ == "number" else ""
    return (f'<div class="pb-q"><label for="{_e(fid)}">{_e(q["ask"])}</label>'
            f'<input id="{_e(fid)}" type="{typ}" name="{_e(name)}" value="{_e(val)}"{extra}>{tail}</div>')


def questions_html(items: List[Dict[str, Any]], people: Dict[str, List[Tuple[str, str]]], *, first_time: bool) -> str:
    """"Your <team>, in your words": one card per team or group, its questions, one Save."""
    by: Dict[str, List[Dict[str, Any]]] = {}
    for i in items:
        by.setdefault(i["for_id"], []).append(i)
    cards = ""
    for fid, qs in by.items():
        fields = "".join(_field(i, people.get(fid)) for i in qs)
        later = ('<button class="pb-btn quiet" type="submit" formaction="/my/lead/questions/later">Not now</button>'
                 if first_time else "")
        cards += (f'<section class="pb-card" aria-label="Your {_e(qs[0]["for"])}, in your words">'
                  f'<p class="pb-eb">{"Asked once, when you were given the team" if first_time else "Your answers"}</p>'
                  f'<h2 class="pb-title">Your {_e(qs[0]["for"])}, in your words</h2>'
                  f'<p class="pb-short">Your answers show in the church\'s guidebook for {_e(qs[0]["for"])}, and the '
                  f'church office and Chief use them.</p>'
                  f'<form method="post" action="/my/lead/questions">{fields}'
                  f'<div class="pb-row"><span class="pb-now">Change these any time from your role.</span>'
                  f'<span>{later}<button class="pb-btn" type="submit">Save our answers</button></span></div></form></section>')
    return cards


def _later(request: Optional[Request]) -> bool:
    try:
        until = datetime.fromisoformat(str((getattr(request, "cookies", None) or {}).get(LATER_COOKIE) or ""))
        return until > datetime.now(timezone.utc)
    except (ValueError, TypeError, AttributeError):
        return False


def card(biz: Dict[str, Any], me: Dict[str, Any], request: Optional[Request] = None) -> str:
    """The cards for the top of the Lead tab and My serving, or "" (switched off, nothing recorded, or a read
    that failed: the page reads as it did)."""
    try:
        return _card(biz, me, request)
    except Exception as e:  # noqa: BLE001 — a card that fails is no card, never a broken page
        print(f"[member_playbook] card not drawn: {type(e).__name__}", flush=True)
        return ""


def _card(biz: Dict[str, Any], me: Dict[str, Any], request: Optional[Request]) -> str:
    if not church_open(biz):
        return ""
    try:
        blocks = playbook(biz, me)
        items: List[Dict[str, Any]] = questions(biz, me) if _answers_open(biz) else []
    except LookupError:
        return ""
    except Exception as e:  # noqa: BLE001 — a card that fails is no card, never a broken page
        print(f"[member_playbook] card not drawn: {type(e).__name__}", flush=True)
        return ""
    if not blocks and not items:
        return ""
    open_items = [i for i in items if i["answer"] is None]
    asks = ""
    if open_items and not _later(request):
        people = {i["for_id"]: team_people(biz, i["for_id"]) for i in open_items if i["q"]["kind"] == "person"}
        asks = questions_html(open_items, people, first_time=True)
    return f"<style>{CSS}</style>{playbook_html(blocks, questions_link=bool(items))}{asks}"


async def card_async(request: Request, biz: Dict[str, Any], me: Dict[str, Any]) -> str:
    return await asyncio.to_thread(card, biz, me, request)


# ─── The questions page and its saves ─────────────────────────────────

def _flash(request: Request) -> str:
    done = DONE.get(request.query_params.get("done") or "")
    err = ERRORS.get(request.query_params.get("err") or "")
    if err:
        return f'<p class="mp-err mp-flash" role="alert">{_e(err)}</p>'
    return f'<p class="mp-ok mp-flash" role="status">{_e(done)}</p>' if done else ""


def _then_html(biz: Dict[str, Any], request: Request) -> str:
    """After a co-leader answer: the Lead tab's own "add a co-leader", which tells them (asked here, never done
    by the answer itself)."""
    gid, cid = str(request.query_params.get("then_group") or ""), str(request.query_params.get("then_person") or "")
    if not (re.fullmatch(r"[0-9a-fA-F-]{36}", gid) and re.fullmatch(r"[0-9a-fA-F-]{36}", cid)):
        return ""
    import church_guide_answers as cga
    name = cga._names(str(biz["id"]), [cid]).get(cid)
    if not name:
        return ""
    return (f'<div class="pb-then"><p class="pb-now">You said {_e(name)} helps you lead. Make them a co-leader of the '
            f'group? They\'ll get a note.</p><form method="post" action="/my/lead/groups/co-leaders">'
            f'<input type="hidden" name="group_id" value="{_e(gid)}"><input type="hidden" name="contact_id" value="{_e(cid)}">'
            f'<input type="hidden" name="do" value="add"><button class="pb-btn" type="submit">Yes, make them a co-leader'
            f'</button></form></div>')


async def serve_questions(request: Request, biz: Dict[str, Any], site, me: Dict[str, Any]):
    """GET /my/lead/questions: (html, status)."""
    from member_portal import _shell
    if not church_open(biz) or not _answers_open(biz):
        return None
    try:
        items = await asyncio.to_thread(questions, biz, me)
    except LookupError:
        body = '<p class="mp-err" role="alert">Your team\'s questions couldn\'t load just now. Please try again in a moment.</p>'
        return _shell(biz, site, "Your answers", f'<style>{CSS}</style><div class="pb-wide">{body}</div>',
                      tab="lead", who=me, back=("/my/lead", "Lead")), 503
    if not items:
        body = ('<section class="pb-card"><p class="pb-short">There are no questions for you to answer: they come with '
                'a team or group you lead.</p></section>')
    else:
        people = {}
        for i in items:
            if i["q"]["kind"] == "person" and i["for_id"] not in people:
                people[i["for_id"]] = await asyncio.to_thread(team_people, biz, i["for_id"])
        body = _then_html(biz, request) + questions_html(items, people, first_time=False)
    return _shell(biz, site, "Your answers", f'<style>{CSS}</style><div class="pb-wide">{_flash(request)}{body}</div>',
                  tab="lead", who=me, back=("/my/lead", "Lead")), 200


def _go(target: str = "/my/lead/questions", **q: str) -> RedirectResponse:
    from urllib.parse import urlencode
    from member_portal import _SECURE_HEADERS
    target = target if target in ("/my/lead", "/my/lead/questions") else "/my/lead/questions"
    return RedirectResponse(f"{target}?{urlencode(q)}" if q else target, status_code=303, headers=_SECURE_HEADERS)


def answers_from(form: Any) -> Dict[Tuple[str, str, str], Any]:
    """The form's answers by (chapter, question, for id): a days question's boxes come as a list; an empty
    field is no answer (an answer is taken back on the office's page)."""
    out: Dict[Tuple[str, str, str], Any] = {}
    for key in set(form.keys()):
        m = FIELD.match(str(key))
        if not m:
            continue
        vals = [str(v).strip() for v in form.getlist(key)]
        vals = [v for v in vals if v]
        if not vals:
            continue
        out[(m.group(1), m.group(2), m.group(3))] = vals if len(vals) > 1 or _is_days(m.group(1), m.group(2)) else vals[0]
    return out


def _is_days(chapter: str, qid: str) -> bool:
    import church_guidebook as gb
    ch = gb.chapters().get(chapter) or {}
    return any(q["id"] == qid and q["kind"] == "days" for q in ch.get("questions") or [])


def save_all(biz: Dict[str, Any], me: Dict[str, Any], answers: Dict[Tuple[str, str, str], Any]) -> Dict[str, Any]:
    """Each answer through church_guide_answers.save, the office's save and walls, as this member.
    {saved, failed: [why], then?}."""
    import church_guide_answers as cga
    who = login(me)
    saved, failed, then = 0, [], None
    for (chapter, qid, fid), value in sorted(answers.items()):
        out = cga.save(biz, "", chapter, qid, value, for_id=fid, me=who)
        if out.get("ok"):
            saved += 1
            if out.get("then") and out["then"].get("verb") == "add_group_co_leader" and out.get("before") != value:
                then = out["then"]
        else:
            failed.append(str(out.get("why") or "that answer couldn't be saved."))
    return {"saved": saved, "failed": failed, "then": then}


async def _member(request: Request):
    """(church, me, err) for a signed-in member of this church (any member; the save checks what they lead)."""
    import church_follow_up as cfu
    from member_portal_church import _signed_in
    church, me, unavailable = await _signed_in(request)
    if unavailable:
        return church, None, "preview" if unavailable == "preview" else "error"
    if not me or not cfu.is_church(church["business"]):
        return church, None, "gone"
    return church, me, ""


@router.post("/my/lead/questions", include_in_schema=False)
async def save_questions(request: Request):
    church, me, err = await _member(request)
    if err == "gone":
        return _go("/my/lead")
    if err:
        return _go(err=err)
    biz = church["business"]
    if not church_open(biz) or not _answers_open(biz):
        return _go("/my/lead")
    import rate_limit
    if not rate_limit.allow_strict("member_action", f"{biz['id']}|{me['id']}"):
        return _go(err="slow")
    answers = answers_from(await request.form())
    try:
        out = await asyncio.to_thread(save_all, biz, me, answers)
    except Exception as e:  # noqa: BLE001 — said, never a blank page
        print(f"[member_playbook] save failed: {type(e).__name__}", flush=True)
        return _go(err="error")
    if out["failed"] and not out["saved"]:
        return _go(err="error")
    q = {"done": "saved"}
    if out["then"]:
        q.update(then_group=out["then"]["group_id"], then_person=out["then"]["contact_id"])
    return _go(**q)


@router.post("/my/lead/questions/later", include_in_schema=False)
async def later(request: Request):
    church, me, err = await _member(request)
    if err:
        return _go("/my/lead")
    resp = _go("/my/lead")
    until = (datetime.now(timezone.utc) + timedelta(days=LATER_DAYS)).isoformat()
    resp.set_cookie(LATER_COOKIE, until, max_age=LATER_DAYS * 86400, httponly=True, secure=True, samesite="lax",
                    path="/my")
    return resp
