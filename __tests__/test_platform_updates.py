"""What's New from the database (platform_updates.py): who an update is for,
how the card ranks, a church's own words, seen-state per login, and the
Mission Control queue with its wording warnings."""
import copy
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import platform_updates as PU
import sb_clients

BIZ = "11111111-1111-4111-8111-111111111111"
OWNER = "aaaaaaaa-1111-4111-8111-111111111111"
SEAT = "aaaaaaaa-2222-4222-8222-222222222222"
TODAY = "2026-11-27"


def up(id_, date="2026-11-20", **kw):
    row = {"id": id_, "date": date, "status": "published", "area": "Operate", "page": None, "kinds": [],
           "areas": [], "roles": [], "weight": "normal", "group_key": None, "title": f"Title {id_}",
           "line": f"Line {id_}", "body": f"Body {id_}", "church_title": None, "church_line": None,
           "church_body": None, "tour": []}
    row.update(kw)
    return row


def viewer(**kw):
    base = dict(kind="coach", church=False, role="owner", areas=None, joined="2026-08-01")
    base.update(kw)
    return PU.Viewer(**base)


# ─── Who an update is for ────────────────────────────────────────────────

def test_kinds_roles_areas_and_the_day_they_joined():
    church_only = up("2026-11-20-a", kinds=["ministry"])
    owner_only = up("2026-11-20-b", roles=["owner"])
    giving = up("2026-11-20-c", areas=["giving_money"])
    old = up("2026-07-01-d", date="2026-07-01")
    coach = viewer()
    assert not PU.shown_to(church_only, coach)
    assert PU.shown_to(church_only, viewer(kind="ministry", church=True))
    assert PU.shown_to(owner_only, coach)
    assert not PU.shown_to(owner_only, viewer(role="admin"))       # an admin seat isn't told about the bill
    assert PU.shown_to(giving, coach)                               # areas only narrow a church office login
    office = viewer(kind="ministry", church=True, role="manager", areas=["people_care"])
    assert not PU.shown_to(giving, office)
    assert PU.shown_to(giving, viewer(kind="ministry", church=True, role="manager", areas=["giving_money"]))
    assert not PU.shown_to(old, coach)                              # dated before they joined
    assert not PU.shown_to(up("2026-08-01-e", date="2026-08-01"), coach)   # the day itself too


def test_drafts_and_archived_never_show_and_a_group_shows_once():
    rows = [up("2026-11-27-phone-3", date="2026-11-27", group_key="chief-phone"),
            up("2026-11-26-phone-2", date="2026-11-26", group_key="chief-phone"),
            up("2026-11-25-draft", date="2026-11-25", status="draft"),
            up("2026-11-24-gone", date="2026-11-24", status="archived"),
            up("2026-11-23-other", date="2026-11-23")]
    got = [e["id"] for e in PU.for_viewer(rows, viewer())]
    assert got == ["2026-11-27-phone-3", "2026-11-23-other"]


def test_the_card_ranks_for_this_login_and_skips_what_they_saw():
    rows = [up("2026-11-27-everyone", date="2026-11-27"),
            up("2026-11-26-small", date="2026-11-26", weight="small"),
            up("2026-11-20-for-churches", kinds=["ministry"], page="operate:contacts"),
            up("2026-11-21-big", date="2026-11-21", weight="big", page="operate:news"),
            up("2026-11-22-used", date="2026-11-22", page="operate:serving"),
            up("2026-10-01-too-old", date="2026-10-01", kinds=["ministry"], weight="big")]
    pastor = viewer(kind="ministry", church=True, pages=["operate:serving"])
    ids = [e["id"] for e in PU.card(rows, pastor, TODAY)]
    assert ids == ["2026-11-20-for-churches", "2026-11-21-big", "2026-11-22-used"]
    pastor.seen = {"2026-11-20-for-churches"}
    ids = [e["id"] for e in PU.card(rows, pastor, TODAY)]
    assert ids == ["2026-11-21-big", "2026-11-22-used", "2026-11-27-everyone"]
    # Nothing from before the last 30 days is ever on the card.
    assert "2026-10-01-too-old" not in [e["id"] for e in PU.card(rows, viewer(kind="ministry", church=True), TODAY)]


def test_a_church_reads_its_own_words_and_a_business_never_does():
    e = up("2026-11-27-chief-phone", title="Chief on your phone", line="Between jobs, ask Chief.",
           church_line="At the hospital or between visits, ask Chief.",
           tour=[{"text": "Ask looks things up.", "church_text": "Ask finds who's been missing."}])
    church = PU.shape(e, viewer(kind="ministry", church=True), TODAY)
    biz = PU.shape(e, viewer(), TODAY)
    assert church["line"].startswith("At the hospital") and church["title"] == "Chief on your phone"
    assert biz["line"] == "Between jobs, ask Chief."
    assert church["tour"] == [{"text": "Ask finds who's been missing."}]
    assert biz["tour"] == [{"text": "Ask looks things up."}]
    assert church["new"] is True and church["seen"] is False


def test_why_it_was_picked_is_plain():
    v = viewer(kind="ministry", church=True, pages=["operate:news"])
    assert PU._why(up("2026-11-20-a", roles=["owner"]), v) == "For the account owner"
    assert PU._why(up("2026-11-20-b", page="operate:news"), v) == "On a page you use"
    assert PU._why(up("2026-11-20-c", page="operate:contacts"), v) == "Where you work lately"
    assert PU._why(up("2026-11-20-d", kinds=["ministry"]), v) == "Made for churches"
    assert PU._why(up("2026-11-20-e", kinds=["coach"]), viewer()) == "Made for businesses like yours"
    assert PU._why(up("2026-11-20-f", page="build:settings"), v) == "New for everyone"


# ─── The switch an update waits on ───────────────────────────────────────

OTHER = "33333333-3333-4333-8333-333333333333"


def test_an_update_shows_only_where_its_switch_is_on(monkeypatch):
    """The M-9 review: an update published at merge, for a feature still on
    only at the platform owner's own church, must not reach another church
    as working (its card, its Updates list, its Chief)."""
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: bid == BIZ)
    hub, plain = up("2026-11-28-hub", needs="sunday_hub"), up("2026-11-28-plain")
    for m, mine, theirs in (("on", True, True), ("owner", True, False), ("off", False, False),
                            ("typo", False, False)):
        monkeypatch.setenv("SUNDAY_HUB", m)
        assert PU.shown_to(hub, viewer(business_id=BIZ)) is mine, m
        assert PU.shown_to(hub, viewer(business_id=OTHER)) is theirs, m
        assert PU.shown_to(plain, viewer(business_id=OTHER)), m       # waits on nothing: as before
    monkeypatch.setenv("SUNDAY_HUB", "on")
    # A key the server doesn't know is nobody's, and so is a viewer with no business.
    assert not PU.shown_to(up("2026-11-28-x", needs="martian_mode"), viewer(business_id=BIZ))
    assert not PU.shown_to(hub, viewer())
    # A kill switch (enabled()) reads the same way, from its own default.
    call = up("2026-11-28-call", needs="support_calls")
    monkeypatch.setenv("SUPPORT_CALLS", "off")
    assert not PU.shown_to(call, viewer(business_id=OTHER))
    monkeypatch.delenv("SUPPORT_CALLS")
    assert PU.shown_to(call, viewer(business_id=OTHER))


def test_a_switch_that_cannot_be_read_is_off_and_is_read_once_a_viewer(monkeypatch):
    import member_asks
    asked = []
    monkeypatch.setenv("FUNDS", "owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: asked.append(bid) or True)
    v = viewer(business_id=BIZ)
    rows = [up(f"2026-11-2{d}-funds", date=f"2026-11-2{d}", needs="funds") for d in range(3)]
    assert len(PU.for_viewer(rows, v)) == 3 and asked == [BIZ]
    def boom(bid):
        raise RuntimeError("read failed")
    monkeypatch.setattr(member_asks, "platform_church", boom)
    assert PU.for_viewer(rows, viewer(business_id=BIZ)) == []
    # Chief's list hands in the hour's answers: nothing is read.
    assert len(PU.for_viewer(rows, viewer(business_id=BIZ, switches_on=["funds"]))) == 3
    assert PU.for_viewer(rows, viewer(business_id=BIZ, switches_on=[])) == []


def test_every_switch_key_reads_its_own_feature():
    """Each key names a module with its own mode() or enabled(): a renamed
    module would hide its updates everywhere, quietly."""
    import importlib
    for key, name in PU.SWITCHES.items():
        assert PU.KEY_RE.match(key), key
        mod = importlib.import_module(name)
        assert callable(getattr(mod, "mode", None)) or callable(getattr(mod, "enabled", None)), key
        assert PU.switch_mode(key) in ("off", "owner", "on"), key


def test_class_news_reaches_a_church_now_that_class_leads_is_on(monkeypatch):
    """CLASS_LEADS is on for every church (2026-12-09). An update that waits on class_leads reaches a church, not a
    business that isn't one (academy_lead.business_open); before the key was known it reached nobody."""
    import member_asks
    import reach_social
    monkeypatch.delenv("CLASS_LEADS", raising=False)            # the code default; the suite pins owner
    monkeypatch.setattr(reach_social, "church_here", lambda bid: bid == BIZ)
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: False)
    news = up("2026-12-09-classes", needs="class_leads")
    assert PU.SWITCHES["class_leads"] == "academy_lead" and PU.switch_mode("class_leads") == "on"
    assert PU.shown_to(news, viewer(business_id=BIZ))
    assert not PU.shown_to(news, viewer(business_id=OTHER))
    monkeypatch.setenv("CLASS_LEADS", "off")                    # the rollback hides it again
    assert not PU.shown_to(news, viewer(business_id=BIZ))


def test_the_new_menus_news_reaches_every_church_and_hides_with_the_rollback(monkeypatch):
    """CHURCH_MENU is on for every church (2026-12-12): its news names church_menu, so it shows at a church, never at
    another business, and goes away if the menu is put back (church_parts.business_open)."""
    import member_asks
    import reach_social
    monkeypatch.delenv("CHURCH_MENU", raising=False)            # the code default; the suite pins off
    monkeypatch.setattr(reach_social, "church_answer", lambda bid: bid == BIZ)
    monkeypatch.setattr(reach_social, "owner_answer", lambda bid: False)
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: False)
    news = up("2026-12-12-menu", needs="church_menu")
    assert PU.switch_mode("church_menu") == PU.switch_mode("church_parts") == "on"
    assert PU.shown_to(news, viewer(business_id=BIZ)) and not PU.shown_to(news, viewer(business_id=OTHER))
    for back in ("owner", "off"):
        monkeypatch.setenv("CHURCH_MENU", back)
        assert not PU.shown_to(news, viewer(business_id=BIZ))


# ─── The routes ──────────────────────────────────────────────────────────

@pytest.fixture
def app(monkeypatch):
    import auth_supabase
    import business_access
    st = SimpleNamespace(rows=[up("2026-11-27-everyone", date="2026-11-27"),
                               up("2026-11-26-churches", date="2026-11-26", kinds=["ministry"],
                                  church_line="For the church office."),
                               up("2026-11-25-owner", date="2026-11-25", roles=["owner"]),
                               up("2026-11-01-older", date="2026-11-01"),
                               up("2026-11-20-draft", status="draft")],
                         seen=set(), posts=[], patches=[], biz={"id": BIZ, "name": "Grace Street", "type": "church",
                                                                "owner_id": OWNER, "created_at": "2026-08-10T00:00:00Z"},
                         seen_fails=False, seat_fails=False)

    def get(path, **kw):
        if path.startswith("/businesses?"):
            return [copy.deepcopy(st.biz)]
        if path.startswith("/business_users?"):
            return None if st.seat_fails else [{"accepted_at": "2026-11-02T00:00:00Z"}]
        if path.startswith("/platform_updates?id=eq."):
            uid = path.split("id=eq.")[1].split("&")[0]
            return [copy.deepcopy(r) for r in st.rows if r["id"] == uid]
        if path.startswith("/platform_updates?"):
            return [copy.deepcopy(r) for r in st.rows if "status=eq.draft" not in path or r["status"] == "draft"]
        return []

    def get_all(path, **kw):
        if path.startswith("/platform_updates?"):
            return [copy.deepcopy(r) for r in st.rows if r["status"] == "published"]
        if path.startswith("/platform_update_seen?"):
            if st.seen_fails:
                raise sb_clients.PartialRead("first page failed")
            return [{"update_id": i} for i in sorted(st.seen)]
        return []

    def post(path, body, prefer=None, **kw):
        st.posts.append((path, body))
        if path.startswith("/platform_update_seen"):
            for r in body:
                st.seen.add(r["update_id"])
            return []
        return [dict(body)]

    def patch(path, body, **kw):
        st.patches.append((path, body))
        uid = path.split("id=eq.")[1]
        for r in st.rows:
            if r["id"] == uid:
                r.update(body)
                return [copy.deepcopy(r)]
        return []

    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(sb_clients, "sb_get_all_as_service", get_all)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", post)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", patch)
    monkeypatch.setattr(sb_clients, "sb_count_as_service", lambda path: 1)
    monkeypatch.setattr(PU, "_today", lambda: TODAY)
    monkeypatch.setattr(business_access, "_resolve_role",
                        lambda b, u: {OWNER: "owner", SEAT: "admin"}.get(u))
    PU.forget_cache()
    who = SimpleNamespace(id=OWNER, email="pastor@gracestreet.org")
    a = FastAPI()
    a.include_router(PU.router)
    a.dependency_overrides[auth_supabase.require_user_session] = lambda: SimpleNamespace(user=who, token="t")
    a.dependency_overrides[auth_supabase.require_user] = lambda: who
    st.client, st.who = TestClient(a), who
    yield st
    PU.forget_cache()


def test_for_me_gives_the_card_and_the_list_in_church_words(app):
    got = app.client.get(f"/updates/for-me?business_id={BIZ}&pages=operate:news,bad page").json()
    assert got["church"] is True
    ids = [e["id"] for e in got["updates"]]
    assert ids == ["2026-11-27-everyone", "2026-11-26-churches", "2026-11-25-owner", "2026-11-01-older"]
    assert got["card"][0]["id"] == "2026-11-26-churches" and got["card"][0]["line"] == "For the church office."
    assert len(got["card"]) == 3 and got["unseen"] == 4


def test_seen_follows_the_login_and_only_counts_what_they_may_see(app):
    r = app.client.post(f"/updates/seen?business_id={BIZ}",
                        json={"ids": ["2026-11-26-churches", "2026-11-20-draft", "nope"], "how": "card"})
    assert r.status_code == 200 and r.json()["saved"] == 1
    assert app.seen == {"2026-11-26-churches"}
    got = app.client.get(f"/updates/for-me?business_id={BIZ}").json()
    assert "2026-11-26-churches" not in [e["id"] for e in got["card"]]
    assert next(e for e in got["updates"] if e["id"] == "2026-11-26-churches")["seen"] is True
    assert got["unseen"] == 3
    assert app.client.post(f"/updates/seen?business_id={BIZ}", json={"ids": [], "how": "card"}).status_code == 400
    # Mark all seen: everything this login may see, never a draft, never twice.
    r = app.client.post(f"/updates/seen?business_id={BIZ}", json={"all": True, "how": "all"})
    assert r.status_code == 200 and r.json()["saved"] == 3
    assert app.seen == {"2026-11-27-everyone", "2026-11-26-churches", "2026-11-25-owner", "2026-11-01-older"}
    assert app.client.get(f"/updates/for-me?business_id={BIZ}").json()["unseen"] == 0
    assert app.client.post(f"/updates/seen?business_id={BIZ}", json={"ids": ["x"], "how": "shout"}).status_code == 400


def test_an_admin_seat_sees_from_the_day_it_joined_and_no_owner_news(app):
    app.who.id = SEAT
    got = app.client.get(f"/updates/for-me?business_id={BIZ}").json()
    assert [e["id"] for e in got["updates"]] == ["2026-11-27-everyone", "2026-11-26-churches"]


def test_reads_that_fail_never_widen_what_a_seat_sees(app, monkeypatch):
    import church_areas
    app.who.id = SEAT
    # The seat's own row can't be read: its day is today, so nothing older shows.
    app.seat_fails = True
    assert app.client.get(f"/updates/for-me?business_id={BIZ}").json()["updates"] == []
    app.seat_fails = False
    # Its areas can't be read while the switch is on: an update for an area is
    # hidden, one for everyone still shows.
    app.rows.append(up("2026-11-24-giving", date="2026-11-24", areas=["giving_money"]))
    PU.forget_cache()
    monkeypatch.setattr(church_areas, "my_areas", lambda b, u, r: None)
    monkeypatch.setattr(church_areas, "mode", lambda: "on")
    ids = [e["id"] for e in app.client.get(f"/updates/for-me?business_id={BIZ}").json()["updates"]]
    assert "2026-11-24-giving" not in ids and "2026-11-27-everyone" in ids
    # With the switch off, None is the whole church, as before.
    monkeypatch.setattr(church_areas, "mode", lambda: "off")
    ids = [e["id"] for e in app.client.get(f"/updates/for-me?business_id={BIZ}").json()["updates"]]
    assert "2026-11-24-giving" in ids


def test_seen_that_cannot_be_read_shows_nothing_as_new(app):
    app.seen_fails = True
    got = app.client.get(f"/updates/for-me?business_id={BIZ}").json()
    assert got["card"] == [] and got["unseen"] == 0 and got["updates"]


def test_the_list_pages_by_date_and_id(app):
    first = app.client.get(f"/updates/for-me?business_id={BIZ}&limit=2").json()
    assert [e["id"] for e in first["updates"]] == ["2026-11-27-everyone", "2026-11-26-churches"]
    assert first["more"] is True and first["next"] == "2026-11-26|2026-11-26-churches"
    rest = app.client.get(f"/updates/for-me?business_id={BIZ}&limit=2&before={first['next']}").json()
    assert [e["id"] for e in rest["updates"]] == ["2026-11-25-owner", "2026-11-01-older"] and rest["more"] is False


def test_a_stranger_gets_nothing(app):
    app.who.id = "bbbbbbbb-1111-4111-8111-111111111111"
    assert app.client.get(f"/updates/for-me?business_id={BIZ}").status_code == 404


# ─── Mission Control ─────────────────────────────────────────────────────

def test_only_the_platform_owner_reaches_the_queue(app):
    assert app.client.get("/platform/updates").status_code == 403
    import lead_admin
    app.who.email = lead_admin.PLATFORM_OWNER_EMAIL
    got = app.client.get("/platform/updates?status=draft").json()
    assert [r["id"] for r in got["rows"]] == ["2026-11-20-draft"] and "warnings" in got["rows"][0]


def test_create_edit_and_publish(app):
    import lead_admin
    app.who.email = lead_admin.PLATFORM_OWNER_EMAIL
    r = app.client.post("/platform/updates", json={"title": "Every page fits a laptop", "line": "More room.",
                                                   "date": "2026-11-26", "area": "Everywhere"})
    assert r.status_code == 200
    row = r.json()["row"]
    assert row["id"] == "2026-11-26-every-page-fits-a-laptop" and row["status"] == "draft" and row["source"] == "editor"
    app.rows.append({**up(row["id"], status="draft"), **row})
    assert app.client.post("/platform/updates", json={"title": "Every page fits a laptop",
                                                      "date": "2026-11-26"}).status_code == 409
    r = app.client.patch(f"/platform/updates/{row['id']}", json={"status": "published", "weight": "big"})
    assert r.status_code == 200 and r.json()["row"]["published_at"]
    for bad in ({"page": "Not A Page"}, {"weight": "huge"}, {"roles": ["boss"]}, {"kinds": ["Has Space"]},
                {"title": ""}, {"line": "x" * 301}, {"tour": [{"nope": 1}]}, {"date": "tomorrow"}):
        assert app.client.patch(f"/platform/updates/{row['id']}", json=bad).status_code == 400, bad
    assert app.client.patch("/platform/updates/2026-01-01-missing", json={"title": "x"}).status_code == 404


def test_for_me_leaves_out_an_update_whose_switch_is_off_here(app, monkeypatch):
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: False)
    app.rows.append(up("2026-11-27-funds", date="2026-11-27", needs="funds"))
    monkeypatch.setenv("FUNDS", "owner")
    PU.forget_cache()
    got = app.client.get(f"/updates/for-me?business_id={BIZ}").json()
    assert "2026-11-27-funds" not in [e["id"] for e in got["updates"] + got["card"]] and got["unseen"] == 4
    # Nor can it be marked seen there.
    app.client.post(f"/updates/seen?business_id={BIZ}", json={"ids": ["2026-11-27-funds"], "how": "list"})
    assert "2026-11-27-funds" not in app.seen
    monkeypatch.setenv("FUNDS", "on")
    got = app.client.get(f"/updates/for-me?business_id={BIZ}").json()
    assert "2026-11-27-funds" in [e["id"] for e in got["updates"]] and got["unseen"] == 5


def test_the_editor_sets_the_switch_an_update_waits_on(app, monkeypatch):
    import lead_admin
    app.who.email = lead_admin.PLATFORM_OWNER_EMAIL
    uid = "2026-11-20-draft"
    r = app.client.patch(f"/platform/updates/{uid}", json={"needs": "sunday_hub"})
    assert r.status_code == 200 and app.patches[-1][1]["needs"] == "sunday_hub"
    assert app.client.patch(f"/platform/updates/{uid}", json={"needs": "nope"}).status_code == 400
    assert app.client.patch(f"/platform/updates/{uid}", json={"needs": ""}).status_code == 200
    assert app.patches[-1][1]["needs"] is None
    # Before APPLY-2026-11-29-whats-new-needs.sql: naming a switch says why it can't; clearing one is nothing.
    monkeypatch.setattr(PU, "needs_ready", lambda: False)
    r = app.client.patch(f"/platform/updates/{uid}", json={"needs": "funds"})
    assert r.status_code == 400 and "APPLY-2026-11-29" in r.json()["detail"]
    n = len(app.patches)
    assert app.client.patch(f"/platform/updates/{uid}", json={"needs": None}).status_code == 200
    assert len(app.patches) == n


def test_the_editor_is_warned_about_a_switch(monkeypatch):
    w = PU.warnings(up("2026-11-27-u", needs="martian_mode"))
    assert any("doesn't know" in s and "nobody sees it" in s for s in w)
    monkeypatch.setenv("FUNDS", "owner")
    assert any("isn't on for everyone" in s for s in PU.warnings(up("2026-11-27-t", needs="funds")))
    monkeypatch.setenv("FUNDS", "on")
    assert not [s for s in PU.warnings(up("2026-11-27-t", needs="funds")) if "waits on" in s]


def test_needs_ready_probes_once_it_answers(monkeypatch):
    asked = []
    monkeypatch.setattr(PU, "_NEEDS_READY", {})
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: asked.append(path) or None)
    assert PU.needs_ready() is False and PU.needs_ready() is False and len(asked) == 2   # asked again while missing
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: asked.append(path) or [])
    assert PU.needs_ready() and PU.needs_ready() and len(asked) == 3                     # then remembered
    assert "select=id,needs" in asked[-1]


def test_the_editor_is_warned_about_words_that_cross_over():
    w = PU.warnings(up("2026-11-27-x", line="If a customer calls while you're between jobs, ask Chief."))
    assert any("Churches will read" in s and "customer" in s for s in w)
    w = PU.warnings(up("2026-11-27-y", line="Your members get a note."))
    assert any("Businesses will read" in s and "members" in s for s in w)
    # Set for churches only, church words are fine; with church words, the business line is fine for churches.
    assert not [s for s in PU.warnings(up("2026-11-27-z", kinds=["ministry"], line="Your members get a note."))
                if "read" in s]
    assert not [s for s in PU.warnings(up("2026-11-27-w", line="Ask Chief between jobs.",
                                          church_line="Ask Chief between visits.")) if "read" in s]
    w = PU.warnings(up("2026-11-27-v", line="", weight="big"))
    assert any("No one-line" in s for s in w) and any("nowhere to go" in s for s in w)


def test_news_drafts_queue(app):
    import lead_admin
    app.who.email = lead_admin.PLATFORM_OWNER_EMAIL
    assert app.client.post("/platform/news-drafts", json={"body": "no headline"}).status_code == 400
    r = app.client.post("/platform/news-drafts", json={"headline": "Chief on your phone", "audience": "church",
                                                       "church_body": "At the hospital…"})
    assert r.status_code == 200 and r.json()["row"]["audience"] == "church"
    assert app.client.post("/platform/news-drafts", json={"headline": "x", "audience": "martians"}).status_code == 400
