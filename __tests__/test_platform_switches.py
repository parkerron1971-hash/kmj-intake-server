"""Mission Control → Switches and the Monday reminder (platform_switches.py)."""
import asyncio
from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException

import feature_switches as fs
import platform_switches as ps

OWNER = type("U", (), {"email": "owner@example.com", "id": "u1"})()


def _row(name, mode="owner", source="code", intent="every_church", days=12, test="Open it", needs_waiting=(),
         modules=("thing.py",), railway_value=None):
    return {"name": name, "words": name.title(), "intent": intent, "mode": mode, "source": source,
            "state": fs.STATE_WORDS[mode], "code_default": "owner", "railway_value": railway_value,
            "days_limited": days if mode in fs.LIMITED else None, "test": test, "needs": [],
            "needs_waiting": list(needs_waiting), "modules": list(modules), "owner_since": "2026-11-20"}


def test_page_counts_and_rollback_words():
    rows = [_row("A"), _row("B", mode="on", days=None), _row("C", mode="owner", source="railway", railway_value="owner"),
            _row("D", mode="off")]
    out = ps.page(rows)
    assert out["counts"] == {"every_church": 1, "love_city_only": 2, "kevin_only": 0, "off": 1,
                             "railway_set": 1, "waiting_over_a_week": 2}
    assert out["switches"][0]["rollback_owner"].startswith("Set A=owner on kmj-intake-server and kmj-intake-worker")
    assert "A=off" in out["switches"][0]["rollback_off"]


def test_the_real_list_renders():
    out = ps.page()
    assert len(out["switches"]) == len(fs.registry())
    assert all("rollback_owner" in r for r in out["switches"])


def test_checklist_names_a_railway_value_and_waiting_needs():
    items = ps.checklist(_row("A", source="railway", railway_value="owner", needs_waiting=["B"]))
    keys = [i["key"] for i in items]
    assert keys[:2] == ["railway", "needs"]
    assert "delete A on kmj-intake-server and kmj-intake-worker" in items[0]["words"]


def test_the_issue_is_the_exact_pr():
    issue = ps.push_issue(_row("FUNDS", modules=("funds.py",)), note="go")
    assert issue["title"] == "Push for every church: Funds (FUNDS)"
    b = issue["body"]
    assert "`funds.py`" in b and '"owner"` to `"on"`' in b and "conftest.py" in b
    assert "Kevin's test before this: Open it" in b and "Kevin's note: go" in b


class _Client:
    def __init__(self, existing=None):
        self.posts, self.gets, self.existing = [], [], existing or []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None):
        self.posts.append((url, json))
        return type("R", (), {"status_code": 201})()

    async def get(self, url, headers=None, params=None):
        self.gets.append((url, params))
        existing = self.existing
        return type("R", (), {"status_code": 200, "json": lambda self: existing})()


@pytest.fixture
def wired(monkeypatch):
    client = _Client()
    monkeypatch.setattr(ps.httpx, "AsyncClient", lambda **k: client)
    monkeypatch.setattr("lead_admin._service_headers", lambda: {"apikey": "k"})
    monkeypatch.setattr("lead_admin.SUPABASE_URL", "https://db.example")
    filed = []

    async def fire(c, title, body, repo):
        filed.append((title, body, repo))
        return "https://github.com/x/y/issues/1"

    import chief_of_staff
    monkeypatch.setattr(chief_of_staff, "_fire_build_issue", fire)
    return client, filed


def _overview(monkeypatch, rows):
    monkeypatch.setattr(fs, "overview", lambda **k: rows)


def test_push_files_the_issue_on_the_backend_and_logs_the_press(monkeypatch, wired):
    client, filed = wired
    _overview(monkeypatch, [_row("FUNDS")])
    out = asyncio.run(ps.push_for_every_church("funds", {"note": ""}, owner=OWNER))
    assert out["ok"] and out["issue_url"].endswith("/1")
    assert filed[0][2] == "backend" and filed[0][0] == "Push for every church: Funds (FUNDS)"
    url, row = client.posts[0]
    assert url.endswith("/platform_changelog") and row["agent"] == "switches" and row["status"] == "done"


def test_push_refuses_unknown_kept_and_already_on(monkeypatch, wired):
    _overview(monkeypatch, [_row("KEEP", intent="owner_by_design"), _row("ON", mode="on", days=None)])
    for name, code in (("NOPE", 404), ("KEEP", 409), ("ON", 409)):
        with pytest.raises(HTTPException) as e:
            asyncio.run(ps.push_for_every_church(name, None, owner=OWNER))
        assert e.value.status_code == code


def test_push_on_by_railway_alone_is_allowed(monkeypatch, wired):
    """On for everyone only because Railway says so: the PR makes the code agree."""
    _overview(monkeypatch, [_row("X", mode="on", source="railway", railway_value="on", days=None)])
    out = asyncio.run(ps.push_for_every_church("X", None, owner=OWNER))
    assert out["checklist"][0]["key"] == "railway"


def test_push_says_so_when_github_doesnt_take_it(monkeypatch, wired):
    client, _ = wired
    _overview(monkeypatch, [_row("FUNDS")])

    async def none(*a):
        return None

    import chief_of_staff
    monkeypatch.setattr(chief_of_staff, "_fire_build_issue", none)
    with pytest.raises(HTTPException) as e:
        asyncio.run(ps.push_for_every_church("FUNDS", None, owner=OWNER))
    assert e.value.status_code == 502 and not client.posts


def test_reminder_words():
    assert ps.reminder([]) is None
    one = ps.reminder([_row("A", days=9)])
    assert one["title"] == "1 feature has been Love City only for over a week"
    many = ps.reminder([_row("A", days=9), _row("B", source="railway", railway_value="owner", days=40, test="")])
    assert many["title"].startswith("2 features have")
    assert "• A (A), 9 days. Try: Open it" in many["detail"]
    assert "set by Railway (owner)" in many["detail"]
    assert many["detail"].endswith("Mission Control → Switches.")


def test_monday_tick_writes_one_card_a_week(monkeypatch, wired):
    client, _ = wired
    _overview(monkeypatch, [_row("A", days=9)])
    out = asyncio.run(ps.switches_tick(datetime(2026, 12, 7, 12, 30, tzinfo=timezone.utc)))
    assert out["logged"] is True
    assert client.posts[0][1]["status"] == "pending" and client.gets[0][1]["agent"] == "eq.switches"
    client.existing = [{"id": 1}]
    client.posts.clear()
    again = asyncio.run(ps.switches_tick())
    assert again["logged"] is False and not client.posts


def test_monday_tick_quiet_when_nothing_waits(monkeypatch, wired):
    client, _ = wired
    _overview(monkeypatch, [_row("A", days=3)])
    assert asyncio.run(ps.switches_tick()) == {"ok": True, "waiting": 0}
    assert not client.posts


def test_monday_tick_never_raises(monkeypatch):
    def boom(**k):
        raise RuntimeError("no list")
    monkeypatch.setattr(fs, "overview", boom)
    assert asyncio.run(ps.switches_tick())["ok"] is False


def test_today_card_opens_switches():
    import platform_today as pt
    now = datetime(2026, 12, 7, 13, tzinfo=timezone.utc)
    item = pt.classify_finding({"agent": "switches", "seen": 1, "latest_at": now, "first_at": now,
                                "title": "6 features have been Love City only for over a week",
                                "detail": "• Site kit (SITE_KIT), 26 days"})
    assert item["action"] == {"label": "Open Switches", "nav": "platform-switches"}
    assert item["room"] == "build" and "SITE_KIT" in item["detail"]


def test_routes_are_owner_only():
    from lead_admin import require_owner
    for route in ps.router.routes:
        deps = [d.call for d in route.dependant.dependencies]
        assert require_owner in deps, route.path
