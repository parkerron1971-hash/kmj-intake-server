"""A group's leader adds someone (group_add, Kevin 2026-12-09): any adult at
church, names only, straight in, and told; children and teens by the office.
Through the member app's real routes on test_member_messaging's in-memory
church (Ben leads Tuesday Night, Carl leads Youth), with MSG_LOOK on."""
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import group_add
import member_directory as mdir
import member_portal as mp
import member_portal_groups as mpg
import member_portal_lead as mpl
import __tests__.test_member_messaging as tmm
from __tests__.test_member_messaging import env  # noqa: F401
from __tests__.test_member_messages_look import (  # noqa: F401  (church: the fuller church, autouse)
    BLOCKED, DANA, GONE, GUEST, KEISHA, MARIA, OUT, STAMP, church)

ANA, BEN, CARL, TEEN = tmm.ANA, tmm.BEN, tmm.CARL, tmm.TEEN
GRP, YOUTH = tmm.GRP, tmm.YOUTH
ADD = f"/my/lead/groups/{GRP}/add"


@pytest.fixture(autouse=True)
def told(monkeypatch, env):  # noqa: F811
    """The notes that would go out, kept instead of sent."""
    sent = []

    async def _tell(business, g, cid, by):
        sent.append({"g": str(g["id"]), "cid": cid, "by": by})
        return "phone"
    monkeypatch.setattr(group_add, "tell", _tell)
    env.t.setdefault("member_push_subscriptions", [])
    for g in env.t["groups"]:
        g["active"] = True                                  # running groups (member_portal_groups.group_row)
    return sent


def _app(env, who=BEN):  # noqa: F811
    env.who["id"] = who
    app = FastAPI()
    for r in (tmm.mpm.router, mdir.router, mpl.router, mpg.router):
        app.include_router(r)

    @app.get("/my{rest:path}")
    async def _page(rest: str, request: mp.Request):
        return await mp.serve(request, "/my" + rest)
    return TestClient(app, base_url=f"https://{tmm.HOST}")


def _people(html):
    return [n for n, h in re.findall(r'<li data-name="([^"]*)"( hidden)?><div class="mx-prow mx-arow">', html) if not h]


def _in_group(env, gid, cid):  # noqa: F811
    return any(r["group_id"] == gid and r["contact_id"] == cid for r in env.t["group_members"])


def _add(c, cid, gid=GRP, q=""):
    return c.post("/my/lead/groups/add", data={"group_id": gid, "contact_id": cid, "q": q}, headers=tmm.ORIGIN,
                  follow_redirects=False)


# ─── the tile and the page ───────────────────────────────────────────

def test_my_group_has_add_someone_for_its_leader(env):  # noqa: F811
    h = _app(env).get(f"/my/lead/groups/{GRP}").text
    assert f'href="{ADD}"' in h and "<span>Add someone</span>" in h


def test_switched_off_there_is_no_tile_and_the_page_is_my_group(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MSG_LOOK", "off")
    c = _app(env)
    assert "Add someone" not in c.get(f"/my/lead/groups/{GRP}").text
    h = c.get(ADD).text
    assert 'id="mx-add-h"' not in h
    r = _add(c, DANA)
    assert r.headers["location"] == f"/my/lead/groups/{GRP}" and not _in_group(env, GRP, DANA)


def test_the_page_offers_adults_at_church_by_name_only(env):  # noqa: F811
    for x in env.t["contacts"]:
        if x["id"] == DANA:
            x["email"], x["phone"] = "dana@example.org", "555-0100"
    h = _app(env).get(ADD).text
    names = _people(h)
    for yes in ("carl moss", "dana wells", "maria santos", "gus guest", "olive out", "bo blocked"):
        assert yes in names, yes                          # a guest, someone who said no to the directory, blocked Ana not Ben
    for no in ("ben cole", "ana rivers", "keisha brown", "tia rivers", "theo hill", "nora lane", "gail gone"):
        assert no not in names, no                        # himself, already in, teens, no birthday, taken out by the office
    assert "<small>Guest</small>" in h and "<small>Member</small>" in h
    assert "dana@example.org" not in h and "555-0100" not in h
    assert "Children and teens are added by the church office." in h
    assert "To <b>Tuesday Night</b>" in h and "People at Grace Fellowship" in h


def test_search_works_without_the_script(env):  # noqa: F811
    h = _app(env).get(f"{ADD}?q=ma").text
    assert _people(h) == ["maria santos"]
    h = _app(env).get(f"{ADD}?q=zzz").text
    assert _people(h) == [] and "Only adults with a birthday on file show here" in h


def test_someone_who_doesnt_lead_the_group_sees_my_group_not_the_page(env):  # noqa: F811
    h = _app(env, ANA).get(ADD).text
    assert 'id="mx-add-h"' not in h


# ─── adding ──────────────────────────────────────────────────────────

def test_a_leader_adds_someone_straight_in_and_they_are_told(env, told):  # noqa: F811
    c = _app(env)
    r = _add(c, DANA, q="da")
    assert r.status_code == 303
    assert r.headers["location"] == f"{ADD}?done=group_added&added={DANA}&q=da"
    row = next(x for x in env.t["group_members"] if x["group_id"] == GRP and x["contact_id"] == DANA)
    assert row["role"] == "member"
    assert told == [{"g": GRP, "cid": DANA, "by": "Ben Cole"}]
    h = c.get(r.headers["location"]).text
    assert "Added. They’ve been told" in h
    assert re.search(r'<li data-name="dana wells"><div class="mx-prow mx-arow">.*?Added</span>', h)
    assert "dana wells" in _people(h)
    dana = next(x for x in env.t["contacts"] if x["id"] == DANA)
    card = dana["metadata"][group_add.KEY][0]
    assert card["g"] == GRP and card["name"] == "Tuesday Night" and card["by"] == "Ben Cole"


def test_home_tells_the_person_once_and_got_it_lets_it_go(env):  # noqa: F811
    _add(_app(env), MARIA)
    c = _app(env, MARIA)
    h = c.get("/my").text
    assert "You’re in Tuesday Night" in h and "Ben Cole added you to the group." in h
    assert f'href="/my/groups/{GRP}">Open</a>' in h
    r = c.post("/my/groups/added/seen", data={"group_id": GRP}, headers=tmm.ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/my"
    assert "You’re in Tuesday Night" not in c.get("/my").text


def test_the_card_goes_when_they_leave_or_it_is_old(env):  # noqa: F811
    from datetime import datetime, timedelta, timezone
    _add(_app(env), MARIA)
    biz, me = env.biz, {"id": MARIA}
    assert "You’re in Tuesday Night" in group_add.home_cards(biz, me)
    later = datetime.now(timezone.utc) + timedelta(days=group_add.CARD_DAYS + 1)
    assert group_add.home_cards(biz, me, now=later) == ""
    env.t["group_members"] = [x for x in env.t["group_members"] if x["contact_id"] != MARIA]
    assert group_add.home_cards(biz, me) == ""


@pytest.mark.parametrize("who,code", [(TEEN, "cant_add"), (GONE, "cant_add"), (ANA, "group_already"),
                                      (BEN, "cant_add")])
def test_who_cant_be_added(env, told, who, code):  # noqa: F811
    before = len(env.t["group_members"])
    r = _add(_app(env), who)
    loc = r.headers["location"]
    assert (f"err={code}" in loc) or (f"done={code}" in loc), loc
    assert len(env.t["group_members"]) == before and told == []


def test_no_birthday_on_file_cant_be_added(env):  # noqa: F811
    nob = next(x["id"] for x in env.t["contacts"] if not x.get("birthdate"))
    assert "err=cant_add" in _add(_app(env), nob).headers["location"]
    assert not _in_group(env, GRP, nob)


def test_blocked_either_way_cant_be_added(env):  # noqa: F811
    env.t["msg_blocks"].append({"blocker_contact_id": BEN, "blocked_contact_id": MARIA, "business_id": tmm.BIZ})
    assert "err=cant_add" in _add(_app(env), MARIA).headers["location"]
    assert "maria santos" not in _people(_app(env).get(ADD).text)


def test_only_the_groups_leader_adds(env, told):  # noqa: F811
    r = _add(_app(env, ANA), DANA)
    assert "err=not_your_group" in r.headers["location"] and not _in_group(env, GRP, DANA) and told == []


def test_a_youth_group_is_the_offices(env):  # noqa: F811
    for g in env.t["groups"]:
        if g["id"] == YOUTH:
            g["youth"] = True
    c = _app(env, CARL)
    assert "Add someone" not in c.get(f"/my/lead/groups/{YOUTH}").text
    r = _add(c, DANA, gid=YOUTH)
    assert "err=youth_group" in r.headers["location"] and not _in_group(env, YOUTH, DANA)


def test_a_full_group_says_so(env):  # noqa: F811
    for g in env.t["groups"]:
        if g["id"] == GRP:
            g["capacity"] = 3                              # Ana, Ben, Keisha
    assert "err=group_full" in _add(_app(env), DANA).headers["location"]
    assert not _in_group(env, GRP, DANA)


def test_the_owners_preview_never_adds(env, told):  # noqa: F811
    env.who["preview"] = True
    r = _add(_app(env), DANA)
    assert "err=preview" in r.headers["location"] and not _in_group(env, GRP, DANA) and told == []


# ─── telling ─────────────────────────────────────────────────────────

def test_told_on_their_phone_or_else_by_email(env, monkeypatch):  # noqa: F811
    import asyncio
    import email_sender
    import group_email
    import member_push
    import sample_church
    pushed, mailed = [], []
    monkeypatch.setattr(member_push, "send", lambda business, kind, **kw: pushed.append((kind, kw)) or 1)

    async def _mail(**kw):
        mailed.append(kw)
    monkeypatch.setattr(email_sender, "send_via_resend", _mail)
    monkeypatch.setattr(group_email, "app_url", lambda b: "https://grace.example")
    monkeypatch.setattr(sample_church, "skip", lambda b: False)
    g = {"id": GRP, "name": "Tuesday Night"}
    for x in env.t["contacts"]:
        if x["id"] == DANA:
            x["email"] = "dana@example.org"
    real = group_add._tell
    env.t["member_push_subscriptions"] = [{"business_id": tmm.BIZ, "contact_id": MARIA}]
    assert asyncio.run(real(env.biz, g, MARIA, "Ben Cole")) == "phone"
    kind, kw = pushed[0]
    assert kind == "groups" and kw["contact_ids"] == [MARIA] and kw["url"] == f"/my/groups/{GRP}"
    assert kw["body"].startswith("Ben Cole added you to Tuesday Night.")
    assert asyncio.run(real(env.biz, g, DANA, "Ben Cole")) == "email"
    assert mailed[0]["to_email"] == "dana@example.org" and "Ben Cole added you to Tuesday Night." in mailed[0]["subject"]
    assert asyncio.run(real(env.biz, g, KEISHA, "Ben Cole")) == ""     # no app, no email: Home's card tells them


# ─── from the group's own page (Kevin, 2026-12-09: "yes add the Add someone button on the group page too") ──

PAGE = f"/my/groups/{GRP}/people"
FROM = f"{ADD}?from=group"


def test_the_groups_people_list_starts_with_add_someone_for_its_leader(env):  # noqa: F811
    h = _app(env).get(PAGE).text
    row = h.index(f'<a class="gs-row gs-add" href="{FROM}">')
    assert "<b>Add someone</b>" in h[row:row + 600]
    assert h.index('<div class="gs-list">') + len('<div class="gs-list">') == row      # first, above the people in it
    assert h.count('class="gs-row') > 1


def test_the_groups_more_menu_has_add_someone_for_its_leader(env):  # noqa: F811
    h = _app(env).get(f"/my/groups/{GRP}").text
    menu = h[h.index('class="lm-gmenu"'):]
    assert f'<a href="{FROM}">Add someone</a>' in menu[:menu.index("</div>")]


def test_someone_in_the_group_who_doesnt_lead_it_sees_no_add(env):  # noqa: F811
    c = _app(env, ANA)
    assert "Add someone" not in c.get(PAGE).text and "Add someone" not in c.get(f"/my/groups/{GRP}").text


def test_no_add_on_the_group_page_when_switched_off_or_a_youth_group(env, monkeypatch):  # noqa: F811
    for g in env.t["groups"]:
        if g["id"] == YOUTH:
            g["youth"] = True
    assert "Add someone" not in _app(env, CARL).get(f"/my/groups/{YOUTH}/people").text
    monkeypatch.setenv("MSG_LOOK", "off")
    assert "Add someone" not in _app(env).get(PAGE).text


def test_opened_from_the_group_page_its_way_back_is_the_group_page(env):  # noqa: F811
    c = _app(env)
    h = c.get(FROM).text
    assert f'class="mx-cancel" href="{PAGE}"' in h
    assert h.count('<input type="hidden" name="from" value="group">') >= 2      # the search, and each Add
    assert f'href="{FROM}" aria-label="Clear the search"' in h
    r = c.post("/my/lead/groups/add", data={"group_id": GRP, "contact_id": DANA, "q": "", "from": "group"},
               headers=tmm.ORIGIN, follow_redirects=False)
    loc = r.headers["location"]
    assert loc.startswith(f"{ADD}?") and "done=group_added" in loc and "from=group" in loc and _in_group(env, GRP, DANA)
    assert f'class="mx-cancel" href="{PAGE}"' in c.get(loc).text


def test_opened_from_lead_its_way_back_stays_my_group(env):  # noqa: F811
    c = _app(env)
    assert f'class="mx-cancel" href="/my/lead/groups/{GRP}"' in c.get(ADD).text
    loc = _add(c, DANA).headers["location"]
    assert "from=group" not in loc
