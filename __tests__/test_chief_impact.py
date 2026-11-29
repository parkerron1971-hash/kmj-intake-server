"""Chief impact: every write route a signed-in login can call either has a
Chief verb or says why Chief should never do it (chief_impact.py, M-9 step 3).

A new route fails here until its PR teaches Chief (a verb, then the route
under "verbs" in chief_impact.json) or opts it out with a reason
("not_for_chief"). Today's gaps are seeded and only shrink: every gap is one
of the frozen seed's routes (chief_impact_seeded_gaps.txt). The last test
prints the gap report into the CI log for the chief desk."""
import hashlib
import json
import pathlib
import sys

import pytest
from fastapi import APIRouter, Depends, FastAPI

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import chief_impact as CI  # noqa: E402

# The gaps as seeded on 2026-11-28 (the cross-review's M5). A count alone let a PR delete one gap and add its
# own new route as a gap, so the seed's routes are frozen in chief_impact_seeded_gaps.txt and every gap must be
# one of them. When Chief learns a route, move it from gaps to verbs: nothing here changes. These two lines pin
# the frozen file itself, so it can't grow a route quietly. They never change.
SEEDED_GAPS = 672
SEEDED_SHA256 = "796bea7913419d757e14233bc781def8bc59929c7fbc5e3397c3e2da016eef8d"

# The exact skip_prefixes (the cross-review's M6). A prefix exempts a whole area from the check, so a new one
# (say "/church/") is a reviewed change to this test, never just a line in the JSON.
SKIP_PREFIXES = frozenset({
    "/agents/chief/", "/chief/", "/chief-proposals/", "/chief-suggestions/", "/ai/proxy", "/ai/whisper/", "/mcp/",
    "/connected-ai/", "/agent-coordination", "/telemetry/", "/push/", "/updates/seen", "/auth/", "/director/_diag/",
})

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
    got = CI.check(app, data, handlers=handlers, known=known, effect_of=effect, seeded=CI.seeded_gaps())
    assert not got["new"], "\n  ".join(["New write routes with no Chief verb and no reason:"] + got["new"]) + HOW_TO_FIX
    assert not got["twice"], f"In more than one list (pick one): {got['twice']}"
    assert not got["gone"], f"The app no longer has these; delete their lines from chief_impact.json: {got['gone']}"
    assert not got["bad_verb"], f"Mapped to a verb Chief doesn't have as a write: {got['bad_verb']}"
    assert not got["no_reason"], (f"not_for_chief needs a real reason (more than {CI.REASON_MIN_CHARS} characters, "
                                  f"three words, not 'later' or 'TBD'): {got['no_reason']}")
    assert not got["unseeded"], (
        "\n  ".join(["In gaps but not in the 2026-11-28 seed (a gap can be removed, never added or swapped):"]
                    + got["unseeded"]) + HOW_TO_FIX)


def test_the_gaps_only_shrink(data):
    gaps = CI._gap_keys(data)
    extra = sorted(set(gaps) - CI.seeded_gaps())
    assert not extra, (
        "\n  ".join(["chief_impact.json has gaps that weren't in the 2026-11-28 seed (gaps only shrink: a new "
                     "route gets a Chief verb or a not_for_chief reason, never a place in gaps):"] + extra)
        + HOW_TO_FIX)
    assert len(gaps) <= SEEDED_GAPS


def test_the_seed_is_frozen():
    text = CI.seeded_text()
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == SEEDED_SHA256, (
        "chief_impact_seeded_gaps.txt changed. It is the 2026-11-28 seed and never changes: to close a gap, "
        "move the route from gaps to verbs in chief_impact.json and leave this file alone.")
    assert len(CI.seeded_gaps()) == SEEDED_GAPS


def test_the_skip_prefixes_are_pinned(data):
    got = {p for p in data["skip_prefixes"] if not p.startswith("_")}
    assert got == SKIP_PREFIXES, (
        f"skip_prefixes changed (added {sorted(got - SKIP_PREFIXES)}, removed {sorted(SKIP_PREFIXES - got)}). A "
        "prefix exempts a whole area from the check: change SKIP_PREFIXES in this test in the same PR, for review.")


def test_the_file_is_tidy(data):
    for section in ("skip_prefixes", "verbs", "not_for_chief", "gaps"):
        assert isinstance(data.get(section), dict), section
    for prefix, why in data["skip_prefixes"].items():
        if not prefix.startswith("_"):
            assert prefix.startswith("/") and CI.real_reason(why), prefix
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


@pytest.mark.parametrize("why", [".", "x", "no", "skip", "n.a.", "TBD.", "later.", "", "   ", None, 7,
                                 "TBD - fix later, todo", "not for Chief yet.", "xxxxxxxxxxxxxxxxxxxx",
                                 "skip skip skip skip", "n/a (see above)."])
def test_a_lazy_reason_is_not_a_reason(why):
    """The cross-review's M4: each of these passed the old pattern, or would have."""
    assert not CI.real_reason(why)
    got = CI.check(_small_app(), _data(not_for_chief={"POST /church/groups/{group_id}/leads": why}))
    assert got["no_reason"] == ["POST /church/groups/{group_id}/leads"]


def test_every_reason_in_the_file_is_real(data):
    for section in ("skip_prefixes", "not_for_chief"):
        for k, why in data[section].items():
            if not k.startswith("_"):
                assert CI.real_reason(why), f"{section}: {k}"


def test_a_gap_cannot_be_swapped_for_a_new_route():
    """The cross-review's M5: delete one seeded gap, add a new route as a gap: the count holds, the check fails."""
    a = _small_app()
    seeded = {"POST /church/old-gap"}
    d = _data(gaps={"/church/groups": ["POST /church/groups/{group_id}/leads"]})
    assert CI.check(a, d, seeded=seeded)["unseeded"] == ["POST /church/groups/{group_id}/leads"]
    assert CI.check(a, d, seeded=seeded | {"POST /church/groups/{group_id}/leads"})["unseeded"] == []
    assert CI.check(a, d)["unseeded"] == []          # no seed given: not checked


def test_the_seed_file_reads_the_same_with_either_line_ending(tmp_path):
    lf = tmp_path / "lf.txt"
    crlf = tmp_path / "crlf.txt"
    lf.write_bytes(b"# a comment\nPOST /a\nPUT /b\n")
    crlf.write_bytes(b"# a comment\r\nPOST /a\r\nPUT /b\r\n")
    assert CI.seeded_text(lf) == CI.seeded_text(crlf)
    assert CI.seeded_gaps(lf) == {"POST /a", "PUT /b"}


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
