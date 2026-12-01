# __tests__/test_giving_people.py
#
# The giver type-ahead (giving_people.py, Kevin 2026-11-30: "type their name
# and matching names pop up as we type"). Made-up people only.
#
#   · only this church's people, every word in the name or email, any order
#   · a page at a time with has_more, alphabetical, limit clamped
#   · typed punctuation never changes the filter's shape
#   · household and email come back to tell two John Smiths apart
#   · a failed read is a 503, never "no one by that name"
#   · the route asks the gift ledger's doors first, and the keeper's wall

import re
import urllib.parse
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import giving_people
import giving_router

BIZ = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"


def _person(i, name, email="", biz=BIZ):
    return {"id": f"c{i:04d}", "name": name, "email": email, "business_id": biz}


PEOPLE = [
    _person(1, "John Smith", "john.smith@example.org"),
    _person(2, "John Smith", "jsmith77@example.org"),
    _person(3, "Joanna Smithers", ""),
    _person(4, "Mary O'Neil", "mary@example.org"),
    _person(5, "Ann Lee", "ann@example.org"),
    _person(6, "John Smith", "other-church@example.org", biz=OTHER),
]


class FakeSB:
    """Answers the three reads giving_people makes, applying the filters the
    way PostgREST would (business, every-word ilike, order, limit, offset)."""

    def __init__(self, people=None, fail=False, households_fail=False):
        self.people = PEOPLE if people is None else people
        self.fail = fail
        self.households_fail = households_fail
        self.paths = []
        self.links = [{"contact_id": "c0001", "household_id": "h1", "business_id": BIZ},
                      {"contact_id": "c0002", "household_id": "h2", "business_id": BIZ}]
        self.homes = [{"id": "h1", "name": "The Smith family", "business_id": BIZ},
                      {"id": "h2", "name": "The Smith household (Elm St)", "business_id": BIZ}]

    def sb_get_as_service(self, path, redact=False):
        self.paths.append(path)
        qs = urllib.parse.parse_qs(path.split("?", 1)[1])
        biz = qs["business_id"][0].removeprefix("eq.")
        if path.startswith("/contacts"):
            if self.fail:
                return None
            rows = [p for p in self.people if p["business_id"] == biz]
            if "id" in qs:
                ids = qs["id"][0].removeprefix("in.(").removesuffix(")").split(",")
                rows = [p for p in rows if p["id"] in ids]
            if "and" in qs:
                words = re.findall(r'name\.ilike\."\*(.+?)\*"', qs["and"][0])
                rows = [p for p in rows if all(
                    w.lower() in p["name"].lower() or w.lower() in p["email"].lower() for w in words)]
            rows.sort(key=lambda p: (p["name"], p["id"]))
            off, lim = int(qs.get("offset", ["0"])[0]), int(qs["limit"][0])
            return [{k: p[k] for k in ("id", "name", "email")} for p in rows[off:off + lim]]
        if self.households_fail:
            raise RuntimeError("households table missing")
        if path.startswith("/household_adults"):
            ids = qs["contact_id"][0].removeprefix("in.(").removesuffix(")").split(",")
            return [l for l in self.links if l["contact_id"] in ids and l["business_id"] == biz]
        if path.startswith("/households"):
            ids = qs["id"][0].removeprefix("in.(").removesuffix(")").split(",")
            return [h for h in self.homes if h["id"] in ids and h["business_id"] == biz]
        raise AssertionError(path)


@pytest.fixture
def sb(monkeypatch):
    fake = FakeSB()
    monkeypatch.setattr(giving_people, "sb_clients", fake)
    return fake


def names(out):
    return [p["name"] for p in out["people"]]


def test_every_word_matches_name_or_email_in_any_order(sb):
    assert names(giving_people.search(BIZ, "smith john")) == ["John Smith", "John Smith"]
    assert names(giving_people.search(BIZ, "jo smi")) == ["Joanna Smithers", "John Smith", "John Smith"]
    assert [p["id"] for p in giving_people.search(BIZ, "jsmith77")["people"]] == ["c0002"]
    assert names(giving_people.search(BIZ, "o'neil")) == ["Mary O'Neil"]
    assert giving_people.search(BIZ, "zzz")["people"] == []


def test_only_this_churchs_people(sb):
    out = giving_people.search(BIZ, "other-church")
    assert out["people"] == []
    assert all(f"business_id=eq.{BIZ}" in p for p in sb.paths)


def test_two_john_smiths_are_told_apart_by_email_and_household(sb):
    out = giving_people.search(BIZ, "john smith")
    assert [(p["email"], p["household"]) for p in out["people"]] == [
        ("john.smith@example.org", "The Smith family"),
        ("jsmith77@example.org", "The Smith household (Elm St)"),
    ]


def test_a_household_read_that_fails_leaves_it_blank(monkeypatch):
    fake = FakeSB(households_fail=True)
    monkeypatch.setattr(giving_people, "sb_clients", fake)
    out = giving_people.search(BIZ, "john")
    assert names(out) == ["John Smith", "John Smith"]
    assert all(p["household"] == "" for p in out["people"])


def test_a_page_at_a_time_with_has_more(monkeypatch):
    many = [_person(i, f"Giver {i:04d}") for i in range(3000)]
    fake = FakeSB(people=many)
    monkeypatch.setattr(giving_people, "sb_clients", fake)
    first = giving_people.search(BIZ, "giver", limit=20)
    assert len(first["people"]) == 20 and first["has_more"] is True
    assert first["people"][0]["name"] == "Giver 0000"
    nxt = giving_people.search(BIZ, "giver", limit=20, offset=20)
    assert nxt["people"][0]["name"] == "Giver 0020" and nxt["offset"] == 20
    last = giving_people.search(BIZ, "giver 2999")
    assert names(last) == ["Giver 2999"] and last["has_more"] is False
    # One contacts read per page: the database pages, never the server.
    assert "limit=21" in fake.paths[0] and "offset=0" in fake.paths[0]


@pytest.mark.parametrize("limit,want", [(500, 51), (0, 2), ("x", 21), (-3, 2)])
def test_the_page_size_is_clamped(sb, limit, want):
    giving_people.search(BIZ, "", limit=limit)
    assert f"limit={want}" in sb.paths[0]


def test_empty_search_is_the_first_names_alphabetically(sb):
    out = giving_people.search(BIZ, "   ")
    assert names(out)[0] == "Ann Lee" and "&and=" not in sb.paths[0]


@pytest.mark.parametrize("typed", ['john,smith', 'jo(hn)', 'jo"hn', 'jo*hn', 'jo%hn', 'jo_hn', 'jo\\hn'])
def test_typed_punctuation_never_changes_the_filter(sb, typed):
    giving_people.search(BIZ, typed)
    clause = urllib.parse.parse_qs(sb.paths[0].split("?", 1)[1]).get("and", [""])[0]
    inner = re.findall(r'"\*(.+?)\*"', clause)
    assert all(re.fullmatch(r"[\w'.@+\-]+", w) and "_" not in w for w in inner), clause


def test_words_are_capped():
    assert giving_people.words_of("a b c d e f") == ["a", "b", "c", "d"]
    assert giving_people.words_of("x" * 200) == ["x" * giving_people.MAX_QUERY]


def test_a_failed_read_is_never_no_one(monkeypatch):
    monkeypatch.setattr(giving_people, "sb_clients", FakeSB(fail=True))
    with pytest.raises(HTTPException) as e:
        giving_people.search(BIZ, "john")
    assert e.value.status_code == 503


def test_the_route_asks_the_ledger_doors_then_the_keeper(monkeypatch, sb):
    import giving_records
    asked = []
    monkeypatch.setattr(giving_records, "require_finance",
                        lambda b, u, need="see": asked.append(("finance", b, need)) or "owner")
    monkeypatch.setattr(giving_router.church_keys, "wall",
                        lambda b, u, key: asked.append(("wall", b, key)))
    user = SimpleNamespace(user_id="u1", email="treasurer@example.org")
    out = giving_router.giving_people_search(BIZ, q="lee", limit=20, offset=0, user=user)
    assert names(out) == ["Ann Lee"]
    assert asked == [("finance", BIZ, "see"), ("wall", BIZ, "giving_money")]


def test_the_route_refuses_before_reading(monkeypatch):
    import giving_records

    def refuse(b, u, need="see"):
        raise HTTPException(403, "Giving is for the owner, an admin or the accountant.")
    monkeypatch.setattr(giving_records, "require_finance", refuse)

    class Exploding:
        def sb_get_as_service(self, *a, **k):
            raise AssertionError("read before the door")
    monkeypatch.setattr(giving_people, "sb_clients", Exploding())
    with pytest.raises(HTTPException) as e:
        giving_router.giving_people_search(BIZ, q="ann", user=SimpleNamespace(user_id="u2"))
    assert e.value.status_code == 403


U1 = "aaaaaaaa-0000-4000-8000-000000000001"
U2 = "aaaaaaaa-0000-4000-8000-000000000002"
U3 = "aaaaaaaa-0000-4000-8000-000000000003"


def test_ids_name_the_people_already_chosen_only_this_churchs(monkeypatch):
    fake = FakeSB(people=[_person(0, "John Smith", "js@example.org") | {"id": U1},
                          _person(0, "Ann Lee") | {"id": U2},
                          _person(0, "Not Ours", biz=OTHER) | {"id": U3}])
    fake.links = [{"contact_id": U1, "household_id": "h1", "business_id": BIZ}]
    monkeypatch.setattr(giving_people, "sb_clients", fake)
    out = giving_people.lookup(BIZ, f"{U1},{U3}, not-a-uuid ,{U1}")
    assert [(p["id"], p["name"], p["household"]) for p in out["people"]] == [(U1, "John Smith", "The Smith family")]
    # Only well-formed ids reach the filter.
    assert "not-a-uuid" not in fake.paths[0] and f"business_id=eq.{BIZ}" in fake.paths[0]


def test_ids_with_nothing_valid_read_nothing(monkeypatch):
    fake = FakeSB()
    monkeypatch.setattr(giving_people, "sb_clients", fake)
    assert giving_people.lookup(BIZ, "x,(y),*")["people"] == [] and fake.paths == []


def test_a_failed_lookup_is_a_503(monkeypatch):
    monkeypatch.setattr(giving_people, "sb_clients", FakeSB(fail=True))
    with pytest.raises(HTTPException) as e:
        giving_people.lookup(BIZ, U1)
    assert e.value.status_code == 503


def test_the_route_looks_up_ids_behind_the_same_doors(monkeypatch):
    import giving_records
    asked = []
    monkeypatch.setattr(giving_records, "require_finance", lambda b, u, need="see": asked.append("finance") or "owner")
    monkeypatch.setattr(giving_router.church_keys, "wall", lambda b, u, key: asked.append("wall"))
    fake = FakeSB(people=[_person(0, "Ann Lee") | {"id": U2}])
    monkeypatch.setattr(giving_people, "sb_clients", fake)
    out = giving_router.giving_people_search(BIZ, ids=U2, user=SimpleNamespace(user_id="u1"))
    assert [p["name"] for p in out["people"]] == ["Ann Lee"] and asked == ["finance", "wall"]
