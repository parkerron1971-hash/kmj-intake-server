"""Chief's replies and the desk's notes name the new Social media page where it is on (reach_words, M-18).

Where REACH_SOCIAL opens the new page for a business, Build's Social Media is Social media's Accounts tab and
Grow → Marketing is Social media (a post waits for an OK on its This week). Every sentence that names the old
places says the new ones there; for every other business it is today's sentence, unchanged. Made-up businesses
only.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.dirname(__file__))

import business_marketing as bm
import business_marketing_desk as d
import business_marketing_dispatch as dispatch
import business_marketing_planner as planner
import chief_clip_actions as clips
import chief_marketing_actions as cma
import chief_of_staff as cos
import chief_social_actions as csa
import image_studio as images
import reach_social
import reach_words
import standing_permissions
from __tests__._social_fakes import BIZ as POST_BIZ, FLYER, OWNER, install
from test_business_marketing_desk import BIZ as DESK_BIZ, state  # noqa: E402

NEW = "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d"      # a business with the new page
OLD = "b2c3d4e5-f6a7-4b8c-9d0e-1f2a3b4c5d6e"      # one with today's
OLD_NAMES = ("Build, Social Media", "Grow → Marketing", "Grow, Marketing")


@pytest.fixture
def opened(monkeypatch):
    """The new page is on at NEW, and at the businesses the other tests' own fakes use, never at OLD."""
    on = {NEW, POST_BIZ, DESK_BIZ}
    monkeypatch.setattr(reach_social, "business_open", lambda biz_id: str(biz_id) in on)
    return on


# Real sentences, as the code says them.
SENTENCES = [
    "Connect an account first, in Build, Social Media.",
    "None of the desk's accounts is still connected. Reconnect one in Build, Social Media, or choose accounts for "
    "this post.",
    "It went out on Instagram, but Facebook did not take it. Open Build, Social Media to see why.",
    planner.NO_CHAIR_ACCOUNTS,
    csa.UNATTENDED,
    "you can cancel it in Build, Social Media until it goes out. How each post goes shows there.",
    "Approve on the desk in Grow → Marketing.",
    "It waits for your OK in Grow → Marketing; nothing posts until you approve it there.",
    "the owner turns that on themselves on the marketing desk (Grow, Marketing); I can't approve it",
]


# ─── the words ────────────────────────────────────────────────────────

def test_off_every_sentence_is_todays_and_unchanged(opened):
    for text in SENTENCES:
        assert reach_words.say(text, OLD) is text


def test_on_no_sentence_names_an_old_place(opened):
    for text in SENTENCES:
        new = reach_words.say(text, NEW)
        assert new != text and not any(o in new for o in OLD_NAMES), new


@pytest.mark.parametrize("old, new", [
    ("Connect an account first, in Build, Social Media.",
     "Connect an account first, on Social media's Accounts tab."),
    ("It went out on Instagram, but Facebook did not take it. Open Build, Social Media to see why.",
     "It went out on Instagram, but Facebook did not take it. Social media's Accounts tab shows why, under Where "
     "your posts went."),
    (csa.UNATTENDED.split(". ")[-1], "Ask me to post it (I can set the time), or post it from Social media."),
    ("Approve on the desk in Grow → Marketing.", "Approve on Social media's This week."),
    ("It waits for your OK in Grow → Marketing; nothing posts until you approve it there.",
     "It waits for your OK on Social media's This week; nothing posts until you approve it there."),
    ("on the marketing desk (Grow, Marketing)", "on the marketing desk (Social media)"),
])
def test_on_each_sentence_reads_in_the_new_pages_words(opened, old, new):
    assert reach_words.say(old, NEW) == new


def test_words_that_name_no_old_place_never_read_the_switch(monkeypatch):
    monkeypatch.setattr(reach_social, "business_open", lambda biz_id: 1 / 0)
    assert reach_words.say("Saved a draft on your marketing desk.", NEW) == "Saved a draft on your marketing desk."
    assert reach_words.say(None, NEW) is None


def test_no_business_or_a_failed_read_is_todays(monkeypatch):
    text = SENTENCES[0]
    monkeypatch.setattr(reach_social, "business_open", lambda biz_id: True)
    assert reach_words.say(text, None) is text and reach_words.say(text, "") is text
    monkeypatch.setattr(reach_social, "business_open", lambda biz_id: 1 / 0)
    assert reach_words.say(text, NEW) is text


def test_it_follows_the_switch_itself(monkeypatch):
    """Not a copy of the rule: owner opens the platform owner's own business, off opens nothing."""
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda biz_id: str(biz_id) == NEW)
    monkeypatch.setenv("REACH_SOCIAL", "owner")
    assert reach_words.on_for(NEW) and not reach_words.on_for(OLD)
    monkeypatch.setenv("REACH_SOCIAL", "off")
    assert not reach_words.on_for(NEW)


# ─── the notes a post and the desk carry ──────────────────────────────

def _partly() -> dict:
    return {"status": "partly_posted", "results": [{"platform": "instagram", "success": True, "url": "u"},
                                                   {"platform": "facebook", "success": False}]}


def test_the_note_on_a_partly_sent_post(opened):
    assert dispatch.outcome_of(_partly(), OLD)["error"] == (
        "It went out on Instagram, but Facebook did not take it. Open Build, Social Media to see why.")
    assert dispatch.outcome_of(_partly())["error"].endswith("Open Build, Social Media to see why.")
    assert dispatch.outcome_of(_partly(), NEW)["error"] == (
        "It went out on Instagram, but Facebook did not take it. Social media's Accounts tab shows why, under "
        "Where your posts went.")


def test_the_desks_refusal_when_no_account_is_connected(opened):
    for biz, want in ((OLD, "Connect an account first, in Build, Social Media."),
                      (NEW, "Connect an account first, on Social media's Accounts tab.")):
        with pytest.raises(HTTPException) as e:
            bm.pick_targets([], None, None, biz)
        assert e.value.detail == want


def test_the_desks_connect_note_and_every_note_on_it(opened, monkeypatch):
    def connect(s):
        return next(i for i in d.attention(d.facts(s)) if i["kind"] == "connect")
    assert connect(state(connections=[]))["detail"] == (
        "Connect Instagram, Facebook or another account on Social media's Accounts tab, and posts can go out "
        "from here.")
    monkeypatch.setattr(reach_social, "business_open", lambda biz_id: False)
    assert connect(state(connections=[]))["detail"] == (
        "Connect Instagram, Facebook or another account in Build, Social Media, and posts can go out from here.")


# ─── Chief ────────────────────────────────────────────────────────────

def test_every_reply_that_names_the_places_is_said_for_its_business():
    for handler in (cma.handle_marketing_desk, cma.handle_marketing_new_post, cma.handle_marketing_edit_post,
                    cma.handle_marketing_skip_post, cma.handle_marketing_replan, cma.handle_marketing_post_now,
                    csa.handle_post_image, clips.handle_post_clip,
                    standing_permissions.handle_grant_standing_permission):
        assert getattr(handler, "__wrapped__", None), handler.__name__
    for verb in ("marketing_desk", "marketing_new_post", "post_image", "post_clip", "grant_standing_permission"):
        assert getattr(cos.ACTION_HANDLERS[verb], "__wrapped__", None), verb


def test_chiefs_button_still_opens_the_accounts_with_the_new_words(opened):
    for words in ("Connect an account first, in Build, Social Media.",
                  "Connect an account first, on Social media's Accounts tab."):
        r = cma._from_api(HTTPException(422, words), "nothing was saved", "Not saved")
        assert r.nav == cma.CONNECT_NAV
    assert cma._from_api(HTTPException(422, "Something else."), "nothing was saved", "x").nav == cma.DESK_NAV


@pytest.fixture
def post_fakes(monkeypatch):
    fakes = install(monkeypatch)
    user_token = cos._TURN_USER_ID.set(OWNER)
    turn_token = images.turn_id.set("turn-1")
    yield fakes
    images.turn_id.reset(turn_token)
    cos._TURN_USER_ID.reset(user_token)


def _post_image(biz_id):
    biz = {"id": biz_id, "owner_id": OWNER, "name": "Fade Street Barbers", "type": "barber", "settings": {}}
    return asyncio.run(cos.ACTION_HANDLERS["post_image"](None, biz, {"type": "post_image", "image_id": FLYER,
                                                                      "caption": "x"}))


def test_chiefs_post_reply_with_no_account_both_ways(post_fakes, opened, monkeypatch):
    post_fakes.db.connections = [c for c in post_fakes.db.connections
                                 if c["business_id"] != POST_BIZ or c["status"] != "connected"]
    on = _post_image(POST_BIZ)
    assert "Connect an account on Social media's Accounts tab" in on["result"]
    assert on["label"] == "Connect an account on Social media's Accounts tab"
    assert on["nav"] == {"tab": "build", "sub": "social-media"}        # the app lands it on Accounts
    monkeypatch.setattr(reach_social, "business_open", lambda biz_id: False)
    off = _post_image(POST_BIZ)
    assert "Connect an account in Build, Social Media" in off["result"]
    assert off["label"] == "Connect an account in Build, Social Media"


def test_the_standing_permission_refusal(opened):
    def ask(biz_id):
        return asyncio.run(standing_permissions.handle_grant_standing_permission(
            None, {"id": biz_id}, {"type": "grant_standing_permission", "kind": "marketing_post"}))
    assert "(Social media)" in ask(NEW)["result"] and "Grow, Marketing" not in ask(NEW)["result"]
    assert "(Grow, Marketing)" in ask(OLD)["result"]


def _digest(payload, now=None):
    return {"time_zone": "Europe/London", "plan_gives": "", "upgrade": None, "sending": "on",
            "posting_paused": False, "accounts": ["Instagram"], "you_can_change": True,
            "chief_read": {"headline": "", "body": []}, "posts": [], "more_posts": 0, "needs_a_look": []}


def test_the_desk_block_names_the_place_for_this_business(opened, monkeypatch):
    monkeypatch.setattr(cma, "desk_digest", _digest)
    assert "own posts in Grow → Marketing;" in cma.format_block({}, business_id=OLD)
    assert "own posts in Grow → Marketing;" in cma.format_block({})
    assert "own posts on Social media's This week;" in cma.format_block({}, business_id=NEW)


def test_a_marketing_turn_gets_the_places_line_only_where_the_page_is_new(opened, monkeypatch):
    import platform_suite

    async def ready():
        return None
    monkeypatch.setattr(platform_suite, "ready", ready)
    monkeypatch.setattr(planner, "desk_on_for", lambda bid: False)
    turn = lambda biz_id, msg: asyncio.run(cma.context_block({"id": biz_id}, msg))
    assert turn(NEW, "post the flyer to instagram") == reach_words.TURN_LINE
    assert turn(OLD, "post the flyer to instagram") == ""
    assert turn(NEW, "send the invoice to Dana") == ""                  # not a marketing turn: nothing

    async def engine(bid):
        return {}
    monkeypatch.setattr(planner, "desk_on_for", lambda bid: True)
    monkeypatch.setattr(cma, "read_engine", engine)
    monkeypatch.setattr(cma, "desk_digest", _digest)
    block = turn(NEW, "what posts are waiting?")
    assert block.startswith(reach_words.TURN_LINE + "\nMARKETING DESK") and "Social media's This week" in block
    assert turn(OLD, "what posts are waiting?").startswith("MARKETING DESK, read just now (this business's own "
                                                           "posts in Grow → Marketing;")


def test_the_places_line_names_what_the_page_has():
    for tab in ("This week", "Create", "Calendar", "Results", "Accounts"):
        assert tab in reach_words.TURN_LINE
    assert "Build, Social Media" in reach_words.TURN_LINE and "Grow → Marketing" in reach_words.TURN_LINE
