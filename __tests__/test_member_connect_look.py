# __tests__/test_member_connect_look.py
#
# Connect and Find a group, redesigned (member_connect_look; Kevin,
# 2026-12-09: "it look generic ... put your foot in the design"). Pins:
#   - The switch: CONNECT_LOOK off | preview | owner | on, on when unset (every church since 2026-12-09)
#     or blank: only the platform owner at a church they own (a preview
#     session, or their own sign-in) sees it; owner = everyone at the platform
#     owner's church; on = every church. Never outside the new look.
#   - Connect: This week (the seven days, each with something a jump to its
#     day; every one of the member's own and the church's next three events,
#     a weekly one once; Later beyond the week), the I'm coming / I'll be there
#     forms through their own routes, Your groups as crests with the unread
#     count and Find a group, Groups to join with Join / Ask to join. Off is
#     today's Connect.
#   - Find a group: the shell's way back to Connect, the title, search, kinds
#     and days (hidden until the page's script shows them), every open group
#     as a card with its kind, days, when, where, who leads and how many, its
#     join form; Leave this group isn't on the list; Tell the office. With no
#     groups at all: today's "Groups are coming".
#   - The crest: a kind's colour and pattern and the name's letter (past The);
#     the church's photo for the group wins.
#   - This week stays short (Kevin, 2026-12-09): whole days up to five rows in
#     view, the first day always, the rest behind Show N more (a <details>
#     the strip opens); an event's flyer, tiny, to the right of its time.
#   - Coming up (/my/events): the days going down under a strip of them,
#     month by month, each event with its time and line, its flyer at the
#     old card's size, the same forms and ids as today's card; off, and with
#     nothing to show, today's page (Kevin, 2026-12-09, second look).
#   - Add to calendar: a tap on the flyer, or the link on every event, opens
#     one sheet (the calendar file, Google Calendar); the file is only for
#     an event this person can see, only where the redesign is on.
#   - The styles: under .lm, tokens only, no $ (string.Template).

import pathlib
import re
import sys
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import member_connect_look as mcx
import member_lumen
import member_portal as mp
import member_portal_church as mpc
import test_church_threads as tct
from test_church_threads import fake  # noqa: F401  (the fixture)
from test_member_lumen_pages import TODAY, _occ, church, _client  # noqa: F401  (fixture)

NY = ZoneInfo("America/New_York")
NOW = datetime.combine(TODAY, time(12, 0), tzinfo=NY)


def _section(html, hid):
    at = html.index(f'aria-labelledby="{hid}"')
    return html[at:html.index("</section>", at)]


# ─── the switch ──────────────────────────────────────────────────────


@pytest.mark.parametrize("raw,want", [(None, "on"), ("", "on"), ("  ", "on"), ("ON", "on"), ("preview", "preview"),
                                      ("owner", "owner"), ("off", "off"), ("maybe", "off")])
def test_mode_is_on_when_unset(monkeypatch, raw, want):
    if raw is None:
        monkeypatch.delenv("CONNECT_LOOK", raising=False)
    else:
        monkeypatch.setenv("CONNECT_LOOK", raw)
    assert mcx.mode() == want


@pytest.fixture
def owner_church(monkeypatch):
    """Grace is the platform owner's church; the owner signs in as Ana's email."""
    monkeypatch.setattr(member_lumen, "_platform_church", lambda bid: bid == tct.BIZ)
    monkeypatch.setattr(member_lumen, "_platform_email", lambda: "owner@example.test")


def _ctx(biz=tct.BIZ, **session):
    me = {"id": tct.ANA, "email": session.pop("email", "ana@example.test")}
    return {"business": {"id": biz}, "session": {"me": me, "claims": {}, **session}}


def test_preview_is_the_platform_owner_at_their_own_church_only(monkeypatch, owner_church):
    monkeypatch.setenv("CONNECT_LOOK", "preview")
    assert mcx.visible(_ctx(preview=True)) is True                       # Preview as a member
    assert mcx.visible(_ctx(email="owner@example.test")) is True         # their own sign-in there
    assert mcx.visible(_ctx()) is False                                  # any member
    assert mcx.visible(_ctx(biz="22222222-2222-2222-2222-222222222222", preview=True)) is False
    assert mcx.visible(_ctx(preview=True, unavailable=True)) is False
    assert mcx.visible({"business": {"id": tct.BIZ}, "session": None}) is False
    assert mcx._needs_lookup(_ctx()) is False                            # no read for anyone else


def test_owner_is_everyone_at_the_owners_church_and_on_is_everyone(monkeypatch, owner_church):
    monkeypatch.setenv("CONNECT_LOOK", "owner")
    assert mcx.visible(_ctx()) is True
    assert mcx.visible(_ctx(biz="22222222-2222-2222-2222-222222222222")) is False
    monkeypatch.setenv("CONNECT_LOOK", "on")
    assert mcx.visible(_ctx(biz="22222222-2222-2222-2222-222222222222")) is True
    monkeypatch.setenv("CONNECT_LOOK", "off")
    assert mcx.visible(_ctx(preview=True)) is False



def test_unset_is_every_church_and_never_asks_whose(church, fake, monkeypatch):  # noqa: F811
    """Every church since 2026-12-09: a member anywhere wears it, with no
    read of whose church this is."""
    monkeypatch.delenv("CONNECT_LOOK", raising=False)
    monkeypatch.setattr(member_lumen, "_platform_church", lambda bid: pytest.fail("asked"))
    assert mcx.visible(_ctx(biz="22222222-2222-2222-2222-222222222222")) is True
    assert mcx._needs_lookup(_ctx()) is False
    _groups(fake)
    html = _client(fake, monkeypatch).get("/my/connect").text
    assert 'id="cx-week-h"' in html and 'id="lm-ev-h"' not in html


# ─── Connect, through the page ───────────────────────────────────────


def _group(fake, gid, **kw):
    next(g for g in fake.t["groups"] if g["id"] == gid).update(kw)


def _groups(fake):
    """The fake church's two groups (test_church_threads): Ana is in the
    Tuesday Night Group (a small group); Choir becomes Young Adults, a class
    anyone can join."""
    _group(fake, tct.GROUP, name="The Tuesday Night Group", meets="Tuesdays, 7:00 PM", location="The Johnsons' home")
    _group(fake, tct.GROUP2, name="Young Adults", kind="class", meets="Mondays 7 pm", location="Daily Grind Coffee",
           join_mode="open", description="Ages 18 to 30.")


def test_preview_session_at_the_owners_church_sees_the_redesign(church, fake, monkeypatch, owner_church):  # noqa: F811
    """Under preview (the rollback short of off) the page decides it once
    (member_portal.serve): the platform owner's Preview as a member wears it
    and Ana doesn't."""
    monkeypatch.setenv("CONNECT_LOOK", "preview")
    _groups(fake)
    c = _client(fake, monkeypatch)
    assert 'id="cx-week-h"' not in c.get("/my/connect").text and 'id="lm-ev-h"' in c.get("/my/connect").text
    real = mp._session_for
    monkeypatch.setattr(mp, "_session_for", lambda request, church: {**real(request, church), "preview": True})
    html = c.get("/my/connect").text
    assert 'id="cx-week-h"' in html and 'id="lm-ev-h"' not in html


def test_connect_this_week_groups_and_joining(church, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CONNECT_LOOK", "on")
    _groups(fake)
    html = _client(fake, monkeypatch).get("/my/connect").text
    assert '<p class="lm-ctsub">Your people at Grace Fellowship</p>' in html
    week = _section(html, "cx-week-h")
    strip = week[week.index('<nav class="cx-strip"'):week.index("</nav>")]
    assert strip.count('class="cx-sd') == 7 and strip.count("is-today") == 1
    # The church's two events (4 and 6 days out) are on the strip as jumps to their day.
    for d in (TODAY + timedelta(days=4), TODAY + timedelta(days=6)):
        assert f'href="#cx-d-{d.isoformat()}"' in strip and f'id="cx-d-{d.isoformat()}"' in week
    assert "Sunday Worship" in week and "Prayer Night" in week
    form = week[week.index("<form"):week.index("</form>")]
    assert 'action="/my/rsvp"' in form and 'name="back" value="/my/connect"' in form
    # Ana's group meets on its own words' day: no regular time, so no row in the week, but its crest is on the shelf.
    shelf = _section(html, "cx-grp-h")
    assert 'href="/my/groups/' + tct.GROUP + '"' in shelf and "The Tuesday Night Group" in shelf
    assert "<b>T</b>" in shelf                                           # the crest's letter, past "The"
    assert 'class="cx-crest cx-k-teal' in shelf                          # a small group: teal
    assert 'href="/my/groups"' in shelf and "Find a group" in shelf
    join = _section(html, "cx-join-h")
    assert "Young Adults" in join and 'action="/my/groups/ask"' in join
    assert f'name="group_id" value="{tct.GROUP2}"' in join and ">Join</button>" in join
    assert 'class="cx-crest cx-k-gold' in join                           # a class: gold
    assert 'id="lm-ev-h"' not in html and 'id="lm-grp-h"' not in html     # not today's sections


def test_connect_off_is_todays(church, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CONNECT_LOOK", "off")
    _groups(fake)
    html = _client(fake, monkeypatch).get("/my/connect").text
    assert 'id="lm-ev-h"' in html and 'id="lm-grp-h"' in html
    assert 'class="cx-' not in html and 'class="lm-cx cx"' not in html


def test_connect_without_groups_leads_with_groups_to_join(church, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CONNECT_LOOK", "on")
    fake.t["group_members"] = [m for m in fake.t["group_members"] if m["contact_id"] != tct.ANA]
    html = _client(fake, monkeypatch).get("/my/connect").text
    join = _section(html, "cx-join-h")
    assert "Find your people" in join and ">Ask to join</button>" in join
    assert 'id="cx-grp-h"' not in html


# ─── This week, the rules ────────────────────────────────────────────


def _event(title, days, hm="10:30", eid=None, mine=None, **kw):
    d = TODAY + timedelta(days=days)
    return {"entry_id": eid or f"e-{title}-{days}", "title": title, "date": d.isoformat(), "time": hm,
            "location": "Sanctuary", "mine": mine, **kw}


def test_this_week_keeps_every_one_of_the_members_own_and_three_church_events():
    occ = [_event("Sunday Worship", 1), _event("Food Drive", 2), _event("Sunday Worship", 8),
           _event("Choir", 3), _event("Picnic", 4), _event("Prayer Night", 5, mine={"status": "yes"}),
           _event("Retreat", 12), _event("Gala", 13), _event("Concert", 14), _event("Fair", 15)]
    serving = {"coming": [{"id": "s1", "team": "Greeters", "place": "Front doors", "call_time": "09:45:00",
                           "service": {"at": datetime.combine(TODAY + timedelta(days=2), time(10, 30), tzinfo=NY).isoformat()}}],
               "asks": []}
    items = mcx.agenda({"occasions": occ, "serving": serving, "groups": {"mine": []}}, NOW)
    week, later = mcx._split(items, TODAY)
    titles = [r["o"]["title"] if r["kind"] == "event" else r["kind"] for r in week]
    assert "Prayer Night" in titles and "serve" in titles               # the member's own, always
    church = [t for t in titles if t not in ("Prayer Night", "serve")]
    assert church == ["Sunday Worship", "Food Drive", "Choir"]           # the next three; Picnic waits for All events
    assert [r["o"]["title"] for r in later] == ["Retreat", "Gala", "Concert"]   # weekly Sunday Worship not again
    serve = next(r for r in week if r["kind"] == "serve")
    assert (serve["at"].hour, serve["at"].minute) == (9, 45)            # when they're asked to be there


def test_week_strip_and_rows_render_the_church_clock():
    occ = [_event("Sunday Worship", 1, hm="10:30")]
    html = mcx.week({"occasions": occ, "groups": {"mine": []}}, NOW)
    assert ">Tomorrow<small>" in html
    assert '<span class="cx-time"><b>10:30</b><small>AM</small></span>' in html
    assert 'class="cx-it cx-k-acc"' in html                              # the church's own: its colour
    assert mcx.week({"occasions": [], "groups": {"mine": []}}, NOW) == ""


# ─── Find a group ────────────────────────────────────────────────────


def test_finder_cards_filters_and_the_way_back(church, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CONNECT_LOOK", "on")
    _groups(fake)
    fake.add("group_members", group_id=tct.GROUP2, business_id=tct.BIZ, contact_id=tct.BEN, role="leader")
    html = _client(fake, monkeypatch).get("/my/groups").text
    top = html[html.index('<header class="mb-top'):html.index("</header>")]
    assert 'href="/my/connect"' in top and "Connect</a>" in top           # the shell's way back
    assert '<h1 class="gf-t">Find your people</h1>' in html
    assert "1 group at Grace Fellowship is open to join." in html
    assert '<div class="gf-tools" hidden>' in html                       # shown by the page's own script
    card = html[html.index('<article class="gf-card"'):html.index("</article>")]
    assert 'data-kind="class"' in card and 'data-days="0"' in card       # Mondays: day 0
    assert "Ages 18 to 30." in card and "Mondays 7 pm" in card and "Daily Grind Coffee" in card
    assert "Led by Ben" in card
    assert 'action="/my/groups/ask"' in card and ">Join</button>" in card
    assert "Leave this group" not in html
    assert 'action="/my/groups/interest"' in html
    mine = _section(html, "gf-mine-h")
    assert "The Tuesday Night Group" in mine
    assert mcx.JS in html


def test_finder_with_no_groups_keeps_groups_are_coming(church, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CONNECT_LOOK", "on")
    fake.t["groups"], fake.t["group_members"] = [], []
    html = _client(fake, monkeypatch).get("/my/groups").text
    assert "Find your people" not in html and 'action="/my/groups/interest"' in html


def test_groups_for_hands_open_groups_their_regular_time(fake):  # noqa: F811
    _group(fake, tct.GROUP2, join_mode="open", meet_day=2, meet_time="19:00")
    data = mpc.groups_for(tct.BIZ, {"id": tct.ANA})
    g = data["open"][0]
    assert g["sched"]["meet_day"] == 2 and g["sched"]["meet_time"] == "19:00"
    assert mcx.group_days(g) == [2]


@pytest.mark.parametrize("meets,days", [("Tuesdays, 7:00 PM", [1]), ("Second Saturdays", [5]),
                                        ("Mon & Thurs evenings", [0, 3]), ("Every two months", []), ("Sat. mornings", [5]), ("", [])])
def test_group_days_from_its_own_words(meets, days):
    assert mcx.group_days({"meets": meets, "sched": {}}) == days


# ─── the crest ───────────────────────────────────────────────────────


@pytest.mark.parametrize("kind,fam", [("Small group", "teal"), ("Serving team", "violet"), ("Class", "gold"),
                                      ("Ministry", "coral"), ("Group", "acc")])
def test_crest_kind_colour_and_letter(kind, fam):
    html = mcx.crest({"id": tct.BIZ, "settings": {}}, {"id": "g1", "name": "A Way Forward", "kind": kind}, [], set())
    assert f'class="cx-crest cx-k-{fam} ' in html and "<b>W</b>" in html and 'aria-hidden="true"' in html


def test_crest_the_churchs_photo_wins(monkeypatch):
    import member_app_photos as photos
    monkeypatch.setattr(photos, "choose", lambda *a, **kw: ("https://pics.test/ya.jpg", "bw"))
    html = mcx.crest({"id": tct.BIZ}, {"id": "g1", "name": "Young Adults", "kind": "Class"}, [], set())
    assert "has-ph" in html and "https://pics.test/ya.jpg" in html and "<b>" not in html


# ─── the styles ──────────────────────────────────────────────────────


def test_styles_are_scoped_tokens_only_and_in_the_lumen_sheet():
    css = mcx.CSS.template
    assert "$" not in css
    body = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", body)                   # colours are tokens
    assert "rgba(" not in body and "rgb(" not in body
    for sel in re.findall(r"(?:^|})\s*([^{}@\s][^{}]*?)\{", body):
        for part in sel.split(","):
            part = part.strip()
            if part and not part.startswith(("from", "to", "0%", "100%")):
                assert part.startswith(".lm"), part
    import member_lumen_ui as lm
    assert any(t is mcx.CSS for t in lm.templates())
    assert ".lm .ev-fly{display:block;width:75%;max-width:315px;" in css   # Coming up's flyer, a quarter smaller


# ─── This week stays short; flyers ───────────────────────────────────

YES = {"status": "yes", "role": None}
FLY = {"url": "https://x.test/f.jpg", "thumb": "https://x.test/t.jpg", "w": 800, "h": 1000}


def _in_view(html):
    cut = html.find('<details class="cx-wkmore"')
    return (html if cut < 0 else html[:cut]).count('<div class="cx-it ')


def test_week_keeps_whole_days_up_to_five_in_view():
    occ = [_event(f"A{i}", 1, f"1{i}:00", mine=YES) for i in range(2)] + \
          [_event(f"B{i}", 2, f"1{i}:00", mine=YES) for i in range(2)] + \
          [_event("C", 3, mine=YES)] + [_event(f"D{i}", 4, f"1{i}:00", mine=YES) for i in range(2)]
    html = mcx.week({"occasions": occ, "groups": {"mine": []}}, NOW)
    assert _in_view(html) == 5
    more = html[html.index('<details class="cx-wkmore"'):html.index("</details>")]
    assert '<span class="cx-mo">Show 2 more</span>' in more and more.count('<div class="cx-it ') == 2
    day4 = (TODAY + timedelta(days=4)).isoformat()
    assert f'id="cx-d-{day4}"' in more and f'href="#cx-d-{day4}"' in html   # the strip still jumps there
    assert mcx.WEEK_JS in html


def test_a_short_week_shows_whole_and_the_first_day_always_shows():
    short = mcx.week({"occasions": [_event("A", 1, mine=YES), _event("B", 2, mine=YES)], "groups": {"mine": []}}, NOW)
    assert _in_view(short) == 2 and "cx-wkmore" not in short and mcx.WEEK_JS not in short
    busy = mcx.week({"occasions": [_event(f"A{i}", 1, f"0{i}:30", mine=YES) for i in range(7)], "groups": {"mine": []}}, NOW)
    assert _in_view(busy) == 7 and "cx-wkmore" not in busy


def test_an_events_flyer_sits_tiny_beside_its_time():
    html = mcx.week({"occasions": [_event("Food Drive", 1, eid="e1", flyer=FLY), _event("Choir", 2, eid="e2")],
                     "groups": {"mine": []}}, NOW)
    assert ('<a class="cx-fly" href="/my/events#mp-occ-e1" tabindex="-1" aria-hidden="true">'
            '<img src="https://x.test/t.jpg" alt=""') in html
    assert html.count('class="cx-fly"') == 1                             # Choir has none
    row = html[html.index('id="cx-ev-e1"') - 400:html.index('id="cx-ev-e1"')]
    assert row.index('class="cx-time"') < row.index('class="cx-fly"')    # to the right of the time
    assert mcx.flyer_thumb({"flyer": {"url": "https://x.test/f.jpg"}}, "/e") == ""   # no thumb, nothing


# ─── Coming up (All events) ──────────────────────────────────────────


def _events_scene(monkeypatch, flyer=True):
    occ = [{**_occ("Sunday Worship", TODAY + timedelta(days=1), n=40, eid="00000000-0000-4000-8000-000000000401"),
            "time": "10:30"},
           {**_occ("Food Drive", TODAY + timedelta(days=4), eid="00000000-0000-4000-8000-000000000402"),
            "time": "09:00", **({"flyer": FLY} if flyer else {}),
            "roles": [{"id": "r1", "label": "Greeter", "needed": 3, "filled": 1, "full": False}]},
           {**_occ("Candlelight", TODAY + timedelta(days=40), eid="00000000-0000-4000-8000-000000000403"), "time": ""}]
    monkeypatch.setattr(mpc, "upcoming_for", lambda b, me: [dict(o) for o in occ])
    return occ


def test_coming_up_redesigned(church, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CONNECT_LOOK", "on")
    occ = _events_scene(monkeypatch)
    html = _client(fake, monkeypatch).get("/my/events").text
    assert '<h1 class="gf-t">Coming up</h1>' in html
    strip = html[html.index('<nav class="ev-strip"'):html.index("</nav>", html.index('<nav class="ev-strip"'))]
    for o in occ:
        assert f'href="#ev-d-{o["date"]}"' in strip and f'id="ev-d-{o["date"]}"' in html
        assert f'id="mp-occ-{o["entry_id"]}"' in html                    # what Connect and alerts link to
    assert html.count('<h2 class="ev-mh">') == 2 or TODAY.month == (TODAY + timedelta(days=40)).month
    assert '<span class="cx-time"><b>10:30</b><small>AM</small></span>' in html
    assert '<span class="cx-time"><b>All</b><small>day</small></span>' in html
    forms = re.findall(r'<form method="post" action="/my/rsvp">.*?</form>', html, re.S)
    assert forms and all('name="back" value="/my/events"' in f for f in forms)
    assert "Sign up to serve" in html                                    # the roles, as today's card offers
    # the flyer at the old card's size (the 480 thumb at its own shape), a tap opening the sheet
    assert (f'<a class="ev-fly" href="{FLY["url"]}" data-fly="{FLY["url"]}" '
            'aria-label="The flyer for Food Drive: see it larger, or add it to your calendar">'
            '<img src="https://x.test/t.jpg" alt="" width="480" height="600"') in html
    item = html[html.index('data-title="Food Drive"') - 200:html.index('id="mp-occ-00000000-0000-4000-8000-000000000402"')]
    assert item.index('class="cx-time"') < item.index('class="ev-fly"')  # the time and line beside it
    assert '<dialog class="ev-dlg" id="ev-dlg" aria-labelledby="ev-dlg-t">' in html and mcx.EV_JS in html
    assert 'class="lm-evc"' not in html


def test_every_event_offers_add_to_calendar(church, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CONNECT_LOOK", "on")
    occ = _events_scene(monkeypatch, flyer=False)
    html = _client(fake, monkeypatch).get("/my/events").text
    for o in occ:
        eid = o["entry_id"]
        assert (f'<a class="ev-cal" href="/my/events/{eid}.ics" data-cal aria-describedby="mp-occ-{eid}">') in html
        assert f'data-ics="/my/events/{eid}.ics" data-g="https://calendar.google.com/calendar/render?' in html
    assert 'class="ev-fly"' not in html and '<dialog class="ev-dlg"' in html   # the sheet, without a flyer
    serve = html[html.index('<div class="ev-more">', html.index('data-title="Food Drive"')):]
    assert serve.index('class="ev-cal"') < serve.index('class="lm-serve"')   # opening the roles moves nothing


def test_google_calendar_link_is_on_the_churchs_clock():
    o = {"title": "Food Drive", "date": "2026-12-13", "time": "09:00", "location": "Fellowship Hall"}
    g = mcx.google_calendar({"name": "Grace"}, o, "America/Chicago")
    assert g.startswith("https://calendar.google.com/calendar/render?action=TEMPLATE&")
    assert "text=Food+Drive+%C2%B7+Grace" in g and "dates=20261213T090000%2F20261213T100000" in g
    assert "ctz=America%2FChicago" in g and "location=Fellowship+Hall" in g
    allday = mcx.google_calendar({"name": "Grace"}, {**o, "time": ""}, "America/Chicago")
    assert "dates=20261213%2F20261214" in allday
    assert mcx.google_calendar({}, {**o, "date": ""}, "America/Chicago") == ""


def test_an_event_goes_to_the_phones_calendar(church, fake, monkeypatch):  # noqa: F811
    import church_checkin as cc  # noqa: F401
    monkeypatch.setenv("CONNECT_LOOK", "on")
    occ = _events_scene(monkeypatch)
    c = _client(fake, monkeypatch)
    r = c.get(f"/my/events/{occ[0]['entry_id']}.ics", follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert r.headers["content-disposition"] == 'inline; filename="sunday-worship.ics"'
    body = r.text
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n")
    assert "BEGIN:VTIMEZONE" in body and "DURATION:PT1H" in body
    assert re.search(r"DTSTART;TZID=[A-Za-z_/+-]+:" + occ[0]["date"].replace("-", "") + r"T103000\r\n", body)
    zone = re.search(r"DTSTART;TZID=([^:]+):", body).group(1)
    assert "TZID:" + zone + "\r\n" in body                       # the zone's own rules ride along
    assert f"UID:event-{occ[0]['entry_id']}-{occ[0]['date'].replace('-', '')}@mysolutionist.app" in body
    if occ[0].get("location"):
        assert f"LOCATION:{occ[0]['location']}" in body
    assert re.search(r"SUMMARY:Sunday Worship \u00b7 .+\r\n", body)
    allday = c.get(f"/my/events/{occ[2]['entry_id']}.ics", follow_redirects=False).text
    d = date.fromisoformat(occ[2]["date"])
    assert f"DTSTART;VALUE=DATE:{d:%Y%m%d}\r\n" in allday and f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}" in allday
    assert "VTIMEZONE" not in allday


@pytest.mark.parametrize("look,eid", [("on", "00000000-0000-4000-8000-000000000499"),   # not one they can see
                                      ("on", "..%2Fsecrets"), ("off", "00000000-0000-4000-8000-000000000401")])
def test_no_calendar_file_for_anything_else(church, fake, monkeypatch, look, eid):  # noqa: F811
    monkeypatch.setenv("CONNECT_LOOK", look)
    _events_scene(monkeypatch)
    r = _client(fake, monkeypatch).get(f"/my/events/{eid}.ics", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/my/events"


@pytest.mark.parametrize("look,occ", [("off", "some"), ("on", "none")])
def test_coming_up_off_or_empty_is_todays(church, fake, monkeypatch, look, occ):  # noqa: F811
    monkeypatch.setenv("CONNECT_LOOK", look)
    if occ == "some":
        _events_scene(monkeypatch)
    else:
        monkeypatch.setattr(mpc, "upcoming_for", lambda b, me: [])
    html = _client(fake, monkeypatch).get("/my/events").text
    assert 'class="ev-strip"' not in html and '<h1 class="gf-t">Coming up</h1>' not in html
    if occ == "some":
        assert 'class="lm-evc"' in html
    else:
        assert "Nothing is on the calendar yet" in html
