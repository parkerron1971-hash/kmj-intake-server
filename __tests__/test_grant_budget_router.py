"""A grant's budget lines through the server (grant_budget_router.py, M-23 step 3).

Who reads and who writes, as the database's own rules let them today: the owner; any active seat reads; a
Member, Manager or Admin seat writes; and at a church or a nonprofit the money wall first (the real
church_money_gate, not a stand-in), so a Manager there with no money standing is told in words, never shown an
empty budget. Every read and write is pinned to the business and to a grant of that business.

The store answers the module's real PostgREST paths (filters parsed, not matched). Made-up ids only."""
from __future__ import annotations

from types import SimpleNamespace
from urllib.parse import unquote

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import grant_budget_router as gb

CHURCH, SHOP, OTHER = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222", \
    "33333333-3333-4333-8333-333333333333"
OWNER, ADMIN, MANAGER, MEMBER, VIEWER, ACCOUNTANT, STRANGER, BARBER, SHOP_HAND, SHOP_VIEWER = (
    f"00000000-0000-4000-8000-{n:012d}" for n in range(1, 11))
GRANT, SHOP_JOB, ELSEWHERE = "aaaaaaaa-0000-4000-8000-000000000001", "aaaaaaaa-0000-4000-8000-000000000002", \
    "aaaaaaaa-0000-4000-8000-000000000003"


class Store:
    def __init__(self):
        self.tables = {
            "businesses": [{"id": CHURCH, "owner_id": OWNER, "type": "church"},
                           {"id": SHOP, "owner_id": BARBER, "type": "barber"},
                           {"id": OTHER, "owner_id": STRANGER, "type": "church"}],
            "business_users": [
                {"business_id": CHURCH, "user_id": ADMIN, "role": "admin", "status": "active"},
                {"business_id": CHURCH, "user_id": MANAGER, "role": "manager", "status": "active"},
                {"business_id": CHURCH, "user_id": MEMBER, "role": "member", "status": "active"},
                {"business_id": CHURCH, "user_id": VIEWER, "role": "viewer", "status": "active"},
                {"business_id": SHOP, "user_id": SHOP_HAND, "role": "member", "status": "active"},
                {"business_id": SHOP, "user_id": SHOP_VIEWER, "role": "viewer", "status": "active"}],
            "business_collaborators": [{"business_id": CHURCH, "user_id": ACCOUNTANT, "role": "accountant",
                                        "status": "active"}],
            "module_entries": [{"id": GRANT, "business_id": CHURCH}, {"id": SHOP_JOB, "business_id": SHOP},
                               {"id": ELSEWHERE, "business_id": OTHER}],
            "grant_budget_lines": [
                {"id": "line-2", "business_id": CHURCH, "module_entry_id": GRANT, "category": "Travel",
                 "description": None, "budgeted": 500, "actual": 120, "sort_order": 1, "created_at": "2"},
                {"id": "line-1", "business_id": CHURCH, "module_entry_id": GRANT, "category": "Personnel",
                 "description": "Director", "budgeted": 9000, "actual": 4000, "sort_order": 0, "created_at": "1"},
                {"id": "line-s", "business_id": SHOP, "module_entry_id": SHOP_JOB, "category": "Supplies",
                 "description": None, "budgeted": 50, "actual": 0, "sort_order": 0, "created_at": "1"},
                {"id": "line-x", "business_id": OTHER, "module_entry_id": ELSEWHERE, "category": "Rent",
                 "description": None, "budgeted": 1, "actual": 1, "sort_order": 0, "created_at": "1"}],
        }
        self.writes, self.fail, self.n = [], set(), 0

    @staticmethod
    def _split(path):
        table, _, query = path.lstrip("/").partition("?")
        filters, order = [], None
        for part in query.split("&") if query else []:
            key, _, val = part.partition("=")
            if key == "order":
                order = val
            if key in ("select", "order", "limit"):
                continue
            op, _, arg = val.partition(".")
            filters.append((key, op, unquote(arg)))
        return table, filters, order

    @staticmethod
    def _keeps(row, filters):
        for key, op, arg in filters:
            v = row.get(key)
            if op == "eq" and str(v) != arg:
                return False
            if op == "in" and str(v) not in arg.strip("()").split(","):
                return False
            if op == "is" and arg == "null" and v is not None:
                return False
        return True

    def get(self, path, redact=False):
        table, f, order = self._split(path)
        if ("get", table) in self.fail:
            return None
        rows = [dict(r) for r in self.tables.get(table, []) if self._keeps(r, f)]
        if order:
            for key in reversed(order.split(",")):
                name = key.split(".")[0]
                rows.sort(key=lambda r: str(r.get(name)))
        return rows

    def post(self, path, body, prefer=None, redact=False):
        table = path.lstrip("/")
        if ("post", table) in self.fail:
            return None
        self.n += 1
        row = {"id": f"new-{self.n}", "created_at": "9", **body}
        self.tables[table].append(row)
        self.writes.append(("post", table, body))
        return [dict(row)]

    def patch(self, path, body, redact=False):
        table, f, _ = self._split(path)
        if ("patch", table) in self.fail:
            return None
        hit = [r for r in self.tables[table] if self._keeps(r, f)]
        for r in hit:
            r.update(body)
        self.writes.append(("patch", table, body))
        return [dict(r) for r in hit]

    def delete(self, path):
        table, f, _ = self._split(path)
        if ("delete", table) in self.fail:
            return False
        self.tables[table] = [r for r in self.tables[table] if not self._keeps(r, f)]
        self.writes.append(("delete", table, path))
        return True


@pytest.fixture()
def db(monkeypatch):
    import sb_clients
    s = Store()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", s.get)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", s.post)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", s.patch)
    monkeypatch.setattr(sb_clients, "sb_delete_as_service", s.delete)
    monkeypatch.delenv("CHURCH_MONEY_TICKS", raising=False)
    return s


def who(uid):
    return SimpleNamespace(id=uid, email=None)


def refused(fn, *a, **k):
    with pytest.raises(HTTPException) as e:
        fn(*a, **k)
    return e.value.status_code, e.value.detail


def test_owner_and_admin_read_a_church_grants_budget_in_form_order(db):
    for uid in (OWNER, ADMIN):
        got = gb.read_budget(CHURCH, GRANT, user=who(uid))["lines"]
        assert [r["id"] for r in got] == ["line-1", "line-2"]
        assert set(got[0]) == {"id", "category", "description", "budgeted", "actual", "sort_order"}


def test_a_church_login_without_money_is_told_in_words_not_shown_an_empty_budget(db):
    for uid in (MANAGER, MEMBER, VIEWER):
        status, detail = refused(gb.read_budget, CHURCH, GRANT, user=who(uid))
        assert status == 403 and "owner" in detail.lower(), (uid, detail)
        for fn, args in ((gb.add_line, (CHURCH, GRANT, gb.NewLine(category="Fringe"))),
                         (gb.change_line, (CHURCH, "line-1", gb.LineChange(actual=1))),
                         (gb.delete_line, (CHURCH, "line-1"))):
            assert refused(fn, *args, user=who(uid))[0] == 403
    assert db.writes == []


def test_the_accountant_holds_no_seat_so_the_door_stays_as_the_database_had_it(db):
    # The database's rules never let the accountant read these rows; moving them to the server doesn't either.
    assert refused(gb.read_budget, CHURCH, GRANT, user=who(ACCOUNTANT))[0] == 403


def test_a_stranger_reads_and_writes_nothing(db):
    for uid in (STRANGER, BARBER):
        assert refused(gb.read_budget, CHURCH, GRANT, user=who(uid))[0] == 403
        assert refused(gb.add_line, CHURCH, GRANT, gb.NewLine(category="x"), user=who(uid))[0] == 403
    assert db.writes == []


def test_outside_a_church_the_seat_ladder_decides_as_before(db):
    assert [r["id"] for r in gb.read_budget(SHOP, SHOP_JOB, user=who(SHOP_VIEWER))["lines"]] == ["line-s"]
    assert refused(gb.add_line, SHOP, SHOP_JOB, gb.NewLine(category="x"), user=who(SHOP_VIEWER))[0] == 403
    made = gb.add_line(SHOP, SHOP_JOB, gb.NewLine(category=" Tools ", budgeted=12.345), user=who(SHOP_HAND))["line"]
    assert made["category"] == "Tools" and made["budgeted"] == 12.35
    assert gb.change_line(SHOP, made["id"], gb.LineChange(actual=3), user=who(SHOP_HAND))["line"]["actual"] == 3
    assert gb.delete_line(SHOP, made["id"], user=who(BARBER)) == {"deleted": True, "id": made["id"]}


def test_a_new_line_is_pinned_to_the_business_and_its_own_grant(db):
    made = gb.add_line(CHURCH, GRANT, gb.NewLine(category="Fringe", description="  ", budgeted=10, sort_order=2),
                       user=who(ADMIN))["line"]
    _, table, body = db.writes[-1]
    assert table == "grant_budget_lines"
    assert body == {"business_id": CHURCH, "module_entry_id": GRANT, "category": "Fringe", "description": None,
                    "budgeted": 10, "actual": 0, "sort_order": 2, "created_by": ADMIN}
    assert made["category"] == "Fringe"
    # Another business's grant, named on this church's door: not found, nothing written.
    n = len(db.writes)
    assert refused(gb.add_line, CHURCH, ELSEWHERE, gb.NewLine(category="x"), user=who(OWNER)) == (404,
                                                                                                    "grant not found")
    assert refused(gb.read_budget, CHURCH, ELSEWHERE, user=who(OWNER))[0] == 404
    assert len(db.writes) == n


def test_a_change_sends_only_what_changed_and_never_reaches_another_business(db):
    got = gb.change_line(CHURCH, "line-1", gb.LineChange(actual=4500.5), user=who(OWNER))["line"]
    assert got["actual"] == 4500.5 and got["category"] == "Personnel"
    assert db.writes[-1][2] == {"actual": 4500.5}
    # Nothing sent, nothing written.
    n = len(db.writes)
    assert gb.change_line(CHURCH, "line-1", gb.LineChange(), user=who(OWNER))["line"]["id"] == "line-1"
    assert len(db.writes) == n
    # A line of another business, named on this church's door.
    assert refused(gb.change_line, CHURCH, "line-x", gb.LineChange(actual=0), user=who(OWNER)) == (
        404, "budget line not found")
    assert refused(gb.delete_line, CHURCH, "line-x", user=who(OWNER))[0] == 404
    assert [r for r in db.tables["grant_budget_lines"] if r["id"] == "line-x"][0]["actual"] == 1


def test_delete_takes_one_line(db):
    assert gb.delete_line(CHURCH, "line-2", user=who(ADMIN)) == {"deleted": True, "id": "line-2"}
    assert [r["id"] for r in gb.read_budget(CHURCH, GRANT, user=who(OWNER))["lines"]] == ["line-1"]


def test_a_failed_read_or_write_says_so_never_an_empty_budget(db):
    db.fail.add(("get", "grant_budget_lines"))
    assert refused(gb.read_budget, CHURCH, GRANT, user=who(OWNER)) == (503, gb.READ_503)
    db.fail.clear()
    db.fail.add(("post", "grant_budget_lines"))
    assert refused(gb.add_line, CHURCH, GRANT, gb.NewLine(category="x"), user=who(OWNER)) == (503, gb.WRITE_503)
    db.fail.clear()
    db.fail.add(("delete", "grant_budget_lines"))
    assert refused(gb.delete_line, CHURCH, "line-1", user=who(OWNER)) == (503, gb.WRITE_503)
    db.fail.clear()
    db.fail.add(("get", "businesses"))
    assert refused(gb.read_budget, CHURCH, GRANT, user=who(OWNER))[0] == 503


def test_ids_that_arent_ids_name_nothing(db):
    for bad in ("", "x&business_id=eq.1", "../businesses"):
        assert refused(gb.read_budget, bad or "-", GRANT, user=who(OWNER))[0] == 404
        assert refused(gb.read_budget, CHURCH, bad or "&", user=who(OWNER))[0] == 404


def test_what_a_line_may_hold():
    with pytest.raises(ValidationError):
        gb.NewLine(category="   ")
    with pytest.raises(ValidationError):
        gb.NewLine(category="x", budgeted=float("inf"))
    with pytest.raises(ValidationError):
        gb.NewLine(category="x", actual=1e13)
    with pytest.raises(ValidationError):
        gb.NewLine(category="x", sort_order=-1)
    with pytest.raises(ValidationError):
        gb.LineChange(category="")
    assert gb.LineChange(budgeted=None).model_dump(exclude_unset=True) == {"budgeted": None}


def test_the_routes_are_mounted_before_the_public_site():
    import kmj_intake_automation as app_mod
    paths = [getattr(r, "path", "") for r in app_mod.app.routes]
    mine = [i for i, p in enumerate(paths) if p.startswith("/grant-budget/")]
    assert len(mine) == 4
    assert max(mine) < paths.index("/public/site/{slug}")
