"""Chief's directions, its Help Center answers and the guidebook follow REACH_SOCIAL (M-18).

Where the switch is open for a login at a church, the app draws Social media as one page (Create, Posts and Build's
Social Media are its tabs), Outreach on the Messages door, and Video studio and Clips on Media. Chief's map
(church_findway), the Help Center answers it hands a turn, the label of a page it opens and the guidebook's Reach
chapter say the same there. With the switch off, and for every other church and login, they are today's, byte for
byte. These tests hold both, and that one church switched on changes nothing for another.
"""
import asyncio
import contextvars
import json
import os
import sys
from types import SimpleNamespace

import pytest

import chief_of_staff as chief
import church_findway as way
import church_guidebook as gb
import church_help_center as hc
import reach_social

sys.path.insert(0, os.path.dirname(__file__))
from test_church_guide_answers import CHURCH as HC_CHURCH  # noqa: E402
from test_church_help_center import _session, db  # noqa: E402,F401  (the help center's fixture)

CHURCH = {"id": "c1", "type": "church", "name": "Grace Fellowship"}
OTHER = {"id": "7a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d", "type": "church", "name": "Hope Chapel"}  # a well-formed id: on reads its type
OWNER_EMAIL = "owner@example.test"
STAFF = SimpleNamespace(id="u-staff", email="staff@example.test")
PLATFORM_OWNER = SimpleNamespace(id="u-owner", email=OWNER_EMAIL)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("CHIEF_FINDWAY", "on")
    monkeypatch.setenv("PLATFORM_OWNER_EMAIL", OWNER_EMAIL)
    monkeypatch.delenv("REACH_SOCIAL", raising=False)
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: str(bid) == CHURCH["id"])
    yield


def _with(reach, fn, *a, **k):
    """fn run in its own context with the map read one way, as a turn or a request binds it."""
    def run():
        way.REACH.set(reach)
        return fn(*a, **k)
    return contextvars.copy_context().run(run)


def _line(menu, door):
    return next(ln for ln in menu.splitlines() if ln.startswith(f"  {door} — "))


def _today():
    """Today's map, from church_findway.json alone (what every caller read before this change)."""
    out = []
    for door in json.loads(way._FILE.read_text(encoding="utf-8"))["doors"]:
        for group in door["groups"]:
            for p in group["pages"]:
                if p["key"] not in way.NOT_ON_THE_MENU:
                    out.append(p["key"])
    return out


# ─── Off: today's, exactly ────────────────────────────────────────────

def test_unbound_and_off_is_todays_map_exactly():
    assert way.REACH.get() is False
    assert way._map_for(False) is way._map()
    assert [p["key"] for p in way.pages()] == _today()
    reach = _line(way.menu_block(CHURCH), "Reach")
    for row in ("Marketing (grow/marketing)", "Create (grow/create)", "Social Media (build/social-media)",
                "Outreach (grow/campaigns)"):
        assert row in reach
    assert "Social media (grow/marketing) is one page" not in way.menu_block(CHURCH)
    assert way.place_of(CHURCH, "grow", "create") == "Reach › Create"
    assert way.place_of(CHURCH, "grow", "campaigns") == "Reach › Outreach"
    assert "Press New post" in way.turn_block(CHURCH, "how do I write a post")


@pytest.mark.parametrize("mode", [None, "off", "owner", "on"])
def test_off_for_this_login_and_church_changes_nothing(monkeypatch, mode):
    import sb_clients
    if mode:
        monkeypatch.setenv("REACH_SOCIAL", mode)
    monkeypatch.setattr(reach_social, "_CHURCH", {})
    # OTHER's type, as the server reads it: on opens every login at a church (reach_social.church_here).
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, *a, **k: [{"type": OTHER["type"]}] if f"id=eq.{OTHER['id']}&select=type" in path
                        else [])
    open_here = way.reach_for(STAFF, OTHER["id"])
    assert open_here is ((mode or reach_social.DEFAULT) == "on")      # unset is the default: on since the launch
    if not open_here:
        assert _with(way.reach_for(STAFF, OTHER["id"]), way.menu_block, OTHER) == way.menu_block(OTHER)
        assert _with(False, way.menu_block, OTHER) is way._menu_text(False)


def test_the_guidebook_is_todays_when_off():
    reach = _with(False, gb.chapters)["reach"]
    assert reach["covers"].startswith("The marketing desk")
    assert reach["pages"] == ["grow:marketing", "grow:create", "build:social-media", "grow:campaigns",
                              "grow:getfound", "grow:reviews"]
    assert str(reach["checked"]) == "2026-12-02"
    text = _with(False, gb.chapter_text, reach, "how/write-a-post")["text"]
    assert "Reach › Marketing" in text and "Press New post" in text


# ─── Who it is open to: per login and per church ──────────────────────

def test_owner_mode_opens_the_platform_owners_church_and_login_only(monkeypatch):
    monkeypatch.setenv("REACH_SOCIAL", "owner")
    assert way.reach_for(STAFF, CHURCH["id"]) is True          # every login at a church the platform owner owns
    assert way.reach_for(STAFF, OTHER["id"]) is False          # another church's logins: today's
    assert way.reach_for(PLATFORM_OWNER, OTHER["id"]) is True  # the platform owner's own login, anywhere
    monkeypatch.setenv("REACH_SOCIAL", "off")
    assert way.reach_for(PLATFORM_OWNER, CHURCH["id"]) is False


def test_a_failed_read_is_todays_map(monkeypatch):
    monkeypatch.setattr(reach_social, "open_for", lambda u, b: 1 / 0)
    assert way.reach_for(STAFF, CHURCH["id"]) is False


def test_one_church_switched_on_never_changes_anothers_answers(monkeypatch):
    monkeypatch.setenv("REACH_SOCIAL", "owner")

    async def turn(user, biz, out):
        way.REACH.set(way.reach_for(user, biz["id"]))
        await asyncio.sleep(0)            # the other turn runs in between
        out[biz["id"]] = (way.menu_block(biz), way.place_of(biz, "grow", "create"),
                          way.turn_block(biz, "how do I write a post"))

    async def both():
        out = {}
        await asyncio.gather(turn(STAFF, CHURCH, out), turn(STAFF, OTHER, out))
        return out

    out = asyncio.run(both())
    assert "Social media (grow/marketing)" in _line(out["c1"][0], "Reach")
    assert out["c1"][1] == "Reach › Social media › Create" and "Make a post" in out["c1"][2]
    assert out[OTHER["id"]][0] == way._menu_text(False) and out[OTHER["id"]][1] == "Reach › Create"
    assert "Press New post" in out[OTHER["id"]][2]
    assert way.REACH.get() is False       # nothing leaked into the process


# ─── On: the menu ─────────────────────────────────────────────────────

def test_on_the_reach_door_is_social_media_testimonies_and_get_found():
    menu = _with(True, way.menu_block, CHURCH)
    assert _line(menu, "Reach") == ("  Reach — Social media (grow/marketing) [media; +Posts]; "
                                    "Testimonies (grow/reviews) [media]; Get found (grow/getfound) [media]")
    assert "Outreach (grow/campaigns)" in _line(menu, "Messages")
    media = _line(menu, "Media")
    assert "Video studio (grow/video-studio)" in media and "Clips (grow/video-clips)" in media
    assert way.REACH_LINE in menu
    for gone in ("(grow/create)", "(build/social-media)", "(grow/content)", "Marketing (grow/marketing)"):
        assert gone not in menu


def test_on_every_page_has_a_name_a_sentence_and_a_place():
    pages = _with(True, way.pages)
    keys = [p["key"] for p in pages]
    assert len(keys) == len(set(keys))
    assert not set(keys) & set(way.TAKEN_BY_REACH)
    for p in pages:
        assert p["name"] and p["what"] and p["where"].startswith(p["door"]), p["key"]
    ids = [a["id"] for p in pages for a in p["answers"]]
    assert len(ids) == len(set(ids))


def test_on_old_addresses_land_on_social_medias_tabs():
    assert _with(True, way.place_of, CHURCH, "grow", "marketing") == "Reach › Social media"
    assert _with(True, way.place_of, CHURCH, "grow", "create") == "Reach › Social media › Create"
    assert _with(True, way.place_of, CHURCH, "grow", "content") == "Reach › Social media › Calendar"
    assert _with(True, way.place_of, CHURCH, "build", "social-media") == "Reach › Social media › Accounts"
    assert _with(True, way.place_of, CHURCH, "grow", "campaigns") == "Messages › Outreach"
    assert _with(True, way.place_of, CHURCH, "grow", "video-clips") == "Media › Clips"
    assert _with(True, way.page, "grow", "create")["key"] == "grow:marketing"


def test_on_navigate_says_the_place_the_app_opens():
    def nav(**a):
        return asyncio.run(chief.handle_navigate(None, CHURCH, {"type": "navigate", **a}))["label"]
    assert _with(True, nav, tab="grow", sub="create") == "Opened Reach › Social media › Create"
    assert _with(True, nav, tab="build", page="social-media") == "Opened Reach › Social media › Accounts"
    assert _with(True, nav, tab="grow", sub="campaigns") == "Opened Messages › Outreach"
    assert _with(False, nav, tab="grow", sub="create") == "Opened Reach › Create"


# ─── On: the Help Center's answers ────────────────────────────────────

@pytest.mark.parametrize("asked, on_says, off_says", [
    ("how do I write a post", "It opens Create at Start blank", "Press New post"),
    ("how do I make a flyer", "Under Or start from something else", "Press Flyer, type what the flyer is for"),
    ("how do I connect our facebook or instagram", "Open Accounts.", "Under Your social accounts press"),
    ("how do I get help with the words for a post", "the words go into the post above", "Press Post in Create"),
    ("how do I cancel a scheduled post", "Under Where your posts went", None),
])
def test_on_the_answers_are_the_apps_new_ones(asked, on_says, off_says):
    on = _with(True, way.turn_block, CHURCH, asked)
    assert on_says in on, on
    assert "Reach › Social media" in on and "Reach › Create" not in on and "Reach › Social Media" not in on
    off = _with(False, way.turn_block, CHURCH, asked)
    if off_says:
        assert off_says in off and on_says not in off


def test_on_the_answers_never_name_a_place_that_left_the_menu():
    gone = ("Reach › Create", "Reach › Social Media", "Reach › Marketing", "Reach › Outreach", "Reach › Posts")
    for p in _with(True, way.pages):
        for a in p["answers"]:
            assert not any(g in a["a"] for g in gone), (p["key"], a["id"])
        assert not any(p["where"].startswith(g) for g in gone), p["key"]


# ─── On: the guidebook ────────────────────────────────────────────────

def test_on_every_page_is_in_exactly_one_chapter():
    def placed():
        keys = [k for ch in gb.chapters().values() for k in ch.get("pages") or []]
        return keys, {p["key"] for p in way.pages()}
    keys, menu = _with(True, placed)
    assert len(keys) == len(set(keys)) and set(keys) == menu


def test_on_the_reach_chapter_is_social_media():
    reach = _with(True, gb.chapters)["reach"]
    assert reach["covers"].startswith("Social media (This week, Create, Calendar, Results and Accounts)")
    assert "Make a post opens it at Start blank" in reach["what"] and "Messages door" in reach["what"]
    assert len(reach["spoken"].split()) < 60 and "›" not in reach["spoken"]
    assert reach["pages"] == ["grow:marketing", "grow:campaigns", "grow:getfound", "grow:reviews"]
    assert [n["page"] for n in reach["not_yet"]] == ["grow:marketing"]
    assert str(reach["checked"]) == "2026-12-08"
    ids = [i["id"] for i in _with(True, gb.how_items, reach, None)]
    assert "see-where-a-post-went" in ids and "write-a-post-for-our-accounts" not in ids
    assert len(ids) == len(set(ids))
    text = _with(True, gb.chapter_text, reach, "how/write-a-post")["text"]
    assert "Reach › Social media" in text and "Start blank" in text
    media = _with(True, gb.chapters)["media"]
    assert media["pages"][-2:] == ["grow:video-studio", "grow:video-clips"]


def test_a_chapters_switch_on_part_only_replaces_what_it_may():
    for ch in gb._chapters(False).values():
        over = ch.get("reach_social") or {}
        assert set(over) <= set(gb.REACH_KEYS), ch["id"]
        for n in over.get("not_yet") or []:
            assert n["page"] in (over.get("pages") or ch["pages"]), (ch["id"], n)


def test_the_help_centers_chapter_follows_the_login(db, monkeypatch):
    monkeypatch.setenv("REACH_SOCIAL", "owner")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: False)
    owner = SimpleNamespace(user=SimpleNamespace(id="u-owner", email=OWNER_EMAIL))
    staff = SimpleNamespace(user=SimpleNamespace(id="u-owner", email="someone@example.test"))
    on = hc.guidebook_chapter("reach", HC_CHURCH["id"], session=owner, biz=HC_CHURCH)
    off = hc.guidebook_chapter("reach", HC_CHURCH["id"], session=staff, biz=HC_CHURCH)
    assert on["covers"].startswith("Social media") and off["covers"].startswith("The marketing desk")
    assert any("Start blank" in i["a"] for i in on["how"]) and not any("Start blank" in i["a"] for i in off["how"])
    assert way.REACH.get() is False


# ─── The change file and the wiring ───────────────────────────────────

def test_the_change_only_moves_what_the_switch_moves():
    change = way.reach_change()
    assert set(change["doors"]) == {"reach", "messages"}
    assert set(change["pages"]) == {"grow:marketing", "grow:campaigns", "grow:video-studio", "grow:video-clips"}
    today = {p["key"]: p for p in way._pages(False)}
    on = {p["key"]: p for p in way._pages(True)}
    laid = {k for g in change["doors"].values() for grp in g for k in grp["pages"]}
    base = {p["key"] for d in way._map()["doors"] for g in d["groups"] for p in g["pages"]}
    assert laid <= base | set(change["pages"]), "a key the change lays out is on neither map"
    for key, page in today.items():
        if key not in change["pages"] and key in on:
            assert {**on[key], "where": "", "door": ""} == {**page, "where": "", "door": ""}, key
    assert set(today) - set(on) == {"grow:create", "build:social-media"}
    assert set(on) - set(today) == {"grow:video-studio", "grow:video-clips"}


def test_chief_chat_binds_and_resets_the_map_for_the_turn():
    import inspect
    src = inspect.getsource(chief.chief_chat)
    assert "_findway_turn.REACH.set(" in src and "_findway_turn.reach_for, user_session.user, req.business_id" in src
    assert "_findway_turn.REACH.reset(_reach_token)" in src
