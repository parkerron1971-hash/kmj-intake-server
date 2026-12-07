"""The guidebook core (church_guidebook, chief_guidebook; mission M-15).

Holds the 26 church chapters to the layout Kevin approved (kai/reviews/M-15-chief-guidebook.md): every Help
Center page in exactly one chapter, four guided questions each, a spoken version a call can say, real verbs and
pages only, and the screens' walls on every read.
"""
import asyncio
import re

import pytest

import church_findway as cf
import church_guidebook as gb
import chief_guidebook

CHURCH = {"id": "b-church", "name": "Grace Baptist", "type": "church", "settings": {}, "owner_id": "u-owner"}


def test_every_chapter_parses_with_its_id_and_group():
    chs = gb.chapters()
    assert len(chs) == 26
    files = sorted(p.stem for p in gb.DIR.glob("*.md"))
    assert sorted(chs) == files
    for ch in chs.values():
        assert ch["group"] in gb.GROUPS, ch["id"]
        assert re.fullmatch(r"[a-z]+(-[a-z]+)*", ch["id"]), ch["id"]
        assert ch["title"] and ch["covers"] and ch["what"], ch["id"]
        assert ch["owner"] in ("church-office", "live-media", "member-app", "money", "messaging", "websites",
                               "system", "tickets", "chief"), ch["id"]


def test_every_help_center_page_is_in_exactly_one_chapter():
    placed = [k for ch in gb.chapters().values() for k in ch.get("pages") or []]
    assert len(placed) == len(set(placed)), "a page is in two chapters"
    on_menu = {p["key"] for p in cf.pages()}
    assert set(placed) <= on_menu, set(placed) - on_menu
    assert on_menu <= set(placed), f"pages in no chapter: {sorted(on_menu - set(placed))}"


def test_every_verb_is_real():
    import chief_of_staff
    for ch in gb.chapters().values():
        missing = [v for v in ch.get("verbs") or [] if v not in chief_of_staff.ACTION_HANDLERS]
        assert not missing, (ch["id"], missing)


def test_four_guided_questions_each_with_a_kind_and_a_save():
    import chief_of_staff
    for ch in gb.chapters().values():
        qs = ch.get("questions") or []
        assert len(qs) == 4, ch["id"]
        assert len({q["id"] for q in qs}) == 4, ch["id"]
        for q in qs:
            assert q["ask"].endswith("?"), (ch["id"], q["id"])
            assert q["kind"] in gb.KINDS, (ch["id"], q["id"])
            assert q["for"] in gb.FOR, (ch["id"], q["id"])
            assert q["saves"] == "ours" or q["saves"] in chief_of_staff.ACTION_HANDLERS, (ch["id"], q["id"])
            if q["kind"] == "choice":
                assert len(q.get("options") or []) >= 2, (ch["id"], q["id"])


def test_spoken_version_is_short_and_said_not_read():
    for ch in gb.chapters().values():
        spoken = ch["spoken"]
        assert len(spoken.split()) < 60, ch["id"]
        assert "›" not in spoken and "→" not in spoken, ch["id"]


def test_related_and_not_yet_point_at_things_that_exist():
    chs = gb.chapters()
    for ch in chs.values():
        assert 2 <= len(ch.get("related") or []) <= 5, ch["id"]
        assert all(r in chs and r != ch["id"] for r in ch["related"]), ch["id"]
        for n in ch.get("not_yet") or []:
            assert cf.page(n["page"]), (ch["id"], n)
            assert n["page"] in ch["pages"], (ch["id"], n)


def test_the_table_of_contents_is_small_and_lists_every_chapter(monkeypatch):
    monkeypatch.setenv("CHIEF_GUIDEBOOK", "on")
    block = gb.toc_block(CHURCH)
    assert "THE GUIDEBOOK" in block and "call guidebook" in block
    assert all(f"{cid} (" in block for cid in gb.chapters())
    assert len(block) < 2600  # about 650 tokens, cached with the church's menu


def test_the_table_of_contents_is_only_where_the_switch_is_open(monkeypatch):
    monkeypatch.setenv("CHIEF_GUIDEBOOK", "off")
    assert gb.toc_block(CHURCH) == ""
    monkeypatch.setenv("CHIEF_GUIDEBOOK", "on")
    assert gb.toc_block({**CHURCH, "type": "salon"}) == ""
    monkeypatch.setenv("CHIEF_GUIDEBOOK", "owner")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: False)
    assert gb.toc_block(CHURCH) == ""
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: True)
    assert "THE GUIDEBOOK" in gb.toc_block(CHURCH)


def test_find_by_id_title_or_everyday_words():
    assert gb.find("serving")["id"] == "serving"
    assert gb.find("money-out#how/x")["id"] == "money-out"
    assert gb.find("payroll")["id"] == "money-out"
    assert gb.find("check a child in")["id"] == "kids"
    assert gb.find("prayer requests")["id"] == "care"
    assert gb.find("qwerty zzz") is None


def test_a_whole_chapter_fits_one_result_in_the_fixed_order():
    for ch in gb.chapters().values():
        out = gb.chapter_text(ch, handlers={}, business_id="b")
        assert out["found"] and len(out["text"]) <= gb.RESULT_MAX, ch["id"]
    text = gb.chapter_text(gb.chapters()["serving"], handlers={}, business_id="b")["text"]
    marks = [text.index(f"(#{s})") for s in ("what", "who", "how", "chief", "off-limits", "related")]
    assert marks == sorted(marks)


def test_one_how_to_by_its_id_or_its_words():
    ch = gb.chapters()["serving"]
    out = gb.chapter_text(ch, "how/offer-a-spot-to-the-whole-team", handlers={})
    assert out["found"] and out["section"] == "how/offer-a-spot-to-the-whole-team"
    assert "navigate operate/serve-schedule" in out["text"]
    assert gb.chapter_text(ch, "how/offer-an-open-spot", handlers={})["section"] == \
        "how/offer-a-spot-to-the-whole-team"


def test_walls_a_lane_never_reads_money_chapters_or_money_steps():
    kids = {"areas": ["kids_youth"], "money": False}
    giving = gb.chapter_text(gb.chapters()["giving"], scope=kids, handlers={})
    assert not giving["found"] and "isn't part of this login's areas" in giving["text"]
    assert "Gifts" not in giving["text"]
    assert gb.chapter_text(gb.chapters()["kids"], scope=kids, handlers={})["found"]
    # A mixed chapter keeps only the steps on pages this login has.
    for ch in gb.chapters().values():
        for item in gb.how_items(ch, kids):
            page = next(p for p in cf.pages() if p["where"] == item["where"])
            assert cf.shown_to(page, kids), (ch["id"], item["id"])


def test_what_chief_can_do_is_only_whats_on_and_allowed():
    ch = gb.chapters()["serving"]
    handlers = {v: (lambda *a: None) for v in ch["verbs"]}
    off = lambda *a: None  # noqa: E731
    off.open_here = lambda bid: False
    handlers["offer_serving_spot"] = off
    verbs = gb.chief_verbs(ch, "b", handlers=handlers, allowed=lambda v: v != "ask_to_serve")
    assert "serving_spot" in verbs
    assert "offer_serving_spot" not in verbs   # switched off at this church
    assert "ask_to_serve" not in verbs         # this login's lane doesn't allow it


def test_never_lines_come_from_chief_impact_in_its_own_words():
    lines = gb.never_lines(gb.chapters()["live"])
    assert lines, "the Live room has routes Chief must never call"


def test_the_lookup_refuses_unattended_and_when_off(monkeypatch):
    out = asyncio.run(chief_guidebook.handle(None, CHURCH, {"chapter": "serving", "_unattended": True}))
    assert out["failed"] and out["result"].startswith("Failed:")
    monkeypatch.setenv("CHIEF_GUIDEBOOK", "off")
    out = asyncio.run(chief_guidebook.handle(None, CHURCH, {"chapter": "serving"}))
    assert out["failed"] and "isn't switched on" in out["result"]
    assert chief_guidebook.open_here("b") is False


def test_the_lookup_reads_a_chapter_for_a_signed_in_login(monkeypatch):
    monkeypatch.setenv("CHIEF_GUIDEBOOK", "on")
    import chief_church_assignments as cca
    import sb_clients
    monkeypatch.setattr(cca, "_turn_user", lambda: "u-owner")
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [CHURCH])
    out = asyncio.run(chief_guidebook.handle(None, CHURCH, {"chapter": "volunteers", "section": "how"}))
    assert not out.get("failed"), out
    assert out["result"] and out["label"].startswith("Guidebook: Serving")
    assert "how/offer-a-spot-to-the-whole-team" in out["result"]


def test_wired_like_whos_who():
    import action_registry
    import chief_areas
    import chief_lean_brief
    import chief_of_staff
    import chief_tool_loop
    assert "guidebook" in chief_of_staff.ACTION_HANDLERS
    assert getattr(chief_of_staff.ACTION_HANDLERS["guidebook"], "open_here", None)
    assert action_registry.REGISTRY["guidebook"]["chief_only"]
    assert not action_registry.may_expose_to_agent("guidebook")
    assert chief_areas.VERBS["guidebook"] == (chief_areas.ALL,)
    assert '"guidebook",' in open(chief_lean_brief.__file__, encoding="utf-8").read()
    src = open(chief_tool_loop.__file__, encoding="utf-8").read()
    assert "chief_guidebook.TOOL" in src
