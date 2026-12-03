"""The teacher hears when a student turns work in (Kevin, 2026-12-02: "look at
if people can turn in homework and it get to the teacher").

Turned-in work already reached the database (academy_save_item_work for the
schedule's homework, academy_save_work for a lesson's workbook), but nothing
told anyone: the work sat in the class's Schedule tab until somebody opened it.
Nobody had ever turned in homework, and the first student's work could have
waited there unseen.

So the classroom, once the database has the work, asks this service to tell
the teacher, by the student's class link (the same key everything else in the
classroom uses):

    POST /academy-work/<class link>/<item>/turned-in
    POST /academy-work/<class link>/lessons/<lesson>/submitted

Nothing the browser says is believed. The work is read again here with the
service role: it must belong to this link's enrollment, in a published class,
and have been turned in during the last 15 minutes. Then the church's owner
gets a phone alert and an email, and each teacher on the class an email. The
answer itself never goes in the alert or the email (it may be personal: a
character assessment, a testimony); it waits in the app, where the class's
teachers read it.

The same turn-in never alerts twice: Resend drops a repeated idempotency key,
the phone alert reuses its tag, and this replica remembers what it sent. A
sample church sends nothing. Every failure is quiet: the student's work is
already saved, and this is only the doorbell.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException

import sb_clients

logger = logging.getLogger(__name__)
router = APIRouter()

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
FRESH = timedelta(minutes=15)
_told: Dict[str, bool] = {}
_told_lock = threading.Lock()


def _uuid(v: str) -> str:
    v = (v or "").strip().lower()
    if not _UUID.match(v):
        raise HTTPException(404, "Not found")
    return v


def _when(v: Any) -> Optional[datetime]:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _fresh(v: Any, now: Optional[datetime] = None) -> bool:
    d = _when(v)
    now = now or datetime.now(timezone.utc)
    return bool(d) and timedelta(minutes=-2) <= now - d <= FRESH


def _one(path: str) -> Optional[Dict[str, Any]]:
    rows = sb_clients.sb_get_as_service(path)
    return rows[0] if isinstance(rows, list) and rows else None


def _enrollment(token: str) -> Optional[Dict[str, Any]]:
    return _one(f"/academy_enrollments?portal_token=eq.{token}&status=in.(active,completed)"
                f"&select=id,course_id,business_id,contacts(name)&limit=1")


def _course(enrollment: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    return _one(f"/academy_courses?id=eq.{enrollment['course_id']}&business_id=eq.{enrollment['business_id']}"
                f"&status=eq.published&select=id,title,business_id&limit=1")


def _student(enrollment: Dict[str, Any]) -> str:
    c = enrollment.get("contacts") or {}
    name = (c.get("name") if isinstance(c, dict) else "") or ""
    return name.strip() or "A student"


def _once(key: str) -> bool:
    """True the first time this replica sees `key`."""
    with _told_lock:
        if key in _told:
            return False
        if len(_told) > 5000:
            _told.clear()
        _told[key] = True
        return True


def _teacher_emails(course_id: str) -> List[str]:
    rows = sb_clients.sb_get_as_service(f"/academy_teachers?course_id=eq.{course_id}&select=email&limit=20") or []
    out: List[str] = []
    for r in rows if isinstance(rows, list) else []:
        e = str(r.get("email") or "").strip().lower()
        if "@" in e and e not in out:
            out.append(e)
    return out


def message(student: str, what: str, course: str) -> Dict[str, str]:
    """The words the teacher reads: who, what, which class, where to read it."""
    first = student.split()[0] if student and student != "A student" else student
    return {
        "title": f"{student} turned in {what}"[:150],
        "body": f"{course}. Open the class in Classes to read what {first} wrote.",
    }


def _send(business: Dict[str, Any], course_id: str, words: Dict[str, str], tag: str) -> None:
    """The owner's phone and inbox, each teacher's inbox. Off the request."""
    biz = str(business["id"])
    owner = str(business.get("owner_id") or "")

    def run() -> None:
        import app_base
        link = f"{app_base.app_base_url()}/?nav=build:course-studio"
        emails: List[str] = []
        if owner:
            try:
                import push_notifications
                push_notifications.send_to_user(owner, title=words["title"], body=words["body"][:160],
                                                nav="build:course-studio", tag=tag, business_id=biz)
            except Exception:  # noqa: BLE001
                logger.warning("turned-in: the owner's phone alert failed", exc_info=True)
            try:
                import messaging_router
                e = (messaging_router.owner_email_read(owner) or "").strip().lower()
                if "@" in e:
                    emails.append(e)
            except Exception:  # noqa: BLE001
                logger.warning("turned-in: the owner's email couldn't be read", exc_info=True)
        for e in _teacher_emails(course_id):
            if e not in emails:
                emails.append(e)
        if not emails:
            return
        import asyncio
        import email_sender
        for n, to in enumerate(emails):
            try:
                asyncio.run(email_sender.send_via_resend(
                    to_email=to, to_name=None,
                    from_email=os.environ.get("RESEND_FROM_EMAIL") or "noreply@mysolutionist.app",
                    from_name=business.get("name") or "Your classes", subject=words["title"], reply_to=None,
                    business_id=biz, idempotency_key=f"{tag}-{n}",
                    body=f"{words['title']}\n\n{words['body']}\n\n{link}\n"))
            except Exception:  # noqa: BLE001
                logger.warning("turned-in: an email to a teacher failed", exc_info=True)

    threading.Thread(target=run, daemon=True).start()


def _tell(enrollment: Dict[str, Any], course: Dict[str, Any], what: str, key: str) -> bool:
    import sample_church
    if sample_church.skip_id(course["business_id"]):
        return False
    business = _one(f"/businesses?id=eq.{course['business_id']}&select=id,name,owner_id&limit=1")
    if not business or not _once(key):
        return False
    tag = "turned-in-" + re.sub(r"[^0-9a-z]+", "", key)[:80]
    _send(business, str(course["id"]), message(_student(enrollment), what, course.get("title") or "Your class"), tag)
    return True


@router.post("/academy-work/{token}/{item_id}/turned-in")
def homework_turned_in(token: str, item_id: str) -> Dict[str, bool]:
    token, item_id = _uuid(token), _uuid(item_id)
    enrollment = _enrollment(token)
    course = _course(enrollment) if enrollment else None
    if not enrollment or not course:
        raise HTTPException(404, "Classroom unavailable")
    item = _one(f"/academy_schedule_items?id=eq.{item_id}&course_id=eq.{course['id']}&status=eq.published"
                f"&select=id,title,kind&limit=1")
    work = _one(f"/academy_item_work?enrollment_id=eq.{enrollment['id']}&item_id=eq.{item_id}"
                f"&select=id,done,done_at&limit=1")
    if not item or not work or not work.get("done") or not _fresh(work.get("done_at")):
        return {"told": False}
    noun = "an answer" if item.get("kind") == "discussion" else "homework"
    what = f"{noun}: “{(item.get('title') or '').strip()}”" if item.get("title") else noun
    return {"told": _tell(enrollment, course, what, f"{work['id']}{work.get('done_at')}")}


@router.post("/academy-work/{token}/lessons/{lesson_id}/submitted")
def workbook_submitted(token: str, lesson_id: str) -> Dict[str, bool]:
    token, lesson_id = _uuid(token), _uuid(lesson_id)
    enrollment = _enrollment(token)
    course = _course(enrollment) if enrollment else None
    if not enrollment or not course:
        raise HTTPException(404, "Classroom unavailable")
    lesson = _one(f"/academy_lessons?id=eq.{lesson_id}&course_id=eq.{course['id']}&select=id,title&limit=1")
    resp = _one(f"/academy_lesson_responses?enrollment_id=eq.{enrollment['id']}&lesson_id=eq.{lesson_id}"
                f"&select=submitted_at&limit=1")
    if not lesson or not resp or not _fresh(resp.get("submitted_at")):
        return {"told": False}
    title = (lesson.get("title") or "").strip()
    what = f"their work for “{title}”" if title else "their lesson work"
    return {"told": _tell(enrollment, course, what, f"{enrollment['id']}{lesson_id}{resp.get('submitted_at')}")}
