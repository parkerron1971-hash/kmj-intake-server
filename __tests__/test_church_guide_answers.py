"""A church's answers to its guidebook's guided questions (church_guide_answers, chief_guide_answer; M-15 PR 3).

Who answers what is checked on the server every time: the pastor and Admins any chapter, a Manager the chapters
its areas show, a Member seat only the questions for a team or group it leads, a Viewer nothing. Each answer is
held to its question's kind; a fact the system keeps is the record's own verb, never this table.
"""
import asyncio

import pytest

import church_guide_answers as cga
import church_guidebook as gb
import chief_guide_answer

CHURCH = {"id": "b-church", "name": "Grace Baptist", "type": "church", "settings": {}, "owner_id": "u-owner"}
WELCOME, SISTERS = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
DELLA = "33333333-3333-3333-3333-333333333333"
GROUPS = ({WELCOME: "Welcome Team", SISTERS: "Sisters in Christ"}, {WELCOME})


class FakeDB:
    def __init__(self):
        self.rows = []
        self.posts = []

    def get(self, path):
        if path.startswith("/church_guide_answers?select=id"):
            return []
        if path.startswith("/church_guide_answers?"):
            want = {kv.split("=", 1)[0]: kv.split("=", 1)[1].replace("eq.", "")
                    for kv in path.split("?", 1)[1].split("&") if "=eq." in kv}
            return [r for r in self.rows if all(str(r.get(k)) == v for k, v in want.items()
                                                if k in ("chapter", "question_id", "for_id", "business_id"))]
        if path.startswith("/contacts?") and "&id=eq." in path:
            return [{"id": DELLA}] if DELLA in path else []
        if path.startswith("/contacts?"):
            return [{"id": DELLA, "name": "Della Reese"}]
        if path.startswith("/group_members?"):
            return [{"group_id": WELCOME}] if "c-della" in path else []
        return []

    def post(self, path, row, prefer=None):
        self.posts.append(row)
        self.rows = [r for r in self.rows if not all(r[k] == row[k] for k in ("chapter", "question_id", "for_id"))]
        self.rows.append(row)
        return [row]

    def delete(self, path):
        self.rows = []
        return True


@pytest.fixture
def db(monkeypatch):
    import sb_clients
    d = FakeDB()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", d.get)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", d.post)
    monkeypatch.setattr(sb_clients, "sb_delete_as_service", d.delete)
    monkeypatch.setattr(cga, "_groups", lambda bid: GROUPS)
    monkeypatch.setattr(cga, "church_open", lambda bid: True)
    monkeypatch.setattr(cga, "ready", lambda: True)
    import business_users_router
    monkeypatch.setattr(business_users_router, "seat_person", lambda b, u: {"name": "Della Reese",
                                                                            "contact_id": "c-della"})
    return d


OWNER = {"seat": "owner", "scope": None, "duties": None, "contact_id": ""}
LEADER = {"seat": "member", "scope": {"areas": [], "role": "member"}, "duties": None, "contact_id": "c-della"}
VIEWER = {"seat": "viewer", "scope": {"areas": [], "role": "viewer"}, "duties": None, "contact_id": ""}
KIDS_MANAGER = {"seat": "manager", "scope": {"areas": ["kids_youth"], "money": False}, "duties": None,
                "contact_id": ""}


def _q(chapter, qid):
    return next(q for q in gb.chapters()[chapter]["questions"] if q["id"] == qid)


def test_who_answers_what(db):
    serving, giving = gb.chapters()["serving"], gb.chapters()["giving"]
    arrive = _q("serving", "arrive")
    church_q = next(q for q in giving["questions"] if q["for"] == "church")
    assert [t["id"] for t in cga.targets("b", OWNER, serving, arrive, GROUPS)] == [WELCOME]
    assert cga.targets("b", OWNER, giving, church_q, GROUPS) == [{"id": "", "name": "the whole church"}]
    # A leader: only the team they lead, never a church-wide question, never a group they don't lead.
    assert [t["id"] for t in cga.targets("b", LEADER, serving, arrive, GROUPS)] == [WELCOME]
    assert cga.targets("b", LEADER, giving, church_q, GROUPS) == []
    assert cga.targets("b", LEADER, gb.chapters()["groups"], _q("groups", "meets"), GROUPS) == []
    # A Viewer answers nothing; a kids-area Manager doesn't answer Giving's questions.
    assert cga.targets("b", VIEWER, serving, arrive, GROUPS) == []
    assert cga.targets("b", KIDS_MANAGER, giving, church_q, GROUPS) == []


@pytest.mark.parametrize("kind,value,kept", [
    ("time", "9:15 am", "09:15"), ("time", "7pm", "19:00"), ("time", "12 am", "00:00"),
    ("yesno", "yes", True), ("yesno", False, False), ("number", "40", 40),
    ("days", "Sunday and Wednesday", ["wednesday", "sunday"]), ("text", "  Bring  water ", "Bring water"),
    ("person", DELLA, DELLA),
])
def test_each_kind_is_kept_in_one_shape(kind, value, kept):
    assert cga.clean({"kind": kind, "options": []}, value) == (kept, None)


@pytest.mark.parametrize("kind,value", [("time", "soon"), ("time", "25:00"), ("yesno", "maybe"),
                                        ("number", "-1"), ("text", "x" * 301), ("person", "Della"),
                                        ("days", "someday")])
def test_a_wrong_answer_says_why(kind, value):
    kept, why = cga.clean({"kind": kind, "options": []}, value)
    assert kept is None and why


def test_a_choice_is_one_of_its_options():
    q = _q("serving", "new-start")
    assert cga.clean(q, q["options"][0].upper()) == (q["options"][0], None)
    assert cga.clean(q, "whatever")[0] is None


def test_a_leader_saves_for_their_team_and_it_replaces_the_old_answer(db):
    out = cga.save(CHURCH, "u-della", "serving", "arrive", "9:15 am", me=LEADER)
    assert out["ok"] and out["for_id"] == WELCOME and out["said"] == "9:15 am" and out["before"] is None
    assert db.posts[-1]["answered_name"] == "Della Reese" and db.posts[-1]["for_kind"] == "team"
    again = cga.save(CHURCH, "u-della", "serving", "arrive", "9:30", me=LEADER)
    assert again["before"] == "09:15" and len(db.rows) == 1


def test_a_leader_cant_answer_for_the_church_or_another_team(db):
    church_q = next(q for q in gb.chapters()["giving"]["questions"] if q["for"] == "church")
    out = cga.save(CHURCH, "u-della", "giving", church_q["id"], "x", me=LEADER)
    assert not out["ok"] and out["status"] == 403
    out = cga.save(CHURCH, "u-della", "serving", "arrive", "9:15", for_id=SISTERS, me=LEADER)
    assert not out["ok"]
    assert not db.posts


def test_a_person_answer_keeps_the_record_id_and_names_the_records_own_save(db):
    out = cga.save(CHURCH, "u-owner", "groups", "co-leader", DELLA, for_id=SISTERS, me=OWNER)
    assert out["ok"] and out["said"] == "Della Reese"
    assert db.posts[-1]["answer"] == DELLA
    assert out["then"] == {"verb": "add_group_co_leader", "group_id": SISTERS, "contact_id": DELLA}
    bad = cga.save(CHURCH, "u-owner", "groups", "co-leader", "44444444-4444-4444-4444-444444444444",
                   for_id=SISTERS, me=OWNER)
    assert not bad["ok"]


def test_saving_waits_for_the_table_and_the_switch(db, monkeypatch):
    monkeypatch.setattr(cga, "ready", lambda: False)
    assert cga.save(CHURCH, "u-owner", "serving", "arrive", "9:15", me=OWNER)["status"] == 503
    monkeypatch.setattr(cga, "church_open", lambda bid: False)
    assert cga.save(CHURCH, "u-owner", "serving", "arrive", "9:15", me=OWNER)["status"] == 403


def test_at_our_church_shows_answers_and_whose_then_the_open_questions(db):
    cga.save(CHURCH, "u-della", "serving", "arrive", "9:15 am", me=LEADER)
    ch = gb.chapters()["serving"]
    got = cga.questions_for(CHURCH, "u-della", "serving", me=LEADER)
    text = cga.ours_text(ch, cga.read("b-church", "serving"), open_questions=got["questions"],
                         group_names=GROUPS[0])
    assert "9:15 am (for Welcome Team) (Della Reese's answer" in text
    assert "- covers:" in text and "- arrive:" not in text      # answered, so not asked again
    assert cga.ours_text(ch, [], open_questions=[]) == "No answers yet."


def test_the_lookup_fills_at_our_church(db, monkeypatch):
    cga.save(CHURCH, "u-della", "serving", "arrive", "9:15 am", me=LEADER)
    monkeypatch.setattr(cga, "login", lambda b, u: LEADER)
    out = gb.chapter_text(gb.chapters()["serving"], "ours", handlers={},
                          ours=cga.ours_for(CHURCH, "u-della", gb.chapters()["serving"]))
    assert out["found"] and "9:15 am" in out["text"]


def test_chief_saves_on_the_persons_word_and_undo_puts_it_back(db, monkeypatch):
    import action_inverse
    import chief_church_assignments as cca
    import sb_clients
    monkeypatch.setattr(cca, "_turn_user", lambda: "u-owner")
    get = db.get
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p: [CHURCH] if p.startswith("/businesses") else get(p))
    out = asyncio.run(chief_guide_answer.handle(None, CHURCH, {"chapter": "serving", "question": "arrive",
                                                                "answer": "9:15 am", "for": "welcome team"}))
    assert not out.get("failed"), out
    assert "Welcome Team" in out["result"] and "9:15 am" in out["result"]
    inv = action_inverse.build_inverse("guide_answer", {}, out)
    assert inv == {"type": "guide_answer", "chapter": "serving", "question": "arrive", "for": WELCOME,
                   "clear": True}
    unattended = asyncio.run(chief_guide_answer.handle(None, CHURCH, {"chapter": "serving", "_unattended": True}))
    assert unattended["failed"]


def test_wired():
    import action_registry
    import chief_areas
    import chief_missions
    import chief_of_staff
    assert "guide_answer" in chief_of_staff.ACTION_HANDLERS
    assert chief_of_staff.ACTION_HANDLERS["guide_answer"].open_here
    assert action_registry.REGISTRY["guide_answer"]["chief_only"]
    assert chief_areas.VERBS["guide_answer"] == (chief_areas.ALL,)
    assert "guide_answer" in chief_missions._FORBIDDEN_VERBS
    import kmj_intake_automation  # noqa: F401 — the router is mounted
    paths = {r.path for r in kmj_intake_automation.app.routes}
    assert "/church/guide/{chapter}/answers" in paths


def test_the_table_of_contents_says_how_to_save_only_where_its_on(monkeypatch):
    monkeypatch.setenv("CHIEF_GUIDEBOOK", "on")
    monkeypatch.setattr(cga, "church_open", lambda bid: True)
    assert "guide_answer" in gb.toc_block(CHURCH)
    monkeypatch.setattr(cga, "church_open", lambda bid: False)
    assert "guide_answer" not in gb.toc_block(CHURCH)
