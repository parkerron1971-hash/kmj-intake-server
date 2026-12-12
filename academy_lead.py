"""academy_lead.py: someone over teachers runs a church's classes the way the owner does (M-21 step 2, CLASS_LEADS).

Kevin, 2026-12-08: "i want anyone over teachers to be able to do this" (start a class, publish it, enroll people),
"and also we oversee teachers so being able to do what I am doing is important." Before this every class write was
the owner's alone (the academy_*_owner policies): an office login could read a class but not start one, publish
it, enroll anyone, or put a teacher on it, and Chief refused them the same way ("Course content was not saved").

OVER TEACHERS (lead_for). The owner; at a church, an Admin login, or a Manager login the church itself put in Groups &
classes (business_users.areas, picked on Logins & areas). Kevin, 2026-12-11: "only assigned managers
should do all class stuff", so a Manager who sees the whole church, is in Groups & classes only by Chief's guess
(church_areas.my_areas), or is at a church with Who sees what off is not over teachers. A role or a seat that
can't be read is a no. A business that isn't a church keeps its owner alone, as before. A teacher
who isn't over teachers is unchanged: lessons, slides, homework and grading in their own classes, through
academy_can_teach.

REACH (in_reach). A class of this business that isn't private, or a private one the caller teaches; the owner
reaches every class. Every read and write names the business, so another church's class is never in reach, and a
class out of reach answers the same as one that doesn't exist.

MONEY. Nothing here sets a price or links a product (academy_courses.product_id stays the owner's, in Course
Studio). On a class with a price, publishing, unpublishing, enrolling and taking someone off are the owner's and
Admins' (the church's money logins); a Manager is told so. A class with no price works fully.

PRIVATE. Making a class private, or not: the owner, or someone over teachers who teaches it, so nobody hides a
class from themselves.

HOW IT LOOKS AND WHO CAN JOIN (Lead.settings). Kevin, 2026-12-11: Admins and Managers set a class's look
(academy_courses.look, supabase/APPLY-2026-12-10-class-look.sql) and who can join it (self_join, private) "only if
they are assigned to that area". Since OVER TEACHERS became the same assigned logins, every Lead that is ok has
settings; the check (WHO_SETS) stays so the two rules can never drift apart. Making a class private still also
needs PRIVATE.

THE SWITCH. CLASS_LEADS = off | owner (the platform owner's own churches, member_asks.platform_church; 2026-12-08)
| on (the default since 2026-12-09, Kevin's yes: every church, reach_social.church_here, and still the platform
owner's own businesses). Unset or blank is on, so owner or off is the rollback. A value it doesn't know is off. Off: every route answers 404 and Chief's class verbs run exactly the
code they ran before. The owner's own Chief path is the old one at every setting.

THE DATABASE (supabase/APPLY-2026-12-08-academy-lead.sql, applied by Kevin): academy_author_as,
academy_inspect_as, academy_save_deck_as and academy_grade_work_as, callable by the service role only. Until it's
applied those four uses answer NOT_READY and everything else works.

WHO DID WHAT. Every write a route makes goes in the audit log (academy.* verbs, authorized_by
over_teachers:<role>); Chief's turns are recorded by its own turn audit.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query

import academy_site
import sb_clients
from auth_supabase import UserSession
from business_access import business_access

logger = logging.getLogger("academy_lead")

router = APIRouter(prefix="/academy-lead", tags=["academy-lead"])

GROUPS = "groups_classes"
WHO_CAN = ("Starting, publishing and enrolling people in classes is for the owner, an Admin, or a Manager the church "
           "put in Groups & classes, on Logins & areas.")
CHIEF_WHO_CAN = (WHO_CAN + " A class's own teachers write its lessons, slides and homework in their teaching "
                 "workspace.")
CANT_READ = "Your login's role and areas couldn't be read just now, so nothing was changed. Try again in a minute."
CANT_READ_CLASSES = "The classes couldn't be read just now. Try again in a minute."
MONEY = ("This class has a price, so the owner or an Admin publishes it and adds or takes off its students. "
         "Its price stays with the owner.")
NOT_HERE = "That class isn't here."
NOT_READY = ("That part isn't ready here yet: it waits on a database update the owner applies. Everything else "
             "about the class works now.")
PRIVATE_WHO = "Only the owner, or someone over teachers who teaches this class, makes it private or not."
WHO_SETS = ("How a class looks and who can join it are set by the owner, an Admin, or a Manager the church put in "
            "Groups & classes.")
# A class's look, as Course setup saves it (solutionist-studio lib/classLook.ts lookRow).
LOOK_STYLES = ("brand", "paper", "glass", "gold")
LOOK_TEXT = ("regular", "large")
LOOK_KEYS = ("style", "accent", "ground", "text", "student_switch")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
# What kind of class it is, as Course setup saves it (solutionist-studio lib/classAbout.ts; academy_site.about_of).
ABOUT_MEETS = ("online_self", "online_live", "in_person", "hybrid")
ABOUT_KEYS = {"type": 60, "where": 200, "for": 160}
NO_EMAIL = "{name} has no email address yet. Add one on their contact, or copy their link and send it yourself."
NOT_OPEN_YET = "Publish the class first: its link opens once it's published."
EMAIL_FAILED = "The email didn't go out. Try again, or copy their link and send it yourself."
# Who can join and the look: only a Lead with settings changes these (HOW IT LOOKS AND WHO CAN JOIN).
SETTINGS_KEYS = ("self_join", "private", "look")
NOT_CHURCH = "Only the owner runs classes here."
LOGIN_EMAIL = "Your login has no email address, so you couldn't be put on the class as its teacher."

COURSE_COLS = ("id,business_id,title,description,status,cover_url,created_at,updated_at,drip_mode,product_id,"
               "grading_mode,passing_grade,self_join,opens_from,opens_tz,remind_live,record_live,private,look,about")
LESSON_COLS = ("id,course_id,business_id,title,content,video_url,sort_order,created_at,updated_at,lesson_type,"
               "duration_minutes,homework,resource_url,drip_offset_days,learning_design")
LESSON_TYPES = ("lesson", "video", "reading", "exercise")
DRIP_MODES = ("none", "weekly", "custom")
GRADING_MODES = ("completion", "percentage", "letter")
TEACHER_ROLES = ("teacher", "assistant")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
URL_RE = re.compile(r"^https?://[^\s/?#]+\S*$", re.I)
DESIGN_BYTES = 200_000
PEOPLE_LIMIT = 25
# What a teacher reads of turned-in lesson work and of homework (never a file's storage path).
WORK_COLS = ("enrollment_id", "lesson_id", "answers", "score", "passed", "teacher_score", "feedback", "submitted_at",
             "graded_at", "updated_at")
HOMEWORK_COLS = ("id", "enrollment_id", "item_id", "done", "answer", "steps_done", "feedback", "feedback_at", "done_at",
                 "updated_at", "hidden", "starred", "file_name", "file_type", "file_size", "file_at")
# The short "you're teaching" email to a new teacher, within its limits (_may_email); False sends none.
TELL_NEW_TEACHERS = True
# A link, an address or a web name in a class title or a church name: left out of the email. A web name is a dotted
# word with small letters after the dot (example.net), or one ending in a common web ending in any case (Example.Com).
# A capital after the dot is a name ("Mt.Zion Baptist", "St.Paul's"), so it stays.
WEB_ENDINGS = ("com|org|net|edu|gov|church|info|biz|io|co|us|me|app|ly|tv|xyz|online|site|dev|ai|uk|ca|to|cc|gl|gd|"
               "in|de|ru|cn|top|click|email|tech|cloud|icu|sbs|lat|vip|bio|ink")
LINKISH = re.compile(r"\S*(?:://|@|(?i:www)\.)\S*|\S+\.[a-z][a-z0-9-]+\S*|\S+\.(?i:" + WEB_ENDINGS + r")\b\S*")


class Refused(Exception):
    """A plain no, with the HTTP status a route answers it with; Chief says the words."""

    def __init__(self, status: int, words: str):
        super().__init__(words)
        self.status = status
        self.words = words


# ─── The switch ───────────────────────────────────────────────────────

def mode() -> str:
    """on when unset or blank (every church, since 2026-12-09); a value it doesn't know is off."""
    m = (os.environ.get("CLASS_LEADS") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def open_for(business_id: Any) -> bool:
    """Off: no. owner: the platform owner's own businesses. on: a church, and still the platform owner's own
    businesses. It reads (kept ten minutes by reach_social and member_asks): call it off the event loop. A read
    that fails is a no."""
    m = mode()
    if m == "off" or not business_id:
        return False
    try:
        if m == "on":
            import reach_social
            if reach_social.church_here(business_id):
                return True
        import member_asks
        return bool(member_asks.platform_church(str(business_id)))
    except Exception:  # noqa: BLE001 — can't tell: closed
        return False


def business_open(business_id: Any) -> bool:
    """open_for, by the name What's New asks a feature with."""
    return open_for(business_id)


# ─── Who is over teachers ─────────────────────────────────────────────

@dataclass(frozen=True)
class Lead:
    business_id: str
    uid: str
    email: str
    role: Optional[str]
    ok: bool
    why: str
    # May set how a class looks and who can join it: the owner, an Admin, or a Manager the church picked Groups &
    # classes for (HOW IT LOOKS AND WHO CAN JOIN).
    settings: bool = False

    @property
    def owner(self) -> bool:
        return self.role == "owner"

    @property
    def money(self) -> bool:
        """The church's money logins: the owner and Admins."""
        return self.role in ("owner", "admin")


def lead_for(business: Dict[str, Any], uid: Any, email: Any) -> Lead:
    """Whether this login is over teachers at this business, and why. Never raises: a read that fails is a no."""
    bid = str((business or {}).get("id") or "")
    uid = str(uid or "")
    mail = str(email or "").strip().lower()

    def no(role: Optional[str], why: str) -> Lead:
        return Lead(bid, uid, mail, role, False, why)

    def yes(role: str, why: str, settings: bool = False) -> Lead:
        return Lead(bid, uid, mail, role, True, why, settings)

    if not bid or not uid:
        return no(None, WHO_CAN)
    try:
        import business_users_router
        role = business_users_router.role_of(bid, uid)
    except Exception:  # noqa: BLE001 — can't tell: no
        logger.warning("academy lead: role read failed (business %s)", bid[:8])
        return no(None, CANT_READ)
    if role == "owner":
        return yes(role, "The owner", settings=True)
    if not role:
        return no(None, WHO_CAN)
    if "type" not in (business or {}):
        rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{_q(bid)}&select=id,type,owner_id&limit=1")
        if not isinstance(rows, list) or not rows:
            return no(role, CANT_READ)
        business = rows[0]
    try:
        import church_follow_up
        church = church_follow_up.is_church(business)
    except Exception:  # noqa: BLE001
        church = False
    if not church:
        return no(role, NOT_CHURCH)
    if role == "admin":
        return yes(role, "An Admin login", settings=True)
    if role != "manager":
        return no(role, WHO_CAN)
    # A Manager only when the church itself put them in Groups & classes (Kevin, 2026-12-11: "only assigned
    # managers should do all class stuff"). The seat's own picks, read on their own; Chief's guess of their areas,
    # seeing the whole church, or Who sees what off is no.
    try:
        seat = sb_clients.sb_get_as_service(f"/business_users?business_id=eq.{_q(bid)}&user_id=eq.{_q(uid)}"
                                            "&status=eq.active&select=areas&limit=1")
    except Exception:  # noqa: BLE001 — can't tell: no
        seat = None
    if not isinstance(seat, list):
        return no(role, CANT_READ)
    picked = seat[0].get("areas") if seat else None
    if isinstance(picked, list) and GROUPS in picked:
        return yes(role, "A Manager login the church put in Groups & classes", settings=True)
    return no(role, WHO_CAN)


# ─── Small helpers ────────────────────────────────────────────────────

def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _uuid(v: Any, words: str = NOT_HERE) -> str:
    try:
        return str(UUID(str(v)))
    except (TypeError, ValueError):
        raise Refused(404, words)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get(path: str) -> List[Dict[str, Any]]:
    rows = sb_clients.sb_get_as_service(path)
    if not isinstance(rows, list):
        raise Refused(503, CANT_READ_CLASSES)
    return rows


def _all(path: str, key: str = "id") -> List[Dict[str, Any]]:
    try:
        rows = sb_clients.sb_get_all_as_service(path, key=key, strict=True)
    except sb_clients.PartialRead:
        raise Refused(503, CANT_READ_CLASSES)
    return rows or []


def _chunks(ids: List[str], n: int = 80) -> List[List[str]]:
    return [ids[i:i + n] for i in range(0, len(ids), n)]


def _in(ids: List[str]) -> str:
    return ",".join(_q(i) for i in ids)


def _db_words(default: str) -> Refused:
    """The database's own refusal, in its words, or NOT_READY when the function isn't there yet."""
    err = sb_clients.last_error() or {}
    code = str(err.get("code") or "")
    if code in ("PGRST202", "42883"):
        return Refused(503, NOT_READY)
    if code == "P0001" and err.get("message"):
        return Refused(409, str(err["message"])[:300])
    return Refused(503, default)


def _rpc(name: str, body: Dict[str, Any], default: str) -> Any:
    """A service-role call to one of the database's own functions. A refusal or a call that never reached the
    database raises (so a void function's empty answer is told from a failure by the failure count)."""
    before = sb_clients.failures()
    got = sb_clients.sb_post_as_service(f"/rpc/{name}", body)
    if sb_clients.failures() > before:
        raise _db_words(default)
    return got


def _audit(lead: Lead, verb: str, summary: str, course_id: Optional[str] = None,
           refs: Optional[List[Dict[str, Any]]] = None, ok: bool = True) -> None:
    try:
        import audit_log
        audit_log.record(lead.business_id, actor_type="user", actor_id=lead.uid, verb=f"academy.{verb}", ok=ok,
                         summary=summary[:300], source="academy_lead", authorized_by=f"over_teachers:{lead.role}",
                         target_type="academy_course" if course_id else None, target_id=course_id,
                         subject_refs=refs)
    except Exception:  # noqa: BLE001 — the record is best-effort; the write already happened
        logger.warning("academy lead: audit failed", exc_info=True)


# ─── Reach ────────────────────────────────────────────────────────────

def taught(lead: Lead) -> Dict[str, str]:
    """course id → this login's teaching role, by its email. A read that fails is nothing (a private class stays
    hidden)."""
    if not lead.email or not EMAIL_RE.match(lead.email):
        return {}
    rows = sb_clients.sb_get_as_service(f"/academy_teachers?email=eq.{_q(lead.email)}&select=course_id,role"
                                        "&limit=2000")
    if not isinstance(rows, list):
        return {}
    return {str(r.get("course_id")): str(r.get("role") or "") for r in rows}


def in_reach(lead: Lead, course: Dict[str, Any], teaches: Optional[Dict[str, str]] = None) -> bool:
    if str(course.get("business_id")) != lead.business_id:
        return False
    if lead.owner or not course.get("private"):
        return True
    return str(course.get("id")) in (teaches if teaches is not None else taught(lead))


def course(lead: Lead, course_id: Any) -> Dict[str, Any]:
    """One class in reach, or NOT_HERE (missing, another church's, or private and not taught)."""
    cid = _uuid(course_id)
    rows = _get(f"/academy_courses?id=eq.{cid}&business_id=eq.{_q(lead.business_id)}&select={COURSE_COLS}&limit=1")
    if not rows or not in_reach(lead, rows[0]):
        raise Refused(404, NOT_HERE)
    return rows[0]


def _must_lead(lead: Lead) -> None:
    """A no in the rule's own words: WHO_CAN, NOT_CHURCH, or CANT_READ (a 503: try again)."""
    if not lead.ok:
        raise Refused(503 if lead.why == CANT_READ else 403, lead.why)


def _money(lead: Lead, c: Dict[str, Any]) -> None:
    if c.get("product_id") and not lead.money:
        raise Refused(403, MONEY)


def _shown(c: Dict[str, Any], teaches: Dict[str, str]) -> Dict[str, Any]:
    out = {k: c.get(k) for k in ("id", "title", "description", "status", "cover_url", "created_at", "updated_at",
                                 "drip_mode", "grading_mode", "passing_grade", "self_join", "opens_from", "opens_tz",
                                 "remind_live", "record_live", "private", "look", "about")}
    out["priced"] = bool(c.get("product_id"))
    out["you_teach"] = teaches.get(str(c.get("id"))) or None
    return out


# ─── Reads: every class, one class ────────────────────────────────────

def overview(lead: Lead) -> Dict[str, Any]:
    """Every class in reach, with how it's doing, and each teacher across them."""
    _must_lead(lead)
    bid = _q(lead.business_id)
    teaches = taught(lead)
    courses = [c for c in _get(f"/academy_courses?business_id=eq.{bid}&select={COURSE_COLS}"
                               "&order=created_at.desc&limit=1000") if in_reach(lead, c, teaches)]
    ids = [str(c["id"]) for c in courses]
    lessons: Dict[str, int] = {}
    seats: Dict[str, List[Dict[str, Any]]] = {}
    staff: Dict[str, List[Dict[str, Any]]] = {}
    waiting: Dict[str, int] = {}
    if ids:
        for r in _all(f"/academy_lessons?business_id=eq.{bid}&select=id,course_id"):
            lessons[str(r["course_id"])] = lessons.get(str(r["course_id"]), 0) + 1
        for r in _all(f"/academy_enrollments?business_id=eq.{bid}&select=id,course_id,status,progress"):
            seats.setdefault(str(r["course_id"]), []).append(r)
        for part in _chunks(ids):
            for r in _get(f"/academy_teachers?course_id=in.({_in(part)})&select=id,course_id,email,role"
                          "&order=created_at.asc&limit=2000"):
                staff.setdefault(str(r["course_id"]), []).append(r)
        for c in courses:
            if c.get("grading_mode") in ("percentage", "letter"):     # completion classes never clear theirs
                n = sb_clients.sb_count_as_service(f"/academy_lesson_responses?course_id=eq.{_q(c['id'])}"
                                                   "&submitted_at=not.is.null&graded_at=is.null")
                if n is None:
                    raise Refused(503, CANT_READ_CLASSES)
                waiting[str(c["id"])] = n
    out, people = [], {}
    for c in courses:
        cid = str(c["id"])
        n = lessons.get(cid, 0)
        rows = [e for e in seats.get(cid, []) if e.get("status") in ("active", "completed")]
        done = [len([k for k, v in (e.get("progress") or {}).items() if v]) if isinstance(e.get("progress"), dict)
                else 0 for e in rows]
        graded = c.get("grading_mode") in ("percentage", "letter")
        row = {**_shown(c, teaches), "lessons": n, "students": len(rows),
               "finished": len([e for e in rows if e.get("status") == "completed"]),
               "progress_pct": round(100 * sum(min(d, n) for d in done) / (n * len(rows))) if n and rows else 0,
               "waiting_to_grade": waiting.get(cid, 0) if graded else 0,
               "teachers": [{"id": t["id"], "email": t.get("email"), "role": t.get("role")}
                            for t in staff.get(cid, [])]}
        out.append(row)
        for t in staff.get(cid, []):
            p = people.setdefault(t.get("email") or "", {"email": t.get("email"), "classes": [], "students": 0,
                                                          "waiting_to_grade": 0})
            p["classes"].append({"id": cid, "title": c.get("title"), "role": t.get("role")})
            p["students"] += row["students"]
            p["waiting_to_grade"] += row["waiting_to_grade"]
    return {"classes": out, "teachers": sorted(people.values(), key=lambda p: str(p["email"]))}


def detail(lead: Lead, course_id: Any) -> Dict[str, Any]:
    """One class: its settings, lessons, teachers and students with their progress."""
    _must_lead(lead)
    c = course(lead, course_id)
    cid, bid = _q(c["id"]), _q(lead.business_id)
    lessons = _get(f"/academy_lessons?course_id=eq.{cid}&business_id=eq.{bid}&select={LESSON_COLS}"
                   "&order=sort_order.asc,id.asc&limit=500")
    teachers = _get(f"/academy_teachers?course_id=eq.{cid}&select=id,email,role,created_at&order=created_at.asc"
                    "&limit=200")
    seats = _get(f"/academy_enrollments?course_id=eq.{cid}&business_id=eq.{bid}&select=id,contact_id,status,"
                 "progress,homework,notes,enrolled_at,completed_at,portal_token,contacts(name)"
                 "&order=enrolled_at.asc&limit=2000")
    waiting = _get(f"/academy_lesson_responses?course_id=eq.{cid}&submitted_at=not.is.null&graded_at=is.null"
                   "&select=enrollment_id,lesson_id,submitted_at,updated_at&limit=2000")
    ids = {str(x["id"]) for x in lessons}
    students = []
    for e in seats:
        prog = e.get("progress") if isinstance(e.get("progress"), dict) else {}
        students.append({"id": e["id"], "contact_id": e.get("contact_id"),
                         "name": ((e.get("contacts") or {}).get("name") or "Student").strip() or "Student",
                         "status": e.get("status"), "lessons_done": len([k for k, v in prog.items() if v and k in ids]),
                         "progress": prog, "homework": e.get("homework") or {}, "notes": e.get("notes") or "",
                         "enrolled_at": e.get("enrolled_at"), "completed_at": e.get("completed_at"),
                         "class_link_token": e.get("portal_token")})
    shown = _shown(c, taught(lead))
    auto = _meets_auto(cid)
    if auto is not False:
        shown["meets_auto"] = auto
    return {"class": shown, "lessons": lessons, "teachers": teachers, "students": students,
            "waiting_to_grade": waiting if c.get("grading_mode") in ("percentage", "letter") else []}


def _meets_auto(cid: str) -> Any:
    """How the class meets when nothing is picked, as its page works it out
    (academy_site.meets_of), for Course setup's "picked for you": online at your
    own pace, live online, or None (it has gatherings: the church picks). False
    when it can't be read, and then Course setup just doesn't say."""
    gatherings = sb_clients.sb_get_as_service(
        f"/academy_schedule_items?course_id=eq.{cid}&status=eq.published&kind=eq.gathering&select=id&limit=1")
    live = sb_clients.sb_get_as_service(
        f"/academy_live_sessions?course_id=eq.{cid}&status=in.(scheduled,live,ended)&select=id,status&limit=1")
    if not isinstance(gatherings, list) or not isinstance(live, list):
        return False
    return academy_site.meets_of({}, [{"kind": "gathering"}] if gatherings else [], live)


# ─── Start a class, its settings, publishing ──────────────────────────

def _text(v: Any, most: int, what: str, need: bool = False, missing: str = "") -> str:
    s = str(v if v is not None else "").strip()
    if need and not s:
        raise Refused(400, missing or f"Give the class {what}.")
    if len(s) > most:
        raise Refused(400, f"Keep {what} under {most} characters.")
    return s


def _look(v: Any) -> Optional[Dict[str, Any]]:
    """A class's look, checked: null (the brand look) or Course setup's small object, nothing else in it."""
    if v is None:
        return None
    bad = Refused(400, "That look isn't one Course setup makes. Pick it again in Course setup.")
    if not isinstance(v, dict) or any(k not in LOOK_KEYS for k in v):
        raise bad
    out: Dict[str, Any] = {}
    if v.get("style") not in LOOK_STYLES:
        raise bad
    out["style"] = v["style"]
    for key in ("accent", "ground"):
        c = v.get(key)
        if c is None:
            continue
        if not isinstance(c, str) or not HEX_RE.match(c.strip()):
            raise bad
        out[key] = c.strip().lower()
    text = v.get("text", "regular")
    if text not in LOOK_TEXT:
        raise bad
    out["text"] = text
    switch = v.get("student_switch", True)
    if not isinstance(switch, bool):
        raise bad
    out["student_switch"] = switch
    return out


def _about(v: Any) -> Optional[Dict[str, Any]]:
    """What kind of class it is: {type, meets, where, for}, each optional; empty is none."""
    if v is None:
        return None
    if not isinstance(v, dict) or set(v) - set(ABOUT_KEYS) - {"meets"}:
        raise Refused(400, "That isn't a way to say what kind of class it is.")
    out: Dict[str, Any] = {}
    for key, most in ABOUT_KEYS.items():
        if key in v and v[key] not in (None, ""):
            if not isinstance(v[key], str):
                raise Refused(400, "That isn't a way to say what kind of class it is.")
            text = " ".join(v[key].split())
            if len(text) > most:
                raise Refused(400, f"Keep that to {most} characters.")
            if text:
                out[key] = text
    meets = v.get("meets")
    if meets not in (None, ""):
        if meets not in ABOUT_MEETS:
            raise Refused(400, f"Choose how it meets: {', '.join(ABOUT_MEETS)}.")
        out["meets"] = meets
    return out or None


def _settings(body: Dict[str, Any], *, starting: bool) -> Dict[str, Any]:
    """The class settings a body may change, checked; never status, price, product or business."""
    out: Dict[str, Any] = {}
    if "title" in body or starting:
        out["title"] = _text(body.get("title"), 240, "a title", need=True)
    if "description" in body:
        out["description"] = _text(body.get("description"), 20000, "the description")
    if "cover_url" in body:
        url = _text(body.get("cover_url"), 2000, "the cover link")
        if url and not url.lower().startswith("https://"):
            raise Refused(400, "Use an https link for the cover picture.")
        out["cover_url"] = url or None
    for key, allowed, words in (("drip_mode", DRIP_MODES, "how lessons open"),
                                ("grading_mode", GRADING_MODES, "how it's graded")):
        if key in body:
            if body[key] not in allowed:
                raise Refused(400, f"Choose {words}: {', '.join(allowed)}.")
            out[key] = body[key]
    if "passing_grade" in body:
        g = body["passing_grade"]
        if isinstance(g, bool) or not isinstance(g, int) or not 1 <= g <= 100:
            raise Refused(400, "The passing grade is a number from 1 to 100.")
        out["passing_grade"] = g
    for key in ("self_join", "remind_live", "record_live", "private"):
        if key in body:
            if not isinstance(body[key], bool):
                raise Refused(400, f"{key.replace('_', ' ')} is yes or no.")
            out[key] = body[key]
    if "opens_from" in body:
        v = body["opens_from"]
        if v in (None, ""):
            out["opens_from"] = None
        else:
            try:
                datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            except ValueError:
                raise Refused(400, "When the class opens needs a date and time.")
            out["opens_from"] = str(v)
    if "opens_tz" in body:
        out["opens_tz"] = _text(body.get("opens_tz"), 64, "the time zone") or None
    if "look" in body:
        out["look"] = _look(body.get("look"))
    if "about" in body:
        out["about"] = _about(body.get("about"))
    return out


def _may_set(lead: Lead, fields: Dict[str, Any]) -> None:
    """Who can join and the look: the owner, an Admin, or a Manager the church put in Groups & classes."""
    if any(k in fields for k in SETTINGS_KEYS) and not lead.settings:
        raise Refused(403, WHO_SETS)


def start_class(lead: Lead, body: Dict[str, Any]) -> Dict[str, Any]:
    """A new draft class, with the caller on it as its Teacher."""
    _must_lead(lead)
    if not lead.email or not EMAIL_RE.match(lead.email):
        raise Refused(400, LOGIN_EMAIL)
    fields = _settings(body or {}, starting=True)
    _may_set(lead, fields)
    made = sb_clients.sb_post_as_service("/academy_courses", {**fields, "business_id": lead.business_id,
                                                              "status": "draft"})
    if not isinstance(made, list) or not made:
        raise _db_words("The class wasn't started. Try again.")
    c = made[0]
    seat = sb_clients.sb_post_as_service("/academy_teachers", {"course_id": c["id"], "email": lead.email,
                                                               "role": "teacher"})
    if not isinstance(seat, list) or not seat:
        sb_clients.sb_delete_as_service(f"/academy_courses?id=eq.{_q(c['id'])}"
                                        f"&business_id=eq.{_q(lead.business_id)}")
        raise Refused(503, "The class wasn't started: you couldn't be put on it as its teacher. Try again.")
    _audit(lead, "start_class", f"started the class {c.get('title')}", str(c["id"]))
    return {"class": _shown(c, {str(c["id"]): "teacher"})}


def change_class(lead: Lead, course_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    _must_lead(lead)
    c = course(lead, course_id)
    fields = _settings(body or {}, starting=False)
    if not fields:
        raise Refused(400, "Nothing to change.")
    teaches = taught(lead)
    if "private" in fields and bool(fields["private"]) == bool(c.get("private")):
        fields.pop("private")    # "Who can join" sends it with self_join: only a real change is checked
        if not fields:
            return {"class": _shown(c, teaches)}
    _may_set(lead, fields)
    if "private" in fields:
        if not (lead.owner or teaches.get(str(c["id"])) == "teacher"):
            raise Refused(403, PRIVATE_WHO)
        _money(lead, c)          # a private class leaves the website: on a class with a price, as unpublishing is
    saved = sb_clients.sb_patch_as_service(f"/academy_courses?id=eq.{_q(c['id'])}"
                                           f"&business_id=eq.{_q(lead.business_id)}",
                                           {**fields, "updated_at": _now()})
    if not isinstance(saved, list) or not saved:
        raise _db_words("That change didn't save. Try again.")
    _audit(lead, "change_class", f"changed {', '.join(sorted(fields))} on {c.get('title')}", str(c["id"]))
    return {"class": _shown(saved[0], teaches)}


def publish(lead: Lead, course_id: Any, published: bool) -> Dict[str, Any]:
    """Publish (when it's ready, as Course Studio and Chief check) or put back to a draft."""
    _must_lead(lead)
    c = course(lead, course_id)
    _money(lead, c)
    if published:
        import chief_door_actions
        lessons = _get(f"/academy_lessons?course_id=eq.{_q(c['id'])}&business_id=eq.{_q(lead.business_id)}"
                       "&select=title,content,video_url,resource_url,learning_design&limit=200")
        issues = chief_door_actions.course_readiness(c, lessons)
        if issues:
            raise Refused(409, f"'{c.get('title')}' isn't ready to publish yet, so it stays a draft: "
                               + " ".join(issues[:4]))
    saved = sb_clients.sb_patch_as_service(f"/academy_courses?id=eq.{_q(c['id'])}"
                                           f"&business_id=eq.{_q(lead.business_id)}",
                                           {"status": "published" if published else "draft", "updated_at": _now()})
    if not isinstance(saved, list) or not saved:
        raise _db_words("That change didn't save. Try again.")
    try:
        import chief_door_actions
        chief_door_actions._forget_doors(lead.business_id)
    except Exception:  # noqa: BLE001 — the site's doors refresh within their own time anyway
        pass
    _audit(lead, "publish_class" if published else "unpublish_class",
           f"{'published' if published else 'unpublished'} {c.get('title')}", str(c["id"]))
    return {"class": _shown(saved[0], taught(lead))}


# ─── Lessons and slides ───────────────────────────────────────────────

def _lesson_fields(body: Dict[str, Any], *, adding: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if "title" in body or adding:
        out["title"] = _text(body.get("title"), 240, "a lesson title", need=True, missing="Give each lesson a title.")
    for key, most in (("content", 200_000), ("homework", 50_000)):
        if key in body:
            out[key] = _text(body.get(key), most, f"the lesson's {key}")
    for key in ("video_url", "resource_url"):
        if key in body:
            url = _text(body.get(key), 2000, "the link")
            if url and not URL_RE.match(url):
                raise Refused(400, "Use a valid http or https link.")
            out[key] = url
    if "lesson_type" in body:
        if body["lesson_type"] not in LESSON_TYPES:
            raise Refused(400, "Choose a lesson, video, reading or exercise.")
        out["lesson_type"] = body["lesson_type"]
    for key, most in (("duration_minutes", 1440), ("drip_offset_days", 3650)):
        if key in body:
            v = body[key]
            if v is None and key == "duration_minutes":     # Course Studio sends null until a length is typed
                out[key] = None
                continue
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= most:
                raise Refused(400, "Use a whole number for the lesson's timing.")
            out[key] = v
    if "learning_design" in body:
        d = body["learning_design"]
        if not isinstance(d, dict) or len(json.dumps(d)) > DESIGN_BYTES:
            raise Refused(400, "The lesson's activities couldn't be read.")
        out["learning_design"] = d
    return out


def _lesson(lead: Lead, c: Dict[str, Any], lesson_id: Any) -> Dict[str, Any]:
    lid = _uuid(lesson_id, "That lesson isn't in this class.")
    rows = _get(f"/academy_lessons?id=eq.{lid}&course_id=eq.{_q(c['id'])}&business_id=eq.{_q(lead.business_id)}"
                f"&select={LESSON_COLS}&limit=1")
    if not rows:
        raise Refused(404, "That lesson isn't in this class.")
    return rows[0]


def add_lesson(lead: Lead, course_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    _must_lead(lead)
    c = course(lead, course_id)
    fields = _lesson_fields(body or {}, adding=True)
    last = _get(f"/academy_lessons?course_id=eq.{_q(c['id'])}&select=sort_order&order=sort_order.desc&limit=1")
    order = (int(last[0].get("sort_order") or 0) + 1) if last else 0
    made = sb_clients.sb_post_as_service("/academy_lessons", {**fields, "course_id": c["id"],
                                                              "business_id": lead.business_id, "sort_order": order})
    if not isinstance(made, list) or not made:
        raise _db_words("The lesson wasn't saved. Try again.")
    _audit(lead, "add_lesson", f"added the lesson {fields['title']} to {c.get('title')}", str(c["id"]))
    return {"lesson": made[0]}


def change_lesson(lead: Lead, course_id: Any, lesson_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    _must_lead(lead)
    c = course(lead, course_id)
    lesson = _lesson(lead, c, lesson_id)
    body = body or {}
    if body.get("updated_at") and str(body["updated_at"]) != str(lesson.get("updated_at")):
        raise Refused(409, "Someone changed this lesson since you opened it. Reload to see the latest.")
    fields = _lesson_fields(body, adding=False)
    if not fields:
        raise Refused(400, "Nothing to change.")
    seen = f"&updated_at=eq.{_q(lesson.get('updated_at'))}" if body.get("updated_at") else ""
    saved = sb_clients.sb_patch_as_service(f"/academy_lessons?id=eq.{_q(lesson['id'])}"
                                           f"&course_id=eq.{_q(c['id'])}&business_id=eq.{_q(lead.business_id)}{seen}",
                                           {**fields, "updated_at": _now()})
    if isinstance(saved, list) and not saved and seen:       # two saves at once: the second finds no match
        raise Refused(409, "Someone changed this lesson since you opened it. Reload to see the latest.")
    if not isinstance(saved, list) or not saved:
        raise _db_words("That lesson didn't save. Try again.")
    _audit(lead, "change_lesson", f"changed the lesson {saved[0].get('title')} in {c.get('title')}", str(c["id"]))
    return {"lesson": saved[0]}


def remove_lesson(lead: Lead, course_id: Any, lesson_id: Any) -> Dict[str, Any]:
    _must_lead(lead)
    c = course(lead, course_id)
    lesson = _lesson(lead, c, lesson_id)
    if not sb_clients.sb_delete_as_service(f"/academy_lessons?id=eq.{_q(lesson['id'])}&course_id=eq.{_q(c['id'])}"
                                           f"&business_id=eq.{_q(lead.business_id)}"):
        raise Refused(503, "The lesson wasn't removed. Try again.")
    _audit(lead, "remove_lesson", f"removed the lesson {lesson.get('title')} from {c.get('title')}", str(c["id"]))
    return {"removed": lesson["id"]}


def move_lesson(lead: Lead, course_id: Any, lesson_id: Any, other_id: Any) -> Dict[str, Any]:
    """Two lessons of one class swap places, in one step (academy_move_lesson_as)."""
    _must_lead(lead)
    c = course(lead, course_id)
    a, b = _lesson(lead, c, lesson_id), _lesson(lead, c, other_id)
    if a["id"] == b["id"]:
        return {"moved": False}
    _rpc("academy_move_lesson_as", {"p_actor": lead.uid, "p_lesson": a["id"], "p_other": b["id"]},
         "The lessons didn't move. Try again.")         # both places change in one step, or neither
    _audit(lead, "move_lesson", f"moved the lesson {a.get('title')} in {c.get('title')}", str(c["id"]))
    return {"moved": True}


def save_slides(lead: Lead, course_id: Any, lesson_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    _must_lead(lead)
    c = course(lead, course_id)
    lesson = _lesson(lead, c, lesson_id)
    body = body or {}
    revision = body.get("revision")
    if revision is None:
        if _deck(lead, c, lesson) is not None:
            raise Refused(409, "This lesson already has saved slides. Open them first, so newer edits aren't overwritten.")
        # "There were none when I looked": a saved deck starts at revision 1, so if someone else's first save lands
        # between that look and this one, the database refuses this save instead of writing over theirs.
        revision = 0
    got = _rpc("academy_save_deck_as", {"p_actor": lead.uid, "p_lesson": lesson["id"],
                                        "p_slides": body.get("slides"), "p_source_hash": body.get("source_hash"),
                                        "p_revision": revision}, "The slides weren't saved. Try again.")
    if not isinstance(got, dict):
        raise Refused(503, "The slides weren't saved. Try again.")
    _audit(lead, "save_slides", f"saved slides for {lesson.get('title')} in {c.get('title')}", str(c["id"]))
    return {"deck": got}


def _deck(lead: Lead, c: Dict[str, Any], lesson: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    rows = _get(f"/academy_decks?lesson_id=eq.{_q(lesson['id'])}&course_id=eq.{_q(c['id'])}"
                f"&business_id=eq.{_q(lead.business_id)}&select=lesson_id,slides,source_hash,revision,updated_at&limit=1")
    return rows[0] if rows else None


def read_slides(lead: Lead, course_id: Any, lesson_id: Any) -> Dict[str, Any]:
    """A lesson's saved slides with their revision (send it back with the next save), or null."""
    _must_lead(lead)
    c = course(lead, course_id)
    return {"deck": _deck(lead, c, _lesson(lead, c, lesson_id))}


def remove_slides(lead: Lead, course_id: Any, lesson_id: Any, revision: Any) -> Dict[str, Any]:
    """Take a lesson's saved slides away ("rebuild from the lesson"), only at the revision the person last saw."""
    _must_lead(lead)
    c = course(lead, course_id)
    lesson = _lesson(lead, c, lesson_id)
    deck = _deck(lead, c, lesson)
    if deck is None:
        return {"removed": False}
    if isinstance(revision, bool) or not isinstance(revision, int) or revision != deck.get("revision"):
        raise Refused(409, "These slides changed since you opened them. Reload to see the latest.")
    if not sb_clients.sb_delete_as_service(f"/academy_decks?lesson_id=eq.{_q(lesson['id'])}&course_id=eq.{_q(c['id'])}"
                                           f"&business_id=eq.{_q(lead.business_id)}&revision=eq.{revision}"):
        raise _db_words("The slides weren't removed. Try again.")
    _audit(lead, "remove_slides", f"removed the slides for {lesson.get('title')} in {c.get('title')}", str(c["id"]))
    return {"removed": True}


# ─── People: find, enroll, take off ───────────────────────────────────

def find_people(lead: Lead, q: Any, course_id: Any = None) -> Dict[str, Any]:
    """People of this church by name, to enroll: id and name, whether they're already in the class, and, when two
    share a name, the month an adult was added. Never a birthdate, contact detail, note, tag, giving or care; a
    child's row is the name alone."""
    _must_lead(lead)
    words = " ".join(str(q or "").replace("*", " ").split())[:80]     # a typed * would match every name
    if len(words) < 2:
        return {"people": []}
    import church_areas
    import church_families
    import merged_contacts
    c = course(lead, course_id) if course_id else None
    pattern = _q("*" + church_areas._escape_ilike(words) + "*")
    rows = _get(f"/contacts?business_id=eq.{_q(lead.business_id)}&name=ilike.{pattern}{merged_contacts.NOT_MERGED}"
                f"&select=id,name,created_at,birthdate,tags&order=name.asc&limit={PEOPLE_LIMIT}")
    seated: Dict[str, str] = {}
    if c and rows:
        for e in _get(f"/academy_enrollments?course_id=eq.{_q(c['id'])}&contact_id=in.({_in([r['id'] for r in rows])})"
                      "&select=contact_id,status&limit=100"):
            seated[str(e["contact_id"])] = str(e.get("status") or "")
    try:
        minors = church_families.minor_ids(lead.business_id)
    except Exception:  # noqa: BLE001
        minors = None
    names: Dict[str, int] = {}
    for r in rows:
        k = str(r.get("name") or "").strip().casefold()
        names[k] = names.get(k, 0) + 1
    out = []
    for r in rows:
        name = str(r.get("name") or "").strip() or "Someone"
        p = {"id": r["id"], "name": name, "enrolled": seated.get(str(r["id"])) in ("active", "completed")}
        adult = minors is not None and not church_families.is_minor(r, minors)
        if names[name.casefold()] > 1 and adult and r.get("created_at"):
            try:
                p["added"] = datetime.fromisoformat(str(r["created_at"]).replace("Z", "+00:00")).strftime("%b %Y")
            except ValueError:
                pass
        out.append(p)
    return {"people": out}


def enroll(lead: Lead, course_id: Any, contact_id: Any) -> Dict[str, Any]:
    _must_lead(lead)
    c = course(lead, course_id)
    _money(lead, c)
    pid = _uuid(contact_id, "That person isn't on this church's records.")
    import merged_contacts
    people = _get(f"/contacts?id=eq.{pid}&business_id=eq.{_q(lead.business_id)}{merged_contacts.NOT_MERGED}"
                  "&select=id,name&limit=1")
    if not people:
        raise Refused(404, "That person isn't on this church's records.")
    name = str(people[0].get("name") or "").strip() or "They"
    had = _get(f"/academy_enrollments?course_id=eq.{_q(c['id'])}&contact_id=eq.{pid}"
               "&select=id,status,completed_at&limit=1")
    if had and had[0].get("status") in ("active", "completed"):
        raise Refused(409, f"{name} is already in {c.get('title')}.")
    if had:
        back = "completed" if had[0].get("completed_at") else "active"     # someone who had finished stays finished
        row = sb_clients.sb_patch_as_service(f"/academy_enrollments?id=eq.{_q(had[0]['id'])}"
                                             f"&course_id=eq.{_q(c['id'])}", {"status": back})
    else:
        row = sb_clients.sb_post_as_service("/academy_enrollments", {"course_id": c["id"], "contact_id": pid,
                                                                     "business_id": lead.business_id})
    if not isinstance(row, list) or not row:
        raise _db_words(f"{name} wasn't enrolled. Try again.")
    _audit(lead, "enroll", f"enrolled {name} in {c.get('title')}", str(c["id"]), [{"type": "contact", "id": pid}])
    return {"enrollment": {"id": row[0]["id"], "status": row[0].get("status") or "active", "name": name},
            "class": c.get("title")}


def unenroll(lead: Lead, course_id: Any, enrollment_id: Any) -> Dict[str, Any]:
    """Off the class: the enrollment is set to dropped, so their work stays and enrolling again brings it back."""
    _must_lead(lead)
    c = course(lead, course_id)
    _money(lead, c)
    eid = _uuid(enrollment_id, "That student isn't in this class.")
    rows = _get(f"/academy_enrollments?id=eq.{eid}&course_id=eq.{_q(c['id'])}&business_id=eq.{_q(lead.business_id)}"
                "&select=id,contact_id,status&limit=1")
    if not rows:
        raise Refused(404, "That student isn't in this class.")
    saved = sb_clients.sb_patch_as_service(f"/academy_enrollments?id=eq.{eid}&course_id=eq.{_q(c['id'])}",
                                           {"status": "dropped"})
    if not isinstance(saved, list) or not saved:
        raise _db_words("They weren't taken off. Try again.")
    _audit(lead, "unenroll", f"took a student off {c.get('title')}", str(c["id"]),
           [{"type": "contact", "id": rows[0].get("contact_id")}])
    return {"enrollment": {"id": eid, "status": "dropped"}}


def email_link(lead: Lead, course_id: Any, enrollment_id: Any) -> Dict[str, Any]:
    """Their class link, by email from the church's name (Kevin, 2026-12-12: the people added to a private class
    get the same email as someone who joins from the page, saying what kind of class it is). Only to the email on
    their own record, only for a published class, and within the day's limits."""
    _must_lead(lead)
    c = course(lead, course_id)
    if c.get("status") != "published":
        raise Refused(409, NOT_OPEN_YET)
    eid = _uuid(enrollment_id, "That student isn't in this class.")
    rows = _get(f"/academy_enrollments?id=eq.{eid}&course_id=eq.{_q(c['id'])}&business_id=eq.{_q(lead.business_id)}"
                "&status=in.(active,completed)&select=id,contact_id,portal_token,contacts(name,email)&limit=1")
    if not rows or not rows[0].get("portal_token"):
        raise Refused(404, "That student isn't in this class.")
    person = rows[0].get("contacts") or {}
    name = " ".join(str(person.get("name") or "").split()) or "This student"
    email = str(person.get("email") or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise Refused(400, NO_EMAIL.format(name=name))
    try:
        import rate_limit
        takes = (("class_link_email_login_day", lead.uid),
                 ("class_link_email_church_hour", lead.business_id),
                 ("class_link_email_church_day", lead.business_id),
                 ("class_link_email_student_day", eid))
        allowed = all(rate_limit.allow_strict(bucket, key) for bucket, key in takes)
    except Exception:  # noqa: BLE001 — a limiter that can't decide is a no
        allowed = False
    if not allowed:
        raise Refused(429, "That's as many class link emails as go out for now. Copy their link, or try again later.")
    try:
        import sample_church
        if sample_church.skip_id(lead.business_id):
            return {"sent": False, "name": name, "why": "A sample church sends no email."}
    except Exception:  # noqa: BLE001
        pass
    try:
        import asyncio
        import academy_join
        asyncio.run(academy_join.send_class_link(
            {**c, "business_id": lead.business_id}, name, email,
            {"token": rows[0]["portal_token"], "contact_id": rows[0].get("contact_id"), "enrollment_id": eid},
            again=False, added=True))
    except Exception as e:  # noqa: BLE001
        logger.warning("academy lead: class link email failed (business %s): %s", lead.business_id[:8], type(e).__name__)
        raise Refused(502, EMAIL_FAILED)
    _audit(lead, "email_class_link", f"emailed a student their link to {c.get('title')}", str(c["id"]),
           [{"type": "contact", "id": rows[0].get("contact_id")}])
    return {"sent": True, "name": name}


# ─── Teachers ─────────────────────────────────────────────────────────

def add_teacher(lead: Lead, course_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """A teacher or assistant on a class, by email or a person on the church's records; they get a short email
    from the church's name, unless they're the one adding themselves."""
    _must_lead(lead)
    c = course(lead, course_id)
    body = body or {}
    role = body.get("role") or "teacher"
    if role not in TEACHER_ROLES:
        raise Refused(400, "Choose a teacher or a teaching assistant.")
    email = str(body.get("email") or "").strip().lower()
    if not email and body.get("contact_id"):
        pid = _uuid(body["contact_id"], "That person isn't on this church's records.")
        import church_families
        import merged_contacts
        people = _get(f"/contacts?id=eq.{pid}&business_id=eq.{_q(lead.business_id)}{merged_contacts.NOT_MERGED}"
                      "&select=id,email,birthdate,tags&limit=1")
        if not people:
            raise Refused(404, "That person isn't on this church's records.")
        kids = church_families.minor_ids(lead.business_id)
        if kids is None:
            raise Refused(503, CANT_READ_CLASSES)
        if church_families.is_minor(people[0], kids):      # a child's record often holds a parent's email
            raise Refused(400, "A child can't be put on a class's teaching team. Put the adult on by their own record.")
        email = str(people[0].get("email") or "").strip().lower()
        if not email:
            raise Refused(400, "That person has no email address on their record. Add one, then put them on.")
    if body.get("me"):
        email = lead.email
    if not EMAIL_RE.match(email):
        raise Refused(400, "That email address doesn't look right.")
    had = _get(f"/academy_teachers?course_id=eq.{_q(c['id'])}&email=eq.{_q(email)}&select=id,role&limit=1")
    if had and had[0].get("role") == role:
        raise Refused(409, "They're already on this class.")
    if had:
        row = sb_clients.sb_patch_as_service(f"/academy_teachers?id=eq.{_q(had[0]['id'])}"
                                             f"&course_id=eq.{_q(c['id'])}", {"role": role})
    else:
        row = sb_clients.sb_post_as_service("/academy_teachers", {"course_id": c["id"], "email": email, "role": role})
    if not isinstance(row, list) or not row:
        raise _db_words("They weren't put on the class. Try again.")
    emailed = False
    if TELL_NEW_TEACHERS and email != lead.email and _may_email(lead, c, email, role):
        emailed = tell_teacher(lead.business_id, c, email, role, str(row[0]["id"]))
    _audit(lead, "add_teacher", f"put a {'teacher' if role == 'teacher' else 'teaching assistant'} on {c.get('title')}",
           str(c["id"]))
    return {"teacher": {"id": row[0]["id"], "email": email, "role": role}, "emailed": emailed}


def remove_teacher(lead: Lead, course_id: Any, teacher_id: Any) -> Dict[str, Any]:
    _must_lead(lead)
    c = course(lead, course_id)
    tid = _uuid(teacher_id, "That teacher isn't on this class.")
    rows = _get(f"/academy_teachers?id=eq.{tid}&course_id=eq.{_q(c['id'])}&select=id&limit=1")
    if not rows:
        raise Refused(404, "That teacher isn't on this class.")
    if not sb_clients.sb_delete_as_service(f"/academy_teachers?id=eq.{tid}&course_id=eq.{_q(c['id'])}"):
        raise Refused(503, "They weren't taken off. Try again.")
    _audit(lead, "remove_teacher", f"took a teacher off {c.get('title')}", str(c["id"]))
    return {"removed": tid}


def _may_email(lead: Lead, c: Dict[str, Any], email: str, role: str) -> bool:
    """Within the limits: per login and per church each day, per church each hour, per church and address each day,
    and once a week for one class, address and role (taken last, so a limit hit first doesn't use it up). A limiter
    that can't decide is a no (allow_strict). Over a limit the teacher is still put on; nobody is emailed."""
    try:
        import rate_limit
        takes = (("class_teacher_email_login_day", lead.uid),
                 ("class_teacher_email_church_hour", lead.business_id),
                 ("class_teacher_email_church_day", lead.business_id),
                 ("class_teacher_email_address_day", f"{lead.business_id}:{_mail_key(email)}"),
                 ("class_teacher_email_class", f"{c['id']}:{_mail_key(email)}:{role}"))
        return all(rate_limit.allow_strict(bucket, key) for bucket, key in takes)
    except Exception:  # noqa: BLE001
        return False


def _plain_words(v: Any, most: int = 80) -> str:
    """A class title or church name as plain words for the email: no link, address or web name, and short."""
    return " ".join(LINKISH.sub(" ", str(v or "")).split())[:most].strip()


def teacher_words(church: str, course_title: str, role: str, link: str) -> Dict[str, str]:
    who = "a teacher" if role == "teacher" else "a teaching assistant"
    return {"subject": f"You're teaching {course_title} at {church}",
            "body": (f"{church} put you on {course_title} as {who}.\n\n"
                     f"Sign in with this email address to open your teaching workspace:\n{link}\n\n"
                     "If you weren't expecting this, you can ignore this email.\n")}


def tell_teacher(business_id: str, c: Dict[str, Any], email: str, role: str, teacher_id: str) -> bool:
    """The short email to a new teacher, off the request. A sample church sends nothing; a failure is quiet (they're
    already on the class, and the owner's Copy sign-in link still works). True when it was sent off to go."""
    try:
        import sample_church
        if sample_church.skip_id(business_id):
            return False
    except Exception:  # noqa: BLE001
        return False
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{_q(business_id)}&select=id,name&limit=1")
    if not isinstance(rows, list) or not rows:
        return False
    church = _plain_words(rows[0].get("name")) or "Your church"
    title = _plain_words(c.get("title")) or "a class"

    def run() -> None:
        try:
            import asyncio
            import app_base
            import email_sender
            words = teacher_words(church, title, role, f"{app_base.app_base_url()}/academy/login")
            asyncio.run(email_sender.send_via_resend(
                to_email=email, to_name=None,
                from_email=os.environ.get("RESEND_FROM_EMAIL") or "noreply@mysolutionist.app",
                from_name=church, subject=words["subject"], reply_to=None, business_id=business_id,
                idempotency_key=f"class-teacher-{c.get('id')}-{_mail_key(email)}-{role}", body=words["body"]))
        except Exception:  # noqa: BLE001
            logger.warning("academy lead: the new teacher's email failed", exc_info=True)

    _background(run)
    return True


def _mail_key(email: str) -> str:
    import hashlib
    return hashlib.sha256(email.encode()).hexdigest()[:16]


def _background(run) -> None:
    """Off the request (a test runs it in place)."""
    threading.Thread(target=run, daemon=True).start()


# ─── Grading ──────────────────────────────────────────────────────────

def _names(c: Dict[str, Any], lead: Lead) -> Dict[str, str]:
    """enrollment id → the student's name, for this class's enrollments only."""
    rows = _get(f"/academy_enrollments?course_id=eq.{_q(c['id'])}&business_id=eq.{_q(lead.business_id)}"
                "&select=id,contacts(name)&limit=2000")
    return {str(r["id"]): ((r.get("contacts") or {}).get("name") or "Student").strip() or "Student" for r in rows}


def work(lead: Lead, course_id: Any, lesson_id: Any = None) -> Dict[str, Any]:
    """Turned-in lesson work, to read before grading: answers, scores, feedback and updated_at (send it with the
    grade). Optionally one lesson's."""
    _must_lead(lead)
    c = course(lead, course_id)
    one = f"&lesson_id=eq.{_q(_lesson(lead, c, lesson_id)['id'])}" if lesson_id else ""
    cols = WORK_COLS
    rows = _get(f"/academy_lesson_responses?course_id=eq.{_q(c['id'])}{one}&submitted_at=not.is.null"
                f"&select={','.join(cols)}&order=submitted_at.desc&limit=2000")
    names = _names(c, lead)
    return {"work": [{**{k: r.get(k) for k in cols}, "student_name": names[str(r["enrollment_id"])]} for r in rows
                     if str(r.get("enrollment_id")) in names]}


def homework(lead: Lead, course_id: Any, item_id: Any = None) -> Dict[str, Any]:
    """Students' homework on this class's schedule: done, answer, steps, feedback, and a file's name and size (the
    file itself opens in the teacher workspace). Optionally one item's."""
    _must_lead(lead)
    c = course(lead, course_id)
    one = ""
    if item_id:
        iid = _uuid(item_id, "That homework isn't in this class.")
        if not _get(f"/academy_schedule_items?id=eq.{iid}&course_id=eq.{_q(c['id'])}&select=id&limit=1"):
            raise Refused(404, "That homework isn't in this class.")
        one = f"&item_id=eq.{iid}"
    cols = HOMEWORK_COLS
    rows = _get(f"/academy_item_work?course_id=eq.{_q(c['id'])}{one}"
                f"&select={','.join(cols)}&order=updated_at.desc&limit=2000")
    names = _names(c, lead)
    return {"work": [{**{k: r.get(k) for k in cols}, "student_name": names[str(r["enrollment_id"])]} for r in rows
                     if str(r.get("enrollment_id")) in names]}


def gradebook(lead: Lead, course_id: Any) -> Dict[str, Any]:
    """Course Studio's gradebook (academy_gradebook's rows, through academy_gradebook_as)."""
    _must_lead(lead)
    c = course(lead, course_id)
    got = _rpc("academy_gradebook_as", {"p_actor": lead.uid, "p_course": c["id"]},
               "The gradebook couldn't be read just now. Try again.")
    if not isinstance(got, list):
        raise Refused(503, "The gradebook couldn't be read just now. Try again.")
    return {"gradebook": got}


def _done(v: Any) -> bool:
    return v is True or (isinstance(v, dict) and v.get("completed") is True)


def change_student(lead: Lead, course_id: Any, enrollment_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """One change to one student, as Course Studio makes it: a lesson done or not (`lesson_id` + `done`; finishing
    every lesson completes the class), a lesson's homework done or not (`lesson_id` + `homework_done`), or `notes`."""
    _must_lead(lead)
    c = course(lead, course_id)
    body = body or {}
    eid = _uuid(enrollment_id, "That student isn't in this class.")
    rows = _get(f"/academy_enrollments?id=eq.{eid}&course_id=eq.{_q(c['id'])}&business_id=eq.{_q(lead.business_id)}"
                "&select=id,status,progress,homework,notes,completed_at&limit=1")
    if not rows:
        raise Refused(404, "That student isn't in this class.")
    e = rows[0]
    if e.get("status") not in ("active", "completed"):
        raise Refused(409, "They're off this class. Enroll them again first.")
    if "notes" in body:
        fields: Dict[str, Any] = {"notes": _text(body.get("notes"), 4000, "the notes")}
        what = "notes"
    elif body.get("lesson_id") and ("done" in body or "homework_done" in body):
        lesson = _lesson(lead, c, body["lesson_id"])
        lid = str(lesson["id"])
        key, on = ("progress", body["done"]) if "done" in body else ("homework", body["homework_done"])
        if not isinstance(on, bool):
            raise Refused(400, "Say done or not done.")
        rec = dict(e.get(key) if isinstance(e.get(key), dict) else {})
        was = rec.get(lid)
        if on:
            rec[lid] = {**was, "completed": True} if isinstance(was, dict) else True
        elif isinstance(was, dict):
            rec[lid] = {**was, "completed": False}       # what the student saved there stays
        else:
            rec.pop(lid, None)
        fields = {key: rec}
        what = "lesson" if key == "progress" else "homework"
        if key == "progress":
            ids = {str(x["id"]) for x in _get(f"/academy_lessons?course_id=eq.{_q(c['id'])}"
                                               f"&business_id=eq.{_q(lead.business_id)}&select=id&limit=1000")}
            finished = bool(ids) and all(_done(rec.get(i)) for i in ids)
            fields["status"] = "completed" if finished else "active"
            fields["completed_at"] = (e.get("completed_at") or _now()) if finished else None
    else:
        raise Refused(400, "Nothing to change.")
    saved = sb_clients.sb_patch_as_service(f"/academy_enrollments?id=eq.{eid}&course_id=eq.{_q(c['id'])}"
                                           f"&business_id=eq.{_q(lead.business_id)}", fields)
    if not isinstance(saved, list) or not saved:
        raise _db_words("That student update didn't save. Try again.")
    _audit(lead, "change_student", f"changed a student's {what} in {c.get('title')}", str(c["id"]))
    out = saved[0]
    return {"enrollment": {k: out.get(k) for k in ("id", "status", "progress", "homework", "notes", "completed_at")}}


def grade(lead: Lead, course_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """A turned-in lesson's grade and feedback, with academy_grade_work's own checks (academy_grade_work_as)."""
    _must_lead(lead)
    c = course(lead, course_id)
    body = body or {}
    eid = _uuid(body.get("enrollment_id"), "That student isn't in this class.")
    lid = _uuid(body.get("lesson_id"), "That lesson isn't in this class.")
    if not _get(f"/academy_enrollments?id=eq.{eid}&course_id=eq.{_q(c['id'])}&select=id&limit=1"):
        raise Refused(404, "That student isn't in this class.")
    score = body.get("score")
    if score is not None and (isinstance(score, bool) or not isinstance(score, int)):
        raise Refused(400, "Use a score from 0 to 100.")
    _rpc("academy_grade_work_as", {"p_actor": lead.uid, "p_enrollment": eid, "p_lesson": lid, "p_score": score,
                                   "p_feedback": str(body.get("feedback") or ""), "p_updated_at": body.get("updated_at")},
         "The grade wasn't saved. Try again.")
    _audit(lead, "grade", f"graded work in {c.get('title')}", str(c["id"]))
    return {"graded": True}


def feedback(lead: Lead, course_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """Feedback on turned-in homework (academy_item_feedback's rule)."""
    _must_lead(lead)
    c = course(lead, course_id)
    body = body or {}
    eid = _uuid(body.get("enrollment_id"), "That student isn't in this class.")
    iid = _uuid(body.get("item_id"), "That homework isn't in this class.")
    if not _get(f"/academy_schedule_items?id=eq.{iid}&course_id=eq.{_q(c['id'])}&select=id&limit=1"):
        raise Refused(404, "That homework isn't in this class.")
    saved = sb_clients.sb_patch_as_service(f"/academy_item_work?enrollment_id=eq.{eid}&item_id=eq.{iid}"
                                           f"&course_id=eq.{_q(c['id'])}",
                                           {"feedback": str(body.get("feedback") or "").strip()[:4000],
                                            "feedback_at": _now(), "updated_at": _now()})
    if saved is None:
        raise _db_words("The feedback wasn't saved. Try again.")
    if not saved:
        raise Refused(404, "Nothing has been turned in yet.")
    _audit(lead, "feedback", f"gave homework feedback in {c.get('title')}", str(c["id"]))
    return {"saved": True}


# ─── Chief's course writer and reader (the database's own checks) ─────

def author(lead: Lead, request_key: str, document: Dict[str, Any]) -> Dict[str, Any]:
    """Chief's create_course / save_course_content for someone over teachers: academy_author's rules
    (academy_author_as), on a class in reach; a new class puts them on it as its Teacher."""
    _must_lead(lead)
    if document.get("course_id"):
        course(lead, document["course_id"])
    elif not lead.email or not EMAIL_RE.match(lead.email):
        raise Refused(400, LOGIN_EMAIL)
    got = _rpc("academy_author_as", {"p_actor": lead.uid, "p_business": lead.business_id,
                                     "p_request_key": request_key, "p_document": document},
               "The class wasn't saved. Try again.")
    if not isinstance(got, dict) or got.get("saved") is not True:
        raise Refused(503, "The class wasn't saved. Try again.")
    if not document.get("course_id") and got.get("course_id"):
        course(lead, got["course_id"])   # a repeat of an earlier request answers with that class: in reach first
        had = sb_clients.sb_get_as_service(f"/academy_teachers?course_id=eq.{_q(got['course_id'])}"
                                           f"&email=eq.{_q(lead.email)}&select=id&limit=1")
        if isinstance(had, list) and not had:
            sb_clients.sb_post_as_service("/academy_teachers", {"course_id": got["course_id"], "email": lead.email,
                                                                "role": "teacher"})
    return got


def inspect(lead: Lead, course_id: Optional[str]) -> Dict[str, Any]:
    """Chief's inspect_course for someone over teachers (academy_inspect_as): one class in reach, or the list of
    classes in reach (a private class they don't teach isn't listed)."""
    _must_lead(lead)
    if course_id:
        course(lead, course_id)
    got = _rpc("academy_inspect_as", {"p_business": lead.business_id, "p_course": course_id},
               "The classes couldn't be read just now. Try again.")
    if not isinstance(got, dict):
        raise Refused(503, CANT_READ_CLASSES)
    if not course_id:
        teaches = taught(lead)
        priv = {str(r["id"]) for r in _get(f"/academy_courses?business_id=eq.{_q(lead.business_id)}&private=is.true"
                                            "&select=id&limit=1000")}
        got = {**got, "courses": [x for x in got.get("courses") or []
                                  if str(x.get("id")) not in priv or lead.owner or str(x.get("id")) in teaches]}
    return got


def pick_class(lead: Lead, wanted: str) -> Dict[str, Any]:
    """The one class in reach a title or id names, for Chief; a Refused names the choices."""
    _must_lead(lead)
    teaches = taught(lead)
    rows = [c for c in _get(f"/academy_courses?business_id=eq.{_q(lead.business_id)}&select={COURSE_COLS}"
                            "&order=updated_at.desc&limit=200") if in_reach(lead, c, teaches)]
    w = " ".join(str(wanted or "").lower().split())
    hit = [c for c in rows if str(c.get("id")) == str(wanted).strip()]
    hit = hit or [c for c in rows if " ".join(str(c.get("title") or "").lower().split()) == w]
    hit = hit or [c for c in rows if w and w in str(c.get("title") or "").lower()]
    if len(hit) == 1:
        return hit[0]
    if not rows:
        raise Refused(404, "There are no classes yet.")
    names = ", ".join(f"'{c.get('title')}'" for c in (hit or rows)[:6])
    if not hit:
        raise Refused(404, f"I couldn't find a class called '{wanted}'. On file: {names}.")
    raise Refused(409, f"More than one class matches '{wanted}': {names}. Which one?")


# ─── Chief: whose turn, and the same rule ─────────────────────────────

def _jwt_claims() -> Dict[str, Any]:
    import base64
    jwt = sb_clients.get_current_user_jwt() or ""
    try:
        payload = jwt.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        got = json.loads(base64.urlsafe_b64decode(payload))
        return got if isinstance(got, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def chief_lead(biz: Dict[str, Any]) -> Optional[Lead]:
    """The rule for this Chief turn's login, or None to run the old code: the switch closed here, no login (the
    scheduler), or the owner (their path is unchanged). It reads: call it off the event loop."""
    if not open_for(biz.get("id")):
        return None
    claims = _jwt_claims()
    uid = str(claims.get("sub") or "")
    if not uid or str(biz.get("owner_id") or "") == uid:
        return None
    lead = lead_for(biz, uid, claims.get("email"))
    return None if lead.owner else lead


def chief_fail(kind: str, err: Any) -> Dict[str, Any]:
    words = err.words if isinstance(err, Refused) else str(err)
    if isinstance(err, Refused) and err.words == WHO_CAN:
        words = CHIEF_WHO_CAN
    return {"type": kind, "result": f"failed: {words}", "failed": True, "label": words[:80], "nav": None}


# ─── Routes ───────────────────────────────────────────────────────────

def _route_lead(biz: Dict[str, Any], session: UserSession) -> Lead:
    if not open_for(biz.get("id")):
        raise HTTPException(404, "Not Found")
    return lead_for(biz, session.user.id, getattr(session.user, "email", None))


def _run(fn, *args: Any) -> Any:
    try:
        return fn(*args)
    except Refused as r:
        raise HTTPException(r.status, r.words)


@router.get("/{business_id}/me")
def me(business_id: str, biz: Dict[str, Any] = Depends(business_access("viewer")),
       session: UserSession = Depends(sb_clients.authed_request)):
    """Whether this login is over teachers here, so the app shows Course Studio's buttons or not."""
    lead = _route_lead(biz, session)
    if not lead.ok and lead.why == CANT_READ:
        raise HTTPException(503, CANT_READ)      # ask again, rather than hiding the buttons on a failed read
    return {"open": True, "over_teachers": lead.ok, "role": lead.role, "why": lead.why, "money": lead.money,
            "class_settings": lead.ok and lead.settings}


@router.get("/{business_id}/classes")
def classes(business_id: str, biz: Dict[str, Any] = Depends(business_access("viewer")),
            session: UserSession = Depends(sb_clients.authed_request)):
    return _run(overview, _route_lead(biz, session))


@router.get("/{business_id}/classes/{course_id}")
def one_class(business_id: str, course_id: str, biz: Dict[str, Any] = Depends(business_access("viewer")),
              session: UserSession = Depends(sb_clients.authed_request)):
    return _run(detail, _route_lead(biz, session), course_id)


@router.post("/{business_id}/classes")
def start(business_id: str, body: Dict[str, Any] = Body(default={}),
          biz: Dict[str, Any] = Depends(business_access("viewer")),
          session: UserSession = Depends(sb_clients.authed_request)):
    return _run(start_class, _route_lead(biz, session), body)


@router.patch("/{business_id}/classes/{course_id}")
def settings(business_id: str, course_id: str, body: Dict[str, Any] = Body(default={}),
             biz: Dict[str, Any] = Depends(business_access("viewer")),
             session: UserSession = Depends(sb_clients.authed_request)):
    return _run(change_class, _route_lead(biz, session), course_id, body)


@router.post("/{business_id}/classes/{course_id}/publish")
def publish_route(business_id: str, course_id: str, body: Dict[str, Any] = Body(default={}),
                  biz: Dict[str, Any] = Depends(business_access("viewer")),
                  session: UserSession = Depends(sb_clients.authed_request)):
    return _run(publish, _route_lead(biz, session), course_id, (body or {}).get("published", True) is not False)


@router.post("/{business_id}/classes/{course_id}/lessons")
def lesson_add(business_id: str, course_id: str, body: Dict[str, Any] = Body(default={}),
               biz: Dict[str, Any] = Depends(business_access("viewer")),
               session: UserSession = Depends(sb_clients.authed_request)):
    return _run(add_lesson, _route_lead(biz, session), course_id, body)


@router.patch("/{business_id}/classes/{course_id}/lessons/{lesson_id}")
def lesson_change(business_id: str, course_id: str, lesson_id: str, body: Dict[str, Any] = Body(default={}),
                  biz: Dict[str, Any] = Depends(business_access("viewer")),
                  session: UserSession = Depends(sb_clients.authed_request)):
    return _run(change_lesson, _route_lead(biz, session), course_id, lesson_id, body)


@router.delete("/{business_id}/classes/{course_id}/lessons/{lesson_id}")
def lesson_remove(business_id: str, course_id: str, lesson_id: str,
                  biz: Dict[str, Any] = Depends(business_access("viewer")),
                  session: UserSession = Depends(sb_clients.authed_request)):
    return _run(remove_lesson, _route_lead(biz, session), course_id, lesson_id)


@router.post("/{business_id}/classes/{course_id}/lessons/{lesson_id}/move")
def lesson_move(business_id: str, course_id: str, lesson_id: str, body: Dict[str, Any] = Body(default={}),
                biz: Dict[str, Any] = Depends(business_access("viewer")),
                session: UserSession = Depends(sb_clients.authed_request)):
    return _run(move_lesson, _route_lead(biz, session), course_id, lesson_id, (body or {}).get("other_id"))


@router.post("/{business_id}/classes/{course_id}/lessons/{lesson_id}/slides")
def lesson_slides(business_id: str, course_id: str, lesson_id: str, body: Dict[str, Any] = Body(default={}),
                  biz: Dict[str, Any] = Depends(business_access("viewer")),
                  session: UserSession = Depends(sb_clients.authed_request)):
    return _run(save_slides, _route_lead(biz, session), course_id, lesson_id, body)


@router.get("/{business_id}/people")
def people(business_id: str, q: str = Query(default=""), course_id: Optional[str] = Query(default=None),
           biz: Dict[str, Any] = Depends(business_access("viewer")),
           session: UserSession = Depends(sb_clients.authed_request)):
    return _run(find_people, _route_lead(biz, session), q, course_id)


@router.post("/{business_id}/classes/{course_id}/students")
def student_add(business_id: str, course_id: str, body: Dict[str, Any] = Body(default={}),
                biz: Dict[str, Any] = Depends(business_access("viewer")),
                session: UserSession = Depends(sb_clients.authed_request)):
    return _run(enroll, _route_lead(biz, session), course_id, (body or {}).get("contact_id"))


@router.get("/{business_id}/classes/{course_id}/lessons/{lesson_id}/slides")
def lesson_slides_read(business_id: str, course_id: str, lesson_id: str,
                       biz: Dict[str, Any] = Depends(business_access("viewer")),
                       session: UserSession = Depends(sb_clients.authed_request)):
    return _run(read_slides, _route_lead(biz, session), course_id, lesson_id)


@router.delete("/{business_id}/classes/{course_id}/lessons/{lesson_id}/slides")
def lesson_slides_remove(business_id: str, course_id: str, lesson_id: str, revision: Optional[int] = Query(default=None),
                         biz: Dict[str, Any] = Depends(business_access("viewer")),
                         session: UserSession = Depends(sb_clients.authed_request)):
    return _run(remove_slides, _route_lead(biz, session), course_id, lesson_id, revision)


@router.get("/{business_id}/classes/{course_id}/work")
def class_work(business_id: str, course_id: str, lesson_id: Optional[str] = Query(default=None),
               biz: Dict[str, Any] = Depends(business_access("viewer")),
               session: UserSession = Depends(sb_clients.authed_request)):
    return _run(work, _route_lead(biz, session), course_id, lesson_id)


@router.get("/{business_id}/classes/{course_id}/homework")
def class_homework(business_id: str, course_id: str, item_id: Optional[str] = Query(default=None),
                   biz: Dict[str, Any] = Depends(business_access("viewer")),
                   session: UserSession = Depends(sb_clients.authed_request)):
    return _run(homework, _route_lead(biz, session), course_id, item_id)


@router.get("/{business_id}/classes/{course_id}/gradebook")
def class_gradebook(business_id: str, course_id: str, biz: Dict[str, Any] = Depends(business_access("viewer")),
                    session: UserSession = Depends(sb_clients.authed_request)):
    return _run(gradebook, _route_lead(biz, session), course_id)


@router.patch("/{business_id}/classes/{course_id}/students/{enrollment_id}")
def student_change(business_id: str, course_id: str, enrollment_id: str, body: Dict[str, Any] = Body(default={}),
                   biz: Dict[str, Any] = Depends(business_access("viewer")),
                   session: UserSession = Depends(sb_clients.authed_request)):
    return _run(change_student, _route_lead(biz, session), course_id, enrollment_id, body)


@router.post("/{business_id}/classes/{course_id}/students/{enrollment_id}/email-link")
def student_email_link(business_id: str, course_id: str, enrollment_id: str,
                       biz: Dict[str, Any] = Depends(business_access("viewer")),
                       session: UserSession = Depends(sb_clients.authed_request)):
    return _run(email_link, _route_lead(biz, session), course_id, enrollment_id)


@router.delete("/{business_id}/classes/{course_id}/students/{enrollment_id}")
def student_remove(business_id: str, course_id: str, enrollment_id: str,
                   biz: Dict[str, Any] = Depends(business_access("viewer")),
                   session: UserSession = Depends(sb_clients.authed_request)):
    return _run(unenroll, _route_lead(biz, session), course_id, enrollment_id)


@router.post("/{business_id}/classes/{course_id}/teachers")
def teacher_add(business_id: str, course_id: str, body: Dict[str, Any] = Body(default={}),
                biz: Dict[str, Any] = Depends(business_access("viewer")),
                session: UserSession = Depends(sb_clients.authed_request)):
    return _run(add_teacher, _route_lead(biz, session), course_id, body)


@router.delete("/{business_id}/classes/{course_id}/teachers/{teacher_id}")
def teacher_remove(business_id: str, course_id: str, teacher_id: str,
                   biz: Dict[str, Any] = Depends(business_access("viewer")),
                   session: UserSession = Depends(sb_clients.authed_request)):
    return _run(remove_teacher, _route_lead(biz, session), course_id, teacher_id)


@router.post("/{business_id}/classes/{course_id}/grade")
def grade_route(business_id: str, course_id: str, body: Dict[str, Any] = Body(default={}),
                biz: Dict[str, Any] = Depends(business_access("viewer")),
                session: UserSession = Depends(sb_clients.authed_request)):
    return _run(grade, _route_lead(biz, session), course_id, body)


@router.post("/{business_id}/classes/{course_id}/feedback")
def feedback_route(business_id: str, course_id: str, body: Dict[str, Any] = Body(default={}),
                   biz: Dict[str, Any] = Depends(business_access("viewer")),
                   session: UserSession = Depends(sb_clients.authed_request)):
    return _run(feedback, _route_lead(biz, session), course_id, body)
