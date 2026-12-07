"""feature_switches.json: every three-way switch is on one list (2026-12-02).

The audit (kai/reviews/love-city-only-switches.md) found 28 features Love City
only, some weeks after Kevin's yes, because nothing listed them. These checks
keep the list whole: a new switch can't ship without a row, a removed one
can't linger, and a switch on for every church never needs one that isn't.
"""
from datetime import date

import pytest

import feature_switches as fs


@pytest.fixture(scope="module")
def scanned():
    return fs.scan()


@pytest.fixture(scope="module")
def rows():
    return fs.registry()


def test_every_switch_in_the_code_is_on_the_list(scanned, rows):
    listed = {r["name"] for r in rows}
    missing = sorted(set(scanned) - listed)
    assert not missing, (
        f"{missing}: a three-way switch (off / owner / on) needs a row in feature_switches.json "
        "with its plain words, intent, the day it went to owner and Kevin's test")


def test_every_row_is_still_in_the_code(scanned, rows):
    stale = sorted(r["name"] for r in rows if r["name"] not in scanned)
    assert not stale, f"{stale}: no code reads these any more; remove their rows"


def test_each_row_names_the_modules_that_read_it(scanned, rows):
    for r in rows:
        want = sorted({h["module"] for h in scanned[r["name"]]})
        assert r["modules"] == want, f"{r['name']}: modules {r['modules']} != {want}"


def test_a_switch_read_in_several_files_has_one_default(scanned):
    split = {n: sorted({h["default"] for h in hits}) for n, hits in scanned.items()
             if len({h["default"] for h in hits}) > 1}
    assert not split, f"{split}: one switch, different defaults in different files"


def test_rows_are_whole(rows):
    names = [r["name"] for r in rows]
    assert len(names) == len(set(names)), "a switch is listed twice"
    for r in rows:
        assert r["words"].strip(), r["name"]
        assert r["intent"] in fs.INTENTS, f"{r['name']}: intent {r['intent']!r}"
        assert isinstance(r["needs"], list), r["name"]
        if r["owner_since"]:
            date.fromisoformat(r["owner_since"])


def test_a_limited_switch_says_since_when_and_what_to_try(scanned, rows):
    """A switch whose code default is owner (or preview) is waiting on Kevin:
    it says since when, so the Monday reminder can count, and what to try."""
    for r in rows:
        default = scanned[r["name"]][0]["default"]
        if default in fs.LIMITED:
            assert r["owner_since"], f"{r['name']} is {default} in the code: give it owner_since"
            assert r["test"].strip(), f"{r['name']} is {default} in the code: give it a test line"


def test_needs_name_real_switches(rows):
    names = {r["name"] for r in rows}
    for r in rows:
        for n in r["needs"]:
            assert n in names, f"{r['name']} needs {n}, which isn't a switch"
            assert n != r["name"]


def test_a_switch_on_for_every_church_never_needs_one_that_isnt(scanned, rows):
    """GUEST_PATH went on for every church while NEW_HERE, whose texts it
    sends, stayed Love City only (audit, 2026-12-01). By code default."""
    rank = {"off": 0, "preview": 1, "owner": 2, "on": 3}
    default = {n: hits[0]["default"] for n, hits in scanned.items()}
    for r in rows:
        for n in r["needs"]:
            assert rank[default[n]] >= rank[default[r["name"]]], (
                f"{r['name']} is {default[r['name']]} but needs {n}, which is {default[n]}")


# ─── The scanner itself ─────────────────────────────────────────────────

def test_scanner_reads_the_usual_pattern():
    src = '''
import os
def mode():
    m = (os.environ.get("THING") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"
'''
    hits = fs.scan_source(src, "thing.py")
    assert [(h["name"], h["default"], h["function"]) for h in hits] == [("THING", "owner", "mode")]


def test_scanner_reads_names_and_defaults_kept_in_constants():
    src = '''
import os
ENV = "LOOK"
MODES = ("off", "preview", "on")
DEFAULT = "preview"
def mode():
    m = (os.environ.get(ENV) or DEFAULT).strip().lower()
    return m if m in MODES else "off"
'''
    assert [(h["name"], h["default"]) for h in fs.scan_source(src)] == [("LOOK", "preview")]


def test_scanner_skips_a_kill_switch_in_a_module_that_says_owner_elsewhere():
    src = '''
import os
def enabled():
    return (os.environ.get("JOBS") or "on").strip().lower() != "off"
def who(row):
    return row.get("role") == "owner"
'''
    assert fs.scan_source(src) == []


def test_scanner_reads_the_two_argument_get_and_a_bom():
    src = '﻿import os\ndef mode():\n    return os.environ.get("X2", "on") if True else "owner"\n'
    assert [(h["name"], h["default"]) for h in fs.scan_source(src)] == [("X2", "on")]


# ─── What the page shows ────────────────────────────────────────────────

ROW = {"name": "FUNDS", "words": "Funds for the year", "intent": "every_church",
       "owner_since": "2026-11-20", "test": "Open Funds", "needs": [], "modules": ["funds.py"]}


def test_state_from_the_code_default():
    s = fs.state_of(ROW, env={}, defaults={"FUNDS": "owner"}, today=date(2026, 12, 2))
    assert (s["mode"], s["state"], s["source"], s["days_limited"]) == ("owner", "Love City only", "code", 12)


def test_a_railway_value_wins_and_says_so():
    s = fs.state_of(ROW, env={"FUNDS": " On "}, defaults={"FUNDS": "owner"}, today=date(2026, 12, 2))
    assert (s["mode"], s["source"], s["railway_value"], s["days_limited"]) == ("on", "railway", "on", None)


def test_an_unknown_value_reads_as_off():
    s = fs.state_of(ROW, env={"FUNDS": "maybe"}, defaults={"FUNDS": "on"})
    assert s["mode"] == "off"


def test_needs_warning_when_what_it_needs_is_narrower():
    a = dict(ROW, name="A", needs=["B"])
    b = dict(ROW, name="B")
    rows = [fs.state_of(a, env={}, defaults={"A": "on"}), fs.state_of(b, env={}, defaults={"B": "owner"})]
    assert fs.needs_warnings(rows) == {"A": ["B"]}


def test_waiting_is_every_church_limited_over_a_week():
    def row(name, intent, since, default):
        return fs.state_of(dict(ROW, name=name, intent=intent, owner_since=since),
                           env={}, defaults={name: default}, today=date(2026, 12, 7))
    rows = [row("OLD", "every_church", "2026-11-20", "owner"),
            row("NEW", "every_church", "2026-12-03", "owner"),
            row("KEEP", "owner_by_design", "2026-10-01", "owner"),
            row("DONE", "every_church", "2026-10-01", "on")]
    assert [r["name"] for r in fs.waiting(rows)] == ["OLD"]


def test_the_overview_puts_love_city_only_and_the_oldest_first():
    rows = fs.overview(env={}, today=date(2026, 12, 2))
    modes = [r["mode"] for r in rows]
    limited = [r for r in rows if r["mode"] == "owner"]
    assert modes.index("on") > max(i for i, m in enumerate(modes) if m == "owner")
    days = [r["days_limited"] or 0 for r in limited]
    assert days == sorted(days, reverse=True)
