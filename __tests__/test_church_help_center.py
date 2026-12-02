"""The Help Center reads the guidebook (church_help_center; M-15 PR 4, the server half).

People see the chapters Chief opens, walled the same way: a chapter whose pages a login has none of is left off
the front page and answers 403; "What Chief can do here" is in plain words; "At our church" is the church's
answers and the questions this login may answer.
"""
import os
import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import church_guide_answers as cga
import church_guidebook as gb
import church_help_center as hc

sys.path.insert(0, os.path.dirname(__file__))
from test_church_guide_answers import CHURCH, GROUPS, LEADER, OWNER, VIEWER, WELCOME, FakeDB  # noqa: E402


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
    monkeypatch.setattr(gb, "church_open", lambda bid: True)
    import business_users_router
    monkeypatch.setattr(business_users_router, "seat_person", lambda b, u: {"name": "Della Reese",
                                                                            "contact_id": "c-della"})
    return d


def _session(uid):
    return SimpleNamespace(user=SimpleNamespace(id=uid))


def test_the_pastor_sees_every_chapter_grouped_and_start_here_ends_with_chief(db):
    page = hc.front_page(CHURCH, OWNER)
    assert page["on"] and page["as"] == "pastor"
    assert page["chapters"] == len(gb.chapters())
    assert [g["name"] for g in page["groups"]] == [g for g in gb.GROUPS if any(
        c["group"] == g for c in gb.chapters().values())]
    start = page["start_here"]
    assert start[0] == {"kind": "read", "chapter": "your-week", "title": gb.chapters()["your-week"]["title"],
                        "minutes": start[0]["minutes"]} and start[0]["minutes"] >= 1
    assert start[-1] == {"kind": "chief", "ask": "Teach me my role"}
    assert sum(1 for s in start if s["kind"] == "read") <= hc.START_READS


def test_a_team_leader_sees_their_chapters_and_their_teams_questions_not_giving(db):
    page = hc.front_page(CHURCH, LEADER)
    ids = {c["id"] for g in page["groups"] for c in g["chapters"]}
    assert "giving" not in ids and "books" not in ids
    assert page["as"] == "team leader"
    asks = [s for s in page["start_here"] if s["kind"] == "questions"]
    assert asks and all(s["chapter"] in ids for s in asks)
    serving = next(s for s in asks if s["chapter"] == "serving")
    cga.save(CHURCH, "u-della", "serving", "arrive", "9:15 am", me=LEADER)
    after = next(s for s in hc.front_page(CHURCH, LEADER)["start_here"]
                 if s["kind"] == "questions" and s["chapter"] == "serving")
    assert after["count"] == serving["count"] - 1


def test_the_counts_read_the_answers_once(db, monkeypatch):
    calls = []
    monkeypatch.setattr(cga, "_led", lambda bid, cid: calls.append(cid) or {WELCOME})
    hc.front_page(CHURCH, LEADER)
    assert len(calls) == 1


def test_a_chapter_has_its_parts_in_plain_words_and_our_answers(db):
    cga.save(CHURCH, "u-della", "serving", "arrive", "9:15 am", me=LEADER)
    page = hc.chapter_page(CHURCH, "u-owner", OWNER, gb.chapters()["serving"])
    assert page["id"] == "serving" and page["what"] and page["spoken"] and page["who"]
    assert page["how"] and all({"id", "q", "a", "where", "path"} <= set(i) for i in page["how"])
    words = hc.plain()
    assert all(c["words"] == words[c["verb"]] and "_" not in c["words"] for c in page["chief"]["can"])
    assert page["ours"]["on"] and page["ours"]["answers"][0]["said"] == "9:15 am"
    assert page["ours"]["answers"][0]["for"] == "Welcome Team" and page["ours"]["answers"][0]["by"] == "Della Reese"
    assert {r["id"] for r in page["related"]} <= set(gb.chapters())


def test_someone_elses_chapter_is_403_and_off_is_todays_help_center(db, monkeypatch):
    monkeypatch.setattr(cga, "login", lambda b, u: LEADER)
    with pytest.raises(HTTPException) as e:
        hc.guidebook_chapter("giving", "b-church", session=_session("u-della"), biz=CHURCH)
    assert e.value.status_code == 403
    assert hc.guidebook_chapter("serving", "b-church", session=_session("u-della"), biz=CHURCH)["id"] == "serving"
    with pytest.raises(HTTPException) as e:
        hc.guidebook_chapter("nope", "b-church", session=_session("u-della"), biz=CHURCH)
    assert e.value.status_code == 404
    monkeypatch.setattr(gb, "church_open", lambda bid: False)
    assert hc.guidebook_front("b-church", session=_session("u-della"), biz=CHURCH) == {"on": False}


def test_a_viewer_reads_but_answers_nothing(db, monkeypatch):
    monkeypatch.setattr(cga, "login", lambda b, u: VIEWER)
    page = hc.guidebook_front("b-church", session=_session("u-v"), biz=CHURCH)
    assert page["on"] and not [s for s in page["start_here"] if s["kind"] == "questions"]


def test_a_business_isnt_a_church(db):
    with pytest.raises(HTTPException) as e:
        hc.guidebook_front("b-shop", session=_session("u"), biz={**CHURCH, "type": "salon"})
    assert e.value.status_code == 404


def test_mounted():
    import kmj_intake_automation
    paths = {r.path for r in kmj_intake_automation.app.routes}
    assert {"/church/guidebook", "/church/guidebook/{chapter}"} <= paths
