"""Chief names a group's leaders through the leaders page's own read and save (chief_group_leads.py; M-9 step 4,
the M-8 verbs). At the three test churches, through church_group_leads' real routes:

  * set_group_lead names the lead on the one leader row; whoever led before stays on as a co-leader; they get
    the page's note, and the receipt says so
  * add_group_co_leader adds one beside the lead; a group with no lead is refused
  * set_group_answers_to picks only someone holding a role; "nobody" clears it; undo puts back who it was
  * group_leaders reads one group and what this login may change; everyone_who_leads is Leaders & roles'
    list, for a manager seat and up
  * who may is the page's: an office login that doesn't look after groups is refused and nothing changes; a
    group's own lead adds co-leaders only
  * nobody signed in, an unattended run, the switch off (and owner mode at another church), the page's own
    switch, and a tainted turn's write are all refused before anything is written
  * the registry: every verb Chief's alone, the two that send a note class C, answers-to A with an undo;
    plans never carry the writes
"""
from __future__ import annotations

import asyncio
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

from test_group_leads import _gid, _owner, _rows, lc  # noqa: E402,F401
from church_three import GRACE, LOVE_CITY as LC  # noqa: E402

import action_inverse  # noqa: E402
import action_registry  # noqa: E402
import chief_church_assignments as cca  # noqa: E402
import chief_group_leads as cgv  # noqa: E402
import chief_missions  # noqa: E402

SISTERS = "Sisters in the City"


@pytest.fixture
def chief(lc, monkeypatch):
    """Love City, Chief's switch on, the owner at the keyboard, an untainted turn."""
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "on")
    who = {"uid": _owner(lc)[0]}
    monkeypatch.setattr(cca, "_turn_user", lambda: who["uid"])
    import chief_of_staff
    taint = {"n": 0}
    monkeypatch.setattr(chief_of_staff, "untrusted_taint", lambda: taint["n"])
    return {"db": lc, "who": who, "taint": taint, "w": lc.who[LC], "gid": _gid(lc, LC, SISTERS)}


def run(verb, biz=LC, **action):
    return asyncio.run(cgv.HANDLERS[verb](None, {"id": biz}, action))


def _group(c):
    return next(g for g in c["db"].t["groups"] if g["id"] == c["gid"])


# ─── The writes, through the page's save ─────────────────────────────

def test_naming_a_lead_keeps_who_led_before_and_tells_them(chief):
    c, w = chief, chief["w"]
    out = run("set_group_lead", group="sisters in the city", person="Dana Owens")
    assert not out.get("failed"), out
    assert out["result"].startswith("Dana Owens now leads Sisters in the City.")
    assert "Gloria Hunt, who led it, stays on as a co-leader." in out["result"]
    assert (w["dana"], "leader", False) in _rows(c["db"], c["gid"])
    assert (w["gloria"], "leader", True) in _rows(c["db"], c["gid"])
    # The page's own note went: an email to Dana (no member app here), and the receipt says she got it.
    assert any("You now lead Sisters in the City" in m["subject"] for m in c["db"].emails)
    assert "Dana Owens got the note" in out["result"]
    assert out["type"] == "set_group_lead" and out["label"] and out["nav"] == cgv.NAV_GROUPS


def test_naming_whoever_leads_already_changes_nothing(chief):
    out = run("set_group_lead", group=SISTERS, person="Gloria Hunt")
    assert "already leads" in out["result"] and not out.get("failed")
    assert chief["db"].emails == []


def test_a_co_leader_is_added_beside_the_lead(chief):
    c, w = chief, chief["w"]
    out = run("add_group_co_leader", group=SISTERS, person="Eve Hall")
    assert not out.get("failed"), out
    assert out["result"].startswith("Eve Hall is now a co-leader of Sisters in the City, beside Gloria Hunt.")
    assert (w["eve"], "leader", True) in _rows(c["db"], c["gid"])
    assert (w["gloria"], "leader", False) in _rows(c["db"], c["gid"])      # the lead is still the lead
    again = run("add_group_co_leader", group=SISTERS, person="Eve Hall")
    assert "already a co-leader" in again["result"]


def test_answers_to_is_only_someone_with_a_role_and_undo_puts_it_back(chief):
    c, w = chief, chief["w"]
    refused = run("set_group_answers_to", group=SISTERS, person="Calvin")
    assert refused["failed"] and "doesn't hold a role here" in refused["result"] and "Nothing changed" in refused["result"]
    out = run("set_group_answers_to", group=SISTERS, person="Marcus Taylor")
    assert not out.get("failed"), out
    assert out["result"].startswith("Sisters in the City now answers to Marcus Taylor")
    assert "Nobody was sent a note." in out["result"] and c["db"].emails == []
    assert _group(c)["answers_to_contact_id"] == w["marcus"]
    assert out["before"] is None
    # Undo: back to nobody named.
    inv = action_inverse.build_inverse("set_group_answers_to", {}, out)
    assert inv == {"type": "set_group_answers_to", "group_id": c["gid"], "clear": True}
    back = run("set_group_answers_to", **{k: v for k, v in inv.items() if k != "type"})
    assert not back.get("failed"), back
    assert _group(c)["answers_to_contact_id"] is None
    assert "Before, it answered to Marcus Taylor." in back["result"]
    # And from someone to someone else, undo names the first.
    run("set_group_answers_to", group=SISTERS, person="Marcus Taylor")
    _group(c)["answers_to_contact_id"] = w["marcus"]
    assert action_inverse.build_inverse("set_group_answers_to", {}, {"group_id": c["gid"], "before": w["marcus"]}) == \
        {"type": "set_group_answers_to", "group_id": c["gid"], "contact_id": w["marcus"]}


def test_nobody_clears_who_it_answers_to(chief):
    run("set_group_answers_to", group=SISTERS, person="Marcus Taylor")
    out = run("set_group_answers_to", group=SISTERS, person="nobody")
    assert "no longer answers to anyone by name" in out["result"]
    assert _group(chief)["answers_to_contact_id"] is None


def test_an_unknown_group_or_person_names_the_real_ones(chief):
    out = run("set_group_lead", group="Parking Ministry", person="Dana Owens")
    assert out["failed"] and SISTERS in out["result"]
    out = run("set_group_lead", group=SISTERS, person="Zebulon Quint")
    assert out["failed"] and "Nobody called" in out["result"]


# ─── Who may is the page's ───────────────────────────────────────────

def test_an_office_login_that_doesnt_look_after_groups_is_refused_and_nothing_changes(chief):
    c, w = chief, chief["w"]
    c["who"]["uid"] = w["laurette@"]
    out = run("set_group_lead", group=SISTERS, person="Dana Owens")
    assert out["failed"] and "names a group’s leader" in out["result"] and "Nothing changed" in out["result"]
    assert (w["gloria"], "leader", False) in _rows(c["db"], c["gid"])
    c["who"]["uid"] = w["mirela@"]                                         # she looks after groups
    assert not run("set_group_lead", group=SISTERS, person="Dana Owens").get("failed")


def test_the_groups_own_lead_adds_co_leaders_only(chief):
    c, w = chief, chief["w"]
    me = "51000000-0000-4000-8000-000000000001"
    c["db"].t["business_users"].append({"business_id": LC, "user_id": me, "role": "viewer", "status": "active",
                                        "contact_id": w["gloria"], "invited_email": "gloria@lovecity.org"})
    c["db"].t["group_members"].append({"group_id": c["gid"], "business_id": LC, "contact_id": w["eve"],
                                       "role": "member", "co_leader": False})
    c["who"]["uid"] = me
    assert not run("add_group_co_leader", group=SISTERS, person="Eve Hall").get("failed")
    for verb, person in (("set_group_lead", "Eve Hall"), ("set_group_answers_to", "Marcus Taylor")):
        out = run(verb, group=SISTERS, person=person)
        assert out["failed"] and "Nothing changed" in out["result"], verb
    seen = run("group_leaders", group=SISTERS)
    assert "You lead it, so you may add or take off co-leaders" in seen["result"]


# ─── The reads ───────────────────────────────────────────────────────

def test_one_groups_leaders_and_what_this_login_may_change(chief):
    run("set_group_answers_to", group=SISTERS, person="Marcus Taylor")
    out = run("group_leaders", group=SISTERS)
    assert out["result"].startswith("Sisters in the City (ministry):")
    assert "leader Gloria Hunt" in out["result"] and "answers to Marcus Taylor" in out["result"]
    assert "You may name its leader, its co-leaders and who it answers to." in out["result"]


def test_everyone_who_leads_is_leaders_and_roles_list_for_a_manager_and_up(chief):
    c, w = chief, chief["w"]
    run("set_group_answers_to", group=SISTERS, person="Marcus Taylor")
    out = run("everyone_who_leads")
    assert not out.get("failed"), out
    assert "people lead something" in out["result"] and "with no leader yet" in out["result"]
    assert "- Gloria Hunt: Sisters in the City (leader); answers to Marcus Taylor" in out["result"]
    groups = run("everyone_who_leads", kind="groups")["result"]
    assert "Sisters in the City (leader)" in groups
    c["who"]["uid"] = w["laurette@"]
    seat = next(s["role"] for s in c["db"].t["business_users"] if s["user_id"] == w["laurette@"])
    out = run("everyone_who_leads")
    if seat in ("viewer", "member"):
        assert out["failed"] and "managers" in out["result"]
    else:
        assert not out.get("failed")


# ─── Refused before anything ─────────────────────────────────────────

def test_nobody_signed_in_or_unattended_is_refused(chief):
    chief["who"]["uid"] = ""
    assert run("set_group_lead", group=SISTERS, person="Dana Owens")["failed"]
    chief["who"]["uid"] = _owner(chief["db"])[0]
    out = run("set_group_lead", group=SISTERS, person="Dana Owens", _unattended=True)
    assert out["failed"] and "only when someone at the church asks" in out["result"]
    assert (chief["w"]["gloria"], "leader", False) in _rows(chief["db"], chief["gid"])


def test_the_switch_owner_mode_and_the_pages_own(chief, monkeypatch):
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "off")
    assert cgv.NOT_ON.rstrip(".") in run("group_leaders", group=SISTERS)["result"]
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "owner")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: bid == LC)
    assert not run("group_leaders", group=SISTERS).get("failed")
    grace = run("group_leaders", biz=GRACE, group=SISTERS)
    assert grace["failed"] and cgv.NOT_ON.rstrip(".") in grace["result"]
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "on")
    monkeypatch.setenv("GROUP_LEADS", "off")
    assert cgv.PAGE_OFF.rstrip(".") in run("group_leaders", group=SISTERS)["result"]
    assert cgv.mode() == "on"
    monkeypatch.delenv("CHIEF_GROUP_LEADS")
    assert cgv.mode() == "on"                          # every church since 2026-12-07
    assert cgv.church_open(GRACE)


def test_a_tainted_turn_holds_the_write_but_not_the_read(chief):
    chief["taint"]["n"] = 1
    out = run("set_group_lead", group=SISTERS, person="Dana Owens")
    assert out["failed"] and out.get("needs_confirmation") and "say it once more" in out["label"]
    assert (chief["w"]["gloria"], "leader", False) in _rows(chief["db"], chief["gid"])
    assert not run("group_leaders", group=SISTERS).get("failed")


def test_the_block_shows_only_where_it_is_open(chief, monkeypatch):
    biz = next(b for b in chief["db"].t["businesses"] if b["id"] == LC)
    assert "GROUP LEADERS" in cgv.turn_line(biz, _owner(chief["db"])[0])
    assert '"type":"set_group_lead"' in cgv.BLOCK
    assert cgv.turn_line(biz, "") == ""
    assert cgv.turn_line(biz, "5f000000-0000-4000-8000-000000000009") == ""      # no seat here
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "off")
    assert cgv.turn_line(biz, _owner(chief["db"])[0]) == ""


# ─── The registry ────────────────────────────────────────────────────

def test_every_verb_is_chiefs_alone_and_a_note_is_class_c():
    for verb in cgv.VERBS:
        c = action_registry.REGISTRY[verb]
        assert c.get("chief_only") is True, verb
    for verb in cgv.READS:
        assert action_registry.effect(verb) == "read", verb
    assert action_registry.reversibility("set_group_lead") == "C"
    assert action_registry.reversibility("add_group_co_leader") == "C"
    assert action_registry.reversibility("set_group_answers_to") == "A"
    assert action_inverse.can_undo("set_group_answers_to")
    assert not action_inverse.can_undo("set_group_lead") and not action_inverse.can_undo("add_group_co_leader")


def test_plans_never_name_group_leaders_and_the_reads_are_tools():
    assert cgv.WRITES <= chief_missions._FORBIDDEN_VERBS
    names = {t["name"] for t in cgv.TOOLS}
    assert names == set(cgv.READS)
    import chief_of_staff
    assert set(cgv.VERBS) <= set(chief_of_staff.ACTION_HANDLERS)


def test_the_leaders_prompt_names_group_leaders_and_points_at_the_block():
    """Kevin's second call (2026-11-29): "What can you do with roles and leaders?" could only speak of roles and
    the leaders map. The leaders text names a group's one leader row, and changes it only through the block,
    which reaches a turn only where CHIEF_GROUP_LEADS lets Chief use it."""
    import inspect
    import chief_prompt
    src = inspect.getsource(chief_prompt._build_system_prompt)
    line = next(ln for ln in src.splitlines() if "A group's own leaders sit on its one leader row" in ln)
    for words in ("its lead", "co-leaders", "the one person the group answers to", "Everyone who leads",
                  "GROUP LEADERS block when it is in this turn", "without it, say where they're set"):
        assert words in line, words
    assert cgv.BLOCK.startswith("GROUP LEADERS"), "the block the line points at"
    # The M-9 review's M1: the shared line reaches every church, the verbs only Love City. "Name the group
    # leaders too" is said only where the verbs are on: in the block, the uncached tail.
    assert "name the group leaders too" not in line
    assert "name the group leaders too" in cgv.BLOCK


def test_the_verbs_are_open_only_where_both_switches_are_and_never_read(monkeypatch):
    """open_here is the answer check's question (chief_truth.actions_capability). It never reads: owner mode is
    the kept answer from the turn's own block, and nothing kept is a no."""
    import member_asks
    kept = {LC: True}
    monkeypatch.setattr(member_asks, "platform_church_kept", lambda bid: kept.get(bid))
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: pytest.fail("open_here must not read"))
    monkeypatch.setenv("GROUP_LEADS", "on")
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "on")
    assert cgv.open_here(LC) and cgv.open_here(GRACE)
    assert not cgv.open_here("") and not cgv.open_here(None)
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "owner")
    assert cgv.open_here(LC) and not cgv.open_here(GRACE)
    kept.clear()
    assert not cgv.open_here(LC), "not kept is a no, never a guess"
    kept[LC] = True
    monkeypatch.setenv("GROUP_LEADS", "off")
    assert not cgv.open_here(LC), "the page's own switch"
    monkeypatch.setenv("GROUP_LEADS", "on")
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "off")
    assert not cgv.open_here(LC)
    assert all(cgv.HANDLERS[v].open_here is cgv.open_here for v in cgv.VERBS)


def test_the_answer_check_backs_an_offer_only_where_the_verbs_are_on(monkeypatch):
    """M1: "I can name a group's leader" was backed at every church, because the answer check's list named every
    verb in ACTION_HANDLERS. Now a verb whose handler carries open_here is listed only where it says yes."""
    import chief_truth
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church_kept", lambda bid: True if bid == LC else None)
    monkeypatch.setenv("GROUP_LEADS", "on")
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "owner")
    draft = "I can name a group's leader or add a co-leader to the group, and they get a note."
    hs = {v: cgv.HANDLERS[v] for v in cgv.VERBS}
    here = chief_truth.actions_capability(draft, handlers=hs, business_id=LC)
    assert "set_group_lead" in here and "add_group_co_leader" in here
    assert chief_truth.actions_capability(draft, handlers=hs, business_id=GRACE) == ""
    assert chief_truth.actions_capability(draft, handlers=hs) == "", "no church named: can't tell is off"

    def broken(_bid):
        raise RuntimeError("no switch")

    async def plain(client, biz, action):
        return {}

    def gated(client, biz, action):
        return {}

    gated.open_here = broken
    both = {"set_group_lead": gated, "add_group_co_leader": plain}
    text = chief_truth.actions_capability(draft, handlers=both, business_id=LC)
    assert "add_group_co_leader" in text, "a verb with no switch is listed as before"
    assert "set_group_lead" not in text, "a switch that fails is off"
