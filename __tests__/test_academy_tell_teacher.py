"""The teacher hears when a student turns work in (academy_tell_teacher.py,
Kevin 2026-12-02).

Pins:
  * homework turned in within 15 minutes, by its own class link, alerts the
    owner's phone and emails the owner and each teacher on the class, once
  * the same turn-in asked twice alerts once
  * work not done, done long ago, from another class or a class not published
    alerts nobody; a link that isn't a class link is 404
  * a lesson's workbook submitted alerts the same way; one only saved does not
  * the student's answer is never in the alert or the email
  * a sample church sends nothing
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import academy_tell_teacher as tt  # noqa: E402
from fastapi import HTTPException  # noqa: E402

TOKEN = "347c42c6-a7bb-4813-b430-3917c24b4cea"
ENR = "7555c405-2cdf-4b12-8b78-8ae1fbbe1901"
COURSE = "59f7a9fe-300d-4027-9f33-834f928505ef"
BIZ = "11111111-2222-3333-4444-555555555555"
OWNER = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
ITEM = "f0d4a649-a67c-424c-a492-4d78cfa41928"
LESSON = "d0528462-9da6-4033-844b-e1489f0b8e3a"
WORK = "99999999-8888-7777-6666-555555555555"
SECRET = "I lose my temper at home more than anyone at church knows."


def _iso(minutes_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat()


@pytest.fixture
def world(monkeypatch):
    state = {
        "enrollment": {"id": ENR, "course_id": COURSE, "business_id": BIZ, "contacts": {"name": "Latoya Wright"}},
        "course": {"id": COURSE, "title": "Ordination Preparation: Youth Pastor", "business_id": BIZ},
        "item": {"id": ITEM, "title": "Assess your character against Scripture", "kind": "homework"},
        "work": {"id": WORK, "done": True, "done_at": _iso(1), "answer": SECRET},
        "lesson": {"id": LESSON, "title": "Week 2: Your character (we meet)"},
        "response": {"submitted_at": _iso(1), "answers": {"workbook-0": SECRET}},
        "teachers": [{"email": "Grace@Example.org"}, {"email": "pastor@example.org"}],
        "sample": False,
    }
    pushes, emails = [], []

    def get(path):
        if path.startswith("/academy_enrollments"):
            return [state["enrollment"]] if TOKEN in path and state["enrollment"] else []
        if path.startswith("/academy_courses"):
            return [state["course"]] if state["course"] and "status=eq.published" in path else []
        if path.startswith("/academy_schedule_items"):
            return [state["item"]] if state["item"] and f"course_id=eq.{COURSE}" in path else []
        if path.startswith("/academy_item_work"):
            return [state["work"]] if state["work"] else []
        if path.startswith("/academy_lessons"):
            return [state["lesson"]] if state["lesson"] else []
        if path.startswith("/academy_lesson_responses"):
            return [state["response"]] if state["response"] else []
        if path.startswith("/academy_teachers"):
            return state["teachers"]
        if path.startswith("/businesses"):
            return [{"id": BIZ, "name": "Love City Church", "owner_id": OWNER}]
        raise AssertionError(path)

    monkeypatch.setattr(tt.sb_clients, "sb_get_as_service", get)

    class Now:
        def __init__(self, target, daemon=None):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(tt.threading, "Thread", Now)
    import push_notifications
    import messaging_router
    import email_sender
    import sample_church
    import app_base
    monkeypatch.setattr(push_notifications, "send_to_user", lambda uid, **k: pushes.append({"uid": uid, **k}) or 1)
    monkeypatch.setattr(messaging_router, "owner_email_read", lambda uid: "Pastor@LoveCity.org" if uid == OWNER else "")

    async def send(**k):
        emails.append(k)
        return {"ok": True}

    monkeypatch.setattr(email_sender, "send_via_resend", send)
    monkeypatch.setattr(sample_church, "skip_id", lambda b: state["sample"])
    monkeypatch.setattr(app_base, "app_base_url", lambda: "https://system.mysolutionist.app")
    tt._told.clear()
    return state, pushes, emails


def test_turned_in_homework_tells_owner_and_teachers_once(world):
    state, pushes, emails = world
    assert tt.homework_turned_in(TOKEN, ITEM) == {"told": True}
    assert [p["uid"] for p in pushes] == [OWNER]
    assert pushes[0]["title"] == "Latoya Wright turned in homework: “Assess your character against Scripture”"
    assert pushes[0]["nav"] == "build:course-studio"
    assert sorted(e["to_email"] for e in emails) == ["grace@example.org", "pastor@example.org", "pastor@lovecity.org"]
    assert len({e["idempotency_key"] for e in emails}) == 3
    assert "Ordination Preparation: Youth Pastor" in emails[0]["body"]
    assert "build:course-studio" in emails[0]["body"]
    # asked again: nothing new
    assert tt.homework_turned_in(TOKEN, ITEM) == {"told": False}
    assert len(pushes) == 1 and len(emails) == 3


def test_the_answer_never_leaves_the_app(world):
    state, pushes, emails = world
    tt.homework_turned_in(TOKEN, ITEM)
    tt.workbook_submitted(TOKEN, LESSON)
    blob = repr(pushes) + repr(emails)
    assert SECRET not in blob


@pytest.mark.parametrize("change", [
    lambda s: s["work"].update(done=False),
    lambda s: s["work"].update(done_at=_iso(60)),
    lambda s: s.update(work=None),
    lambda s: s.update(item=None),
])
def test_work_not_just_turned_in_tells_nobody(world, change):
    state, pushes, emails = world
    change(state)
    assert tt.homework_turned_in(TOKEN, ITEM) == {"told": False}
    assert pushes == [] and emails == []


def test_not_a_class_link_is_404(world):
    state, pushes, emails = world
    with pytest.raises(HTTPException) as e:
        tt.homework_turned_in("not-a-token", ITEM)
    assert e.value.status_code == 404
    state["course"] = None  # class not published
    with pytest.raises(HTTPException):
        tt.homework_turned_in(TOKEN, ITEM)
    assert pushes == [] and emails == []


def test_workbook_submitted_tells_saved_does_not(world):
    state, pushes, emails = world
    assert tt.workbook_submitted(TOKEN, LESSON) == {"told": True}
    assert pushes[0]["title"] == "Latoya Wright turned in their work for “Week 2: Your character (we meet)”"
    state["response"] = {"submitted_at": None}
    tt._told.clear()
    pushes.clear()
    assert tt.workbook_submitted(TOKEN, LESSON) == {"told": False}
    assert pushes == []


def test_sample_church_sends_nothing(world):
    state, pushes, emails = world
    state["sample"] = True
    assert tt.homework_turned_in(TOKEN, ITEM) == {"told": False}
    assert pushes == [] and emails == []


def test_router_is_mounted_before_the_site_catch_all():
    src = open(os.path.join(ROOT, "kmj_intake_automation.py"), encoding="utf-8").read()
    assert src.index("include_router(academy_tell_teacher_router)") < src.index("include_router(public_site_router)")
