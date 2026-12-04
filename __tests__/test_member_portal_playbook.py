"""A member-app leader's role and their team's guided questions (member_portal_playbook; M-15 PR 5, section 8a).

Someone with only the member app sees "Your role" (the same playbook parts the office and Chief read) and their
team's questions until they're answered; they answer only for a team or group they lead, through the office's own
save and walls, by their own sign-in.
"""
import os
import sys

import pytest

import church_guide_answers as cga
import member_portal_playbook as mpp

sys.path.insert(0, os.path.dirname(__file__))
from test_church_guide_answers import CHURCH, DELLA, GROUPS, SISTERS, WELCOME, FakeDB  # noqa: E402

ME = {"id": "c-della", "name": "Della Reese"}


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
    monkeypatch.setattr(mpp, "church_open", lambda biz: True)
    return d


def _picture(monkeypatch, name="Della Reese"):
    import church_over
    import church_whos_who as ww
    pic = ww.Picture("Grace Baptist")
    p = pic.person(contact_id="c-della", name=name)
    pic.role(p, "group", "Welcome Team", how="leads (serving team)")
    monkeypatch.setattr(ww, "picture", lambda biz: pic)
    monkeypatch.setattr(church_over, "Church", lambda biz: (_ for _ in ()).throw(RuntimeError("no library")))
    return pic


def test_a_member_is_a_member_seat_by_their_contact():
    assert mpp.login(ME) == {"seat": "member", "scope": {"areas": [], "role": "member"}, "duties": None,
                             "contact_id": "c-della", "name": "Della Reese"}


def test_their_playbook_is_the_offices_parts_without_an_office_seat(db, monkeypatch):
    _picture(monkeypatch)
    blocks = mpp.playbook(CHURCH, ME)
    assert blocks and "Welcome Team" in blocks[0]["title"]
    assert not any(b.get("kind") == "duties" for b in blocks)


def test_they_answer_only_for_what_they_lead(db):
    items = mpp.questions(CHURCH, ME)
    assert items and {i["for_id"] for i in items} == {WELCOME}
    assert any(i["chapter"] == "serving" and i["q"]["id"] == "arrive" for i in items)
    assert not any(i["chapter"] == "groups" for i in items)          # Welcome Team is a team, not a group
    assert all(i["q"]["for"] != "church" for i in items)


def test_the_card_shows_the_role_then_the_questions_until_answered_and_not_now_hides_them(db, monkeypatch):
    _picture(monkeypatch)
    html = mpp.card(CHURCH, ME)
    assert "Your role" in html and "Your Welcome Team, in your words" in html and "Save our answers" in html
    assert 'name="a|serving|arrive|' + WELCOME + '"' in html
    assert "Change our answers" in html

    class Req:
        cookies = {mpp.LATER_COOKIE: "2999-01-01T00:00:00+00:00"}
    later = mpp.card(CHURCH, ME, Req())
    assert "Your role" in later and "in your words" not in later


def test_names_are_escaped(db, monkeypatch):
    _picture(monkeypatch, name="<script>x</script>")
    monkeypatch.setattr(mpp, "questions", lambda b, m: [])
    html = mpp.card(CHURCH, {**ME, "name": "<b>"})
    assert "<script>" not in html


def test_switched_off_or_a_failed_read_is_no_card(db, monkeypatch):
    monkeypatch.setattr(mpp, "church_open", lambda biz: False)
    assert mpp.card(CHURCH, ME) == ""
    monkeypatch.setattr(mpp, "church_open", lambda biz: True)

    def boom(biz):
        raise LookupError("x")
    import church_whos_who as ww
    monkeypatch.setattr(ww, "picture", boom)
    assert mpp.card(CHURCH, ME) == ""


class Form:
    def __init__(self, pairs):
        self.pairs = pairs

    def keys(self):
        return [k for k, _ in self.pairs]

    def getlist(self, k):
        return [v for kk, v in self.pairs if kk == k]


def test_the_form_reads_each_answer_and_a_days_question_as_a_list():
    got = mpp.answers_from(Form([(f"a|serving|arrive|{WELCOME}", "09:15"), (f"a|groups|meets|{SISTERS}", ""),
                                 ("a|bad key", "x"), (f"a|serving|new-start|{WELCOME}", "Shadow someone")]))
    assert got == {("serving", "arrive", WELCOME): "09:15", ("serving", "new-start", WELCOME): "Shadow someone"}


def test_saving_goes_through_the_offices_save_as_the_member(db):
    out = mpp.save_all(CHURCH, ME, {("serving", "arrive", WELCOME): "09:15",
                                    ("serving", "arrive", SISTERS): "10:00"})
    assert out["saved"] == 1 and len(out["failed"]) == 1               # not their group: refused by the walls
    row = db.posts[-1]
    assert row["answer"] == "09:15" and row["answered_by"] is None and row["answered_name"] == "Della Reese"


def test_a_co_leader_answer_offers_the_lead_tabs_own_add(db, monkeypatch):
    monkeypatch.setattr(cga, "_led", lambda bid, cid: {WELCOME, SISTERS})
    out = mpp.save_all(CHURCH, ME, {("groups", "co-leader", SISTERS): DELLA})
    assert out["saved"] == 1
    assert out["then"] == {"verb": "add_group_co_leader", "group_id": SISTERS, "contact_id": DELLA}


def test_wired():
    import kmj_intake_automation
    paths = {r.path for r in kmj_intake_automation.app.routes}
    assert {"/my/lead/questions", "/my/lead/questions/later"} <= paths
    import inspect
    import member_portal_lead
    assert 'selected == "questions"' in inspect.getsource(member_portal_lead.serve)
    assert "ROLE_CARD" in inspect.getsource(member_portal_lead._context)


def test_unset_is_on_for_every_church(monkeypatch):
    # Pushed to every church on 2026-12-02 (M-15); owner is the platform owner's only, the rollback.
    monkeypatch.delenv("CHURCH_APP_PLAYBOOKS", raising=False)
    assert mpp.mode() == "on" and mpp.church_open({"id": "any-church"})
