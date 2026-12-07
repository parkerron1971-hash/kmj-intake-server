"""member_portal_documents.py — the church's documents in the members app (M-17 PR 2).

The office keeps the church's documents (church_documents.py): its bylaws, policies, agreements. The members app
shows a member the ones written for them, under Connect's More and on Me, in the Lumen look and rendered on the
server like the rest of the app.

    GET  /my/documents ............ Waiting on you (a team's or a board's document asked of them, not yet read),
                                    For everyone, then each team they serve on and each board they sit on;
                                    ?q= searches the words of the versions in effect they may see
    GET  /my/documents/{id} ....... the version in effect: In short, a jump to each part, the words (a file opens as
                                    the PDF), and "I've read this" (or "I agree to this") when it's asked of them;
                                    a team's leader also sees who on their team has read it, and nothing else
    POST /my/documents/{id}/read .. the tick, for the version they read (a newer one in effect since says so)

Who sees what is the office's rule for the church's people (church_documents.person_sees): only a document in
effect, and only its version in effect; Everyone at church; a team's document when they serve on one of its teams;
a board's when they sit on it. The office's own papers, drafts and a version still to start never show here.

For a document people sign, the tick is the signature (Kevin, 2026-12-05, K4): "I agree to this", and the church
keeps their name, the version and the time (church_document_reads, how tick). One the office sent for e-signature
and they signed shows "You signed it".

Switched by CHURCH_DOCUMENTS through church_documents.church_open (off | owner: Kevin's own churches | on), and
only once its tables answer. Never in Kids.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

import sb_clients

logger = logging.getLogger(__name__)

router = APIRouter()

Q_MAX = 120
ENTRY_TTL = 120.0
_ENTRY: Dict[str, Tuple[float, Optional[Dict[str, int]]]] = {}
_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
DONE = {"read": "Thank you. The church knows you've read it.",
        "agreed": "Thank you. The church has your name, the version and the time."}
YOUNG = "This one is for reading. People under 18 don't sign church documents."
ERRORS = {"preview": "This is a preview, so nothing was saved.",
          "error": "That didn't save. Please try again.",
          "slow": "That's a lot at once. Please wait a moment and try again.",
          "tick": "Tick the box first, to say you've read it.",
          "newer": "A newer version came into effect while you were reading. Here it is.",
          "young": YOUNG}

CSS = """
.cdm-h{margin:6px 0 4px;font-family:var(--mb-serif,inherit);font-size:32px;font-weight:600;letter-spacing:-.02em;line-height:1.1;color:var(--fg);}
.cdm-sub{margin:0 0 6px;font-size:14.5px;color:var(--fg2);line-height:1.45;}
.cdm-find{position:relative;margin:14px 0 4px;}
.cdm-find .mb-ic{position:absolute;left:15px;top:50%;transform:translateY(-50%);color:var(--fg3);pointer-events:none;}
.cdm-find .mp-input{padding-left:44px;}
.cdm-k{margin:22px 2px 8px;font-size:12.5px;font-weight:650;letter-spacing:.08em;text-transform:uppercase;color:var(--fg3);
  display:flex;align-items:center;gap:8px;}
.cdm-k i{width:7px;height:7px;border-radius:50%;background:var(--success,var(--acc));flex:none;}
.cdm-list{list-style:none;margin:0;padding:0;background:var(--s1);border-radius:var(--r-md);overflow:hidden;}
.cdm-list li + li{border-top:1px solid var(--s2);}
.cdm-row{display:flex;align-items:center;gap:12px;padding:13px 14px;min-height:64px;text-decoration:none;color:var(--fg);}
.cdm-row:focus-visible{outline:2px solid var(--acc);outline-offset:-2px;}
.cdm-ic{flex:none;width:34px;height:34px;border-radius:10px;display:grid;place-items:center;background:var(--acc-soft);color:var(--acc);}
.cdm-t{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;}
.cdm-t strong{font-size:16px;font-weight:620;letter-spacing:-.01em;overflow-wrap:anywhere;}
.cdm-t span{font-size:13.5px;color:var(--fg2);overflow-wrap:anywhere;}
.cdm-st{flex:none;display:inline-flex;align-items:center;gap:5px;font-size:13px;font-weight:600;color:var(--success,var(--acc));}
.cdm-st .mb-ic{width:15px;height:15px;}
.cdm-go{flex:none;color:var(--fg3);}
.cdm-wait .cdm-list{box-shadow:inset 0 0 0 1.5px var(--acc);}
.cdm-pill{flex:none;font-size:13.5px;font-weight:650;color:var(--on-acc);background:var(--acc-fill,var(--acc));border-radius:999px;
  padding:7px 14px;}
.cdm-none{margin:18px 2px;font-size:14.5px;color:var(--fg2);line-height:1.5;}
.cdm-hit p{margin:2px 0 0;font-size:13.5px;color:var(--fg2);line-height:1.45;}
.cdm-meta{margin:2px 0 12px;font-size:14px;color:var(--fg2);}
.cdm-jump{display:flex;gap:8px;overflow-x:auto;padding:2px 0 10px;margin:0 0 4px;scrollbar-width:thin;}
.cdm-jump a{flex:none;display:inline-flex;align-items:center;min-height:36px;padding:0 13px;border-radius:999px;font-size:13.5px;
  font-weight:550;color:var(--fg);background:var(--s1);box-shadow:inset 0 0 0 1px var(--s2);text-decoration:none;white-space:nowrap;}
.cdm-jump a:first-child{color:var(--acc);box-shadow:inset 0 0 0 1.5px var(--acc);}
.cdm-short{margin:6px 0 14px;padding:14px 16px;border-radius:var(--r-md);background:var(--acc-soft);}
.cdm-short b{display:block;margin-bottom:6px;font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--acc);}
.cdm-short ul{margin:0;padding-left:20px;}
.cdm-short li,.cdm-short p{margin:0 0 4px;font-size:14.5px;line-height:1.5;color:var(--fg);}
.cdm-words{padding:16px;border-radius:var(--r-md);background:var(--s1);font-size:15.5px;line-height:1.6;color:var(--fg);overflow-wrap:anywhere;}
.cdm-words h2{margin:18px 0 6px;font-family:var(--mb-serif,inherit);font-size:18px;font-weight:650;line-height:1.3;scroll-margin-top:80px;}
.cdm-words h2:first-child{margin-top:0;}
.cdm-words h3{margin:14px 0 4px;font-size:16px;font-weight:650;line-height:1.35;scroll-margin-top:80px;}
.cdm-words h2+h3{margin-top:6px;}
.cdm-words p{margin:0 0 10px;}
.cdm-words p.cdm-item{padding-left:1.6em;text-indent:-1.6em;}
.cdm-words p.cdm-sub{padding-left:3.2em;}
.cdm-words ul{margin:0 0 10px;padding-left:20px;}
.cdm-file{display:flex;flex-direction:column;gap:10px;}
.cdm-file .mp-go{width:auto;}
.cdm-act{margin:16px 0 0;display:flex;flex-direction:column;gap:12px;}
.cdm-act .mp-check{min-height:44px;}
.cdm-act small{font-size:13px;color:var(--fg2);}
.cdm-done{display:flex;align-items:center;gap:8px;margin:16px 2px 0;font-size:14.5px;font-weight:600;color:var(--success,var(--acc));}
.cdm-team{margin-top:22px;padding:14px 16px;border-radius:var(--r-md);background:var(--s1);}
.cdm-team h2{margin:0 0 4px;font-size:16px;font-weight:650;}
.cdm-team ul{list-style:none;margin:8px 0 0;padding:0;}
.cdm-team li{display:flex;justify-content:space-between;gap:12px;padding:9px 0;font-size:14.5px;}
.cdm-team li + li{border-top:1px solid var(--s2);}
.cdm-team li span{color:var(--fg2);flex:none;}
.cdm-team li span.ok{color:var(--success,var(--acc));font-weight:600;}
.cdm-team p{margin:8px 0 0;font-size:13px;color:var(--fg2);}
@media (min-width:900px){.cdm-wide{max-width:760px;}}
"""


def _e(s: Any) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def _day(v: Any) -> str:
    import church_documents as cd
    d = cd._day(v)
    return f"{d:%b} {d.day}, {d.year}" if d else ""


def church_open(biz: Dict[str, Any]) -> bool:
    """Church documents are open at this church (the switch) and its tables answer."""
    import church_documents as cd
    import church_follow_up as cfu
    try:
        return cfu.is_church(biz) and cd.mode() != "off" and cd.church_open(str(biz["id"])) and cd._ready(str(biz["id"]))
    except Exception:  # noqa: BLE001 — a page never breaks on the switch
        return False


def _in_kids() -> bool:
    import member_spaces as msp
    return (msp.CURRENT.get() or {}).get("space") == "kids"


# ─── What a member sees ───────────────────────────────────────────────

def _theirs(biz_id: str, contact_id: str) -> Dict[str, Any]:
    import church_documents as cd
    teams, leads = cd.person_teams(biz_id, contact_id)
    boards = cd.person_boards(biz_id, contact_id)
    return {"teams": teams, "leads": leads, "boards": boards,
            "sees": (lambda d: cd.person_sees(d, teams, boards))}


def _as_board_login(biz_id: str, contact_id: str, current: Dict[str, int]) -> Dict[str, Dict[str, Any]]:
    """Someone seated on a board as one of the church's people and as a login (the same email: one seat with both)
    who read a board paper in the office: that read is theirs here too, as the office counts it (the review's N1).
    {document id: read}. A failed read leaves it waiting, never more."""
    import church_documents as cd
    rows = sb_clients.sb_get_as_service(
        f"/church_board_members?business_id=eq.{cd._q(biz_id)}&contact_id=eq.{cd._q(contact_id)}&active=eq.true"
        "&user_id=not.is.null&select=user_id&limit=20")
    out: Dict[str, Dict[str, Any]] = {}
    for uid in sorted({str(r["user_id"]) for r in rows if r.get("user_id")} if isinstance(rows, list) else set()):
        for did, r in cd.person_reads(biz_id, current, user_id=uid).items():
            out.setdefault(did, r)
    return out


def asked(doc: Dict[str, Any]) -> bool:
    """A document asks something of the people it's for: read it, or agree to it."""
    return (doc.get("ask") or "have") in ("read", "sign")


def under_18(me: Dict[str, Any], *, youth_space: Optional[bool] = None) -> bool:
    """Kevin (M-17 K2): someone under 18 reads a document to sign but never agrees to it, and nothing they do counts
    as signing. By their birthday on record; with none on record, someone in the youth space counts as under 18.
    `youth_space`: the space they're in, when it isn't this page's (a form posted outside member_portal.serve)."""
    import member_spaces as msp
    a = msp.age(me)
    if a is not None:
        return a < msp.ADULT_AGE
    if youth_space is None:
        youth_space = (msp.CURRENT.get() or {}).get("space") == "youth"
    return bool(youth_space)


def can_agree(doc: Dict[str, Any], me: Dict[str, Any], *, youth_space: Optional[bool] = None) -> bool:
    """Whether this member's tick may be asked for: anything asked, except agreeing to sign under 18 (K2)."""
    return asked(doc) and not (doc.get("ask") == "sign" and under_18(me, youth_space=youth_space))


def library(biz: Dict[str, Any], me: Dict[str, Any]) -> Dict[str, Any]:
    """{waiting, everyone, groups: [{name, kind, docs}]}: each document in effect this member may see that has a
    version in effect, once (Waiting on you first, then where it belongs)."""
    import church_documents as cd
    bid, cid = str(biz["id"]), str(me["id"])
    out: Dict[str, Any] = {"waiting": [], "everyone": [], "groups": []}
    shelf = [d for d in cd.documents_of(bid) if d.get("status") == "in_effect"]
    if not shelf:
        return out               # nothing in effect: no reads of their teams and boards (the review's S5)
    who = _theirs(bid, cid)
    docs = [d for d in shelf if who["sees"](d)]
    if not docs:
        return out
    versions = cd.versions_of(bid, [str(d["id"]) for d in docs])
    now_n = cd.currents(versions, cd._today(bid))
    reads = cd.person_reads(bid, now_n, contact_id=cid)
    unread_board = {str(d["id"]): now_n[str(d["id"])] for d in docs
                    if d.get("audience") == "board" and str(d["id"]) in now_n and str(d["id"]) not in reads}
    for did, r in (_as_board_login(bid, cid, unread_board) if unread_board else {}).items():
        reads.setdefault(did, r)
    since = {str(v["document_id"]): v.get("effective_on") for v in versions
             if now_n.get(str(v["document_id"])) == int(v.get("n") or 0)}
    teams = {str(t["id"]): t.get("name") or "A team" for t in cd.teams_of(bid)}
    boards = {str(b["id"]): b.get("name") or "A board" for b in cd.boards_of(bid)} if who["boards"] else {}
    items = []
    for d in sorted(docs, key=lambda x: (x.get("title") or "").lower()):
        did = str(d["id"])
        if did not in now_n:
            continue
        mine = reads.get(did) or {}
        items.append({"id": did, "title": d.get("title") or "A document", "short": d.get("short") or "",
                      "ask": d.get("ask") or "have", "n": now_n[did], "since": _day(since.get(did)),
                      "read_at": mine.get("at"), "how": mine.get("how"), "must": bool(d.get("must_read")),
                      "audience": d.get("audience"), "teams": [str(t) for t in d.get("audience_teams") or []],
                      "board": str(d.get("audience_board") or "")})
    placed = set()
    for i in items:
        if can_agree(i, me) and i["audience"] in ("teams", "board") and not i["read_at"]:
            team = next((teams[t] for t in i["teams"] if t in who["teams"] and t in teams), "")
            out["waiting"].append({**i, "where": team or boards.get(i["board"], "")})
            placed.add(i["id"])
    out["waiting"].sort(key=lambda i: (not i["must"], i["title"].lower()))
    out["everyone"] = [i for i in items if i["audience"] == "everyone" and i["id"] not in placed]
    for tid in sorted(who["teams"], key=lambda t: teams.get(t, "").lower()):
        mine = [i for i in items if i["audience"] == "teams" and tid in i["teams"] and i["id"] not in placed]
        if mine and tid in teams:
            out["groups"].append({"name": teams[tid], "kind": "team", "docs": mine})
            placed.update(i["id"] for i in mine)
    for b in sorted(who["boards"], key=lambda b: boards.get(b, "").lower()):
        mine = [i for i in items if i["audience"] == "board" and i["board"] == b and i["id"] not in placed]
        if mine:
            out["groups"].append({"name": boards.get(b, "Your board"), "kind": "board", "docs": mine})
            placed.update(i["id"] for i in mine)
    return out


def find(biz: Dict[str, Any], me: Dict[str, Any], q: str) -> List[Dict[str, Any]]:
    """The passages that hold every word asked, only in what this member may see (the office's own search, with
    the member's wall)."""
    import church_documents as cd
    who = _theirs(str(biz["id"]), str(me["id"]))
    return cd.search({"biz": biz}, q, sees=who["sees"]).get("hits") or []


def entry(biz: Dict[str, Any], me: Dict[str, Any]) -> Optional[Dict[str, int]]:
    """{total, waiting} for Connect's More row and Me's door; None when there's nothing to show or it couldn't be
    read (the row hides, never an error on Connect). Kept two minutes per member."""
    key = f"{biz.get('id')}|{me.get('id')}"
    hit = _ENTRY.get(key)
    if hit and time.monotonic() - hit[0] < ENTRY_TTL:
        return hit[1]
    got: Optional[Dict[str, int]] = None
    try:
        if church_open(biz) and not _in_kids():
            lib = library(biz, me)
            total = len(lib["waiting"]) + len(lib["everyone"]) + sum(len(g["docs"]) for g in lib["groups"])
            got = {"total": total, "waiting": len(lib["waiting"])} if total else None
    except Exception as e:  # noqa: BLE001 — Connect never waits on this
        logger.warning(f"documents entry not read: {type(e).__name__}")
        return None
    if len(_ENTRY) > 5000:
        _ENTRY.clear()
    _ENTRY[key] = (time.monotonic(), got)
    return got


def forget(biz: Dict[str, Any], me: Dict[str, Any]) -> None:
    _ENTRY.pop(f"{biz.get('id')}|{me.get('id')}", None)


def reader(biz: Dict[str, Any], me: Dict[str, Any], doc_id: str) -> Optional[Dict[str, Any]]:
    """One document as this member reads it, or None when it isn't theirs to see (or isn't there)."""
    import church_documents as cd
    bid, cid = str(biz["id"]), str(me["id"])
    if not _ID.match(doc_id or ""):
        return None
    rows = cd._need(f"/church_documents?business_id=eq.{cd._q(bid)}&id=eq.{cd._q(doc_id)}&select={cd.FIELDS}&limit=1")
    who = _theirs(bid, cid)
    if not rows or not who["sees"](rows[0]):
        return None
    doc = rows[0]
    current, coming = cd.in_effect(cd.versions_of(bid, [doc_id]), cd._today(bid))
    if not current:
        return {"doc": doc, "current": None, "until": cd.day_words(cd._day((coming or {}).get("effective_on")))}
    n = int(current["n"])
    got = cd._need(f"/church_document_versions?business_id=eq.{cd._q(bid)}&document_id=eq.{cd._q(doc_id)}"
                   f"&n=eq.{n}&select=body&limit=1")
    mine = cd.person_reads(bid, {doc_id: n}, contact_id=cid).get(doc_id)
    if not mine and doc.get("audience") == "everyone" and "@" in str(me.get("email") or ""):
        mine = cd.twin_read(biz, doc_id, n, contact_email=str(me["email"]))   # read as an office login: once
    if not mine and doc.get("audience") == "board":
        mine = _as_board_login(bid, cid, {doc_id: n}).get(doc_id)
    team = None
    led = [t for t in (doc.get("audience_teams") or []) if str(t) in who["leads"]] if doc.get("audience") == "teams" else []
    if led and asked(doc):
        team = team_reads(bid, doc_id, n, [str(t) for t in led], sign=doc.get("ask") == "sign")
    return {"doc": doc, "current": current, "body": (got[0].get("body") if got else "") or "",
            "file": cd.links(bid, doc_id, current), "mine": mine, "team": team}


def team_reads(biz_id: str, doc_id: str, n: int, team_ids: List[str], *, sign: bool = False) -> Dict[str, Any]:
    """What a team's leader sees: each person on the teams they lead that a document is for, and whether (and
    when) they've read version n. Only that: never anyone else's, never more about them. A document to sign
    leaves out anyone under 18 by their birthday, as the office's list does (cd.under_18): they never sign it."""
    import church_documents as cd
    teams = {str(t["id"]): t.get("name") or "Your team" for t in cd.teams_of(biz_id)}
    people: List[str] = []
    for gid in team_ids:
        for r in cd._all(f"/group_members?business_id=eq.{cd._q(biz_id)}&group_id=eq.{cd._q(gid)}"
                         "&select=group_id,contact_id", key="contact_id"):
            c = str(r.get("contact_id") or "")
            if c and c not in people:
                people.append(c)
    if sign and people:
        young = cd.under_18(biz_id, people)
        people = [c for c in people if c not in young]
    names = cd._names(biz_id, people)
    reads = {str(r.get("contact_id")): r for r in cd.reads_of(biz_id, {doc_id: n}) if r.get("contact_id")}
    rows = sorted(({"name": names.get(c, "Someone on the team"), "at": (reads.get(c) or {}).get("at"),
                    "how": (reads.get(c) or {}).get("how")} for c in people),
                  key=lambda p: (bool(p["at"]), p["name"].lower()))
    return {"names": [teams.get(t, "Your team") for t in team_ids], "people": rows,
            "read": sum(1 for p in rows if p["at"])}


def tick(biz: Dict[str, Any], me: Dict[str, Any], doc_id: str, n: Any, *, youth_space: Optional[bool] = None) -> str:
    """The member says they've read (or agree to) the version they were shown. "ok", "newer" (another version came
    into effect since), "gone" (not theirs, or nothing asked), "young" (a document to sign, under 18: K2)."""
    import church_documents as cd
    got = reader(biz, me, doc_id)
    if not got or not got.get("current") or not asked(got["doc"]):
        return "gone"
    if not can_agree(got["doc"], me, youth_space=youth_space):
        return "young"
    try:
        shown = int(str(n))
    except (TypeError, ValueError):
        return "gone"
    if shown != int(got["current"]["n"]):
        return "newer"
    if got.get("mine"):
        return "ok"
    cd.record_read(str(biz["id"]), doc_id, shown, name=cd._plain(me.get("name"))[:120] or "A member", how="tick",
                   contact_id=str(me["id"]))
    forget(biz, me)
    return "ok"


# ─── The words, as a page ─────────────────────────────────────────────

def part_id(heading: str) -> str:
    """A part's anchor, from its heading: the same for the reader and for a search hit's link."""
    return "p-" + (re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")[:60] or "part")


_NUMBERED = re.compile(r"^(?:\d{1,2}[.)]|[a-zA-Z][.)]|\(\w{1,3}\))\s")
_SUB_ITEM = re.compile(r"^(?:[a-z][.)]|\([a-z]{1,3}\))\s")          # 'a.', '(iv)': a step in, under its number


def words_html(body: str, source: str) -> Tuple[str, List[Tuple[str, str]]]:
    """(the words as paragraphs, lists and part headings; [(anchor, heading)] for the jumps). Typed words mark a
    heading with '# ' (a sub-heading '## '); words read from a file also count a line that looks like one (ARTICLE
    IV, ALL CAPS). When there are both, the jumps are the parts ('# ') alone. A numbered item hangs its number."""
    import church_documents as cd
    out: List[str] = []
    parts: List[Tuple[str, str]] = []
    tops: List[Tuple[str, str]] = []
    seen: set = set()
    items: List[str] = []

    def flush() -> None:
        if items:
            out.append("<ul>" + "".join(f"<li>{_e(i)}</li>" for i in items) + "</ul>")
            items.clear()
    for line in (body or "").replace("\f", "\n").split("\n"):
        s = line.strip()
        if not s:
            flush()
            continue
        heading = s.lstrip("#").strip() if s.startswith("#") else (s if source in ("pdf", "docx") and cd._is_heading(s) else "")
        if heading:
            flush()
            pid = part_id(heading)
            if pid in seen:
                k = 2
                while f"{pid}-{k}" in seen:
                    k += 1
                pid = f"{pid}-{k}"
            seen.add(pid)
            parts.append((pid, cd._plain(heading)[:cd.HEADING_MAX]))
            if s.startswith("##"):
                out.append(f'<h3 id="{_e(pid)}">{_e(heading)}</h3>')
            else:
                tops.append(parts[-1])
                out.append(f'<h2 id="{_e(pid)}">{_e(heading)}</h2>')
        elif re.match(r"^[-*•]\s+", s):
            items.append(re.sub(r"^[-*•]\s+", "", s))
        else:
            flush()
            kind = ("cdm-item cdm-sub" if _SUB_ITEM.match(s) else "cdm-item") if _NUMBERED.match(s) else ""
            out.append(f'<p class="{kind}">{_e(s)}</p>' if kind else f"<p>{_e(s)}</p>")
    flush()
    return "".join(out), (tops if tops and len(tops) < len(parts) else parts)


def short_html(short: str) -> str:
    lines = [re.sub(r"^[-*•]\s+", "", x.strip()) for x in (short or "").split("\n") if x.strip()]
    if not lines:
        return ""
    inner = (f"<p>{_e(lines[0])}</p>" if len(lines) == 1 else
             "<ul>" + "".join(f"<li>{_e(x)}</li>" for x in lines) + "</ul>")
    return f'<section class="cdm-short" id="cdm-short" aria-label="In short"><b>In short</b>{inner}</section>'


def _row(i: Dict[str, Any], *, waiting: bool = False) -> str:
    import member_app_ui as ui
    sub = i.get("where") or (f"Version {int(i['n'])}" + (f" · {i['since']}" if i.get("since") else ""))
    if waiting:
        end = f'<span class="cdm-pill">{"Agree" if i["ask"] == "sign" else "Read"}</span>'
    elif i.get("read_at"):
        said = ("Signed" if i.get("how") == "esign" else "Agreed" if i["ask"] == "sign" else "Read")
        end = f'<span class="cdm-st">{ui.icon("check", 15)}{_e(said)} {_e(_day(i["read_at"]))}</span>'
    else:
        end = f'<span class="cdm-go">{ui.icon("chevron", 18)}</span>'
    return (f'<li><a class="cdm-row" href="/my/documents/{_e(i["id"])}"><span class="cdm-ic">{ui.icon("doc", 18)}</span>'
            f'<span class="cdm-t"><strong>{_e(i["title"])}</strong><span>{_e(sub)}</span></span>{end}</a></li>')


def _flash(request: Request) -> str:
    done = DONE.get(request.query_params.get("done") or "")
    err = ERRORS.get(request.query_params.get("err") or "")
    if err:
        return f'<p class="mp-err mp-flash" role="alert">{_e(err)}</p>'
    return f'<p class="mp-ok mp-flash" role="status">{_e(done)}</p>' if done else ""


def _back() -> Tuple[str, str]:
    import member_lumen
    return ("/my/connect", "Connect") if member_lumen.page() else ("/my/me", "Me")


def render_library(biz: Dict[str, Any], site, request: Request, me: Dict[str, Any], lib: Optional[Dict[str, Any]],
                   q: str, hits: Optional[List[Dict[str, Any]]]) -> str:
    import member_app_ui as ui
    from member_portal import _shell
    church = (biz.get("name") or "").strip() or "your church"
    head = (f'<h1 class="cdm-h">Church documents</h1><p class="cdm-sub">What {_e(church)} has written down for you: '
            f"what's for everyone, and what's for the teams you serve on.</p>")
    search = (f'<form class="cdm-find" role="search" method="get" action="/my/documents">{ui.icon("search", 18)}'
              f'<label class="mp-sr" for="cdm-q">Search the church\'s documents</label>'
              f'<input class="mp-input" id="cdm-q" type="search" name="q" value="{_e(q)}" maxlength="{Q_MAX}" '
              f'placeholder="Search the church\'s documents" autocomplete="off" enterkeyhint="search"></form>')
    parts: List[str] = [head, _flash(request), search]
    if q:
        if hits is None:
            parts.append('<p class="mp-err" role="alert">The search couldn\'t run just now. Please try again in a moment.</p>')
        elif not hits:
            parts.append(f'<p class="cdm-none">Nothing in your church\'s documents says “{_e(q)}”. Try fewer words.</p>')
        else:
            rows = []
            for h in hits:
                href = f'/my/documents/{_e(h["doc_id"])}' + (f'#{_e(part_id(h["section"]))}' if h.get("section") else "")
                where = " · ".join(x for x in (h.get("section") or "", f'version {h["n"]}' if h.get("n") else "") if x)
                rows.append(f'<li><a class="cdm-row cdm-hit" href="{href}"><span class="cdm-ic">{ui.icon("doc", 18)}</span>'
                            f'<span class="cdm-t"><strong>{_e(h["title"])}</strong><span>{_e(where)}</span>'
                            f'<p>{_e(h.get("snippet") or "")}</p></span></a></li>')
            n = len(hits)
            parts.append(f'<h2 class="cdm-k">{n} {"place" if n == 1 else "places"} it says that</h2>'
                         f'<ul class="cdm-list">{"".join(rows)}</ul>')
        parts.append('<p class="cdm-none"><a class="mp-link" href="/my/documents">See all your documents</a></p>')
    elif lib is None:
        parts.append('<p class="mp-err" role="alert">Your church\'s documents couldn\'t load just now. Please try again in a '
                     'moment.</p>')
    else:
        if lib["waiting"]:
            parts.append(f'<section class="cdm-wait" aria-labelledby="cdm-w"><h2 class="cdm-k" id="cdm-w">Waiting on you</h2>'
                         f'<ul class="cdm-list">{"".join(_row(i, waiting=True) for i in lib["waiting"])}</ul></section>')
        if lib["everyone"]:
            parts.append(f'<section aria-labelledby="cdm-e"><h2 class="cdm-k" id="cdm-e">For everyone</h2>'
                         f'<ul class="cdm-list">{"".join(_row(i) for i in lib["everyone"])}</ul></section>')
        for k, g in enumerate(lib["groups"]):
            label = f'For your team · {g["name"]}' if g["kind"] == "team" else f'For the {g["name"]}'
            parts.append(f'<section aria-labelledby="cdm-g{k}"><h2 class="cdm-k" id="cdm-g{k}"><i aria-hidden="true"></i>'
                         f'{_e(label)}</h2><ul class="cdm-list">{"".join(_row(i) for i in g["docs"])}</ul></section>')
        if not (lib["waiting"] or lib["everyone"] or lib["groups"]):
            parts.append(f'<p class="cdm-none">Nothing here yet. When {_e(church)} shares a document with everyone, or '
                         f'with a team you serve on, it shows here.</p>')
    body = f'<style>{CSS}</style><div class="cdm-wide">{"".join(p for p in parts if p)}</div>'
    return _shell(biz, site, "Church documents", body, tab="documents", who=me, back=_back())


def render_reader(biz: Dict[str, Any], site, request: Request, me: Dict[str, Any], got: Dict[str, Any], *,
                  preview: bool) -> str:
    import church_documents as cd
    import member_app_ui as ui
    from member_portal import _shell
    doc, current = got["doc"], got.get("current")
    title = doc.get("title") or "A document"
    head = f'<h1 class="cdm-h">{_e(title)}</h1>'
    if not current:
        until = got.get("until")
        body = (f'{head}<p class="cdm-none">Nothing to read yet{f": it takes effect {_e(until)}" if until else ""}.</p>')
        return _shell(biz, site, title, f'<style>{CSS}</style><div class="cdm-wide">{body}</div>', tab="documents",
                      who=me, back=("/my/documents", "Church documents"))
    n = int(current["n"])
    since = _day(current.get("effective_on"))
    meta = f'<p class="cdm-meta">Version {n}{f" · in effect {_e(since)}" if since else ""}</p>'
    words, parts = ("", [])
    if not current.get("scanned"):
        shaped, _, how = cd.reading_of(got.get("body") or "", current.get("source") or "typed")
        words, parts = words_html(shaped, how)
    short = short_html(doc.get("short") or "")
    jumps = ""
    if parts:
        links = ([f'<a href="#cdm-short">In short</a>'] if short else []) + [
            f'<a href="#{_e(pid)}">{_e(h)}</a>' for pid, h in parts[:24]]
        jumps = f'<nav class="cdm-jump" aria-label="Parts of this document">{"".join(links)}</nav>'
    f = got.get("file")
    if current.get("scanned") or (not words and f):
        what = ("This one is a scan, so it opens as the PDF." if current.get("scanned") else "It opens as the file.")
        page = (f'<div class="cdm-words cdm-file"><p>{_e(what)}</p>'
                + (f'<a class="mp-go mp-go-2" href="{_e(f["view_url"])}" target="_blank" rel="noopener">'
                   f'{"Open the PDF" if (f.get("mime") or "").endswith("pdf") else "Open it"}</a>' if f and f.get("view_url") else
                   '<p class="mp-err">The file couldn\'t be opened just now. Please try again in a moment.</p>') + '</div>')
    else:
        page = f'<article class="cdm-words">{words or "<p>There are no words in this version.</p>"}</article>'
        if f and f.get("view_url"):
            page += (f'<p class="cdm-none"><a class="mp-link" href="{_e(f["view_url"])}" target="_blank" rel="noopener">'
                     f'See the original</a></p>')
    act = ""
    mine = got.get("mine")
    sign = doc.get("ask") == "sign"
    if mine:
        how = mine.get("how")
        said = (f"You signed version {n} on {_day(mine.get('at'))}." if how == "esign" else
                f"You read version {n} with your room request on {_day(mine.get('at'))}." if how == "room_request" else
                f"You agreed to version {n} on {_day(mine.get('at'))}." if sign else
                f"You read version {n} on {_day(mine.get('at'))}.")
        act = f'<p class="cdm-done">{ui.icon("check", 17)}<span>{_e(said)}</span></p>'
    elif sign and not can_agree(doc, me):
        act = f'<p class="cdm-none">{_e(YOUNG)}</p>'                       # under 18: reading only (K2)
    elif asked(doc) and not preview:
        box = (f"I agree to the {title}, version {n}." if sign else f"I've read the {title}, version {n}, and I'll follow it.")
        note = ('<small>We keep your name, the version and the time.</small>' if sign else "")
        act = (f'<form class="cdm-act" method="post" action="/my/documents/{_e(doc["id"])}/read">'
               f'<input type="hidden" name="n" value="{n}"><label class="mp-check"><input type="checkbox" name="agree" '
               f'value="yes" required> {_e(box)}</label>{note}'
               f'<button class="mp-go" type="submit">{"I agree to this" if sign else "Done"}</button></form>')
    team = ""
    t = got.get("team")
    if t:
        def said(p: Dict[str, Any]) -> str:
            if not p["at"]:
                return '<span>Not yet</span>'
            word = "Signed" if p.get("how") == "esign" else "Agreed" if sign else "Read"
            return f'<span class="ok">{word} {_e(_day(p["at"]))}</span>'
        rows = "".join(f'<li><b>{_e(p["name"])}</b>{said(p)}</li>' for p in t["people"])
        team = (f'<section class="cdm-team" aria-labelledby="cdm-tm"><h2 id="cdm-tm">Your team · {_e(", ".join(t["names"]))}</h2>'
                f'<p>{t["read"]} of {len(t["people"])} {"have agreed to" if sign else "have read"} version {n}. You see who has, '
                f'and nothing else.</p><ul>{rows}</ul></section>')
    body = f'{head}{meta}{_flash(request)}{jumps}{short}{page}{act}{team}'
    return _shell(biz, site, title, f'<style>{CSS}</style><div class="cdm-wide">{body}</div>', tab="documents", who=me,
                  back=("/my/documents", "Church documents"))


# ─── The routes ───────────────────────────────────────────────────────

async def serve(request: Request, biz: Dict[str, Any], site, me: Dict[str, Any], sub: str, *, preview: bool = False):
    """GET /my/documents and /my/documents/{id}: (html, status), or a redirect when it isn't open here."""
    from member_portal import _SECURE_HEADERS
    if _in_kids() or not await asyncio.to_thread(church_open, biz):
        return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
    if sub == "/my/documents":
        q = re.sub(r"\s+", " ", str(request.query_params.get("q") or "")).strip()[:Q_MAX]
        lib = hits = None
        try:
            if q:
                hits = await asyncio.to_thread(find, biz, me, q)
            else:
                lib = await asyncio.to_thread(library, biz, me)
        except Exception as e:  # noqa: BLE001 — said, never a blank page
            logger.warning(f"member documents not read: {type(e).__name__}")
            return render_library(biz, site, request, me, None, q, None), 503
        return render_library(biz, site, request, me, lib, q, hits), 200
    doc_id = sub[len("/my/documents/"):].strip("/")
    try:
        got = await asyncio.to_thread(reader, biz, me, doc_id)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"member document not read: {type(e).__name__}")
        return render_library(biz, site, request, me, None, "", None), 503
    if not got:
        return RedirectResponse("/my/documents", status_code=303, headers=_SECURE_HEADERS)
    return render_reader(biz, site, request, me, got, preview=preview), 200


def _go(doc_id: str, **q: str) -> RedirectResponse:
    from urllib.parse import urlencode
    from member_portal import _SECURE_HEADERS
    target = f"/my/documents/{doc_id}" if _ID.match(doc_id or "") else "/my/documents"
    return RedirectResponse(f"{target}?{urlencode(q)}" if q else target, status_code=303, headers=_SECURE_HEADERS)


@router.post("/my/documents/{doc_id}/read", include_in_schema=False)
async def read_it(request: Request, doc_id: str):
    import church_follow_up as cfu
    from member_portal_church import _signed_in
    church, me, unavailable = await _signed_in(request)
    if unavailable:
        return _go(doc_id, err="preview" if unavailable == "preview" else "error")
    if not me or not cfu.is_church(church["business"]):
        return _go("")
    biz = church["business"]
    if not await asyncio.to_thread(church_open, biz):
        return _go("")
    import rate_limit
    if not rate_limit.allow_strict("member_action", f"{biz['id']}|{me['id']}"):
        return _go(doc_id, err="slow")
    form = await request.form()
    if str(form.get("agree") or "") != "yes":
        return _go(doc_id, err="tick")
    try:
        import member_spaces as msp
        ctx = await msp.resolve_async(biz["id"], me, request.cookies.get(msp.COOKIE) or "")   # this post's space
        out = await asyncio.to_thread(tick, biz, me, doc_id, form.get("n"), youth_space=ctx.get("space") == "youth")
    except Exception as e:  # noqa: BLE001
        print(f"[member_documents] read not kept: {type(e).__name__}", flush=True)
        return _go(doc_id, err="error")
    if out == "gone":
        return _go("")
    if out in ("newer", "young"):
        return _go(doc_id, err=out)
    import church_documents as cd
    sign = False
    try:
        rows = cd._need(f"/church_documents?business_id=eq.{cd._q(str(biz['id']))}&id=eq.{cd._q(doc_id)}&select=ask&limit=1")
        sign = bool(rows) and rows[0].get("ask") == "sign"
    except Exception:  # noqa: BLE001 — only the thank-you's words
        pass
    return _go(doc_id, done="agreed" if sign else "read")
