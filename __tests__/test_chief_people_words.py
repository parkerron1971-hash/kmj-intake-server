"""M-15 (2026-12-01): the shared manual is every church's, so its people are made up, and the
places Chief reads about people say one thing.

Kevin: Chief must know each church's people, roles and responsibilities, at EVERY church. The audit
found one church's real names, an admin's email and "the Executive Pastor" in the manual every
business gets, and eight places where two instructions disagreed about people. These pin the fixes.
"""
from __future__ import annotations

import inspect
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import chief_of_staff  # noqa: E402,F401  (chief_prompt imports through it)
import chief_areas  # noqa: E402
import chief_office  # noqa: E402
import chief_prompt  # noqa: E402
import church_duties  # noqa: E402
import church_room_lookups as crl  # noqa: E402

# Every person the shared manual may name in an example: made up, and the same few throughout.
# A new example uses one of these, so no real person's name ever reaches every business's Chief.
MADE_UP = frozenset({
    "Alma", "Alma Price", "Dana", "Dana Reed", "Lena Brooks", "Pastor Andre Mills", "Ruth Okafor", "Sam Ortiz",
    "Tom Reyes", "Maria Lopez",
    "Marcus",                  # the business manual's one example client, by first name only
})
NOT_PEOPLE = frozenset({"first_visit", "regulars", "me"})

_NAMED = re.compile(r'"who":"([^"<]+)"|\bwho="([^"<]+)"|"to":\["([^"\]]+)"\]|"to":"(Pastor [^"]+)"')


def _manual() -> str:
    return inspect.getsource(chief_prompt)


def test_every_person_the_shared_manual_names_is_made_up():
    named = {next(g for g in m.groups() if g) for m in _NAMED.finditer(_manual())}
    strangers = sorted(n for n in named if n not in MADE_UP | NOT_PEOPLE and not n.startswith("the "))
    assert not strangers, f"use one of MADE_UP in the shared manual, not {strangers}"


# Any person-shaped name in the text every church's Chief reads: a titled name ("Deacon Ortiz"), a person field's value
# ("to", "who", "contact_name", a list of people), "X's now", "Hey X!". The M-15 review's M4 found a real admin's
# full name in a "to" that _NAMED only caught after "Pastor". Each word of the name must come from MADE_UP.
TITLES = r"(?:Pastor|Minister|Deacon|Deaconess|Elder|Sister|Brother|Bishop|Mother|Evangelist|Apostle|Prophet)"
_WORD = r"[A-Z][a-z]+(?:[ -][A-Z][a-z'-]+)*"
_PERSON_SHAPED = (
    re.compile(r'"(?:to|who|person|contact_name|leader|overseer|holder|by)":"(' + TITLES + "? ?" + _WORD + r')"'),
    re.compile(r'\[\{\{?"name":"(' + _WORD + r')"'),
    re.compile(r"\b(" + TITLES + " " + _WORD + ")"),
    re.compile(r"\b([A-Z][a-z]+)'s now\b"),
    re.compile(r"\bHey ([A-Z][a-z]+)!"),
)
_PARTS = frozenset(w for n in MADE_UP for w in n.split()) - {"Pastor"}


def _shared_texts():
    import glob
    import chief_lean_brief
    import church_playbooks
    root = os.path.join(os.path.dirname(__file__), "..")
    out = {"the manual (_build_system_prompt)": inspect.getsource(chief_prompt._build_system_prompt),
           "the lean brief": inspect.getsource(chief_lean_brief), "the playbooks": inspect.getsource(church_playbooks)}
    for p in glob.glob(os.path.join(root, "guidebook", "church", "*.md")) + glob.glob(
            os.path.join(root, "church_skills", "*.md")):
        out[os.path.relpath(p, root)] = open(p, encoding="utf-8").read()
    return out


def test_every_person_shaped_name_in_the_shared_text_is_made_up():
    for where, text in _shared_texts().items():
        found = {m.group(1) for pat in _PERSON_SHAPED for m in pat.finditer(text)}
        strangers = sorted(n for n in found
                           if any(w not in _PARTS for w in re.sub("^" + TITLES + " ?", "", n).replace("-", " ").split()))
        assert not strangers, f"{where}: use a name made from MADE_UP, not {strangers}"


def test_the_person_shaped_guard_sees_the_shapes_it_missed():
    seen = lambda s: {m.group(1) for pat in _PERSON_SHAPED for m in pat.finditer(s)}  # noqa: E731
    assert seen('"duty_move":{"duty":"kids","to":"Jane Doe-Smith"}') == {"Jane Doe-Smith"}
    assert seen('"said":"Kids check-in is Jane\'s now"') == {"Jane"}
    assert seen('send it to Minister Kay') == {"Minister Kay"}
    assert seen('"gifts":[{{"name":"Jo Bloggs","amount":5}}]') == {"Jo Bloggs"}
    assert seen('"message":"Hey Jo! See you"') == {"Jo"}


def test_the_shared_manual_assumes_no_executive_pastor_and_no_real_address():
    src = _manual()
    assert "Executive Pastor" not in src, "not every church has one: say whoever is over the office's lanes"
    for addr in re.findall(r"\b[\w.]+@[\w-]+\.[\w.]+", src):
        assert addr.split("@", 1)[1] in ("yourchurch.org", "example.com", "acme.com"), addr


def test_the_starting_duties_are_in_every_churchs_words():
    words = " ".join(d["label"] + " " + d["does"] for d in church_duties.CATALOG.values())
    for one_church in ("Love Works", "City Serve", "Leaderschool", "Next Step,", "Teen Bible Study", "worship pastor"):
        assert one_church not in words, one_church
    assert church_duties.PSEUDO_LANES[church_duties.EXEC]["label"] == "Over the office"
    # Team leaders are the group's own leader row (M-8): the serving duty no longer claims them too.
    assert "leader named on the team itself" in church_duties.CATALOG["serve_teams"]["does"]


def test_a_member_seat_is_not_called_an_office_login():
    biz = {"name": "Grace Grove Fellowship"}
    member = chief_areas.talking_with({"role": "member", "name": "Dana Reed", "first_name": "Dana"}, biz)
    office = chief_areas.talking_with({"role": "manager", "name": "Sam Ortiz", "first_name": "Sam"}, biz)
    nameless = chief_areas.talking_with({"role": "member", "name": ""}, biz)
    assert ", a Member login on " in member and "office login" not in member
    assert ", an office login on " in office
    assert "someone with a Member login on " in nameless


def test_the_manual_promises_the_office_block_only_where_it_is_carried():
    assert "THE OFFICE, when your instructions carry it (the owner and office logins; a Member login has none)" \
        in _manual()


def test_off_the_job_switches_the_office_rule_names_a_read_instead_of_i_dont_know():
    off = chief_office._rule(False, [])
    assert "say you don't know" not in off
    assert "church_people section=leaders" in off and "The job lookups aren't open at this church yet" in off
    assert "whose_job" not in off                      # a closed verb isn't named where it's closed
    on = chief_office._rule(True, [])
    assert "→ whose_job" in on and "→ job_of" in on
    # The manual defers to the church's own rule where it says those reads are closed.
    assert "Where THE OFFICE's own rule says the job lookups aren't open at a church" in _manual()


def test_the_people_rooms_name_the_reads_that_came_with_m7_and_m8():
    assert "shepherding" not in crl.NO_LOOKUP.get("operate:shepherding", "")
    assert crl.LOOKUPS["operate:shepherding"] == ("church_people",)
    assert "this_sunday" in crl.LOOKUPS["operate:sunday-home"]
    assert "group_leaders" in crl.LOOKUPS["operate:groups"]
    assert crl.LOOKUPS["operate:leaders"][0] == "everyone_who_leads"
