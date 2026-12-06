"""church_role_courses.py — a short course for each role, made from its playbook (mission M-15 PR 6).

Kevin, 2026-12-02 (kai/reviews/M-15-chief-guidebook.md section 8b): "When someone is given a role, the system
makes a short course from that role's playbook in the existing Classes & discipleship (Course Studio), and
enrolls them."

    What's in it ........ the same parts as "teach me my role" (church_playbooks.lesson), so Chief and the course
                          teach the same thing: 1 the role, 2 your week, 3 where it's done, 4 one real thing (with
                          the first week's checklist as its workbook), 5 who to go to; then three quick questions
                          (one right is a pass, and they can try again: never graded harshly)
    Built once ........... per role, per church: the second person given "Greeter" is enrolled in the same course.
                           church_role_courses (APPLY-2026-12-02-church-role-courses.sql) keeps which course is
                           which role's, and a fingerprint of what was written. An edited course is never written
                           over; the course list (GET /church/role-courses) says when the playbook it came from
                           has changed since
    Given a role ......... a leader role said yes to (church_leader_roles), a group's leader row (group_members),
                           or a serving place (serve_trained), in the last RECENT_DAYS. Anyone given a role before
                           the switch opened isn't enrolled after the fact
    Finished ............. a serving place's course finished moves them from "learning" to "trained" on that
                           place (serve_trained.level); trained is never moved back
    Taken anywhere ....... the member app's Classes page and the office's Classes, through the existing
                           enrollments (academy_enrollments); the course is published, private and not self-join
    The church's papers .. each church document in effect that shows up in a role's course (church_documents,
                           place role_course), for everyone at church or for the role's team, is a reading lesson
                           before the questions: its In short, and its Lesson resource opens it in the members app,
                           where they say they've read it (M-17). Those lessons are the documents', not the
                           playbook's, so they're left out of the fingerprints (an edit is still only the church's)

No model call: every word comes from the playbook (church_playbooks), which comes from the church's records.
Switched by CHURCH_ROLE_COURSES (default owner: Love City), needing CHIEF_ROLE_PLAYBOOKS open too. Nothing here
writes until Kevin has applied the SQL: a church_role_courses read that fails is "not yet", every time.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import quote

from fastapi import APIRouter, Depends

from business_access import business_access

router = APIRouter(prefix="/church", tags=["church"])

RECENT_DAYS = 14           # a role given within this many days gets its course
FINISHED_DAYS = 30         # finished courses looked at for "trained"
PASS_SCORE = 34            # one right of three
OWNS_IN_LESSON = 5
CHECKLIST_MAX = 6


def mode() -> str:
    m = (os.environ.get("CHURCH_ROLE_COURSES") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(biz: Any) -> bool:
    """On for this church: this switch, and role playbooks (the course is made from one)."""
    bid = biz.get("id") if isinstance(biz, dict) else biz
    m = mode()
    if m == "off":
        return False
    import chief_whos_who
    if not chief_whos_who.playbooks_open(bid):
        return False
    if m == "on":
        return True
    import member_asks
    return member_asks.platform_church(bid)


# ── reads and writes (one place, so a test can stand in for the database) ──

def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _get(path: str) -> Optional[Any]:
    import sb_clients
    return sb_clients.sb_get_as_service(path)


def _post(path: str, body: Any, prefer: str = "return=representation") -> Optional[Any]:
    """None is a failed write. sb_clients also answers None for an empty success body, so every write here that
    is checked asks for return=representation: never return=minimal (2026-12-05, see build)."""
    import sb_clients
    return sb_clients.sb_post_as_service(path, body, prefer=prefer)


def _patch(path: str, body: Dict[str, Any]) -> Optional[Any]:
    import sb_clients
    return sb_clients.sb_patch_as_service(path, body)


def _delete(path: str) -> bool:
    import sb_clients
    return sb_clients.sb_delete_as_service(path)


# ── the course, from one playbook block ──────────────────────────────

def name_of(block: Dict[str, Any]) -> str:
    """The role's own name: the words in quotes in the block's title ("the role “Greeter”" → Greeter)."""
    m = re.search(r"“([^”]+)”", str(block.get("title") or ""))
    return m.group(1).strip() if m else str(block.get("title") or "your role").strip()


def course_title(block: Dict[str, Any]) -> str:
    name = name_of(block)
    kind = block.get("kind")
    if kind == "group":
        return f"Your role: leading {name}"
    if kind == "place":
        return f"Your role: serving as {name}"
    return f"Your role: {name}"


def _bullets(lines: Sequence[str]) -> str:
    return "\n".join(f"- {str(x).rstrip('.')}." for x in dict.fromkeys(l for l in lines if l))


def checklist(block: Dict[str, Any]) -> List[str]:
    """The first week's tasks, from the playbook: find the page, try what's theirs, ask a question."""
    tasks: List[str] = []
    where = [w for w in block.get("where") or [] if w]
    if where:
        tasks.append(f"Find {where[0]} in the menu and open it")
    for o in (block.get("owns") or [])[:3]:
        tasks.append(f"Try it once: {str(o).rstrip('.')[:1].lower()}{str(o).rstrip('.')[1:]}")
    up = next((a for a in block.get("answers") or [] if str(a).startswith("You answer to ")), "")
    tasks.append(f"Ask {up[len('You answer to '):]} one question about the role" if up
                 else "Ask your leader one question about the role")
    return tasks[:CHECKLIST_MAX]


# Wrong answers for the questions, from no particular church: plainly not the role's.
OTHER_THINGS = ("Changing the church's giving records", "Writing the Sunday sermon", "Approving the church's budget",
                "Setting the church's bank details")
OTHER_PLACES = ("Bookkeeping, in Money", "Payroll, in Money", "The church's bank, in Money", "Settings, Billing")


def _choice(qid: str, prompt: str, right: str, wrong: Sequence[str]) -> Optional[Dict[str, Any]]:
    others = [w for w in dict.fromkeys(wrong) if w and w.lower() != right.lower()][:2]
    if not right or len(others) < 2:
        return None
    slot = int(hashlib.sha1(qid.encode() + right.encode()).hexdigest(), 16) % 3   # the same place every build
    options = list(others)
    options.insert(slot, right)
    return {"id": qid, "prompt": prompt, "kind": "choice", "options": options, "correct": slot, "required": True}


def questions(block: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Up to three questions, each answered by the lessons: what's yours, where it's done, what isn't yours."""
    owns = [str(o).rstrip(".") for o in block.get("owns") or [] if o]
    never = [str(n).rstrip(".") for n in block.get("never") or [] if n]
    where = [str(w).rstrip(".") for w in block.get("where") or [] if w]
    out = [
        _choice("yours", "Which of these is part of your role?", owns[0] if owns else "",
                [n for n in never] + list(OTHER_THINGS)),
        _choice("where", "Where is it done?", where[0] if where else "", [p for p in OTHER_PLACES if p not in where]),
        _choice("not-yours", "Which of these isn't yours?", never[0] if never else "", owns[1:] + owns[:1]),
    ]
    return [q for q in out if q]


def lessons(block: Dict[str, Any], can: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """The course's lessons, in order: each {title, lesson_type, duration_minutes, content, learning_design?}."""
    import church_playbooks as pb
    name = name_of(block)
    owns = list(block.get("owns") or [])[:OWNS_IN_LESSON]
    week = list(block.get("week") or [])
    where = [w for w in block.get("where") or [] if w]
    answers = list(block.get("answers") or [])
    never = list(block.get("never") or [])
    says = [pb.VERB_SAYS.get(v) or "" for v in can]
    out: List[Dict[str, Any]] = [
        {"title": "The role", "lesson_type": "reading", "duration_minutes": 2,
         "content": (str(block.get("short") or "").strip() + "\n\nWhat's yours:\n" + _bullets(owns)).strip()
         if owns else str(block.get("short") or f"What {name} is, at your church.").strip()},
        {"title": "Your week", "lesson_type": "reading", "duration_minutes": 1,
         "content": ("How the week goes:\n" + _bullets(week)) if week else
         "There are no set days for this role: it comes up as it's needed. Your leader will say when."},
        {"title": "Where it's done", "lesson_type": "reading", "duration_minutes": 2,
         "content": "\n\n".join(x for x in (
             ("In the system:\n" + _bullets(where)) if where else "",
             ("Chief can do these for you, if you ask:\n" + _bullets([s for s in says if s])) if any(says) else "",
         ) if x) or "Your leader will show you where this is done."},
        {"title": "One real thing", "lesson_type": "exercise", "duration_minutes": 5,
         "content": "Do one real piece of the role this week. The checklist is your first week: tick off what you've "
                    "done, and write a line about anything that wasn't clear.",
         "learning_design": {"version": 1, "workbook": {"title": "Your first week", "introduction":
                                                        "Write done, or a line about how it went.",
                                                        "prompts": checklist(block)}}},
        {"title": "Who to go to", "lesson_type": "reading", "duration_minutes": 1,
         "content": "\n\n".join(x for x in (
             ("Who to go to:\n" + _bullets(answers)) if answers else "Go to your leader with any question.",
             ("Not yours (someone else has these):\n" + _bullets(never)) if never else "",
         ) if x)},
    ]
    qs = questions(block)
    if qs:
        out.append({"title": "Three quick questions" if len(qs) == 3 else "Quick questions", "lesson_type": "exercise",
                    "duration_minutes": 2,
                    "content": "Pick the best answer to each. One right is a pass, and you can try again any time.",
                    "learning_design": {"version": 1, "questions": qs, "passing_score": PASS_SCORE}})
    return out


def document_lessons(business_id: str, team_ids: Sequence[str]) -> List[Dict[str, Any]]:
    """A reading lesson for each church document in effect that shows up in a role's course: for everyone at
    church, or for one of the role's teams. [] when Church documents isn't open here or couldn't be read: a
    course never waits on it."""
    try:
        import church_documents as cd
        if not cd.church_open(business_id) or not cd._ready(business_id):
            return []
        teams = {str(t) for t in team_ids if t}
        docs = [d for d in cd.documents_of(business_id) if d.get("status") == "in_effect"
                and "role_course" in (d.get("places") or [])
                and (d.get("audience") == "everyone"
                     or (d.get("audience") == "teams" and teams & {str(t) for t in d.get("audience_teams") or []}))]
        now_n = cd.currents(cd.versions_of(business_id, [str(d["id"]) for d in docs]), cd._today(business_id)) \
            if docs else {}
    except Exception as e:  # noqa: BLE001
        print(f"[role_courses] documents not read: {type(e).__name__}", flush=True)
        return []
    out: List[Dict[str, Any]] = []
    for d in sorted(docs, key=lambda x: str(x.get("title") or "").lower()):
        did = str(d["id"])
        if did not in now_n:
            continue
        title = str(d.get("title") or "The church's document").strip()
        then = {"sign": "Open it with the lesson's resource, read it, and tap I agree to this at the end.",
                "read": "Open it with the lesson's resource, read it, and tick I've read this at the end."}.get(
            str(d.get("ask") or ""), "Open it with the lesson's resource to read it.")
        out.append({"title": f"Read: {title}"[:120], "lesson_type": "reading", "duration_minutes": 3,
                    "content": "\n\n".join(x for x in (str(d.get("short") or "").strip(), then) if x),
                    "resource_url": f"/my/documents/{did}",
                    "learning_design": {"version": 1, "document": {"id": did, "n": now_n[did]}}})
    return out


def _is_document(row: Dict[str, Any]) -> bool:
    d = row.get("learning_design")
    return isinstance(d, dict) and isinstance(d.get("document"), dict)


def _lesson_keep(row: Dict[str, Any]) -> Dict[str, Any]:
    d = row.get("learning_design") or {}
    return {"title": row.get("title"), "content": row.get("content"), "learning_design": d or None}


def current_fingerprint(rows: Sequence[Dict[str, Any]]) -> str:
    """The lessons as they read today, fingerprinted the way spec_fingerprint fingerprints what was written: a
    difference is the church's edit."""
    keep = [_lesson_keep(r) for r in sorted(rows, key=lambda r: (r.get("sort_order") or 0, str(r.get("id"))))
            if not _is_document(r)]
    for k in keep:
        if not k["learning_design"]:
            k.pop("learning_design")
    return hashlib.sha1(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _spec_for_hash(spec: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The spec as the lessons read back (no learning_design key where there's none)."""
    out = []
    for l in spec:
        k = {"title": l["title"], "content": l["content"]}
        if l.get("learning_design"):
            k["learning_design"] = l["learning_design"]
        out.append(k)
    return out


def spec_fingerprint(spec: Sequence[Dict[str, Any]]) -> str:
    """What was written (or would be, from today's playbook)."""
    return hashlib.sha1(json.dumps(_spec_for_hash(spec), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ── who was given what ───────────────────────────────────────────────

def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def given(since: datetime, business_id: Optional[str] = None) -> Optional[List[Dict[str, Any]]]:
    """Roles given since then: [{business_id, contact_id, key, kind, ref}]. key is the role, per church:
    role:<role key>, group:<group id>, place:<position id>. None when a read fails."""
    t = _q(_iso(since))
    b = f"business_id=eq.{_q(business_id)}&" if business_id else ""
    roles = _get(f"/church_leader_roles?{b}status=eq.active&or=(answered_at.gte.{t},invited_at.gte.{t})"
                 "&select=business_id,contact_id,role&limit=500")
    leads = _get(f"/group_members?{b}role=eq.leader&created_at=gte.{t}&select=business_id,contact_id,group_id&limit=500")
    places = _get(f"/serve_trained?{b}created_at=gte.{t}&select=business_id,contact_id,position_id,level&limit=500")
    if not all(isinstance(x, list) for x in (roles, leads, places)):
        return None
    out: List[Dict[str, Any]] = []
    for r in roles:
        if r.get("contact_id") and r.get("role"):
            out.append({"business_id": str(r["business_id"]), "contact_id": str(r["contact_id"]),
                        "key": f"role:{r['role']}", "kind": "role", "ref": str(r["role"])})
    for r in leads:
        if r.get("contact_id") and r.get("group_id"):
            out.append({"business_id": str(r["business_id"]), "contact_id": str(r["contact_id"]),
                        "key": f"group:{r['group_id']}", "kind": "group", "ref": str(r["group_id"])})
    for r in places:
        if r.get("contact_id") and r.get("position_id"):
            out.append({"business_id": str(r["business_id"]), "contact_id": str(r["contact_id"]),
                        "key": f"place:{r['position_id']}", "kind": "place", "ref": str(r["position_id"])})
    return out


def _names(business_id: str, sigs: Sequence[Dict[str, Any]], defs: Sequence[Dict[str, Any]]) -> Dict[str, Tuple[str, str]]:
    """Each signal's role name (and a place's team), to find its block: key → (name, team)."""
    out: Dict[str, Tuple[str, str]] = {}
    b = _q(business_id)
    for s in sigs:
        if s["kind"] == "role":
            d = next((d for d in defs if str(d.get("key")) == s["ref"]), None)
            if d and d.get("title"):
                out[s["key"]] = (str(d["title"]).strip(), "")
    gids = sorted({s["ref"] for s in sigs if s["kind"] == "group"})
    pids = sorted({s["ref"] for s in sigs if s["kind"] == "place"})
    pos = _get(f"/serve_positions?business_id=eq.{b}&id=in.({','.join(_q(p) for p in pids)})&select=id,name,group_id") \
        if pids else []
    gids_all = sorted(set(gids) | {str(p.get("group_id")) for p in pos or [] if p.get("group_id")})
    groups = {str(g["id"]): str(g.get("name") or "").strip() for g in (_get(
        f"/groups?business_id=eq.{b}&id=in.({','.join(_q(g) for g in gids_all)})&select=id,name") or [])} \
        if gids_all else {}
    for g in gids:
        if groups.get(g):
            out[f"group:{g}"] = (groups[g], "")
    for p in pos or []:
        out[f"place:{p['id']}"] = (str(p.get("name") or "").strip(), groups.get(str(p.get("group_id"))) or "a Sunday team")
    return out


def match(kind: str, name: str, team: str, blocks: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The playbook block for this role among a person's blocks."""
    import church_playbooks as pb
    want = pb._plain(name).lower()
    for blk in blocks:
        if blk.get("kind") != kind or not want:
            continue
        if name_of(blk).lower() != want:
            continue
        if kind == "place" and team and f" on {pb._plain(team).lower()}" not in str(blk.get("title") or "").lower():
            continue
        return blk
    return None


# ── building and enrolling ───────────────────────────────────────────

MADE_LINE = "Made from your church's playbook for this role"   # in every role course's description


def _keep(business_id: str, key: str, block: Dict[str, Any], cid: str, built_hash: str) -> Optional[bool]:
    """Record which role this course is. True when recorded; False when the role already had one (the duplicate
    is skipped, so the answer is []); None when the write failed."""
    got = _post("/church_role_courses?on_conflict=business_id,role_key", {
        "business_id": business_id, "role_key": key, "course_id": cid, "kind": str(block.get("kind") or ""),
        "role_title": str(block.get("title") or ""), "built_hash": built_hash},
        prefer="resolution=ignore-duplicates,return=representation")
    if got is None:
        return None
    return bool(got)


def _drop(cid: str) -> None:
    """Take back a course this sweep made and couldn't finish: its lessons, then the course. A course that no
    role keeps is never left behind."""
    if not (_delete(f"/academy_lessons?course_id=eq.{_q(cid)}") and _delete(f"/academy_courses?id=eq.{_q(cid)}")):
        print("[role_courses] a course that wasn't finished couldn't be taken back", flush=True)


def _left_over(business_id: str, title: str, taken: Iterable[str]) -> Optional[str]:
    """A course made for this role before whose record never stuck: the oldest one with the role's title and the
    playbook's line that no role keeps. "" when there's none. None when it couldn't be read: then nothing is
    made, so a failed read can never become a second copy."""
    rows = _get(f"/academy_courses?business_id=eq.{_q(business_id)}&title=eq.{_q(title)}"
                "&select=id,description&order=created_at.asc&limit=1000")
    if not isinstance(rows, list):
        return None
    taken = {str(t) for t in taken}
    return next((str(r["id"]) for r in rows
                 if MADE_LINE in str(r.get("description") or "") and str(r.get("id")) not in taken), "")


def build(business_id: str, key: str, block: Dict[str, Any], can: Sequence[str] = (),
          taken: Iterable[str] = (), teams: Sequence[str] = ()) -> Optional[str]:
    """Make the course (published, private, not self-join) and its lessons, and keep which role it's for.
    The course id, or None when a write fails. A failed build takes its course back, and a course an earlier
    build left without a record is taken over instead of made again. 2026-12-05: the lessons were written with
    return=minimal, sb_clients answers that empty success with None, the build read it as a failure and the role
    was never recorded. So every sweep made the course again: 677 copies at Love City in a day and a half, until
    the class list was too long to read. `taken`: the course ids that roles already keep. The church's
    documents for the role's teams (`teams`, document_lessons) go in before the questions."""
    spec = lessons(block, can)
    title = course_title(block)
    old = _left_over(business_id, title, taken)
    if old is None:
        return None
    if old:
        rows = _get(f"/academy_lessons?course_id=eq.{_q(old)}"
                    "&select=id,title,content,learning_design,sort_order&order=sort_order.asc&limit=200")
        if not isinstance(rows, list) or not _keep(business_id, key, block, old, current_fingerprint(rows)):
            return None
        print(f"[role_courses] took over a {key.split(':')[0]} course left at {business_id[:8]}", flush=True)
        return old
    made = _post("/academy_courses", {
        "business_id": business_id, "title": title,
        "description": (f"{str(block.get('short') or '').strip()} {MADE_LINE}, "
                        "so it says what Chief says. Change any of it here; it's never written over.").strip(),
        "status": "published", "self_join": False, "private": True})
    course = (made[0] if isinstance(made, list) and made else made) if made else None
    cid = str((course or {}).get("id") or "")
    if not cid:
        return None
    at = next((i for i, l in enumerate(spec) if (l.get("learning_design") or {}).get("questions")), len(spec))
    every = spec[:at] + document_lessons(business_id, teams) + spec[at:]
    # Every row the same keys: PostgREST refuses a bulk insert whose rows' keys differ (PGRST102), and only a
    # document's lesson has a resource.
    rows = [{"course_id": cid, "business_id": business_id, "title": l["title"], "content": l["content"],
             "lesson_type": l["lesson_type"], "duration_minutes": l["duration_minutes"], "sort_order": n,
             "learning_design": l.get("learning_design") or {}, "resource_url": l.get("resource_url")}
            for n, l in enumerate(every)]
    if _post("/academy_lessons", rows) is None or not _keep(business_id, key, block, cid, spec_fingerprint(spec)):
        _drop(cid)
        return None
    print(f"[role_courses] built {key.split(':')[0]} course at {business_id[:8]}", flush=True)
    return cid


def enroll(business_id: str, course_id: str, contact_id: str) -> bool:
    """Enroll them once; someone who dropped the course isn't enrolled again (one row per course and person).
    return=representation, so an enrollment that went through is never read as failed ([] is a skipped repeat)."""
    got = _post("/academy_enrollments?on_conflict=course_id,contact_id", {
        "course_id": course_id, "business_id": business_id, "contact_id": contact_id, "status": "active"},
        prefer="resolution=ignore-duplicates,return=representation")
    return got is not None


def _kept(business_id: str) -> Optional[Dict[str, Dict[str, Any]]]:
    rows = _get(f"/church_role_courses?business_id=eq.{_q(business_id)}"
                "&select=role_key,course_id,kind,role_title,built_hash,built_at&limit=1000")
    return {str(r["role_key"]): r for r in rows} if isinstance(rows, list) else None


def _enrolled(business_id: str, course_ids: Sequence[str]) -> Optional[set]:
    if not course_ids:
        return set()
    rows = _get(f"/academy_enrollments?business_id=eq.{_q(business_id)}&course_id=in.({','.join(_q(c) for c in course_ids)})"
                "&select=course_id,contact_id&limit=5000")
    return {(str(r["course_id"]), str(r["contact_id"])) for r in rows} if isinstance(rows, list) else None


def _person_blocks(biz: Dict[str, Any], pic: Any, defs: Sequence[Dict[str, Any]], contact_id: str) -> List[Dict[str, Any]]:
    import church_playbooks as pb
    import church_whos_who as ww
    key = pic.by_contact.get(str(contact_id))
    p = pic.people.get(key) if key else None
    if not p:
        return []
    blocks = pb._person_blocks(pic, {**p, "seat": None, "duties": []}, defs, ww._plain(biz.get("name")) or "the church")
    for b in blocks:
        b["answers"] = list(b.get("answers") or [])
        if p.get("answers_to"):
            b["answers"].insert(0, f"You answer to {p['answers_to']}")
    return blocks


def _teams_of(business_id: str, sig: Dict[str, Any]) -> List[str]:
    """The team a role is on, for its documents: a group leader's group, a serving place's team; a church
    role has none (its course gets the documents for everyone)."""
    if sig["kind"] == "group":
        return [sig["ref"]]
    if sig["kind"] == "place":
        rows = _get(f"/serve_positions?business_id=eq.{_q(business_id)}&id=eq.{_q(sig['ref'])}&select=id,group_id&limit=1")
        return [str(r["group_id"]) for r in rows or [] if r.get("group_id")]
    return []


def _defs(biz: Dict[str, Any]) -> List[Dict[str, Any]]:
    try:
        import church_over as co
        return list(co.Church(biz).defs or [])
    except Exception:  # noqa: BLE001 — without the role library a church role's course waits
        return []


def church_sweep(biz: Dict[str, Any], sigs: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    """One church: a course for each role given that has none yet, then each person enrolled in theirs."""
    bid = str(biz["id"])
    done = {"built": 0, "enrolled": 0, "waiting": 0}
    kept = _kept(bid)
    if kept is None:
        done["waiting"] = len(sigs)          # the table isn't there yet (Kevin applies the SQL), or a read failed
        return done
    need = [s for s in sigs if s["key"] not in kept]
    if need:
        import church_playbooks as pb
        import church_whos_who as ww
        pic = ww.picture(biz)
        defs = _defs(biz)
        names = _names(bid, need, defs)
        for s in need:
            if s["key"] in kept or s["key"] not in names:
                continue
            name, team = names[s["key"]]
            blk = match(s["kind"], name, team, _person_blocks(biz, pic, defs, s["contact_id"]))
            if not blk:
                continue
            can = pb.chief_can(blk.get("verbs") or [], bid)
            cid = build(bid, s["key"], blk, can, {str(v.get("course_id")) for v in kept.values()},
                        teams=_teams_of(bid, s))
            if cid:
                kept[s["key"]] = {"role_key": s["key"], "course_id": cid, "kind": blk.get("kind")}
                done["built"] += 1
    have = _enrolled(bid, sorted({str(kept[s["key"]]["course_id"]) for s in sigs if s["key"] in kept}))
    if have is None:
        return done
    for s in sigs:
        k = kept.get(s["key"])
        if not k or (str(k["course_id"]), s["contact_id"]) in have:
            continue
        if enroll(bid, str(k["course_id"]), s["contact_id"]):
            have.add((str(k["course_id"]), s["contact_id"]))
            done["enrolled"] += 1
    return done


def trained(biz: Dict[str, Any], now: datetime) -> int:
    """A serving place's course finished: learning → trained on that place. Never the other way."""
    bid = str(biz["id"])
    kept = _kept(bid) or {}
    places = {str(r["course_id"]): k.split(":", 1)[1] for k, r in kept.items() if k.startswith("place:")}
    if not places:
        return 0
    since = _q(_iso(now - timedelta(days=FINISHED_DAYS)))
    rows = _get(f"/academy_enrollments?business_id=eq.{_q(bid)}&course_id=in.({','.join(_q(c) for c in places)})"
                f"&status=eq.completed&completed_at=gte.{since}&select=course_id,contact_id&limit=2000")
    moved = 0
    for r in rows if isinstance(rows, list) else []:
        pos = places.get(str(r["course_id"]))
        if not pos:
            continue
        got = _patch(f"/serve_trained?business_id=eq.{_q(bid)}&position_id=eq.{_q(pos)}"
                     f"&contact_id=eq.{_q(r['contact_id'])}&level=eq.learning", {"level": "trained"})
        if isinstance(got, list) and got:
            moved += 1
    return moved


def sweep(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Every church with the switch open that gave a role lately. Never raises."""
    now = now or datetime.now(timezone.utc)
    out = {"ok": True, "churches": 0, "built": 0, "enrolled": 0, "trained": 0, "waiting": 0}
    try:
        if mode() == "off":
            return out
        sigs = given(now - timedelta(days=RECENT_DAYS))
        if sigs is None:
            return {**out, "ok": False}
        import sample_church
        sigs = sample_church.drop_samples(sigs)       # a sample church is never written to
        by: Dict[str, List[Dict[str, Any]]] = {}
        for s in sigs:
            by.setdefault(s["business_id"], []).append(s)
        if mode() == "owner":
            import member_asks
            by = {b: v for b, v in by.items() if member_asks.platform_church(b)}
        if not by:
            return out
        rows = _get(f"/businesses?id=in.({','.join(_q(b) for b in by)})&select=*")
        import church_follow_up as cfu
        for biz in rows if isinstance(rows, list) else []:
            try:
                if not cfu.is_church(biz) or not church_open(biz):
                    continue
                got = church_sweep(biz, by.get(str(biz["id"])) or [])
                out["churches"] += 1
                for k in ("built", "enrolled", "waiting"):
                    out[k] += got[k]
                out["trained"] += trained(biz, now)
            except Exception as e:  # noqa: BLE001 — one church never stops the rest
                print(f"[role_courses] a church's sweep failed: {type(e).__name__}", flush=True)
        return out
    except Exception as e:  # noqa: BLE001 — the scheduler keeps going
        print(f"[role_courses] sweep failed: {type(e).__name__}", flush=True)
        return {**out, "ok": False}


async def sweep_tick() -> Dict[str, Any]:
    import asyncio
    return await asyncio.to_thread(sweep)


# ── the list, for Course Studio ──────────────────────────────────────

def listing(biz: Dict[str, Any]) -> Dict[str, Any]:
    """Each role's course: who's in it, who finished, whether the church changed it, and whether the playbook
    it came from has changed since it was made."""
    bid = str(biz["id"])
    kept = _kept(bid)
    if kept is None:
        return {"on": True, "ready": False, "courses": []}
    if not kept:
        return {"on": True, "ready": True, "courses": []}
    ids = sorted({str(r["course_id"]) for r in kept.values()})
    lessons_now = _get(f"/academy_lessons?business_id=eq.{_q(bid)}&course_id=in.({','.join(_q(c) for c in ids)})"
                       "&select=id,course_id,title,content,learning_design,sort_order&limit=2000") or []
    enrolls = _get(f"/academy_enrollments?business_id=eq.{_q(bid)}&course_id=in.({','.join(_q(c) for c in ids)})"
                   "&select=course_id,status&limit=5000") or []
    by_course: Dict[str, List[Dict[str, Any]]] = {}
    for l in lessons_now:
        by_course.setdefault(str(l["course_id"]), []).append(l)
    pic = None
    defs: List[Dict[str, Any]] = []
    try:
        import church_whos_who as ww
        pic = ww.picture(biz)
        defs = _defs(biz)
    except Exception:  # noqa: BLE001 — without the who's who, "changed since" isn't said
        pic = None
    out = []
    for key, r in sorted(kept.items(), key=lambda kv: str(kv[1].get("role_title") or "")):
        cid = str(r["course_id"])
        edited = current_fingerprint(by_course.get(cid, [])) != str(r.get("built_hash") or "")
        changed = None
        if pic is not None:
            changed = _changed(biz, pic, defs, r)
        mine = [e for e in enrolls if str(e.get("course_id")) == cid]
        out.append({"role_key": key, "course_id": cid, "kind": r.get("kind") or "", "role": r.get("role_title") or "",
                    "built_at": str(r.get("built_at") or "")[:10], "edited": edited, "playbook_changed": changed,
                    "enrolled": sum(1 for e in mine if e.get("status") != "dropped"),
                    "finished": sum(1 for e in mine if e.get("status") == "completed")})
    return {"on": True, "ready": True, "courses": out}


def _changed(biz: Dict[str, Any], pic: Any, defs: Sequence[Dict[str, Any]], row: Dict[str, Any]) -> Optional[bool]:
    """Whether the role's playbook now says something other than what the course was made from. None when no one
    holds the role today, so there's nothing to compare."""
    import church_playbooks as pb
    title = str(row.get("role_title") or "")
    for p in pic.people.values():
        if not p.get("contact_id"):
            continue
        for blk in _person_blocks(biz, pic, defs, str(p["contact_id"])):
            if str(blk.get("title") or "") == title:
                spec = lessons(blk, pb.chief_can(blk.get("verbs") or [], str(biz["id"])))
                return spec_fingerprint(spec) != str(row.get("built_hash") or "")
    return None


@router.get("/role-courses")
async def role_courses(business: Dict[str, Any] = Depends(business_access("admin"))):
    """The role courses, for Course Studio: {on: false} while the switch is closed here."""
    import asyncio
    import church_follow_up as cfu
    if not cfu.is_church(business) or not church_open(business):
        return {"on": False}
    return await asyncio.to_thread(listing, business)
