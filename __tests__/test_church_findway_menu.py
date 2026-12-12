"""Chief's directions follow the combined church menu (church_parts.CHURCH_MENU).

Kevin, 2026-12-11: "the combine setup 60 you did is great and I agree to that. build this." Where the switch is open
for a login at a church, the app draws 101 pages as 60 rows with tabs. Chief's map (church_findway_menu.json, the
app's export), the Help Center answers it hands a turn, the label of a page it opens and the guidebook's places say
the same there. With the switch off, and for every other church and login, they are the menu as it was, byte for byte.
"""
import asyncio
import contextvars
import inspect
import json
from types import SimpleNamespace

import pytest

import chief_of_staff as chief
import church_findway as way
import church_guidebook as gb
import church_parts
import system_destinations

CHURCH = {"id": "c1", "type": "church", "name": "Grace Fellowship", "settings": {}}
COACH = {"id": "b1", "type": "coach", "name": "Bright Coaching"}
PEOPLE_LANE = {"areas": ["people_care"], "role": "manager", "lane": "people_care"}
STAFF = SimpleNamespace(id="u-staff", email="staff@example.test")


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("CHIEF_FINDWAY", "on")


def _menu(fn, *a, reach=False, **k):
    """fn run in its own context with the combined menu on, as a turn or a request binds it."""
    def run():
        way.MENU.set(True)
        way.REACH.set(reach)
        return fn(*a, **k)
    return contextvars.copy_context().run(run)


def _line(menu, door):
    return next(ln for ln in menu.splitlines() if ln.startswith(f"  {door} — "))


# ─── Off: the menu as it was, exactly ─────────────────────────────────

def test_unbound_is_the_menu_as_it_was():
    assert way.MENU.get() is False
    assert way._drawn() is False and way._map_for(False) is way._map()
    assert all("label" not in p and "part" not in p and "inside" not in p for p in way.pages())
    assert "Each door lists its pages, some under a small heading." in way.menu_block(CHURCH)
    assert way.place_of(CHURCH, "operate", "checks") == "Office › Money out › Check requests"


def test_one_church_on_it_never_changes_anothers_answers(monkeypatch):
    other = {**CHURCH, "id": "c2", "name": "Hope Chapel"}
    monkeypatch.setattr(church_parts, "menu_open", lambda user, bid: bid == "c1")

    async def turn(biz, out):
        way.MENU.set(way.menu_for(STAFF, biz["id"]))
        await asyncio.sleep(0)            # the other turn runs in between
        out[biz["id"]] = (way.menu_block(biz), way.place_of(biz, "operate", "checks"))

    async def both():
        out = {}
        await asyncio.gather(turn(CHURCH, out), turn(other, out))
        return out
    got = asyncio.run(both())
    assert got["c1"][1] == "Giving › Money out › Check requests" and "Money out: Check requests" in _line(got["c1"][0], "Giving")
    assert got["c2"] == (way.menu_block(other), "Office › Money out › Check requests")
    assert way.MENU.get() is False


def test_a_failed_read_or_an_unreadable_map_is_the_menu_as_it_was(monkeypatch):
    monkeypatch.setattr(church_parts, "menu_open", lambda u, b: 1 / 0)
    assert way.menu_for(STAFF, "c1") is False
    monkeypatch.setattr(way, "_menu_map", lambda: {"doors": []})
    assert _menu(way._drawn) is False
    assert _menu(way.menu_block, CHURCH) == way.menu_block(CHURCH)


# ─── The copy of the combined map ─────────────────────────────────────

def test_every_page_chief_had_a_place_for_still_has_one():
    for p in way._pages(False) + way._pages(True):
        if p["key"] in ("grow:ideas", "grow:timeline"):      # not pages of a church's app any more
            continue
        assert _menu(way.page, p["key"]), p["key"]
        assert _menu(way.place_of, CHURCH, p["tab"], p["sub"]), p["key"]


def test_every_page_on_it_is_a_page_chief_can_open():
    routes = system_destinations.CONTRACT["routes"]
    pages = _menu(way.pages)
    assert len(pages) > 95 and len({p["key"] for p in pages}) == len(pages)
    for p in pages:
        assert p["name"] and p["what"] and p["where"].startswith(p["door"] + " › "), p["key"]
        if p["sub"] not in ("@roster", "overview"):
            assert p["sub"] in routes[p["tab"]], f"{p['key']} is on the map but not on the server's page list"


def test_the_doors_are_the_same_eleven_and_the_rows_are_sixty():
    export = json.loads(way._MENU_FILE.read_text(encoding="utf-8"))
    assert [d["id"] for d in export["doors"]] == [d["id"] for d in way._map()["doors"]]
    rows = [r for d in export["doors"] for r in d["rows"] if any(not t.get("inside") for t in r["tabs"])]
    assert len(rows) == 60


def test_each_part_is_one_the_church_can_turn_on_and_off():
    parts = {p["part"] for p in _menu(way.pages) if p.get("part")}
    assert parts == set(church_parts.PARTS)
    always = {p["key"] for p in _menu(way.pages) if not p.get("part")}
    assert {"operate:contacts", "grow:funnel", "operate:bookkeeping", "operate:email", "operate:calendar",
            "operate:tasks", "operate:church-parts", "operate:help-center"} <= always


def test_who_sees_a_page_did_not_move_with_it():
    was = {p["key"]: (p["sees"], p.get("duties")) for p in way._pages(True)}
    for p in _menu(way.pages):
        if p["key"] in was:
            assert (p["sees"], p.get("duties")) == was[p["key"]], p["key"]
        if p["sees"] == "money":
            assert not way.shown_to(p, PEOPLE_LANE), p["key"]


# ─── The menu in the prompt ───────────────────────────────────────────

def test_the_menu_reads_row_then_tab():
    menu = _menu(way.menu_block, CHURCH)
    assert "Members: Everyone (operate/contacts) [people]; Families (operate/families) [people]" in _line(menu, "People")
    assert "Guests (grow/funnel; was Visitor flow)" in _line(menu, "People")
    assert "Next Sunday (operate/sunday-home)" in _line(menu, "Sunday")
    assert "Money out: Check requests (operate/checks) [money]; Pay staff" in _line(menu, "Giving")
    assert "Money out" not in _line(menu, "Office")
    # A row that is one page is that page, with no heading of its own.
    assert "| Attendance (operate/attendance" in _line(menu, "Sunday") and "Social media (grow/marketing" in _line(menu, "Reach")
    # Said the way the menu is drawn, and never the old place of a page that moved.
    assert "in Giving, under Money out, on the Check requests tab" in menu
    assert "Opened Giving › Money out › Check requests" in menu
    assert "Office, under Money out" not in menu and "in Office, never Giving" not in menu
    assert way.REACH_LINE in menu
    assert _menu(way.menu_block, COACH) == ""


def test_the_menu_is_the_same_for_every_login_so_it_caches():
    assert _menu(way.menu_block, CHURCH) is _menu(way.menu_block, {"id": "c2", "type": "ministry"}, reach=True)


def test_a_page_opened_from_inside_another_is_on_no_menu_but_has_a_place():
    menu = _menu(way.menu_block, CHURCH)
    for sub in ("serve-order", "serve-teams", "volunteer-teams", "volunteer-schedule", "worship-media"):
        assert f"operate/{sub}" not in menu
        assert _menu(way.place_of, CHURCH, "operate", sub), sub
    assert _menu(way.place_of, CHURCH, "operate", "serve-order") == "Sunday › This Sunday › Order of service"
    assert _menu(way.place_of, CHURCH, "operate", "worship-media") == "Sunday › This Sunday › Pictures & videos"


# ─── What Chief says it opened ────────────────────────────────────────

@pytest.mark.parametrize("action,place", [
    ({"tab": "operate", "sub": "checks"}, "Giving › Money out › Check requests"),
    ({"tab": "operate", "sub": "contacts"}, "People › Members › Everyone"),
    ({"tab": "operate", "sub": "attendance"}, "Sunday › Attendance"),
    ({"tab": "build", "page": "member-app"}, "Web › Member app"),
    ({"tab": "operate", "sub": "church-parts"}, "Settings › Parts of your church"),
    ({"tab": "home"}, "Home"),
])
def test_a_page_is_opened_by_the_menus_name_for_it(action, place):
    out = _menu(lambda: asyncio.run(chief.handle_navigate(None, CHURCH, {"type": "navigate", **action})))
    assert out["result"] == "opened" and out["label"] == f"Opened {place}"


def test_an_old_address_is_named_by_the_page_it_opens():
    assert _menu(way.place_of, CHURCH, "grow", "create") == "Reach › Social media › Create"
    assert _menu(way.place_of, CHURCH, "grow", "notes") == "Office › Tasks & notes › Notes"
    assert _menu(way.place_of, CHURCH, "operate", "guests") == "People › New people › Guests"
    assert _menu(way.place_of, CHURCH, "operate", "not-on-the-map") is None


# ─── This turn's answers ──────────────────────────────────────────────

@pytest.mark.parametrize("asked,where", [
    ("Where do I pay Deacon Ray back for the paint?", "Pay someone back — Giving › Money out › Check requests (open with navigate operate/checks)"),
    ("how do i give someone a login", "Give someone a login — Settings › Logins & areas (open with navigate operate/areas)"),
    ("how do I put more on the menu", "Put more on the menu — Settings › Parts of your church (open with navigate operate/church-parts)"),
    ("where can I see who is drifting", "The page People › Shepherding › Who’s drifting (grow/retention)"),
])
def test_an_answer_says_where_its_page_is_now(asked, where):
    assert where in _menu(way.turn_block, CHURCH, asked)


def test_a_page_is_still_found_by_the_name_it_had():
    for old, key in (("visitor flow", "grow:funnel"), ("the follow-up board", "operate:follow-up"),
                     ("giving health", "grow:intelligence"), ("money controls", "operate:money-controls")):
        assert key in [p["key"] for p in _menu(way.match_pages, f"where is {old}")], old


def test_a_tabs_everyday_name_asks_for_no_page_on_its_own():
    keys = [p["key"] for p in _menu(way.match_pages, "how was the week for everyone", None, 50)]
    assert "operate:volunteer-week" not in keys and "operate:contacts" not in keys


def test_a_lane_is_never_pointed_at_a_page_it_does_not_have():
    assert "Check requests" not in _menu(way.turn_block, CHURCH, "Where do I pay Deacon Ray back for the paint?", PEOPLE_LANE)
    assert "Add a member or a guest — People › Members" in _menu(way.turn_block, CHURCH, "how do I add a new member", PEOPLE_LANE)


# ─── A part that is off ───────────────────────────────────────────────

def _off(monkeypatch, *parts):
    monkeypatch.setattr(church_parts, "parts_open", lambda bid, email="": True)
    return {**CHURCH, "settings": {"church_parts": {p: False for p in parts}}}


def test_an_answer_in_a_part_that_is_off_says_so_and_still_helps(monkeypatch):
    biz = _off(monkeypatch, "money")
    block = _menu(way.turn_block, biz, "Where do I pay Deacon Ray back for the paint?")
    assert "Pay someone back — Giving › Money out › Check requests (open with navigate operate/checks) (off their menu: " \
           "it is in Money out & store, a part that is off here): Press Add a request" in block
    assert "off their menu" not in _menu(way.turn_block, biz, "how do I add a new member")
    assert "off their menu" not in _menu(way.turn_block, CHURCH, "Where do I pay Deacon Ray back for the paint?")


def test_the_menus_own_answers_come_before_a_part_that_is_off(monkeypatch):
    # Two answers that fit the same, the part's first on the menu: off, it comes after the menu's own.
    def a(q):
        return {"id": q, "q": "Order new shirts", "a": q, "words": []}
    rows = [{"key": "operate:kids", "name": "Check in", "sees": "every", "part": "kids", "answers": [a("kids")]},
            {"key": "operate:tasks", "name": "Tasks", "sees": "every", "answers": [a("tasks")]}]
    monkeypatch.setattr(way, "pages", lambda: rows)
    assert [p["key"] for _, p in way.match_answers("order new shirts")] == ["operate:kids", "operate:tasks"]
    assert [p["key"] for _, p in way.match_answers("order new shirts", off=("kids",))] == ["operate:tasks", "operate:kids"]
    assert [p["key"] for _, p in way.match_answers("order new shirts", off=("care",))] == ["operate:kids", "operate:tasks"]


def test_parts_that_are_not_open_here_are_never_said_to_be_off(monkeypatch):
    biz = _off(monkeypatch, "money")
    monkeypatch.setattr(church_parts, "parts_open", lambda bid, email="": False)
    assert "off their menu" not in _menu(way.turn_block, biz, "Where do I pay Deacon Ray back for the paint?")
    assert way.off_here(biz) == ()                # and never on the menu as it was


# ─── The turn and the Help Center bind it ─────────────────────────────

def test_the_turn_and_the_help_center_read_the_menu_this_login_has():
    src = inspect.getsource(chief)
    assert "_findway_turn.MENU.set(" in src and "_findway_turn.menu_for, user_session.user, req.business_id" in src
    assert "_findway_turn.MENU.reset(_menu_token)" in src
    import church_help_center as hc
    for fn in (hc.guidebook_front, hc.guidebook_chapter):
        body = inspect.getsource(fn)
        assert "cf.bind_menu(session.user, biz.get(\"id\"))" in body and "cf.MENU.reset(menu)" in body


def test_the_guidebooks_how_tos_say_the_new_place():
    items = _menu(lambda: gb.how_items(gb.chapters()["money-out"], None))
    assert items and all(i["where"].startswith("Giving › Money out › ") for i in items)
    assert _menu(lambda: gb.chapters()["reach"]["pages"]) == gb._chapters(True)["reach"]["pages"]
