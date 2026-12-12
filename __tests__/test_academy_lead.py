"""Over teachers (academy_lead.py, CLASS_LEADS): who may start, write, publish, enroll, put teachers on and grade,
at two churches; another church's class, a private class and a class with a price; a failed areas read; the switch
off; people found by name; the new teacher's email; and Chief's class verbs holding the same rule as the routes.

The store below answers the module's real PostgREST paths (its filters are parsed, not matched), so a write that
dropped its business filter would reach the other church's rows here too. Made-up ids, names and addresses only."""
from __future__ import annotations

import asyncio
import base64
import json
import uuid
from types import SimpleNamespace
from urllib.parse import unquote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import academy_lead as al
import business_access as ba
import sb_clients

CH1, CH2 = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
PASTOR, PASTOR2 = "a0000000-0000-4000-8000-0000000000a1", "a0000000-0000-4000-8000-0000000000a2"
ADMIN, LEAD, PLAIN = "b0000000-0000-4000-8000-0000000000b1", "b0000000-0000-4000-8000-0000000000b2", \
    "b0000000-0000-4000-8000-0000000000b3"
MEMBER, WIDE, ODD = "b0000000-0000-4000-8000-0000000000b4", "b0000000-0000-4000-8000-0000000000b5", \
    "b0000000-0000-4000-8000-0000000000b6"
LEAD2 = "b0000000-0000-4000-8000-0000000000c2"
# A Manager the church itself put in Groups & classes (business_users.areas), not by Chief's guess.
PICK = "b0000000-0000-4000-8000-0000000000b7"
# A Manager in Groups & classes only by Chief's guess (church_areas.my_areas), nothing picked.
GUESS = "b0000000-0000-4000-8000-0000000000b8"
EMAIL = {PICK: "pick@example.org", GUESS: "guess@example.org", PASTOR: "pastor@example.org", PASTOR2: "pastor2@example.org", ADMIN: "admin@example.org",
         LEAD: "lead@example.org", PLAIN: "plain@example.org", MEMBER: "member@example.org",
         WIDE: "wide@example.org", ODD: "odd@example.org", LEAD2: "lead2@example.org"}
# The areas each Manager's view reads (church_areas.my_areas); None: the read failed.
VIEWS = {LEAD: {"areas": ["people_care", "groups_classes"]}, PLAIN: {"areas": ["worship_media"]},
         WIDE: {"areas": None}, ODD: None, LEAD2: {"areas": ["groups_classes"]}, GUESS: {"areas": ["groups_classes"]}}

C_OPEN, C_QUIET, C_TAUGHT, C_PRICED, C_THEIRS = (f"c0000000-0000-4000-8000-00000000000{i}" for i in range(1, 6))
L1, L2, L9 = "d0000000-0000-4000-8000-000000000001", "d0000000-0000-4000-8000-000000000002", \
    "d0000000-0000-4000-8000-000000000009"
P_ADA, P_KID, P_ADA2, P_THEIRS = (f"e0000000-0000-4000-8000-00000000000{i}" for i in range(1, 5))
ITEM = "f0000000-0000-4000-8000-000000000001"
T1, T2 = "f1000000-0000-4000-8000-000000000001", "f1000000-0000-4000-8000-000000000002"

READY = {"content": "Read this.", "title": "One"}


def _rows():
    return {
        "businesses": [{"id": CH1, "owner_id": PASTOR, "type": "church", "name": "Made-up Church"},
                       {"id": CH2, "owner_id": PASTOR2, "type": "church", "name": "Other Made-up Church"}],
        "business_users": [
            {"business_id": CH1, "user_id": ADMIN, "status": "active", "role": "admin"},
            {"business_id": CH1, "user_id": LEAD, "status": "active", "role": "manager",
             "areas": ["people_care", "groups_classes"]},
            {"business_id": CH1, "user_id": PLAIN, "status": "active", "role": "manager"},
            {"business_id": CH1, "user_id": MEMBER, "status": "active", "role": "member"},
            {"business_id": CH1, "user_id": WIDE, "status": "active", "role": "manager"},
            {"business_id": CH1, "user_id": ODD, "status": "active", "role": "manager"},
            {"business_id": CH1, "user_id": PICK, "status": "active", "role": "manager",
             "areas": ["people_care", "groups_classes"]},
            {"business_id": CH2, "user_id": LEAD2, "status": "active", "role": "manager", "areas": ["groups_classes"]},
            {"business_id": CH1, "user_id": GUESS, "status": "active", "role": "manager"}],
        "academy_courses": [
            {"id": C_OPEN, "business_id": CH1, "title": "Foundations", "description": "Begin here.", "status": "draft",
             "private": False, "product_id": None, "grading_mode": "percentage", "updated_at": "1"},
            {"id": C_QUIET, "business_id": CH1, "title": "Quiet class", "description": "x", "status": "draft",
             "private": True, "product_id": None, "grading_mode": "completion", "updated_at": "2"},
            {"id": C_TAUGHT, "business_id": CH1, "title": "Taught privately", "description": "x", "status": "draft",
             "private": True, "product_id": None, "grading_mode": "completion", "updated_at": "3"},
            {"id": C_PRICED, "business_id": CH1, "title": "Paid workshop", "description": "x", "status": "draft",
             "private": False, "product_id": "prod-1", "grading_mode": "completion", "updated_at": "4"},
            {"id": C_THEIRS, "business_id": CH2, "title": "Their class", "description": "x", "status": "draft",
             "private": False, "product_id": None, "grading_mode": "completion", "updated_at": "5"}],
        "academy_lessons": [
            {"id": L1, "course_id": C_OPEN, "business_id": CH1, "sort_order": 0, "updated_at": "u1", **READY},
            {"id": L2, "course_id": C_OPEN, "business_id": CH1, "sort_order": 1, "updated_at": "u2",
             "title": "Two", "content": "More."},
            {"id": "d0000000-0000-4000-8000-000000000003", "course_id": C_PRICED, "business_id": CH1,
             "sort_order": 0, **READY},
            {"id": L9, "course_id": C_THEIRS, "business_id": CH2, "sort_order": 0, **READY}],
        "academy_teachers": [{"id": T1, "course_id": C_TAUGHT, "email": "lead@example.org", "role": "teacher"},
                             {"id": T2, "course_id": C_OPEN, "email": "member@example.org", "role": "teacher"}],
        "academy_enrollments": [],
        "academy_lesson_responses": [],
        "academy_schedule_items": [{"id": ITEM, "course_id": C_OPEN, "business_id": CH1}],
        "academy_item_work": [],
        "academy_decks": [],
        "contacts": [
            {"id": P_ADA, "business_id": CH1, "name": "Ada Made-up", "created_at": "2024-03-02T00:00:00+00:00",
             "birthdate": "1980-01-01", "tags": ["choir"], "email": "ada@example.org", "metadata": {}},
            {"id": P_ADA2, "business_id": CH1, "name": "Ada Made-up", "created_at": "2025-07-02T00:00:00+00:00",
             "birthdate": None, "tags": [], "email": None, "metadata": {}},
            {"id": P_KID, "business_id": CH1, "name": "Ada Made-up", "created_at": "2026-01-02T00:00:00+00:00",
             "birthdate": "2016-05-05", "tags": [], "email": None, "metadata": {}},
            {"id": "e0000000-0000-4000-8000-000000000009", "business_id": CH1, "name": "Ada Made-up (old copy)",
             "created_at": "2020-01-01", "metadata": {"merged_into": P_ADA}},
            {"id": P_THEIRS, "business_id": CH2, "name": "Ada Made-up", "metadata": {}}],
        "children": [],
    }


class Store:
    """The class tables behind sb_clients' service-role calls, with real filters."""

    def __init__(self):
        self.t = _rows()
        self.n = 0
        self.reads = 0
        self.failed = 0
        self.error = None
        self.rpcs = []
        self.down = set()

    @staticmethod
    def _parse(path):
        table, _, query = path.lstrip("/").partition("?")
        out, limit = [], None
        for part in query.split("&"):
            if not part:
                continue
            key, _, val = part.partition("=")
            if key in ("select", "order"):
                continue
            if key == "limit":
                limit = int(val)
                continue
            op, _, arg = val.partition(".")
            neg = op == "not"
            if neg:
                op, _, arg = arg.partition(".")
            out.append((unquote(key), op, unquote(arg), neg))
        return table, out, limit, query

    @staticmethod
    def _val(row, key):
        if "->>" in key:
            col, _, sub = key.partition("->>")
            return (row.get(col) or {}).get(sub)
        return row.get(key)

    def _keep(self, row, f):
        for key, op, arg, neg in f:
            v = self._val(row, key)
            if op == "eq":
                ok = str(v) == arg
            elif op == "neq":
                ok = str(v) != arg
            elif op == "is":
                ok = (v is None) if arg == "null" else (v is True if arg == "true" else v is False)
            elif op == "in":
                ok = str(v) in arg.strip("()").split(",")
            elif op == "ilike":
                ok = arg.strip("*").replace("\\", "").lower() in str(v or "").lower()
            elif op == "gt":
                ok = str(v) > arg
            else:
                raise AssertionError(f"filter {op}")
            if ok == neg:
                return False
        return True

    def _fail(self, status=503, code="", message=""):
        self.failed += 1
        self.error = {"status": status, "code": code, "message": message}
        return None

    def get(self, path, redact=False):
        self.error = None
        self.reads += 1
        table, f, limit, query = self._parse(path)
        if table in self.down:
            return self._fail()
        rows = [dict(r) for r in self.t.get(table, []) if self._keep(r, f)]
        if table == "academy_enrollments" and "contacts(name)" in query:
            names = {c["id"]: c.get("name") for c in self.t["contacts"]}
            for r in rows:
                r["contacts"] = {"name": names.get(r.get("contact_id"))}
        if table == "academy_enrollments" and "contacts(name,email)" in query:
            people = {c["id"]: c for c in self.t["contacts"]}
            for r in rows:
                p = people.get(r.get("contact_id")) or {}
                r["contacts"] = {"name": p.get("name"), "email": p.get("email")}
        if table == "academy_lessons" and "sort_order.desc" in query:
            rows.sort(key=lambda r: -int(r.get("sort_order") or 0))
        return rows[:limit] if limit else rows

    def get_all(self, path, key="id", strict=False, redact=False):
        got = self.get(path)
        if got is None and strict:
            raise sb_clients.PartialRead("down")
        return got

    def post(self, path, body, prefer=None, redact=False):
        self.error = None
        table = path.lstrip("/").partition("?")[0]
        if table.startswith("rpc/"):
            return self.rpc(table[4:], body)
        if table in self.down:
            return self._fail()
        uniq = {"academy_teachers": ("course_id", "email"), "academy_enrollments": ("course_id", "contact_id")}
        if table in uniq and any(all(str(r.get(k)) == str(body.get(k)) for k in uniq[table]) for r in self.t[table]):
            return self._fail(409, "23505", "duplicate")
        row = {"id": str(uuid.uuid4()), **body}
        if table == "academy_enrollments":
            row.setdefault("status", "active")
        self.t.setdefault(table, []).append(row)
        return [dict(row)]

    def patch(self, path, body, redact=False):
        self.error = None
        table, f, _, _ = self._parse(path)
        if table in self.down:
            return self._fail()
        hit = [r for r in self.t.get(table, []) if self._keep(r, f)]
        for r in hit:
            r.update(body)
        return [dict(r) for r in hit]

    def delete(self, path):
        table, f, _, _ = self._parse(path)
        before = len(self.t.get(table, []))
        self.t[table] = [r for r in self.t.get(table, []) if not self._keep(r, f)]
        return len(self.t[table]) < before or True

    def rpc(self, name, body):
        self.rpcs.append((name, body))
        if name in self.down:
            return self._fail(404, "PGRST202", "Could not find the function")
        if name == "academy_author_as":
            doc = body["p_document"]
            cid = doc.get("course_id") or str(uuid.uuid4())
            if not doc.get("course_id"):
                self.t["academy_courses"].append({"id": cid, "business_id": body["p_business"],
                                                  "title": doc.get("title"), "status": "draft", "private": False})
            return {"saved": True, "course_id": cid, "course_title": doc.get("title") or "Foundations",
                    "lesson_ids": ["x"], "status": "draft"}
        if name == "academy_inspect_as":
            if body["p_course"]:
                return {"course": {"id": body["p_course"]}, "lessons": [
                    {**r, "slides_saved": False} for r in self.t["academy_lessons"] if r["course_id"] == body["p_course"]]}
            return {"courses": [{"id": c["id"], "title": c["title"]} for c in self.t["academy_courses"]
                                if c["business_id"] == body["p_business"]]}
        if name == "academy_save_deck_as":           # as the live function: a deck starts at 1, a wrong revision stops
            d = next((r for r in self.t.setdefault("academy_decks", []) if r["lesson_id"] == body["p_lesson"]), None)
            if d is not None and body.get("p_revision") is not None and d["revision"] != body["p_revision"]:
                return self._fail(400, "P0001", "These slides changed since you opened them. Reload to see the latest.")
            if d is None:
                d = {"lesson_id": body["p_lesson"], "revision": 0}
                self.t["academy_decks"].append(d)
            d.update(slides=body.get("p_slides"), revision=d["revision"] + 1)
            return {"lesson_id": body["p_lesson"], "revision": d["revision"]}
        if name == "academy_grade_work_as":
            return None
        if name == "academy_move_lesson_as":
            a = next(r for r in self.t["academy_lessons"] if r["id"] == body["p_lesson"])
            b = next(r for r in self.t["academy_lessons"] if r["id"] == body["p_other"])
            a["sort_order"], b["sort_order"] = b["sort_order"], a["sort_order"]
            return None
        if name == "academy_gradebook_as":
            return [{"id": e["id"], "name": "Student", "status": e["status"], "result": {}}
                    for e in self.t["academy_enrollments"] if e["course_id"] == body["p_course"]]
        raise AssertionError(name)


@pytest.fixture
def db(monkeypatch):
    s = Store()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", s.get)
    monkeypatch.setattr(sb_clients, "sb_get_all_as_service", s.get_all)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", s.post)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", s.patch)
    monkeypatch.setattr(sb_clients, "sb_delete_as_service", s.delete)
    monkeypatch.setattr(sb_clients, "failures", lambda: s.failed)
    monkeypatch.setattr(sb_clients, "sb_count_as_service", lambda path: (lambda got: None if got is None else len(got))(
        s.get(path)))
    import rate_limit
    s.limits, s.taken = set(), []
    monkeypatch.setattr(rate_limit, "allow_strict",
                        lambda bucket, key, **k: bucket not in s.limits and (s.taken.append((bucket, key)) or True))
    monkeypatch.setattr(sb_clients, "last_error", lambda: s.error)
    monkeypatch.setenv("CLASS_LEADS", "on")
    import church_areas
    import church_follow_up
    import member_asks
    import reach_social
    import sample_church
    monkeypatch.setattr(church_areas, "mode", lambda: "on")
    monkeypatch.setattr(church_areas, "my_areas", lambda b, u, r: VIEWS.get(str(u)))
    monkeypatch.setattr(church_follow_up, "is_church", lambda b: (b or {}).get("type") == "church")
    monkeypatch.setattr(reach_social, "church_here", lambda b: True)
    monkeypatch.setattr(member_asks, "platform_church", lambda b: False)
    monkeypatch.setattr(sample_church, "skip_id", lambda b: False)
    s.audit = []
    import audit_log
    monkeypatch.setattr(audit_log, "record", lambda *a, **k: s.audit.append((a, k)) or True)
    s.mail = []

    async def send(**k):
        s.mail.append(k)
        return {"id": "made-up"}

    import email_sender
    monkeypatch.setattr(al, "_background", lambda run: run())
    monkeypatch.setattr(email_sender, "send_via_resend", send)
    monkeypatch.setattr(ba.billing_context, "set_current", lambda b: None)
    return s


def lead(uid, church=CH1):
    biz = next(b for b in _rows()["businesses"] if b["id"] == church)
    return al.lead_for(biz, uid, EMAIL[uid])


def client(uid):
    app = FastAPI()
    app.include_router(al.router)
    user = SimpleNamespace(user=SimpleNamespace(id=uid, email=EMAIL[uid], user_metadata={}), token="t")
    app.dependency_overrides[sb_clients.authed_request] = lambda: user
    return TestClient(app)


# ─── 1. The rule ──────────────────────────────────────────────────────

@pytest.mark.parametrize("uid,ok", [(PASTOR, True), (ADMIN, True), (LEAD, True), (PICK, True), (WIDE, False),
                                    (GUESS, False), (PLAIN, False), (MEMBER, False), (ODD, False)])
def test_who_is_over_teachers(db, uid, ok):
    """Kevin 2026-12-11: "only assigned managers should do all class stuff". A Manager the church picked Groups &
    classes for is over teachers; one who sees the whole church (WIDE) or is there by Chief's guess (GUESS) isn't."""
    got = lead(uid)
    assert got.ok is ok, got.why


def test_a_seat_read_that_fails_is_a_no_and_says_try_again(db, monkeypatch):
    plain_get = db.get
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, redact=False: db._fail() if (
        path.startswith("/business_users?") and "select=areas&" in path) else plain_get(path))
    got = lead(LEAD)
    assert not got.ok and got.why == al.CANT_READ
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes", json={"title": "New"})
    assert r.status_code == 503 and "couldn't be read" in r.json()["detail"]


def test_chiefs_guess_of_areas_is_never_asked(db, monkeypatch):
    import church_areas

    def boom(*a):
        raise AssertionError("the guess was asked")
    monkeypatch.setattr(church_areas, "my_areas", boom)
    assert lead(LEAD).ok and not lead(GUESS).ok and not lead(WIDE).ok


def test_a_role_read_that_raises_is_a_no(db, monkeypatch):
    import business_users_router

    def boom(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(business_users_router, "role_of", boom)
    got = lead(ADMIN)
    assert not got.ok and got.why == al.CANT_READ


def test_a_business_that_isnt_a_church_keeps_its_owner_alone(db):
    biz = {"id": CH1, "owner_id": PASTOR, "type": "coaching"}
    assert al.lead_for(biz, PASTOR, EMAIL[PASTOR]).ok
    assert not al.lead_for(biz, ADMIN, EMAIL[ADMIN]).ok
    assert al.lead_for(biz, ADMIN, EMAIL[ADMIN]).why == al.NOT_CHURCH


def test_who_sees_what_off_still_needs_the_churchs_pick(db, monkeypatch):
    import church_areas
    monkeypatch.setattr(church_areas, "mode", lambda: "off")
    assert not lead(PLAIN).ok and not lead(WIDE).ok and lead(LEAD).ok


# ─── 2. Every action, every role, two churches ────────────────────────

ACTIONS = {
    "start": lambda c: c.post(f"/academy-lead/{CH1}/classes", json={"title": "Leaders 101"}),
    "list": lambda c: c.get(f"/academy-lead/{CH1}/classes"),
    "detail": lambda c: c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}"),
    "settings": lambda c: c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"description": "Better."}),
    "publish": lambda c: c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/publish", json={"published": True}),
    "unpublish": lambda c: c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/publish", json={"published": False}),
    "add_lesson": lambda c: c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons", json={"title": "Three"}),
    "change_lesson": lambda c: c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}", json={"content": "x"}),
    "move_lesson": lambda c: c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/move", json={"other_id": L2}),
    "slides": lambda c: c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides", json={"slides": []}),
    "people": lambda c: c.get(f"/academy-lead/{CH1}/people", params={"q": "Ada"}),
    "enroll": lambda c: c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students", json={"contact_id": P_ADA}),
    "add_teacher": lambda c: c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers",
                                    json={"email": "new.teacher@example.org", "role": "assistant"}),
    "remove_teacher": lambda c: c.delete(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers/{T2}"),
    "feedback": lambda c: c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/feedback",
                                 json={"enrollment_id": "e1000000-0000-4000-8000-000000000001", "item_id": ITEM,
                                       "feedback": "Good"}),
    "remove_lesson": lambda c: c.delete(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L2}"),
    "slides_read": lambda c: c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides"),
    "slides_remove": lambda c: c.delete(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides",
                                        params={"revision": 1}),
    "work": lambda c: c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}/work"),
    "homework": lambda c: c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}/homework"),
    "gradebook": lambda c: c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}/gradebook"),
    "change_student": lambda c: c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}", json={"notes": "Kind."}),
}
E1 = "e1000000-0000-4000-8000-000000000001"


@pytest.mark.parametrize("action", sorted(ACTIONS))
@pytest.mark.parametrize("uid,allowed", [(PASTOR, True), (ADMIN, True), (LEAD, True),
                                         (PLAIN, False), (MEMBER, False)])
def test_each_role_for_each_action(db, action, uid, allowed):
    if action == "feedback":
        db.t["academy_item_work"].append({"enrollment_id": "e1000000-0000-4000-8000-000000000001", "item_id": ITEM,
                                          "course_id": C_OPEN})
    if action == "change_student":
        db.t["academy_enrollments"].append({"id": E1, "course_id": C_OPEN, "business_id": CH1, "contact_id": P_ADA,
                                            "status": "active", "progress": {}, "homework": {}, "notes": ""})
    r = ACTIONS[action](client(uid))
    if allowed:
        assert r.status_code == 200, (action, r.status_code, r.text)
    else:
        assert r.status_code == 403, (action, r.status_code, r.text)
        assert "Groups & classes" in r.json()["detail"]


@pytest.mark.parametrize("action", sorted(set(ACTIONS) - {"list", "start", "people"}))
def test_one_church_never_reaches_anothers_classes(db, action):
    """The other church's Manager over teachers, through their own church's id: their class isn't there; through
    this church's id: they're not even a login here."""
    c = client(LEAD2)
    r = ACTIONS[action](_Swap(c, {C_OPEN: C_THEIRS, L1: L9, L2: L9}))
    assert r.status_code == 404, (action, r.text)     # this church's id: they're no login here (business_access)
    r = ACTIONS[action](_Swap(c, {CH1: CH2}))           # their own church's id, this church's class: not there
    assert r.status_code == 404, (action, r.text)
    mine = next(c for c in db.t["academy_courses"] if c["id"] == C_OPEN)
    assert mine["description"] == "Begin here." and mine["status"] == "draft"
    assert {x["id"] for x in db.t["academy_lessons"]} >= {L1, L2}
    assert db.t["academy_enrollments"] == [] and len(db.t["academy_teachers"]) == 2


def test_the_other_church_runs_its_own_classes(db):
    """Two churches: the same rule holds at the other one, on its own class."""
    c = client(LEAD2)
    assert c.post(f"/academy-lead/{CH2}/classes/{C_THEIRS}/publish", json={"published": True}).status_code == 200
    assert c.post(f"/academy-lead/{CH2}/classes/{C_THEIRS}/students", json={"contact_id": P_THEIRS}).status_code == 200
    assert c.post(f"/academy-lead/{CH2}/classes", json={"title": "Theirs too"}).status_code == 200
    assert next(x for x in db.t["academy_courses"] if x["id"] == C_THEIRS)["status"] == "published"
    assert c.post(f"/academy-lead/{CH2}/classes/{C_THEIRS}/students", json={"contact_id": P_ADA}).status_code == 404


def test_a_class_id_from_another_church_is_not_here(db):
    """This church's Manager names the other church's class from inside this church: not here, nothing changed."""
    c = client(LEAD)
    for r in (c.get(f"/academy-lead/{CH1}/classes/{C_THEIRS}"),
              c.post(f"/academy-lead/{CH1}/classes/{C_THEIRS}/publish", json={"published": True}),
              c.post(f"/academy-lead/{CH1}/classes/{C_THEIRS}/students", json={"contact_id": P_ADA}),
              c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students", json={"contact_id": P_THEIRS}),
              c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L9}", json={"title": "x"})):
        assert r.status_code == 404, r.text
    assert next(x for x in db.t["academy_courses"] if x["id"] == C_THEIRS)["status"] == "draft"
    assert db.t["academy_enrollments"] == []
    ids = {x["id"] for x in client(LEAD).get(f"/academy-lead/{CH1}/classes").json()["classes"]}
    assert C_THEIRS not in ids


class _Swap:
    """A client whose paths have ids swapped, to aim the same action at another church."""

    def __init__(self, c, swap):
        self.c, self.swap = c, swap

    def _p(self, p):
        for a, b in self.swap.items():
            p = p.replace(a, b)
        return p

    def __getattr__(self, m):
        return lambda p, **k: getattr(self.c, m)(self._p(p), **k)


# ─── 3. A teacher, private classes, a price ───────────────────────────

def test_a_teacher_who_isnt_over_teachers_is_refused_even_on_their_own_class(db):
    """MEMBER teaches Foundations (academy_teachers) but is a member-level login: the routes are for those over
    teachers; their own class stays theirs through the teacher workspace, as before."""
    c = client(MEMBER)
    for r in (c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"title": "Mine"}),
              c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students", json={"contact_id": P_ADA}),
              c.get(f"/academy-lead/{CH1}/classes/{C_QUIET}")):
        assert r.status_code == 403
    assert next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)["title"] == "Foundations"


def test_a_private_class_is_out_of_reach_unless_you_teach_it(db):
    c = client(LEAD)
    ids = {x["id"] for x in c.get(f"/academy-lead/{CH1}/classes").json()["classes"]}
    assert C_QUIET not in ids and C_TAUGHT in ids
    assert c.get(f"/academy-lead/{CH1}/classes/{C_QUIET}").status_code == 404
    assert c.get(f"/academy-lead/{CH1}/classes/{C_TAUGHT}").status_code == 200
    assert client(ADMIN).get(f"/academy-lead/{CH1}/classes/{C_QUIET}").status_code == 404
    assert client(PASTOR).get(f"/academy-lead/{CH1}/classes/{C_QUIET}").status_code == 200


def test_making_a_class_private_is_the_owners_or_its_own_teachers(db):
    r = client(ADMIN).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"private": True})
    assert r.status_code == 403 and r.json()["detail"] == al.PRIVATE_WHO
    db.t["academy_teachers"].append({"id": "f1000000-0000-4000-8000-000000000009", "course_id": C_TAUGHT,
                                     "email": EMAIL[PICK], "role": "teacher"})
    assert client(PICK).patch(f"/academy-lead/{CH1}/classes/{C_TAUGHT}", json={"private": False}).status_code == 200
    assert client(PASTOR).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"private": True}).status_code == 200


# ─── How a class looks and who can join: assigned logins only ───────

@pytest.mark.parametrize("uid,sets", [(PASTOR, True), (ADMIN, True), (PICK, True), (LEAD, True), (WIDE, False),
                                      (GUESS, False), (PLAIN, False), (MEMBER, False), (ODD, False)])
def test_who_sets_how_a_class_looks_and_who_can_join(db, uid, sets):
    """Kevin 2026-12-11: "only if they are assigned to that area", then "only assigned managers should do all class
    stuff": whoever is over teachers sets these too, and nobody else."""
    got = lead(uid)
    assert got.settings is sets and got.ok is sets, got.why
    if uid in (PASTOR, PICK, LEAD, GUESS):
        me = client(uid).get(f"/academy-lead/{CH1}/me").json()
        assert me["over_teachers"] is sets and me["class_settings"] is sets


def test_who_sees_what_off_leaves_these_with_the_assigned(db, monkeypatch):
    import church_areas
    monkeypatch.setattr(church_areas, "mode", lambda: "off")
    assert lead(PICK).ok and lead(PICK).settings
    assert lead(ADMIN).settings and lead(PASTOR).settings and not lead(WIDE).ok


@pytest.mark.parametrize("uid", [GUESS, WIDE])
def test_a_manager_by_chiefs_guess_or_the_whole_church_runs_no_class(db, uid):
    c = client(uid)
    for body in ({"description": "Fine."}, {"self_join": False, "private": False}, {"look": {"style": "paper"}}):
        r = c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json=body)
        assert r.status_code == 403 and r.json()["detail"] == al.WHO_CAN, (body, r.text)
    for r in (c.post(f"/academy-lead/{CH1}/classes", json={"title": "New"}),
              c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/publish", json={"published": True}),
              c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students", json={"contact_id": P_ADA})):
        assert r.status_code == 403 and "Groups & classes" in r.json()["detail"], r.text
    row = next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)
    assert "look" not in row and "self_join" not in row and row["description"] == "Begin here."
    assert row["status"] == "draft" and db.t["academy_enrollments"] == []


def test_an_assigned_manager_sets_the_look_and_who_can_join(db):
    c = client(PICK)
    look = {"style": "paper", "accent": "#C2185B", "text": "large", "student_switch": False}
    r = c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"look": look})
    assert r.status_code == 200, r.text
    saved = {"style": "paper", "accent": "#c2185b", "text": "large", "student_switch": False}
    row = next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)
    assert row["look"] == saved and r.json()["class"]["look"] == saved
    assert c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}").json()["class"]["look"] == saved
    assert c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}",
                   json={"self_join": False, "private": False}).status_code == 200
    assert row["self_join"] is False and row["private"] is False
    assert c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"look": None}).status_code == 200
    assert row["look"] is None
    assert any("look" in str((a, k)) for a, k in db.audit)
    r = client(ADMIN).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"look": {"style": "gold"}})
    assert r.status_code == 200 and row["look"] == {"style": "gold", "text": "regular", "student_switch": True}


@pytest.mark.parametrize("bad", [{"style": "neon"}, {"style": "paper", "accent": "red"},
                                 {"style": "paper", "ground": "#12345"}, {"style": "paper", "text": "huge"},
                                 {"style": "paper", "student_switch": "yes"}, {"style": "paper", "extra": 1},
                                 {}, "paper", [1], 3])
def test_a_look_course_setup_never_makes_is_refused(db, bad):
    r = client(ADMIN).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"look": bad})
    assert r.status_code == 400, (bad, r.text)
    assert "look" not in next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)


def test_a_class_with_a_price_publishes_and_enrolls_only_with_the_money_logins(db):
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_PRICED}/publish", json={"published": True})
    assert r.status_code == 403 and "price" in r.json()["detail"]
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_PRICED}/students", json={"contact_id": P_ADA})
    assert r.status_code == 403
    assert client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_PRICED}/lessons",
                             json={"title": "x", "content": "Read this."}).status_code == 200
    assert client(ADMIN).post(f"/academy-lead/{CH1}/classes/{C_PRICED}/publish", json={"published": True}).status_code == 200
    assert client(ADMIN).post(f"/academy-lead/{CH1}/classes/{C_PRICED}/students",
                              json={"contact_id": P_ADA}).status_code == 200


def test_no_route_changes_a_price_or_a_status_through_the_settings(db):
    client(LEAD).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}",
                       json={"description": "New", "product_id": "prod-9", "status": "published",
                             "business_id": CH2})
    row = next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)
    assert row["product_id"] is None and row["status"] == "draft" and row["business_id"] == CH1
    assert row["description"] == "New"


# ─── 4. What each action does ─────────────────────────────────────────

def test_starting_a_class_puts_its_starter_on_it_as_teacher(db):
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes", json={"title": "Leaders 101", "description": "Hi"})
    new = r.json()["class"]
    assert new["status"] == "draft" and new["you_teach"] == "teacher"
    row = next(x for x in db.t["academy_courses"] if x["id"] == new["id"])
    assert row["business_id"] == CH1
    assert {"course_id": new["id"], "email": "lead@example.org", "role": "teacher"}.items() <= next(
        t for t in db.t["academy_teachers"] if t["course_id"] == new["id"]).items()
    assert any(a[1]["verb"] == "academy.start_class" and a[1]["authorized_by"] == "over_teachers:manager"
               for a in db.audit)


def test_a_class_not_ready_stays_a_draft_and_says_why(db):
    db.t["academy_courses"][0]["description"] = ""
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/publish", json={"published": True})
    assert r.status_code == 409 and "Tell students" in r.json()["detail"]
    assert db.t["academy_courses"][0]["status"] == "draft"


def test_enrolling_again_brings_back_a_dropped_student_with_their_work(db):
    c = client(LEAD)
    eid = c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students", json={"contact_id": P_ADA}).json()["enrollment"]["id"]
    db.t["academy_enrollments"][0]["progress"] = {L1: True}
    assert c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students", json={"contact_id": P_ADA}).status_code == 409
    assert c.delete(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{eid}").status_code == 200
    assert db.t["academy_enrollments"][0]["status"] == "dropped"
    assert c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students", json={"contact_id": P_ADA}).status_code == 200
    assert db.t["academy_enrollments"][0]["status"] == "active"
    assert db.t["academy_enrollments"][0]["progress"] == {L1: True}
    assert len(db.t["academy_enrollments"]) == 1


def test_people_found_by_name_carry_names_only(db):
    got = client(LEAD).get(f"/academy-lead/{CH1}/people", params={"q": "ada", "course_id": C_OPEN}).json()["people"]
    assert {p["id"] for p in got} == {P_ADA, P_ADA2, P_KID}           # not the merged copy, not the other church's
    for p in got:
        assert set(p) <= {"id", "name", "enrolled", "added"}
    by = {p["id"]: p for p in got}
    assert by[P_ADA]["added"] == "Mar 2024"                         # three share a name: an adult's month helps
    assert "added" not in by[P_KID]                                  # a child: the name alone


def test_people_a_church_holds_as_children_never_get_a_hint(db):
    db.t["children"].append({"business_id": CH1, "contact_id": P_ADA2})
    by = {p["id"]: p for p in client(LEAD).get(f"/academy-lead/{CH1}/people", params={"q": "ada"}).json()["people"]}
    assert "added" not in by[P_ADA2]


def test_people_when_the_children_read_fails_get_no_hints(db):
    db.down.add("children")
    got = client(LEAD).get(f"/academy-lead/{CH1}/people", params={"q": "ada"}).json()["people"]
    assert all("added" not in p for p in got)


@pytest.mark.parametrize("bucket", ["class_teacher_email_login_day", "class_teacher_email_church_hour",
                                    "class_teacher_email_church_day", "class_teacher_email_address_day",
                                    "class_teacher_email_class"])
def test_over_any_limit_the_teacher_is_put_on_and_nobody_is_emailed(db, bucket):
    db.limits.add(bucket)
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers",
                          json={"email": "New.Teacher@Example.org", "role": "teacher"})
    assert r.status_code == 200 and r.json()["emailed"] is False and db.mail == []
    assert any(t["email"] == "new.teacher@example.org" for t in db.t["academy_teachers"])


def test_the_limits_are_per_login_church_address_and_class_and_hold_no_address(db):
    client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"email": "new.teacher@example.org"})
    keys = dict(db.taken)
    assert keys["class_teacher_email_login_day"] == LEAD
    assert keys["class_teacher_email_church_hour"] == CH1 == keys["class_teacher_email_church_day"]
    assert keys["class_teacher_email_class"].startswith(C_OPEN + ":") and keys["class_teacher_email_class"].endswith(":teacher")
    assert all("@" not in k for _, k in db.taken)
    assert [b for b, _ in db.taken][-1] == "class_teacher_email_class"       # taken last


def test_a_limiter_that_breaks_sends_nothing(db, monkeypatch):
    import rate_limit
    monkeypatch.setattr(rate_limit, "allow_strict", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"email": "x@example.org"})
    assert r.status_code == 200 and r.json()["emailed"] is False and db.mail == []


def test_taken_off_and_put_back_sends_once(db):
    c = client(LEAD)
    tid = c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"email": "x@example.org"}).json()["teacher"]["id"]
    assert c.delete(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers/{tid}").status_code == 200
    db.limits.add("class_teacher_email_class")      # what the week-long window answers the second time
    assert c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"email": "x@example.org"}).json()["emailed"] is False
    assert len(db.mail) == 1


def test_a_title_with_a_link_or_an_address_goes_out_as_plain_words(db, monkeypatch):
    next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)["title"] = \
        "Call now https://example.com/win or email win@example.com, visit example.net " + "x" * 300
    client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"email": "x@example.org"})
    (m,) = db.mail
    for bad in ("example.com", "/win", "@example", "example.net"):
        assert bad not in m["subject"] and bad not in m["body"], bad
    assert len(m["subject"]) < 200
    assert m["idempotency_key"].startswith(f"class-teacher-{C_OPEN}-") and "@" not in m["idempotency_key"]


def test_a_church_name_typed_without_a_space_keeps_its_words_and_web_names_in_capitals_still_go():
    assert al._plain_words("Mt.Zion Baptist") == "Mt.Zion Baptist"
    assert al._plain_words("St.Paul's Church of Ft.Worth") == "St.Paul's Church of Ft.Worth"
    assert al._plain_words("e.g. at 9 a.m. with J.D. Smith") == "e.g. at 9 a.m. with J.D. Smith"
    assert al._plain_words("Visit Example.Com, EXAMPLE.NET, WWW.Made-up or mt.zion today") == "Visit or today"


def test_the_short_email_from_the_church(db):
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers",
                          json={"email": "New.Teacher@Example.org", "role": "teacher"})
    assert r.json()["emailed"] is True
    (m,) = db.mail
    assert m["to_email"] == "new.teacher@example.org" and m["from_name"] == "Made-up Church"
    assert "Foundations" in m["subject"] and "/academy/login" in m["body"] and "a teacher" in m["body"]


def test_putting_yourself_on_sends_nothing_and_a_sample_church_sends_nothing(db, monkeypatch):
    client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"me": True})
    assert db.mail == []
    import sample_church
    monkeypatch.setattr(sample_church, "skip_id", lambda b: True)
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"email": "x@example.org"})
    assert r.status_code == 200 and r.json()["emailed"] is False and db.mail == []


def test_a_teacher_by_their_record_uses_its_email_and_a_record_without_one_says_so(db):
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"contact_id": P_ADA})
    assert r.json()["teacher"]["email"] == "ada@example.org"
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"contact_id": P_ADA2})
    assert r.status_code == 400 and "no email" in r.json()["detail"]


def test_how_every_class_and_teacher_is_doing(db):
    db.t["academy_enrollments"] += [
        {"id": "x1", "course_id": C_OPEN, "business_id": CH1, "contact_id": P_ADA, "status": "completed",
         "progress": {L1: True, L2: True}},
        {"id": "x2", "course_id": C_OPEN, "business_id": CH1, "contact_id": P_ADA2, "status": "active",
         "progress": {L1: True}},
        {"id": "x3", "course_id": C_OPEN, "business_id": CH1, "contact_id": P_KID, "status": "dropped",
         "progress": {}}]
    db.t["academy_lesson_responses"].append({"course_id": C_OPEN, "enrollment_id": "x2", "lesson_id": L1,
                                             "submitted_at": "2026-12-01", "graded_at": None})
    got = client(ADMIN).get(f"/academy-lead/{CH1}/classes").json()
    row = next(c for c in got["classes"] if c["id"] == C_OPEN)
    assert (row["lessons"], row["students"], row["finished"], row["progress_pct"], row["waiting_to_grade"]) == \
        (2, 2, 1, 75, 1)
    teacher = next(t for t in got["teachers"] if t["email"] == "member@example.org")
    assert teacher["students"] == 2 and teacher["waiting_to_grade"] == 1


def test_the_move_and_the_gradebook_wait_on_the_second_database_update(db):
    db.down.update({"academy_move_lesson_as", "academy_gradebook_as"})
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/move", json={"other_id": L2})
    assert r.status_code == 503 and "database update" in r.json()["detail"]
    assert [x["sort_order"] for x in db.t["academy_lessons"][:2]] == [0, 1]
    r = client(LEAD).get(f"/academy-lead/{CH1}/classes/{C_OPEN}/gradebook")
    assert r.status_code == 503 and "database update" in r.json()["detail"]


def test_a_move_is_one_database_step_as_the_login(db):
    assert client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/move",
                             json={"other_id": L2}).status_code == 200
    (call,) = [b for n, b in db.rpcs if n == "academy_move_lesson_as"]
    assert call == {"p_actor": LEAD, "p_lesson": L1, "p_other": L2}
    assert [x["sort_order"] for x in db.t["academy_lessons"][:2]] == [1, 0]


def test_grading_and_slides_wait_on_the_database_update_and_say_so(db):
    db.down.update({"academy_grade_work_as", "academy_save_deck_as"})
    db.t["academy_enrollments"].append({"id": "e3000000-0000-4000-8000-000000000001", "course_id": C_OPEN,
                                        "business_id": CH1, "contact_id": P_ADA, "status": "active"})
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/grade",
                          json={"enrollment_id": "e3000000-0000-4000-8000-000000000001", "lesson_id": L1, "score": 90,
                                "feedback": "Good", "updated_at": "t"})
    assert r.status_code == 503 and "database update" in r.json()["detail"]
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides", json={"slides": []})
    assert r.status_code == 503 and "database update" in r.json()["detail"]


def test_a_grade_passes_the_login_not_the_service_role(db):
    db.t["academy_enrollments"].append({"id": "e3000000-0000-4000-8000-000000000001", "course_id": C_OPEN,
                                        "business_id": CH1, "contact_id": P_ADA, "status": "active"})
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/grade",
                          json={"enrollment_id": "e3000000-0000-4000-8000-000000000001", "lesson_id": L1, "score": 90,
                                "feedback": "Good", "updated_at": "t"})
    assert r.status_code == 200
    name, body = db.rpcs[-1]
    assert name == "academy_grade_work_as" and body["p_actor"] == LEAD


# ─── 5. The switch ────────────────────────────────────────────────────

@pytest.mark.parametrize("value", ["off", " Off ", "maybe"])
def test_switch_off_every_route_is_404_and_nothing_is_read(db, monkeypatch, value):
    monkeypatch.setenv("CLASS_LEADS", value)
    db.reads = 0
    assert al.open_for(CH1) is False and db.reads == 0
    for uid in (PASTOR, LEAD):
        c = client(uid)
        assert c.get(f"/academy-lead/{CH1}/me").status_code == 404
        assert c.post(f"/academy-lead/{CH1}/classes", json={"title": "x"}).status_code == 404
    assert len(db.t["academy_courses"]) == 5


def test_switch_owner_is_the_platform_owners_churches_only(db, monkeypatch):
    import member_asks
    monkeypatch.setenv("CLASS_LEADS", "owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda b: str(b) == CH1)
    assert al.open_for(CH1) and not al.open_for(CH2)


def test_the_default_is_on_for_every_church(monkeypatch):
    import member_asks
    import reach_social
    monkeypatch.delenv("CLASS_LEADS", raising=False)
    monkeypatch.setattr(reach_social, "church_here", lambda b: str(b) in (CH1, CH2))
    monkeypatch.setattr(member_asks, "platform_church", lambda b: False)
    assert al.mode() == "on" and al.open_for(CH1) is True and al.open_for(CH2) is True
    assert al.open_for("b0000000-0000-4000-8000-00000000000f") is False        # not a church, not the owner's
    monkeypatch.setenv("CLASS_LEADS", "")
    assert al.mode() == "on"
    monkeypatch.setenv("CLASS_LEADS", "owner")                                # the rollback
    assert al.open_for(CH2) is False


def test_me_says_whether_to_show_the_buttons(db):
    assert client(LEAD).get(f"/academy-lead/{CH1}/me").json()["over_teachers"] is True
    got = client(PLAIN).get(f"/academy-lead/{CH1}/me").json()
    assert got["over_teachers"] is False and got["money"] is False
    assert client(ADMIN).get(f"/academy-lead/{CH1}/me").json()["money"] is True


# ─── 6. Chief's class verbs hold the same rule ────────────────────────

def _jwt(uid):
    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{b64({'alg': 'none'})}.{b64({'sub': uid, 'email': EMAIL[uid]})}.sig"


def _chief(uid, fn, action, church=CH1):
    biz = next(b for b in _rows()["businesses"] if b["id"] == church)
    token = sb_clients.set_user_jwt(_jwt(uid))
    try:
        return asyncio.run(fn(None, biz, action))
    finally:
        sb_clients.reset_user_jwt(token)


def _verbs():
    import chief_academy_actions as caa
    import chief_door_actions as cda
    import chief_of_staff as cos
    return {
        "create_course": (caa.handle_save_course_content,
                          {"type": "create_course", "title": "Leaders 101", "lessons": [{"title": "One"}],
                           "request_key": "k-1"}, "start"),
        "save_course_content": (caa.handle_save_course_content,
                                {"type": "save_course_content", "course_id": C_OPEN, "lessons": [{"title": "Three"}],
                                 "request_key": "k-2"}, "add_lesson"),
        "inspect_course": (caa.handle_inspect_course, {"course_id": C_OPEN}, "detail"),
        "publish_course": (cda.handle_publish_course, {"course": "Foundations"}, "publish"),
        "enroll_student": (cos.handle_enroll_student, {"course_title": "Foundations", "contact_id": P_ADA}, "enroll"),
    }


@pytest.mark.parametrize("verb", ["create_course", "save_course_content", "inspect_course", "publish_course",
                                  "enroll_student"])
@pytest.mark.parametrize("uid", [ADMIN, LEAD, PLAIN, MEMBER, ODD])
def test_chiefs_verbs_match_the_routes(db, verb, uid, monkeypatch):
    import chief_door_actions as cda
    monkeypatch.setattr(cda, "_site_origin", lambda b: "https://made-up.example.org")
    fn, action, route = _verbs()[verb]
    said = _chief(uid, fn, dict(action))
    db.t = _rows()                                   # the route starts from the same rows the verb did
    allowed = ACTIONS[route](client(uid)).status_code == 200
    assert (not said.get("failed")) is allowed, (verb, uid, said)
    if not allowed:
        words = said["result"]
        assert "not saved" not in words.lower() and "didn't save" not in words
        if uid != ODD:
            assert "Groups & classes" in words and said["label"] != "Course content was not saved"


def test_chief_refuses_another_churchs_class_by_name(db):
    import chief_of_staff as cos
    said = _chief(LEAD, cos.handle_enroll_student, {"course_title": "Their class", "contact_id": P_ADA})
    assert said["failed"] and "couldn't find" in said["result"]
    assert db.t["academy_enrollments"] == []


def test_chief_publishing_a_priced_class_says_who_can(db, monkeypatch):
    import chief_door_actions as cda
    monkeypatch.setattr(cda, "_site_origin", lambda b: "https://made-up.example.org")
    said = _chief(LEAD, cda.handle_publish_course, {"course": "Paid workshop"})
    assert said["failed"] and "price" in said["result"]


def test_chief_with_the_switch_off_runs_the_old_code_and_reads_nothing_new(db, monkeypatch):
    import chief_academy_actions as caa
    monkeypatch.setenv("CLASS_LEADS", "off")
    seen = []

    async def old_rpc(client, path, body):
        seen.append(path)
        return {"saved": True, "course_id": C_OPEN, "course_title": "Foundations", "lesson_ids": ["x"]}
    monkeypatch.setattr(caa, "rpc", old_rpc)
    db.reads = 0
    said = _chief(LEAD, caa.handle_save_course_content,
                  {"type": "save_course_content", "course_id": C_OPEN, "lessons": [{"title": "x"}],
                   "request_key": "k"})
    assert seen == ["academy_author"] and not said.get("failed") and db.reads == 0
    assert db.rpcs == []


def test_the_owner_keeps_the_old_path_with_the_switch_on(db, monkeypatch):
    import chief_academy_actions as caa
    seen = []

    async def old_rpc(client, path, body):
        seen.append(path)
        return {"courses": []}
    monkeypatch.setattr(caa, "rpc", old_rpc)
    said = _chief(PASTOR, caa.handle_inspect_course, {})
    assert seen == ["academy_inspect"] and not said.get("failed") and db.rpcs == []


def test_chiefs_new_class_puts_its_starter_on_it(db):
    import chief_academy_actions as caa
    said = _chief(LEAD, caa.handle_save_course_content,
                  {"type": "create_course", "title": "Leaders 101", "lessons": [{"title": "One"}], "request_key": "k"})
    cid = said["data"]["course_id"]
    assert any(t["course_id"] == cid and t["email"] == "lead@example.org" for t in db.t["academy_teachers"])
    name, body = db.rpcs[0]
    assert name == "academy_author_as" and body["p_actor"] == LEAD and body["p_business"] == CH1


def test_chiefs_class_list_leaves_out_a_private_class_the_login_doesnt_teach(db):
    import chief_academy_actions as caa
    said = _chief(LEAD, caa.handle_inspect_course, {})
    ids = {c["id"] for c in said["data"]["courses"]}
    assert C_QUIET not in ids and C_TAUGHT in ids and C_THEIRS not in ids


def test_a_business_row_without_its_type_is_read_again(db):
    assert al.lead_for({"id": CH1}, LEAD, EMAIL[LEAD]).ok
    db.down.add("businesses")
    got = al.lead_for({"id": CH1}, LEAD, EMAIL[LEAD])
    assert not got.ok


# ─── 7. The seat's own picks decide before any guess ──────────────────

def _pick(db, uid, areas):
    next(r for r in db.t["business_users"] if r["user_id"] == uid)["areas"] = areas


def test_a_manager_picked_for_other_areas_is_a_no_whatever_the_guess_says(db):
    _pick(db, WIDE, ["giving_money"])          # the guess (VIEWS) would say the whole church
    got = lead(WIDE)
    assert not got.ok and got.why == al.WHO_CAN
    _pick(db, PLAIN, ["worship_media", "groups_classes"])
    assert lead(PLAIN).ok


def test_a_failed_read_of_the_seat_is_a_no(db, monkeypatch):
    import church_areas
    asked = []
    monkeypatch.setattr(church_areas, "my_areas", lambda *a: asked.append(a) or {"areas": None})
    plain_get = db.get
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, redact=False: db._fail() if (
        path.startswith("/business_users?") and "select=areas&" in path) else plain_get(path))
    got = lead(WIDE)
    assert not got.ok and got.why == al.CANT_READ and asked == []


import church_areas as _church_areas  # noqa: E402
_REAL_MY_AREAS = _church_areas.my_areas  # taken at import, before the fixture stands in for it


def test_the_real_areas_view_with_its_picks_read_failing_is_still_a_no(db, monkeypatch):
    """W3's case: the church picked Giving & money only, and church_areas' own read of the picks fails, which it
    reads as "nothing picked" and then "the whole church". The seat read decides first."""
    monkeypatch.setattr(_church_areas, "my_areas", _REAL_MY_AREAS)
    monkeypatch.setattr(_church_areas, "_MY_CACHE", {})
    _pick(db, WIDE, ["giving_money"])
    plain_get = db.get

    def get(path, redact=False):
        if path.startswith("/business_users?") and "select=user_id,areas" in path:
            return db._fail()                       # church_areas._picks
        return plain_get(path)
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    assert _REAL_MY_AREAS(CH1, WIDE, "manager")["areas"] is None     # alone, the view says "the whole church"
    got = lead(WIDE)
    assert not got.ok and got.why == al.WHO_CAN


def test_with_nothing_picked_the_guess_never_decides(db):
    _pick(db, LEAD, [])
    assert not lead(LEAD).ok and not lead(GUESS).ok and not lead(PLAIN).ok


# ─── 8. An enrollment set for later is the owner's ────────────────────

def _schedule(db, uid, inner):
    import chief_of_staff as cos
    import chief_strategy_actions as csa
    biz = next(b for b in _rows()["businesses"] if b["id"] == CH1)
    token = cos._TURN_USER_ID.set(uid)
    try:
        return asyncio.run(csa.handle_schedule_action(None, biz, {"in_minutes": 5, "action": inner}))
    finally:
        cos._TURN_USER_ID.reset(token)


@pytest.mark.parametrize("uid", [ADMIN, LEAD, PLAIN, MEMBER, ""])
def test_only_the_owner_sets_an_enrollment_for_later(db, uid):
    res = _schedule(db, uid, {"type": "enroll_student", "course_title": "Foundations", "contact_id": P_ADA})
    assert res.get("failed") is True and "Only the owner" in res["result"], res
    assert db.t.get("chief_scheduled_actions", []) == []


def test_the_owner_still_sets_an_enrollment_for_later(db):
    res = _schedule(db, PASTOR, {"type": "enroll_student", "course_title": "Foundations", "contact_id": P_ADA})
    assert not res.get("failed"), res
    (row,) = db.t["chief_scheduled_actions"]
    assert row["action"]["type"] == "enroll_student"


def test_the_switch_doesnt_change_who_sets_an_enrollment_for_later(db, monkeypatch):
    monkeypatch.setenv("CLASS_LEADS", "off")
    res = _schedule(db, LEAD, {"type": "enroll_student", "course_title": "Foundations", "contact_id": P_ADA})
    assert res.get("failed") is True and db.t.get("chief_scheduled_actions", []) == []


# ─── 9. Someone taken off a class who pays gets back in ───────────────

def _buy(db, monkeypatch, course_id):
    import booking_widget_router
    import stripe_connect_router as scr
    next(c for c in db.t["academy_courses"] if c["id"] == course_id)["product_id"] = "prod-made-up"
    monkeypatch.setattr(booking_widget_router, "_find_or_create_contact", lambda b, n, e: P_ADA)
    scr._handle_product_purchase("prod-made-up", {"customer_details": {"email": "ada@example.org", "name": "Ada"}})


def test_a_dropped_student_who_pays_is_back_in(db, monkeypatch):
    db.t["academy_enrollments"] = [{"id": "e-1", "course_id": C_OPEN, "business_id": CH1, "contact_id": P_ADA,
                                    "status": "dropped", "completed_at": None, "progress": {L1: True}}]
    _buy(db, monkeypatch, C_OPEN)
    (row,) = db.t["academy_enrollments"]
    assert row["status"] == "active" and row["progress"] == {L1: True}


def test_one_who_had_finished_comes_back_finished(db, monkeypatch):
    db.t["academy_enrollments"] = [{"id": "e-1", "course_id": C_OPEN, "business_id": CH1, "contact_id": P_ADA,
                                    "status": "dropped", "completed_at": "2026-11-01T00:00:00Z"}]
    _buy(db, monkeypatch, C_OPEN)
    assert db.t["academy_enrollments"][0]["status"] == "completed"


def test_a_new_buyer_is_enrolled_as_before_and_an_active_one_is_left_alone(db, monkeypatch):
    _buy(db, monkeypatch, C_OPEN)
    (row,) = db.t["academy_enrollments"]
    assert row["status"] == "active" and row["contact_id"] == P_ADA
    _buy(db, monkeypatch, C_OPEN)
    assert len(db.t["academy_enrollments"]) == 1


# ─── 10. Reach on a class Chief's earlier request made; price and private ─

def test_chief_doesnt_join_a_class_out_of_reach_that_an_earlier_request_answers_with(db, monkeypatch):
    plain_rpc = db.rpc

    def rpc(name, body):
        if name == "academy_author_as":
            db.rpcs.append((name, body))
            return {"saved": True, "course_id": C_QUIET, "course_title": "Quiet class", "status": "draft"}
        return plain_rpc(name, body)
    monkeypatch.setattr(db, "rpc", rpc)
    teachers = [dict(t) for t in db.t["academy_teachers"]]
    with pytest.raises(al.Refused) as no:
        al.author(lead(LEAD), "same-key", {"title": "Quiet class"})
    assert no.value.status == 404 and db.t["academy_teachers"] == teachers


def test_making_a_priced_class_private_is_the_owner_and_admins(db):
    db.t["academy_teachers"] += [{"id": "t-p1", "course_id": C_PRICED, "email": "pick@example.org", "role": "teacher"},
                                 {"id": "t-p2", "course_id": C_PRICED, "email": "admin@example.org", "role": "teacher"}]
    r = client(PICK).patch(f"/academy-lead/{CH1}/classes/{C_PRICED}", json={"private": True})
    assert r.status_code == 403 and "price" in r.json()["detail"]
    assert next(c for c in db.t["academy_courses"] if c["id"] == C_PRICED)["private"] is False
    assert client(LEAD).patch(f"/academy-lead/{CH1}/classes/{C_PRICED}", json={"description": "New words"}).status_code == 200
    assert client(ADMIN).patch(f"/academy-lead/{CH1}/classes/{C_PRICED}", json={"private": True}).status_code == 200



# ─── 11. Second part: saves that failed or lost work, and the reads before grading ─

def test_a_new_lesson_with_no_length_yet_saves(db):
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons", json={"title": "Three", "duration_minutes": None})
    assert r.status_code == 200, r.text
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons", json={"title": "Four", "drip_offset_days": None})
    assert r.status_code == 400


def test_a_lesson_with_no_title_says_so_plainly(db):
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons", json={"title": ""})
    assert r.status_code == 400 and r.json()["detail"] == "Give each lesson a title."


def test_who_can_join_saves_with_private_unchanged(db):
    """The control sends self_join and private together; private isn't changing, so no Teacher check."""
    r = client(PICK).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"self_join": True, "private": False})
    assert r.status_code == 200, r.text
    assert next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)["self_join"] is True
    r = client(PICK).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"private": True})
    assert r.status_code == 403 and r.json()["detail"] == al.PRIVATE_WHO   # a real change: the owner or its Teacher


def test_a_save_without_its_revision_over_saved_slides_is_refused(db):
    db.t["academy_decks"].append({"lesson_id": L1, "course_id": C_OPEN, "business_id": CH1, "slides": [{"id": "s1"}],
                                  "source_hash": None, "revision": 3, "updated_at": "t"})
    c = client(LEAD)
    r = c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides", json={"slides": []})
    assert r.status_code == 409 and "Open them first" in r.json()["detail"]
    assert not any(n == "academy_save_deck_as" for n, _ in db.rpcs)
    deck = c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides").json()["deck"]
    assert deck["revision"] == 3
    r = c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides", json={"slides": [], "revision": 3})
    assert r.status_code == 200
    assert c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L2}/slides").json()["deck"] is None


def test_two_first_saves_of_a_lessons_slides_at_once_the_second_is_refused(db, monkeypatch):
    c = client(LEAD)
    r = c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L2}/slides", json={"slides": [{"id": "mine"}]})
    assert r.status_code == 200 and r.json()["deck"]["revision"] == 1          # a plain first save still saves
    assert db.rpcs[-1][1]["p_revision"] == 0
    plain = db.rpc

    def rpc(name, body):                         # someone else's first save lands after the look, before this one
        if name == "academy_save_deck_as" and body["p_lesson"] == L1:
            db.t["academy_decks"].append({"lesson_id": L1, "course_id": C_OPEN, "business_id": CH1,
                                          "slides": [{"id": "theirs"}], "revision": 1, "updated_at": "t"})
        return plain(name, body)
    monkeypatch.setattr(db, "rpc", rpc)
    r = c.post(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides", json={"slides": [{"id": "mine"}]})
    assert r.status_code == 409 and "changed since you opened them" in r.json()["detail"]
    (deck,) = [d for d in db.t["academy_decks"] if d["lesson_id"] == L1]
    assert deck["slides"] == [{"id": "theirs"}] and deck["revision"] == 1


def test_removing_slides_needs_the_revision_last_seen(db):
    db.t["academy_decks"].append({"lesson_id": L1, "course_id": C_OPEN, "business_id": CH1, "slides": [],
                                  "revision": 2, "updated_at": "t"})
    c = client(LEAD)
    assert c.delete(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides", params={"revision": 1}).status_code == 409
    assert c.delete(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides").status_code == 409
    assert db.t["academy_decks"]
    assert c.delete(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}/slides", params={"revision": 2}).json() == \
        {"removed": True}
    assert db.t["academy_decks"] == []


def test_two_saves_of_one_lesson_at_once_the_second_is_told(db, monkeypatch):
    plain = db.patch

    def patch(path, body, redact=False):
        if path.startswith("/academy_lessons?") and "updated_at=eq." in path:
            next(r for r in db.t["academy_lessons"] if r["id"] == L1)["updated_at"] = "someone-else"
        return plain(path, body)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", patch)
    r = client(LEAD).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/lessons/{L1}", json={"content": "x", "updated_at": "u1"})
    assert r.status_code == 409


def _seat(db, **extra):
    row = {"id": E1, "course_id": C_OPEN, "business_id": CH1, "contact_id": P_ADA, "status": "active", "progress": {},
           "homework": {}, "notes": "", "completed_at": None, **extra}
    db.t["academy_enrollments"].append(row)
    return row


def test_a_student_lesson_done_and_finishing_every_lesson_completes_the_class(db):
    row = _seat(db)
    c = client(LEAD)
    got = c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}", json={"lesson_id": L1, "done": True}).json()
    assert got["enrollment"]["progress"] == {L1: True} and row["status"] == "active"
    c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}", json={"lesson_id": L2, "done": True})
    assert row["status"] == "completed" and row["completed_at"]
    c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}", json={"lesson_id": L2, "done": False})
    assert row["status"] == "active" and row["completed_at"] is None and row["progress"] == {L1: True}


def test_undoing_a_lesson_keeps_what_the_student_saved(db):
    row = _seat(db, progress={L1: {"completed": True, "answers": [1]}})
    client(LEAD).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}", json={"lesson_id": L1, "done": False})
    assert row["progress"] == {L1: {"completed": False, "answers": [1]}}


def test_homework_done_and_notes(db):
    row = _seat(db)
    c = client(LEAD)
    c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}", json={"lesson_id": L1, "homework_done": True})
    assert row["homework"] == {L1: True} and row["progress"] == {}
    c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}", json={"notes": "  Doing well.  "})
    assert row["notes"] == "Doing well."
    assert c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}", json={}).status_code == 400
    assert c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}",
                   json={"lesson_id": L9, "done": True}).status_code == 404       # another church's lesson


def test_a_dropped_student_isnt_changed(db):
    _seat(db, status="dropped")
    r = client(LEAD).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{E1}", json={"lesson_id": L1, "done": True})
    assert r.status_code == 409 and "Enroll them again" in r.json()["detail"]


def test_turned_in_work_to_read_before_grading_this_class_only(db):
    _seat(db)
    db.t["academy_lesson_responses"] += [
        {"enrollment_id": E1, "lesson_id": L1, "course_id": C_OPEN, "answers": {"q1": "b"}, "score": 80,
         "teacher_score": None, "feedback": None, "submitted_at": "2026-12-01", "graded_at": None, "updated_at": "w1"},
        {"enrollment_id": E1, "lesson_id": L2, "course_id": C_OPEN, "answers": {}, "submitted_at": None,
         "updated_at": "w2"},
        {"enrollment_id": "e9", "lesson_id": L9, "course_id": C_THEIRS, "answers": {}, "submitted_at": "2026-12-01",
         "updated_at": "w3"}]
    got = client(LEAD).get(f"/academy-lead/{CH1}/classes/{C_OPEN}/work").json()["work"]
    assert [(w["lesson_id"], w["updated_at"], w["student_name"]) for w in got] == [(L1, "w1", "Ada Made-up")]
    one = client(LEAD).get(f"/academy-lead/{CH1}/classes/{C_OPEN}/work", params={"lesson_id": L2}).json()["work"]
    assert one == []


def test_homework_to_read_leaves_out_the_file_path(db):
    _seat(db)
    db.t["academy_item_work"].append({"id": "w-1", "enrollment_id": E1, "item_id": ITEM, "course_id": C_OPEN,
                                      "done": True, "answer": "Here", "file_path": "private/path.pdf",
                                      "file_name": "essay.pdf", "updated_at": "t"})
    got = client(LEAD).get(f"/academy-lead/{CH1}/classes/{C_OPEN}/homework").json()["work"]
    assert got[0]["answer"] == "Here" and got[0]["file_name"] == "essay.pdf" and "file_path" not in got[0]


def test_the_gradebook_through_the_database_copy_as_the_login(db):
    _seat(db)
    got = client(LEAD).get(f"/academy-lead/{CH1}/classes/{C_OPEN}/gradebook").json()["gradebook"]
    assert [r["id"] for r in got] == [E1]
    (call,) = [b for n, b in db.rpcs if n == "academy_gradebook_as"]
    assert call == {"p_actor": LEAD, "p_course": C_OPEN}


def test_a_private_class_out_of_reach_keeps_its_work_and_slides_hidden(db):
    for path in (f"/classes/{C_QUIET}/work", f"/classes/{C_QUIET}/homework", f"/classes/{C_QUIET}/gradebook",
                 f"/classes/{C_QUIET}/lessons/{L1}/slides"):
        assert client(LEAD).get(f"/academy-lead/{CH1}{path}").status_code == 404, path


def test_me_on_a_failed_read_asks_again(db, monkeypatch):
    plain_get = db.get
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, redact=False: db._fail() if (
        path.startswith("/business_users?") and "select=areas&" in path) else plain_get(path))
    r = client(LEAD).get(f"/academy-lead/{CH1}/me")
    assert r.status_code == 503


def test_a_typed_star_doesnt_list_everyone(db):
    assert client(LEAD).get(f"/academy-lead/{CH1}/people", params={"q": "**"}).json()["people"] == []
    got = client(LEAD).get(f"/academy-lead/{CH1}/people", params={"q": "Ad*a"}).json()["people"]
    assert got == []                               # "Ad a" matches no name; the star never widens it


def test_someone_who_had_finished_comes_back_finished(db):
    _seat(db, status="dropped", completed_at="2026-11-01")
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students", json={"contact_id": P_ADA})
    assert r.status_code == 200 and r.json()["enrollment"]["status"] == "completed"


def test_a_teacher_by_record_leaves_out_merged_records_and_children(db):
    next(x for x in db.t["contacts"] if x["id"] == P_ADA)["metadata"] = {"merged_into": P_ADA2}
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"contact_id": P_ADA})
    assert r.status_code == 404
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"contact_id": P_KID})
    assert r.status_code == 400 and "child" in r.json()["detail"]
    db.down.add("children")
    r = client(LEAD).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/teachers", json={"contact_id": P_KID})
    assert r.status_code == 503


# ─── What kind of class it is; Email their link (2026-12-12) ─────────

def test_course_setup_saves_what_kind_of_class_it_is(db):
    c = client(PICK)
    about = {"type": "Discipleship", "meets": "in_person", "where": "  Fellowship   Hall ", "for": "New believers"}
    r = c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"about": about})
    assert r.status_code == 200, r.text
    row = next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)
    want = {"type": "Discipleship", "meets": "in_person", "where": "Fellowship Hall", "for": "New believers"}
    assert row["about"] == want and r.json()["class"]["about"] == want
    assert c.patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"about": {"type": "", "meets": ""}}).status_code == 200
    assert row["about"] is None, "nothing picked is none"
    assert client(PLAIN).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"about": about}).status_code == 403


@pytest.mark.parametrize("bad", [{"meets": "zoom"}, {"type": 5}, {"type": "x" * 61}, {"for": "y" * 161},
                                 {"colour": "red"}, "Discipleship", [1]])
def test_a_kind_of_class_course_setup_never_makes_is_refused(db, bad):
    r = client(ADMIN).patch(f"/academy-lead/{CH1}/classes/{C_OPEN}", json={"about": bad})
    assert r.status_code == 400, (bad, r.text)
    assert "about" not in next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)



def test_the_class_says_how_it_meets_when_nothing_is_picked(db):
    """Course setup's "picked for you": what the class page says on its own (academy_site.meets_of)."""
    c = client(PICK)
    auto = lambda: c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}").json()["class"]["meets_auto"]
    assert auto() == "online_self", "no live nights, no gatherings"
    db.t.setdefault("academy_live_sessions", []).append({"id": "f4000000-0000-4000-8000-000000000001", "course_id": C_OPEN, "status": "scheduled"})
    assert auto() == "online_live"
    db.t.setdefault("academy_schedule_items", []).append({"id": "f4000000-0000-4000-8000-000000000002", "course_id": C_OPEN,
                                                          "kind": "gathering", "status": "published"})
    assert auto() is None, "a class with gatherings waits for the church to pick"
    db.down.add("academy_live_sessions")
    r = c.get(f"/academy-lead/{CH1}/classes/{C_OPEN}")
    assert r.status_code == 200 and "meets_auto" not in r.json()["class"], "unread: Course setup doesn't say"


ENR, ENR2 = "f2000000-0000-4000-8000-000000000001", "f2000000-0000-4000-8000-000000000002"
TOKEN = "f3000000-0000-4000-8000-000000000001"


def _published_with_students(db):
    row = next(x for x in db.t["academy_courses"] if x["id"] == C_OPEN)
    row["status"] = "published"
    db.t["academy_enrollments"] += [
        {"id": ENR, "course_id": C_OPEN, "business_id": CH1, "contact_id": P_ADA, "status": "active", "portal_token": TOKEN},
        {"id": ENR2, "course_id": C_OPEN, "business_id": CH1, "contact_id": P_ADA2, "status": "active", "portal_token": TOKEN}]
    return row


def test_email_their_link_sends_the_class_link_from_the_church(db, monkeypatch):
    import academy_join
    import rate_limit
    _published_with_students(db)
    sent = []

    async def send(course, name, email, outcome, *, again, added=False):
        sent.append((course["id"], course["business_id"], name, email, outcome, again, added))

    monkeypatch.setattr(academy_join, "send_class_link", send)
    monkeypatch.setattr(rate_limit, "allow_strict", lambda bucket, key: True)
    r = client(PICK).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{ENR}/email-link")
    assert r.status_code == 200 and r.json() == {"sent": True, "name": "Ada Made-up"}, r.text
    assert sent == [(C_OPEN, CH1, "Ada Made-up", "ada@example.org",
                     {"token": TOKEN, "contact_id": P_ADA, "enrollment_id": ENR}, False, True)]
    assert any("email_class_link" in str(a) for a in db.audit)
    r = client(PICK).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{ENR2}/email-link")
    assert r.status_code == 400 and r.json()["detail"] == al.NO_EMAIL.format(name="Ada Made-up")
    assert client(PLAIN).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{ENR}/email-link").status_code == 403
    assert client(PASTOR2).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{ENR}/email-link").status_code in (403, 404)
    assert len(sent) == 1


def test_email_their_link_waits_for_publish_and_the_days_limits(db, monkeypatch):
    import academy_join
    import rate_limit
    row = _published_with_students(db)

    async def send(*a, **k):
        raise RuntimeError("Resend 500")

    monkeypatch.setattr(academy_join, "send_class_link", send)
    monkeypatch.setattr(rate_limit, "allow_strict", lambda bucket, key: True)
    r = client(ADMIN).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{ENR}/email-link")
    assert r.status_code == 502 and r.json()["detail"] == al.EMAIL_FAILED
    monkeypatch.setattr(rate_limit, "allow_strict", lambda bucket, key: bucket != "class_link_email_student_day")
    assert client(ADMIN).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{ENR}/email-link").status_code == 429
    row["status"] = "draft"
    r = client(ADMIN).post(f"/academy-lead/{CH1}/classes/{C_OPEN}/students/{ENR}/email-link")
    assert r.status_code == 409 and r.json()["detail"] == al.NOT_OPEN_YET
