"""church_role_courses: a short course from each role's playbook (M-15 PR 6).

Grace Baptist is made up: no church's own words. The database is a dict here (the module's _get/_post/_patch);
the who's who and the playbook blocks are stood in for, since they have their own tests (test_church_playbooks).
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import church_role_courses as crc  # noqa: E402

BIZ = {"id": "11111111-1111-1111-1111-111111111111", "name": "Grace Baptist", "type": "church"}
NOW = datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)

PLACE = {"title": "serving as “Greeter” on Welcome", "kind": "place",
         "short": "Serves on Welcome as Greeter on the Sundays they're asked, and says yes or no in the app.",
         "owns": ["Saying yes or no when asked to serve as Greeter", "Being there on time on the day",
                  "Telling Welcome's leader early when they can't"],
         "week": ["Sun: serving, on the Sundays they said yes to"], "where": ["Sunday › Serving"],
         "verbs": ["serving_spot"], "never": ["Giving", "Changing the schedule (the team's leader does)"],
         "answers": ["You answer to Ruth Hale"]}
GROUP = {"title": "leading “Youth Night” (small group)", "kind": "group", "short": "Leads Youth Night.",
         "owns": ["Its people"], "week": [], "where": [], "verbs": [], "never": [], "answers": []}


# ── the course ───────────────────────────────────────────────────────

def test_a_course_has_the_five_parts_the_checklist_and_three_easy_questions():
    spec = crc.lessons(PLACE, ["serving_spot"])
    assert [l["title"] for l in spec] == ["The role", "Your week", "Where it's done", "One real thing", "Who to go to",
                                          "Three quick questions"]
    assert crc.course_title(PLACE) == "Your role: serving as Greeter"
    assert "Being there on time on the day." in spec[0]["content"]
    assert "Sun: serving" in spec[1]["content"]
    assert "Sunday › Serving" in spec[2]["content"] and "Chief can do these" in spec[2]["content"]
    tasks = spec[3]["learning_design"]["workbook"]["prompts"]
    assert tasks[0] == "Find Sunday › Serving in the menu and open it"
    assert tasks[-1] == "Ask Ruth Hale one question about the role"
    assert "Ruth Hale" in spec[4]["content"] and "Not yours" in spec[4]["content"]
    quiz = spec[5]["learning_design"]
    assert quiz["passing_score"] == crc.PASS_SCORE <= 34          # one right of three passes
    for q in quiz["questions"]:
        assert q["kind"] == "choice" and len(q["options"]) == 3 and 0 <= q["correct"] < 3
    yours = next(q for q in quiz["questions"] if q["id"] == "yours")
    assert yours["options"][yours["correct"]] == "Saying yes or no when asked to serve as Greeter"
    not_yours = next(q for q in quiz["questions"] if q["id"] == "not-yours")
    assert not_yours["options"][not_yours["correct"]] == "Giving"


def test_the_same_playbook_writes_the_same_course():
    assert crc.lessons(PLACE) == crc.lessons(PLACE)
    assert crc.spec_fingerprint(crc.lessons(PLACE)) == crc.spec_fingerprint(crc.lessons(dict(PLACE)))


def test_a_thin_playbook_still_reads_and_skips_questions_it_cannot_ask():
    spec = crc.lessons(GROUP)
    assert crc.course_title(GROUP) == "Your role: leading Youth Night"
    assert "no set days" in spec[1]["content"]
    assert "Your leader will show you" in spec[2]["content"]
    assert spec[-1]["title"] != "Three quick questions" or len(spec[-1]["learning_design"]["questions"]) == 3
    for l in spec:
        for q in (l.get("learning_design") or {}).get("questions") or []:
            assert q["options"][q["correct"]]


def _rows(spec: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The lessons as the database hands them back (no design is '{}')."""
    return [{"id": f"l{n}", "sort_order": n, "title": l["title"], "content": l["content"],
             "learning_design": l.get("learning_design") or {}} for n, l in enumerate(spec)]


def test_an_edit_shows_and_an_untouched_course_does_not():
    spec = crc.lessons(PLACE)
    rows = _rows(spec)
    assert crc.current_fingerprint(rows) == crc.spec_fingerprint(spec)
    rows[1]["content"] += " Doors open at 9:30."
    assert crc.current_fingerprint(rows) != crc.spec_fingerprint(spec)


def test_a_role_is_found_among_a_persons_blocks():
    blocks = [GROUP, PLACE]
    assert crc.match("place", "Greeter", "Welcome", blocks) is PLACE
    assert crc.match("place", "Greeter", "Parking", blocks) is None
    assert crc.match("group", "Youth Night", "", blocks) is GROUP
    assert crc.match("role", "Greeter", "", blocks) is None


# ── the sweep ────────────────────────────────────────────────────────

class DB:
    def __init__(self, kept=True):
        self.kept: Any = {} if kept else None
        self.courses: List[Dict[str, Any]] = []
        self.lessons: List[Dict[str, Any]] = []
        self.enrolls: List[Dict[str, Any]] = []
        self.trained: List[Dict[str, Any]] = []
        self.given: Dict[str, List[Dict[str, Any]]] = {"church_leader_roles": [], "group_members": [], "serve_trained": []}
        self.prefers: List[str] = []
        self.keep_fails = False          # the record write fails (the table is there: the read works)
        self.courses_read_fails = False

    def get(self, path: str):
        table = path.split("?")[0].strip("/")
        if table in self.given and "created_at=gte" in path or table == "church_leader_roles":
            return list(self.given[table])
        if table == "church_role_courses":
            return None if self.kept is None else list(self.kept.values())
        if table == "academy_enrollments":
            if "status=eq.completed" in path:
                return [e for e in self.enrolls if e["status"] == "completed"]
            return list(self.enrolls)
        if table == "academy_courses":
            if self.courses_read_fails:
                return None
            return [dict(c) for c in self.courses if f"title=eq.{crc._q(c['title'])}&" in path]
        if table == "academy_lessons":
            return [dict(l) for l in self.lessons if f"course_id=eq.{l['course_id']}&" in path]
        if table == "serve_positions":
            return [{"id": "p1", "name": "Greeter", "group_id": "g1"}]
        if table == "groups":
            return [{"id": "g1", "name": "Welcome"}, {"id": "g2", "name": "Youth Night"}]
        if table == "businesses":
            return [BIZ]
        return []

    def post(self, path: str, body: Any, prefer: str = "return=representation"):
        """As sb_clients answers: the written rows for return=representation ([] when a duplicate is skipped),
        and None for return=minimal, whose success body is empty: the same None as a failure. A bulk insert whose
        rows don't all have the same keys is refused whole, as PostgREST refuses it (PGRST102)."""
        self.prefers.append(prefer)
        table = path.split("?")[0].strip("/")
        if isinstance(body, list) and len({frozenset(r) for r in body}) > 1:
            return None
        out: Any = None
        if table == "academy_courses":
            row = {**body, "id": f"c{len(self.courses) + 1}"}
            self.courses.append(row)
            out = [row]
        elif table == "academy_lessons":
            self.lessons += body
            out = list(body)
        elif table == "church_role_courses":
            if self.kept is None or self.keep_fails:
                return None
            fresh = body["role_key"] not in self.kept
            self.kept.setdefault(body["role_key"], body)
            out = [body] if fresh else []
        elif table == "academy_enrollments":
            out = []
            if not any(e["course_id"] == body["course_id"] and e["contact_id"] == body["contact_id"] for e in self.enrolls):
                self.enrolls.append(dict(body))
                out = [dict(body)]
        else:
            return None
        return None if "return=minimal" in prefer else out

    def delete(self, path: str) -> bool:
        table, query = path.split("?")[0].strip("/"), path.split("?")[1]
        if table == "academy_lessons":
            self.lessons = [l for l in self.lessons if f"course_id=eq.{l['course_id']}" != query]
        elif table == "academy_courses":
            self.courses = [c for c in self.courses if f"id=eq.{c['id']}" != query]
        return True

    def patch(self, path: str, body: Dict[str, Any]):
        if path.startswith("/serve_trained") and "level=eq.learning" in path:
            hit = [t for t in self.trained if t["level"] == "learning" and f"contact_id=eq.{t['contact_id']}" in path]
            for t in hit:
                t.update(body)
            return hit
        return []


class Pic:
    def __init__(self, people):
        self.people = {f"k{n}": p for n, p in enumerate(people)}
        self.by_contact = {p["contact_id"]: k for k, p in self.people.items()}


@pytest.fixture()
def db(monkeypatch):
    d = DB()
    monkeypatch.setattr(crc, "_get", d.get)
    monkeypatch.setattr(crc, "_post", d.post)
    monkeypatch.setattr(crc, "_patch", d.patch)
    monkeypatch.setattr(crc, "_delete", d.delete)
    import church_playbooks as pb
    import church_whos_who as ww
    monkeypatch.setattr(ww, "picture", lambda biz: Pic([{"contact_id": "a", "name": "Ana"}, {"contact_id": "b", "name": "Ben"}]))
    monkeypatch.setattr(crc, "_defs", lambda biz: [])
    monkeypatch.setattr(crc, "_person_blocks", lambda biz, pic, defs, cid: [dict(PLACE)])
    monkeypatch.setattr(pb, "chief_can", lambda verbs, bid, **k: list(verbs))
    return d


def _place(cid: str) -> Dict[str, Any]:
    return {"business_id": BIZ["id"], "contact_id": cid, "key": "place:p1", "kind": "place", "ref": "p1"}


def test_built_once_per_role_and_both_people_enrolled(db):
    got = crc.church_sweep(BIZ, [_place("a"), _place("b")])
    assert got == {"built": 1, "enrolled": 2, "waiting": 0}
    assert len(db.courses) == 1 and db.courses[0]["private"] is True and db.courses[0]["self_join"] is False
    assert db.courses[0]["status"] == "published"
    assert [l["sort_order"] for l in db.lessons] == list(range(6))
    assert {e["contact_id"] for e in db.enrolls} == {"a", "b"}
    assert db.kept["place:p1"]["built_hash"] == crc.spec_fingerprint(crc.lessons(PLACE, ["serving_spot"]))
    again = crc.church_sweep(BIZ, [_place("a"), _place("b")])
    assert again == {"built": 0, "enrolled": 0, "waiting": 0}            # nothing twice


def test_no_write_that_is_checked_asks_for_return_minimal(db):
    """sb_clients answers an empty success body with None, the same as a failure (2026-12-05: the lessons'
    return=minimal was read as failed, the role never recorded, and every sweep made the course again)."""
    crc.church_sweep(BIZ, [_place("a"), _place("b")])
    assert db.prefers and not any("return=minimal" in p for p in db.prefers)


def test_a_role_whose_record_will_not_write_never_piles_up_courses(db):
    db.keep_fails = True
    for _ in range(3):
        got = crc.church_sweep(BIZ, [_place("a")])
        assert got["built"] == 0 and got["enrolled"] == 0
    assert db.courses == [] and db.lessons == []           # each try's course is taken back


def test_a_course_left_without_a_record_is_taken_over_not_made_again(db):
    spec = crc.lessons(PLACE, ["serving_spot"])
    db.courses.append({"id": "old1", "business_id": BIZ["id"], "title": crc.course_title(PLACE),
                       "description": f"Greeters welcome people. {crc.MADE_LINE}, so it says what Chief says."})
    db.lessons += [{**r, "course_id": "old1"} for r in _rows(spec)]
    got = crc.church_sweep(BIZ, [_place("a"), _place("b")])
    assert got == {"built": 1, "enrolled": 2, "waiting": 0}
    assert [c["id"] for c in db.courses] == ["old1"]
    assert db.kept["place:p1"]["course_id"] == "old1"
    assert db.kept["place:p1"]["built_hash"] == crc.current_fingerprint(_rows(spec))
    assert {e["course_id"] for e in db.enrolls} == {"old1"}


def test_a_church_class_with_the_same_title_is_never_taken_over(db):
    db.courses.append({"id": "mine", "business_id": BIZ["id"], "title": crc.course_title(PLACE),
                       "description": "Our own greeter class."})
    crc.church_sweep(BIZ, [_place("a")])
    assert db.kept["place:p1"]["course_id"] != "mine" and len(db.courses) == 2


def test_when_the_course_list_cannot_be_read_nothing_is_made(db):
    db.courses_read_fails = True
    got = crc.church_sweep(BIZ, [_place("a")])
    assert got["built"] == 0 and db.courses == [] and "place:p1" not in db.kept


def test_the_churchs_documents_go_in_before_the_questions_and_never_count_as_an_edit(db, monkeypatch):
    doc = {"title": "Read: Child Safety Policy", "lesson_type": "reading", "duration_minutes": 3,
           "content": "Two adults, always.", "resource_url": "/my/documents/d1",
           "learning_design": {"version": 1, "document": {"id": "d1", "n": 2}}}
    seen = []
    monkeypatch.setattr(crc, "document_lessons", lambda bid, teams: seen.append(list(teams)) or [dict(doc)])
    crc.church_sweep(BIZ, [_place("a")])
    assert seen == [["g1"]]                                   # the serving place's team
    titles = [l["title"] for l in db.lessons]
    assert titles.index("Read: Child Safety Policy") == titles.index("Three quick questions") - 1
    got = next(l for l in db.lessons if l["title"] == "Read: Child Safety Policy")
    assert got["resource_url"] == "/my/documents/d1" and db.lessons[0]["resource_url"] is None
    assert len({frozenset(l) for l in db.lessons}) == 1                 # one insert, every row the same keys
    assert [l["sort_order"] for l in db.lessons] == list(range(7))
    rows = [{**l, "id": f"l{l['sort_order']}"} for l in db.lessons]
    assert crc.current_fingerprint(rows) == db.kept["place:p1"]["built_hash"]       # untouched, not "edited"


def test_before_the_sql_nothing_is_built_or_enrolled(db):
    db.kept = None
    got = crc.church_sweep(BIZ, [_place("a")])
    assert got["waiting"] == 1 and not db.courses and not db.enrolls


def test_a_role_with_no_block_today_gets_no_course(db, monkeypatch):
    monkeypatch.setattr(crc, "_person_blocks", lambda biz, pic, defs, cid: [GROUP])
    got = crc.church_sweep(BIZ, [_place("a")])
    assert got["built"] == 0 and not db.courses


def test_a_finished_place_course_moves_learning_to_trained_never_back(db):
    db.kept = {"place:p1": {"role_key": "place:p1", "course_id": "c1", "kind": "place"}}
    db.enrolls = [{"course_id": "c1", "contact_id": "a", "status": "completed"},
                  {"course_id": "c1", "contact_id": "b", "status": "completed"}]
    db.trained = [{"contact_id": "a", "level": "learning"}, {"contact_id": "b", "level": "trained"}]
    assert crc.trained(BIZ, NOW) == 1
    assert [t["level"] for t in db.trained] == ["trained", "trained"]


def test_given_reads_three_kinds_and_fails_soft(db, monkeypatch):
    db.given["church_leader_roles"] = [{"business_id": BIZ["id"], "contact_id": "a", "role": "greeter_lead"}]
    db.given["group_members"] = [{"business_id": BIZ["id"], "contact_id": "b", "group_id": "g2"}]
    db.given["serve_trained"] = [{"business_id": BIZ["id"], "contact_id": "a", "position_id": "p1", "level": "learning"}]
    got = crc.given(NOW)
    assert {g["key"] for g in got} == {"role:greeter_lead", "group:g2", "place:p1"}
    monkeypatch.setattr(crc, "_get", lambda path: None)
    assert crc.given(NOW) is None


def test_the_sweep_is_quiet_when_off_and_owner_only_at_platform_churches(db, monkeypatch):
    monkeypatch.setenv("CHURCH_ROLE_COURSES", "off")
    assert crc.sweep(NOW)["churches"] == 0
    monkeypatch.setenv("CHURCH_ROLE_COURSES", "owner")
    db.given["serve_trained"] = [{"business_id": BIZ["id"], "contact_id": "a", "position_id": "p1", "level": "learning"}]
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda b: False)
    assert crc.sweep(NOW)["churches"] == 0 and not db.courses
    monkeypatch.setattr(member_asks, "platform_church", lambda b: True)
    import church_follow_up as cfu
    monkeypatch.setattr(cfu, "is_church", lambda b: True)
    monkeypatch.setattr(crc, "church_open", lambda b: True)
    got = crc.sweep(NOW)
    assert got["churches"] == 1 and got["built"] == 1 and got["enrolled"] == 1


def test_mode_defaults_to_owner_and_needs_playbooks(monkeypatch):
    monkeypatch.delenv("CHURCH_ROLE_COURSES", raising=False)
    assert crc.mode() == "owner"
    monkeypatch.setenv("CHURCH_ROLE_COURSES", "sideways")
    assert crc.mode() == "off"
    monkeypatch.setenv("CHURCH_ROLE_COURSES", "on")
    import chief_whos_who
    monkeypatch.setattr(chief_whos_who, "playbooks_open", lambda b: False)
    assert crc.church_open(BIZ) is False
    monkeypatch.setattr(chief_whos_who, "playbooks_open", lambda b: True)
    assert crc.church_open(BIZ) is True


def test_the_list_says_edited_and_changed(db, monkeypatch):
    spec = crc.lessons(PLACE, ["serving_spot"])
    db.kept = {"place:p1": {"role_key": "place:p1", "course_id": "c1", "kind": "place", "role_title": PLACE["title"],
                            "built_hash": crc.spec_fingerprint(spec), "built_at": "2026-12-02T10:00:00Z"}}
    rows = [{**r, "course_id": "c1"} for r in _rows(spec)]
    db.enrolls = [{"course_id": "c1", "contact_id": "a", "status": "active"},
                  {"course_id": "c1", "contact_id": "b", "status": "completed"}]
    real_get = db.get
    monkeypatch.setattr(crc, "_get", lambda p: rows if p.startswith("/academy_lessons") else real_get(p))
    got = crc.listing(BIZ)
    c = got["courses"][0]
    assert (c["edited"], c["playbook_changed"], c["enrolled"], c["finished"]) == (False, False, 2, 1)
    rows[0]["content"] = "Our own words."
    monkeypatch.setattr(crc, "_person_blocks", lambda biz, pic, defs, cid: [{**PLACE, "owns": ["Something new"]}])
    c = crc.listing(BIZ)["courses"][0]
    assert c["edited"] is True and c["playbook_changed"] is True


def test_the_list_before_the_sql(db):
    db.kept = None
    assert crc.listing(BIZ) == {"on": True, "ready": False, "courses": []}
