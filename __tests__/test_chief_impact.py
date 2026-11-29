"""Chief impact: every write route a signed-in login can call either has a
Chief verb or says why Chief should never do it (chief_impact.py, M-9 step 3).

A new route fails here until its PR teaches Chief (a verb, then the route
under "verbs" in chief_impact.json) or opts it out with a reason
("not_for_chief"). Today's gaps are seeded and only shrink. The last test
prints the gap report into the CI log for the chief desk."""
import json
import pathlib
import sys

import pytest
from fastapi import APIRouter, Depends, FastAPI

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import chief_impact as CI  # noqa: E402

# Today's gaps (2026-11-28). This number only goes down: when Chief learns a
# route, move it from gaps to verbs and lower this. A new route never goes in gaps.
SEEDED_GAPS = 672

HOW_TO_FIX = (
    "\n\nEach of these is new, and Chief can't do it. In the same PR, either:\n"
    "  - teach Chief: a verb in chief_of_staff.ACTION_HANDLERS and action_registry, then put the route\n"
    "    under \"verbs\" in chief_impact.json (\"POST /church/x\": \"the_verb\"), or\n"
    "  - put it under \"not_for_chief\" with the reason Chief should never do it.\n"
    "Never under \"gaps\". The rule: CLAUDE.md, \"Chief impact\"."
)


@pytest.fixture(scope="module")
def app():
    import warnings
    warnings.filterwarnings("ignore")
    import kmj_intake_automation
    return kmj_intake_automation.app


@pytest.fixture(scope="module")
def data():
    return CI.load()


@pytest.fixture(scope="module")
def verbs():
    import action_registry
    import chief_of_staff
    return set(chief_of_staff.ACTION_HANDLERS), action_registry.known_verbs(), action_registry.effect


# ─── The real app ─────────────────────────────────────────────────────────

def test_every_write_route_a_login_can_call_is_placed(app, data, verbs):
    handlers, known, effect = verbs
    got = CI.check(app, data, handlers=handlers, known=known, effect_of=effect)
    assert not got["new"], "\n  ".join(["New write routes with no Chief verb and no reason:"] + got["new"]) + HOW_TO_FIX
    assert not got["twice"], f"In more than one list (pick one): {got['twice']}"
    assert not got["gone"], f"The app no longer has these; delete their lines from chief_impact.json: {got['gone']}"
    assert not got["bad_verb"], f"Mapped to a verb Chief doesn't have as a write: {got['bad_verb']}"
    assert not got["no_reason"], f"not_for_chief needs a real reason ('later' isn't one): {got['no_reason']}"


def test_the_gaps_only_shrink(data):
    n = len(CI._gap_keys(data))
    assert n <= SEEDED_GAPS, (
        f"chief_impact.json has {n} gaps; it was seeded with {SEEDED_GAPS} and only shrinks. A new route gets a "
        "Chief verb or a not_for_chief reason, never a place in gaps." + HOW_TO_FIX)


def test_the_file_is_tidy(data):
    for section in ("skip_prefixes", "verbs", "not_for_chief", "gaps"):
        assert isinstance(data.get(section), dict), section
    for prefix, why in data["skip_prefixes"].items():
        if not prefix.startswith("_"):
            assert prefix.startswith("/") and isinstance(why, str) and len(why) > 15, prefix
    for area, keys in data["gaps"].items():
        if not area.startswith("_"):
            assert keys == sorted(keys) and all(CI.area_of(k.split(" ", 1)[1]) == area for k in keys), area


def test_step_four_is_named_first(app, data):
    """KAI's step 4 (verbs for M-8 group leaders and M-7 Sunday hub roles) reads its routes off the report."""
    text = CI.report(app, data)
    assert "PUT /church/groups/{group_id}/leads" in text and "PUT /worship/team-areas" in text
    assert text.index("NEXT:") < text.index("/worship  (")


# ─── The check itself, on a small app ─────────────────────────────────────

def _small_app():
    from auth_supabase import require_user
    from lead_admin import require_owner
    r = APIRouter()

    @r.post("/church/groups/{group_id}/leads")
    def leads(group_id: str, user=Depends(require_user)):
        return {}

    @r.put("/church/known")
    def known_route(user=Depends(require_user)):
        return {}

    @r.post("/platform/thing")
    def owner_only(user=Depends(require_owner)):
        return {}

    @r.post("/webhooks/stripe")
    def webhook():
        return {}

    @r.post("/agents/chief/chat")
    def chat(user=Depends(require_user)):
        return {}

    @r.get("/church/read")
    def read(user=Depends(require_user)):
        return {}

    a = FastAPI()
    a.include_router(r)
    return a


def _data(**kw):
    base = {"skip_prefixes": {"/agents/chief/": "Chief's own endpoints: the turn itself"},
            "verbs": {"PUT /church/known": "give_assignment"}, "not_for_chief": {}, "gaps": {}}
    base.update(kw)
    return base


def test_which_routes_count():
    keys = [r["key"] for r in CI.in_scope(_small_app(), _data())]
    # A login's writes only: not the platform owner's, not a webhook, not Chief's own, not a read.
    assert keys == ["POST /church/groups/{group_id}/leads", "PUT /church/known"]


def test_a_new_route_fails_until_it_has_a_verb_or_a_reason():
    a = _small_app()
    effect = {"give_assignment": "write", "church_people": "read"}.get
    got = CI.check(a, _data(), handlers={"give_assignment", "church_people"},
                   known={"give_assignment", "church_people"}, effect_of=effect)
    assert got["new"] == ["POST /church/groups/{group_id}/leads"]
    ok = CI.check(a, _data(not_for_chief={"POST /church/groups/{group_id}/leads": "the owner's own call, never Chief's"}),
                  handlers={"give_assignment"}, known={"give_assignment"}, effect_of=effect)
    assert not any(ok.values())
    lazy = CI.check(a, _data(not_for_chief={"POST /church/groups/{group_id}/leads": "later"}))
    assert lazy["no_reason"] == ["POST /church/groups/{group_id}/leads"]


def test_a_mapped_verb_must_be_a_write_chief_has():
    a = _small_app()
    d = _data(gaps={"/church/groups": ["POST /church/groups/{group_id}/leads"]})
    assert CI.check(a, d, handlers={"give_assignment"}, known={"give_assignment"},
                    effect_of={"give_assignment": "write"}.get)["bad_verb"] == []
    assert CI.check(a, d, handlers=set(), known={"give_assignment"})["bad_verb"]          # Chief hasn't it
    assert CI.check(a, d, handlers={"give_assignment"}, known=set())["bad_verb"]          # unclassified
    read = CI.check(a, _data(verbs={"PUT /church/known": "church_people"}, gaps=d["gaps"]),
                    handlers={"church_people"}, known={"church_people"}, effect_of={"church_people": "read"}.get)
    assert read["bad_verb"], "a read (or a navigate) doesn't do what a write route does"


def test_twice_and_gone():
    a = _small_app()
    d = _data(not_for_chief={"PUT /church/known": "the owner's own call, never Chief's",
                             "POST /church/old": "the owner's own call, never Chief's"},
              gaps={"/church/groups": ["POST /church/groups/{group_id}/leads"]})
    got = CI.check(a, d)
    assert got["twice"] == ["PUT /church/known"] and got["gone"] == ["POST /church/old"]


# ─── The report, in the CI log ────────────────────────────────────────────

def test_print_the_gap_report(app, data, capsys):
    text = CI.report(app, data)
    assert text.startswith("CHIEF IMPACT:")
    # Into the CI log even when everything passes (pytest keeps a passing test's prints otherwise).
    with capsys.disabled():
        print("\n" + text + "(every route: python scripts/chief_impact_tool.py report --full)\n", flush=True)
