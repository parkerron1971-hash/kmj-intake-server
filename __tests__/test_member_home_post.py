"""Post to the whole church, right from Home (member_home_post.py).

Kevin, 2026-12-08: "develop the look for people that have permission to post
to the entire church setup to have where they can create a post right from
home tab along with how the stories are made currently so that it's easier
for them ... make sure it look good please".

Pins:
  1. who gets the box: a pastor or someone the office picked (and the switch
     on for their church); never a member or a group's leader, whose Home is
     as before. It replaces the moment's card and the members' box; the
     sheet keeps the way to the members' form and to the full form
  2. the sheet's post: the full form's route answers JSON, asks who may post
     again, decides the kind from what the post carries, refuses in words,
     and a retry after a lost answer never posts twice
  3. Home's line after: "It's up" with See it for a real post id only
  4. the switch: off, owner (the platform owner's church only), on (unset or
     blank too: every church since 2026-12-08), never asking for on
  5. the sheet's CSS: every rule under .lm or its own classes, the look's
     tokens, moves only with the phone's yes to motion
"""
import pathlib
import re
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import member_home_post as mhp  # noqa: E402
import member_moments as mmo  # noqa: E402
import member_portal_write as mpw  # noqa: E402
import test_church_threads as tct  # noqa: E402
import test_member_lumen_home5 as h5  # noqa: E402
from test_church_threads import fake  # noqa: E402,F401
from test_member_lumen_home import _client, _group, church  # noqa: E402,F401
import test_news_write as nw  # noqa: E402
from test_member_portal_group_space import BIZ, G, MONIQUE, ROCHELLE, TASHA  # noqa: E402

PID = "00000000-0000-4000-8000-000000000881"


# ── 1. who gets the box ──────────────────────────────────────────────

def _home(fake, monkeypatch, *, pastors=(), picked=(), leads=False, switch="on"):  # noqa: F811
    _group(fake)
    if leads:
        for m in fake.t["group_members"]:
            if m["contact_id"] == tct.ANA and m["group_id"] == tct.GROUP:
                m["role"] = "leader"

    async def data(biz, me, **k):
        return {"moments": [], "people": {}, "groups": {}, "pastors": set(pastors), "picked": set(picked),
                "marks": {}, "counts": {}, "write": {}}
    monkeypatch.setattr(mmo, "home_data", data)
    monkeypatch.setenv("CHURCH_HOME_POST", switch)
    r = _client(fake, monkeypatch).get("/my")
    assert r.status_code == 200
    return r.text


@pytest.mark.parametrize("who", ["pastors", "picked"])
def test_a_pastor_or_someone_picked_posts_from_home(church, fake, monkeypatch, who):  # noqa: F811
    html = _home(fake, monkeypatch, **{who: {tct.ANA}})
    box = html[html.index('class="lm-hp"'):html.index("</section>", html.index('class="lm-hp"'))]
    assert "Post to your church…" in box
    assert re.findall(r'<a href="([^"]+)"(?: data-hs="(\w+)")?>', box) == [
        ("/my/news/write", "photo"), ("/my/news/write", "event"), ("/my/moment/new", "")]
    main = h5._main(html)
    assert main.index('class="lm-brief"') < main.index('class="lm-hp"') < main.index('class="lm-doors"')  # under the greeting
    # In place of the moment's card and the members' box; the band still opens the feed.
    assert 'class="lm-mtip"' not in html and 'class="lm-hcp"' not in html and 'class="lm-band"' in html
    # The sheet: hidden, posting to everyone through the full form's route, with the ways out.
    sheet = html[html.index('id="lm-hs"'):]
    assert 'role="dialog" aria-modal="true" aria-labelledby="lm-hs-h" hidden' in sheet[:120]
    assert 'action="/my/news/write"' in sheet and '<input type="hidden" name="to" value="all">' in sheet
    assert "Everyone at Grace Fellowship" in sheet and 'href="/my/post"' in sheet and "data-carry" in sheet
    assert 'name="body"' in sheet and 'name="pin"' in sheet and 'value="sunday"' in sheet
    # The events a post can carry: the calendar's, one a title.
    assert sheet.count('class="lm-hsevr"') == 2 and "Sunday Worship" in sheet and "Prayer Night" in sheet


def test_a_member_and_a_group_leader_keep_their_home(church, fake, monkeypatch):  # noqa: F811
    member = _home(fake, monkeypatch)
    assert 'class="lm-hp"' not in member and 'id="lm-hs"' not in member and 'class="lm-hcp"' in member
    leader = _home(fake, monkeypatch, leads=True)
    assert 'class="lm-hp"' not in leader and 'class="lm-mtip"' in leader and 'class="lm-hcp"' in leader


def test_no_event_no_event_button(church, fake, monkeypatch):  # noqa: F811
    church["occ"] = []
    html = _home(fake, monkeypatch, pastors={tct.ANA})
    assert 'data-hs="event"' not in html and 'data-p="event"' not in html and 'id="lm-hs-ev"' not in html
    assert 'data-hs="photo"' in html


def test_events_for_skips_samples_and_repeats(church):  # noqa: F811
    occ = [dict(o) for o in church["occ"]]
    sample = {**occ[0], "entry_id": "s1", "title": "Sample", "sample": True}
    again = {**occ[0], "entry_id": "x2", "date": "2099-01-01"}
    got = mhp.events_for(occ + [sample, again], church["now"])
    assert [e["title"] for e in got] == ["Sunday Worship", "Prayer Night"]


# ── 4. the switch ────────────────────────────────────────────────────

def test_the_switch(church, fake, monkeypatch):  # noqa: F811
    import member_asks
    assert 'class="lm-hp"' not in _home(fake, monkeypatch, pastors={tct.ANA}, switch="off")
    monkeypatch.setattr(member_asks, "platform_church", lambda b: False)
    assert 'class="lm-hp"' not in _home(fake, monkeypatch, pastors={tct.ANA}, switch="owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda b: True)
    assert 'class="lm-hp"' in _home(fake, monkeypatch, pastors={tct.ANA}, switch="owner")
    monkeypatch.delenv("CHURCH_HOME_POST")
    assert mhp.mode() == "on"                                      # every church since 2026-12-08
    monkeypatch.setattr(member_asks, "platform_church", lambda b: pytest.fail("asked"))
    assert 'class="lm-hp"' in _home(fake, monkeypatch, pastors={tct.ANA}, switch="")
    monkeypatch.setenv("CHURCH_HOME_POST", " ")
    assert mhp.mode() == "on"
    monkeypatch.setenv("CHURCH_HOME_POST", "sideways")
    assert mhp.mode() == "off"


def test_the_switch_is_never_asked_for_someone_who_cant_post(monkeypatch):
    import member_asks
    monkeypatch.setenv("CHURCH_HOME_POST", "owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda b: pytest.fail("asked"))
    assert mhp.shows({"id": BIZ}, "groups") is False and mhp.shows({"id": BIZ}, "") is False


# ── 2. the sheet's post ──────────────────────────────────────────────

def _json(monkeypatch, me, form, files=None, unavailable=False):
    c = nw._client(monkeypatch, me)
    if unavailable:
        import member_portal_church as mpc

        async def signed_in(request):
            return {"business": nw.BUSINESS}, me, unavailable
        monkeypatch.setattr(mpc, "_signed_in", signed_in)
    return c.post("/my/news/write", data={"to": "all", **form}, files=files or None,
                  headers={"Accept": "application/json", "Origin": "http://testserver"})


def test_the_sheet_posts_to_everyone_and_the_kind_follows_what_it_carries(monkeypatch, request):
    f = request.getfixturevalue("fake_news")
    r = _json(monkeypatch, nw._me(ROCHELLE), {"body": "Christmas Eve is at 6."})
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["later"] is False
    row = f.t["church_posts"][0]
    assert (row["kind"], row["title"], row["body"], row["group_id"]) == ("announcement", "", "Christmas Eve is at 6.", None)
    assert r.json()["id"] == str(row["id"])
    _json(monkeypatch, nw._me(ROCHELLE), {"body": "Baptism Sunday", "event": nw.EV, "signup": "1"})
    assert f.t["church_posts"][1]["kind"] == "event" and f.t["church_posts"][1]["attach"] == {"event": nw.EV, "signup": True}
    _json(monkeypatch, nw._me(ROCHELLE), {"body": "The picnic"}, files=[("photos", ("a.jpg", b"a", "image/jpeg"))])
    assert f.t["church_posts"][2]["kind"] == "photos"
    r = _json(monkeypatch, nw._me(ROCHELLE), {"body": "Sunday morning", "when": "sunday"})
    assert r.json()["later"] is True


def test_the_sheet_is_refused_in_words(monkeypatch, request):
    f = request.getfixturevalue("fake_news")
    for who in (MONIQUE, TASHA):                                       # a member; a leader of a group only
        r = _json(monkeypatch, nw._me(who), {"body": "Hello everyone"})
        assert r.status_code == 403 and r.json() == {"ok": False, "code": "write_who", "error": mpw.ERRORS["write_who"]}
    assert _json(monkeypatch, nw._me(ROCHELLE), {"body": " "}).json()["code"] == "write_none"
    f.verdicts = ["no"]
    r = _json(monkeypatch, nw._me(ROCHELLE), {"body": "x"}, files=[("photos", ("a.jpg", b"a", "image/jpeg"))])
    assert r.status_code == 400 and r.json()["error"] == mpw.ERRORS["photo_no"]
    r = _json(monkeypatch, nw._me(ROCHELLE), {"body": "x"}, unavailable="preview")
    assert r.status_code == 403 and "preview" in r.json()["error"]
    assert f.t["church_posts"] == []
    # Never an edit from the sheet.
    _json(monkeypatch, nw._me(ROCHELLE), {"body": "First"})
    r = _json(monkeypatch, nw._me(ROCHELLE), {"body": "Changed", "edit": str(f.t["church_posts"][0]["id"])})
    assert r.json()["ok"] and [p["body"] for p in f.t["church_posts"]] == ["First", "Changed"]


def test_a_retry_after_a_lost_answer_never_posts_twice(monkeypatch, request):
    f = request.getfixturevalue("fake_news")
    first = _json(monkeypatch, nw._me(ROCHELLE), {"body": "Christmas Eve is at 6."}).json()["id"]
    # Five minutes after the fake stamped it (its stamps are fixed), then eleven.
    from datetime import datetime, timedelta
    import church_news as cn
    made = datetime.fromisoformat(f.t["church_posts"][0]["created_at"])
    monkeypatch.setattr(cn, "_now", lambda: made + timedelta(minutes=5))
    again = _json(monkeypatch, nw._me(ROCHELLE), {"body": "Christmas Eve is at 6.", "retry": "1"}).json()
    assert again == {"ok": True, "id": first, "later": False} and len(f.t["church_posts"]) == 1
    other = _json(monkeypatch, nw._me(ROCHELLE), {"body": "Something else", "retry": "1"}).json()
    assert other["ok"] and other["id"] != first and len(f.t["church_posts"]) == 2
    monkeypatch.setattr(cn, "_now", lambda: made + timedelta(minutes=11))
    late = _json(monkeypatch, nw._me(ROCHELLE), {"body": "Christmas Eve is at 6.", "retry": "1"}).json()
    assert late["id"] not in (first, other["id"]) and len(f.t["church_posts"]) == 3   # past the window: a new post
    monkeypatch.setattr(cn, "_now", lambda: made + timedelta(minutes=5))
    import sb_clients
    plain = sb_clients.sb_get_as_service
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda p, *a, **k: None if p.startswith("/church_posts?") and "created_at=gte." in p else plain(p, *a, **k))
    r = _json(monkeypatch, nw._me(ROCHELLE), {"body": "Christmas Eve is at 6.", "retry": "1"})
    assert r.status_code == 503 and len(f.t["church_posts"]) == 3    # can't tell: nothing posted


def test_the_form_post_still_redirects(monkeypatch, request):
    request.getfixturevalue("fake_news")
    c = nw._client(monkeypatch, nw._me(ROCHELLE))
    r = c.post("/my/news/write", data={"to": "all", "title": "Hi", "body": "Hello"})
    assert r.status_code == 303 and r.headers["location"].startswith("/my/news/write?done=")


@pytest.fixture
def fake_news(monkeypatch):
    """test_news_write's church (Rochelle picked to post to everyone, Tasha a
    group's leader, Monique a member), through its own fixture function."""
    return nw.fake.__wrapped__(monkeypatch)


# ── 3. Home's line after ─────────────────────────────────────────────

def _req(qs):
    from starlette.requests import Request
    return Request({"type": "http", "query_string": qs.encode(), "headers": []})


def test_its_up_with_see_it_for_a_real_id_only():
    got = mhp.flash(_req(f"done=church_post&p={PID}"), "Grace Fellowship")
    assert "It's up. Everyone at Grace Fellowship can see it." in got and f'href="/my/news/{PID}">See it' in got
    bad = mhp.flash(_req("done=church_post&p=%22%3E%3Cscript%3E"), "Grace Fellowship")
    assert "See it" not in bad and "<script" not in bad
    assert "Sunday at 7:00 AM" in mhp.flash(_req("done=church_post_later"), "Grace")
    assert mhp.flash(_req("done=moment_up"), "Grace") == ""


# ── 5. the sheet's CSS ───────────────────────────────────────────────

def test_the_css_stays_in_its_lane():
    rules = [s.strip() for block in re.findall(r"([^{}]+)\{[^{}]*\}", re.sub(r"/\*.*?\*/|@media[^{]*\{|@keyframes[^{]*\{[^{}]*\{[^{}]*\}\}", "", mhp.CSS, flags=re.S))
             for s in block.split(",")]
    for sel in rules:
        assert re.match(r"^(\.lm[ -]|\.lm\b|body\.lm)", sel) or sel.startswith((".lm-hp", ".lm-hs")), sel
    colours = re.findall(r"#[0-9a-fA-F]{3,6}\b", mhp.CSS)
    assert set(colours) <= {"#fff"}, colours                        # the switch's knob, as everywhere
    assert "animation:" not in mhp.CSS.split("prefers-reduced-motion:no-preference")[0]
    import member_lumen_ui as lm
    assert ".lm-hsgo" in lm.css() and lm.css().index(".lm-hsgo") < lm.css().rindex("@font-face")
