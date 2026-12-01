"""A church's stream waits for a check before it goes out (stream_hold.py,
mission M-14). Kevin, 2026-11-30: "hold video for a check before live (live
at Go live or the service start time)".

Driven through the real stream router against the stream tests' own small
database (test_stream_relay.DB), with the two filters these reads need
added (is.null, lt).
"""
from __future__ import annotations

import pathlib
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import sb_clients  # noqa: E402
import live_router  # noqa: E402
import stream_hold as sh  # noqa: E402
import stream_relay_router as sr  # noqa: E402
import test_stream_relay as base  # noqa: E402
from test_stream_relay import (BIZ, EDT, OWNER, RELAY, RUN_A, RUN_B, STRANGER, _app, _end, _key,  # noqa: E402,F401
                               _parts, _start, _verify, ready)

SUNDAY_11 = datetime(2026, 12, 6, 11, 0, tzinfo=EDT)


class DB(base.DB):
    """The stream tests' database, plus `is.null` and `lt.`, a second
    filter on one column, and the new columns' defaults."""

    def __init__(self):
        super().__init__()
        self.t["worship_services"] = []

    def _match(self, row, q):
        for k, vals in q.items():
            if k in ("select", "order", "limit", "on_conflict"):
                continue
            for v in vals:
                cell = row.get(k)
                if v == "is.null":
                    if cell is not None:
                        return False
                elif v.startswith("lt."):
                    if not (cell is not None and str(cell) < v[3:]):
                        return False
                elif not super()._match(row, {k: [v]}):
                    return False
        return True

    def _new_session(self, *a, **kw):
        row = super()._new_session(*a, **kw)
        row.update(held=False, on_air_at=None, on_air_by=None)
        return row


@pytest.fixture
def db(monkeypatch):
    d = DB()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", d.get)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", d.post)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", d.patch)
    monkeypatch.setattr(live_router, "_tell_members_live",
                        lambda biz, row: d.t.setdefault("told", []).append(row["id"]))
    monkeypatch.setattr(sr, "_church_tz", lambda biz: EDT)
    monkeypatch.setenv("LIVE_FLOW", "on")
    sr._cache.clear()
    sh.forget_ready()
    return d


def _hold(c, on=True):
    r = c.patch("/stream-relay/settings", json={"business_id": BIZ, "hold_for_check": on})
    assert r.status_code == 200, r.text
    return r.json()


def _with_youtube(c):
    r = c.patch("/stream-relay/settings",
                json={"business_id": BIZ, "youtube_key": "abcd-efgh-ijkl-mnop", "youtube_on": True})
    assert r.status_code == 200, r.text


def _session(db):
    return db.t["stream_sessions"][-1]


def _plan(db, starts, minutes=65, **more):
    db.t["worship_services"].append({
        "id": f"00000000-0000-4000-9000-{len(db.t['worship_services']):012d}", "business_id": BIZ,
        "title": "A Light Has Dawned", "starts_at": starts.astimezone(timezone.utc).isoformat(),
        "archived_at": None, "is_template": False, "items": [{"kind": "text", "minutes": minutes}], **more})


def _clock(monkeypatch, when):
    monkeypatch.setattr(sh, "now_utc", lambda: when.astimezone(timezone.utc))


# ─── off is exactly today ────────────────────────────────────────────


def test_a_church_without_the_hold_goes_live_at_once_as_before(db, ready):
    c = _app()
    full = _key(c)
    _with_youtube(c)
    assert [d["name"] for d in _verify(c, full).json()["destinations"]] == ["youtube"]
    r = _start(c, full).json()
    assert r["held"] is False and [d["name"] for d in r["destinations"]] == ["youtube"]
    assert len(db.t["live_sessions"]) == 1 and db.t["told"]
    assert _session(db)["held"] is False


@pytest.mark.parametrize("mode", ["off", "nonsense"])
def test_switched_off_the_churchs_setting_is_ignored(db, ready, monkeypatch, mode):
    c = _app()
    full = _key(c)
    _hold(c)
    monkeypatch.setenv("LIVE_FLOW", mode)
    assert _start(c, full).json()["held"] is False
    assert len(db.t["live_sessions"]) == 1
    # and it can't be turned on while it is off
    assert c.patch("/stream-relay/settings", json={"business_id": BIZ, "hold_for_check": True}).status_code == 409


def test_owner_mode_is_the_platform_owners_churches_only(db, ready, monkeypatch):
    import member_asks
    monkeypatch.setenv("LIVE_FLOW", "owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda biz: False)
    c = _app()
    _key(c)
    assert c.patch("/stream-relay/settings", json={"business_id": BIZ, "hold_for_check": True}).status_code == 409
    assert c.get("/stream-relay", params={"business_id": BIZ}).json()["hold"]["available"] is False
    monkeypatch.setattr(member_asks, "platform_church", lambda biz: True)
    assert _hold(c)["hold_for_check"] is True
    assert c.get("/stream-relay", params={"business_id": BIZ}).json()["hold"] == {
        "available": True, "on": True, "checked_at": None, "service": None, "alert_on": False}


def test_before_the_columns_exist_nothing_is_held(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    db.t["church_streams"][0].pop("hold_for_check", None)          # the SQL isn't applied: the row has no such column
    real = db.get

    def no_columns(path):
        return None if "held" in path or "hold_for_check" in path else real(path)
    monkeypatch.setattr(sb_clients, "sb_get_as_service", no_columns)
    sh.forget_ready()
    assert sh.ready() is False
    assert _start(c, full).json()["held"] is False
    assert len(db.t["live_sessions"]) == 1
    assert c.patch("/stream-relay/settings", json={"business_id": BIZ, "hold_for_check": True}).status_code == 409


# ─── a failed read holds, it never releases (the cross-review's M1) ──


def test_a_failed_owner_read_never_lets_a_holding_churchs_stream_out(db, ready, monkeypatch):
    """LIVE_FLOW=owner is how this ships. member_asks.platform_church answers
    False when its read fails, and that must not read as "this church
    doesn't hold"."""
    import member_asks
    monkeypatch.setenv("LIVE_FLOW", "owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda biz: True)
    c = _app()
    full = _key(c)
    _with_youtube(c)
    _hold(c)
    monkeypatch.setattr(member_asks, "platform_church", lambda biz: False)      # the read failed
    assert _verify(c, full).json()["destinations"] == []
    r = _start(c, full).json()
    assert r["held"] is True and r["destinations"] == []
    assert db.t["live_sessions"] == [] and not db.t.get("told")
    # and the team keeps its room: the church's own row says it holds
    hold = c.get("/stream-relay", params={"business_id": BIZ}).json()
    assert hold["hold"]["available"] is True and hold["live"]["held"] is True
    # it can still be turned off, and stays as it was while this stream is held
    assert _hold(c, False)["hold_for_check"] is False


def test_a_failed_column_probe_never_lets_a_holding_churchs_stream_out(db, ready, monkeypatch):
    """A probe that fails is kept as "no" for five minutes. For those five
    minutes after a restart every holding church still holds."""
    c = _app()
    full = _key(c)
    _with_youtube(c)
    _hold(c)
    sh.forget_ready()
    real = db.get
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path: None if "limit=1" in path and "select=id,held" in path.replace("business_id,", "id,") else real(path))
    monkeypatch.setattr(sh, "ready", lambda: False)
    assert _verify(c, full).json()["destinations"] == []
    r = _start(c, full).json()
    assert r["held"] is True and r["destinations"] == [] and db.t["live_sessions"] == []


def test_whether_a_church_holds_is_read_from_its_own_row_alone(db, monkeypatch):
    calls = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: calls.append(path))
    monkeypatch.setenv("LIVE_FLOW", "owner")
    assert sh.wants({"business_id": BIZ, "hold_for_check": True}) is True
    assert sh.wants({"business_id": BIZ, "hold_for_check": False}) is False
    assert sh.wants({"business_id": BIZ}) is False and sh.wants({}) is False and sh.wants(None) is False
    monkeypatch.setenv("LIVE_FLOW", "off")
    assert sh.wants({"business_id": BIZ, "hold_for_check": True}) is False
    assert calls == []                                              # no read can fail, because there is none


# ─── held ────────────────────────────────────────────────────────────


def test_a_held_stream_opens_nothing_and_goes_nowhere(db, ready):
    c = _app()
    full = _key(c)
    _with_youtube(c)
    _hold(c)
    assert _verify(c, full).json()["destinations"] == []          # nothing starts on the first frame
    r = _start(c, full).json()
    assert r["held"] is True and r["destinations"] == []
    assert db.t["live_sessions"] == [] and not db.t.get("told")    # members see and hear nothing
    s = _session(db)
    assert s["held"] is True and s["on_air_at"] is None
    assert db.t["church_streams"][0]["checked_at"]                 # the check has something to show
    # every heartbeat after says the same
    r = _start(c, full).json()
    assert r["held"] is True and r["destinations"] == [] and db.t["live_sessions"] == []


def test_a_held_stream_is_the_teams_alone_to_watch(db, ready):
    c = _app()
    full = _key(c)
    _hold(c)
    sid = _start(c, full).json()["session_id"]
    assert c.get(f"/stream-relay/watch/{sid}").status_code == 404
    assert c.get(f"/stream-relay/media/{sid}/index.m3u8").status_code == 404
    assert sr.media_access(sid, sr.staff_token(sid))["id"] == sid   # the team's signed link plays it
    view = c.get("/stream-relay", params={"business_id": BIZ}).json()
    assert view["live"]["held"] is True and "?t=" in view["live"]["watch_url"]


def test_go_live_opens_the_service_and_the_next_heartbeat_sends_the_copies(db, ready):
    c = _app()
    full = _key(c)
    _with_youtube(c)
    _hold(c)
    sid = _start(c, full).json()["session_id"]
    r = c.post("/stream-relay/go-live", json={"business_id": BIZ})
    assert r.status_code == 200 and r.json() == {"ok": True, "on_air": True, "session_id": sid}
    s = _session(db)
    assert s["on_air_at"] and s["on_air_by"] == OWNER
    assert len(db.t["live_sessions"]) == 1 and db.t["told"] == [db.t["live_sessions"][0]["id"]]
    assert c.get(f"/stream-relay/watch/{sid}").status_code == 200   # public at once, not in ten seconds
    beat = _start(c, full).json()
    assert beat["held"] is False and [d["name"] for d in beat["destinations"]] == ["youtube"]
    assert [d["name"] for d in _verify(c, full).json()["destinations"]] == ["youtube"]   # a reconnect keeps them
    assert c.get("/stream-relay", params={"business_id": BIZ}).json()["live"]["held"] is False


def test_go_live_twice_is_one_service_and_one_alert(db, ready):
    c = _app()
    full = _key(c)
    _hold(c)
    _start(c, full)
    first = _session(db)
    assert c.post("/stream-relay/go-live", json={"business_id": BIZ}).status_code == 200
    stamp = first["on_air_at"]
    assert c.post("/stream-relay/go-live", json={"business_id": BIZ}).status_code == 200
    assert first["on_air_at"] == stamp and len(db.t["live_sessions"]) == 1 and len(db.t["told"]) == 1


def test_go_live_with_nothing_arriving_says_so(db, ready):
    c = _app()
    _key(c)
    _hold(c)
    r = c.post("/stream-relay/go-live", json={"business_id": BIZ})
    assert r.status_code == 409 and "On Air" in r.json()["detail"]


def test_only_the_church_may_press_go_live(db, ready):
    c = _app()
    full = _key(c)
    _hold(c)
    _start(c, full)
    assert _app(STRANGER).post("/stream-relay/go-live", json={"business_id": BIZ}).status_code in (403, 404)
    assert _session(db)["on_air_at"] is None and db.t["live_sessions"] == []


def test_a_failed_go_live_is_a_503_and_nothing_opens(db, ready):
    c = _app()
    full = _key(c)
    _hold(c)
    _start(c, full)
    db.fail[("PATCH", "stream_sessions")] = 1
    assert c.post("/stream-relay/go-live", json={"business_id": BIZ}).status_code == 503
    assert _session(db)["on_air_at"] is None and db.t["live_sessions"] == []
    assert c.post("/stream-relay/go-live", json={"business_id": BIZ}).status_code == 200


# ─── by itself, at the service's time ────────────────────────────────


def test_it_waits_before_the_service_and_goes_on_air_when_it_starts(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    _plan(db, SUNDAY_11)
    _clock(monkeypatch, SUNDAY_11 - timedelta(minutes=10))
    assert _start(c, full).json()["held"] is True and db.t["live_sessions"] == []
    view = c.get("/stream-relay", params={"business_id": BIZ}).json()["hold"]["service"]
    assert view["due"] is False and view["title"] == "A Light Has Dawned"
    assert view["starts_at"] == SUNDAY_11.astimezone(timezone.utc).isoformat()
    _clock(monkeypatch, SUNDAY_11 + timedelta(seconds=20))
    assert _start(c, full).json()["held"] is False
    s = _session(db)
    assert s["on_air_at"] and s["on_air_by"] is None                # by itself: nobody pressed it
    assert len(db.t["live_sessions"]) == 1 and db.t["told"]


def test_a_late_press_of_on_air_is_live_at_once(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    _plan(db, SUNDAY_11)
    _clock(monkeypatch, SUNDAY_11 + timedelta(minutes=3))
    assert _start(c, full).json()["held"] is False
    assert _session(db)["held"] is True and len(db.t["live_sessions"]) == 1


def test_a_test_after_the_service_has_run_its_course_stays_held(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    _plan(db, SUNDAY_11, minutes=65)                               # over by 12:20 with the margin
    _clock(monkeypatch, SUNDAY_11 + timedelta(hours=3))
    assert _start(c, full).json()["held"] is True and db.t["live_sessions"] == []


@pytest.mark.parametrize("plan", [{"is_template": True}, {"archived_at": "2026-12-01T00:00:00+00:00"}])
def test_a_template_or_an_archived_plan_never_puts_a_stream_on_air(db, ready, monkeypatch, plan):
    c = _app()
    full = _key(c)
    _hold(c)
    _plan(db, SUNDAY_11, **plan)
    _clock(monkeypatch, SUNDAY_11 + timedelta(minutes=1))
    assert _start(c, full).json()["held"] is True


def test_a_saturday_check_with_no_service_that_day_stays_held(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    _plan(db, SUNDAY_11)
    _clock(monkeypatch, SUNDAY_11 - timedelta(hours=19))            # Saturday 4 PM
    assert _start(c, full).json()["held"] is True and db.t["live_sessions"] == []


def test_plans_that_cannot_be_read_keep_it_held(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    _plan(db, SUNDAY_11)
    _clock(monkeypatch, SUNDAY_11 + timedelta(minutes=1))
    db.fail[("GET", "worship_services")] = 1
    assert _start(c, full).json()["held"] is True
    assert _start(c, full).json()["held"] is False                  # the next heartbeat reads them


def test_the_service_runs_at_least_an_hour_whatever_the_plan_says(db):
    _plan(db, SUNDAY_11, minutes=10)
    svc = sh.today(BIZ, EDT, (SUNDAY_11 + timedelta(minutes=70)).astimezone(timezone.utc))
    assert svc["due"] is True and svc["ends"] == SUNDAY_11 + timedelta(minutes=75)
    assert sh.today(BIZ, EDT, (SUNDAY_11 + timedelta(minutes=80)).astimezone(timezone.utc)) == {}


def test_with_two_services_the_one_under_way_wins_then_the_next(db):
    _plan(db, SUNDAY_11 - timedelta(hours=2))                       # 9 AM
    _plan(db, SUNDAY_11)
    at = lambda h, m: datetime(2026, 12, 6, h, m, tzinfo=EDT).astimezone(timezone.utc)   # noqa: E731
    assert sh.today(BIZ, EDT, at(8, 30))["starts"] == SUNDAY_11 - timedelta(hours=2)
    assert sh.today(BIZ, EDT, at(9, 30))["due"] is True
    assert sh.today(BIZ, EDT, at(10, 40))["starts"] == SUNDAY_11 and sh.today(BIZ, EDT, at(10, 40))["due"] is False


# ─── fails closed ────────────────────────────────────────────────────


def test_a_stream_that_cannot_be_marked_held_is_not_let_out(db, ready):
    c = _app()
    full = _key(c)
    _with_youtube(c)
    _hold(c)
    db.fail[("PATCH", "stream_sessions")] = 1
    db.fail[("GET", "stream_sessions")] = 2                        # was it on air a moment ago, and its own state
    # Answered as held, in a 200 (M2). A 503 here reads to the relay as "the
    # backend is down", and it then sends last Sunday's destinations.
    first = _start(c, full)
    assert first.status_code == 200 and first.json()["held"] is True and first.json()["destinations"] == []
    assert db.t["live_sessions"] == [] and not db.t.get("told")
    assert _session(db)["held"] is False                           # not marked yet...
    r = _start(c, full).json()
    assert r["held"] is True and r["destinations"] == []
    assert _session(db)["held"] is True                            # ...the next heartbeat marks it


def test_the_relay_is_told_nothing_when_the_hold_cannot_be_read(db, ready):
    c = _app()
    full = _key(c)
    _with_youtube(c)
    _hold(c)
    db.fail[("GET", "stream_sessions")] = 1
    r = _verify(c, full)
    # 200 with nowhere to send (M2): never a 503, and never YouTube on a guess.
    assert r.status_code == 200 and r.json()["destinations"] == []
    assert [d["name"] for d in _verify(c, full).json()["destinations"]] == []    # still held: nothing is on air


def test_a_church_that_does_not_hold_is_never_answered_as_held_on_a_failed_read(db, ready):
    c = _app()
    full = _key(c)
    _with_youtube(c)
    db.fail[("GET", "stream_sessions")] = 1
    assert [d["name"] for d in _verify(c, full).json()["destinations"]] == ["youtube"]


def test_a_held_stream_is_never_public_on_a_failed_read(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    sid = _start(c, full).json()["session_id"]
    sr._cache.clear()
    real = sh.state
    monkeypatch.setattr(sh, "state", lambda session_id: None)      # the hold's own read fails
    assert c.get(f"/stream-relay/watch/{sid}").status_code == 503
    assert c.get(f"/stream-relay/media/{sid}/index.m3u8").status_code == 503
    monkeypatch.setattr(sh, "state", real)
    assert c.get(f"/stream-relay/watch/{sid}").status_code == 404   # and a 503 was not remembered as an answer


def test_a_church_that_turns_the_hold_on_mid_service_stays_on_air(db, ready):
    c = _app()
    full = _key(c)
    _with_youtube(c)
    _start(c, full)
    assert len(db.t["live_sessions"]) == 1
    _hold(c)
    r = _start(c, full).json()
    assert r["held"] is False and [d["name"] for d in r["destinations"]] == ["youtube"]
    assert _session(db)["held"] is False
    assert [d["name"] for d in _verify(c, full).json()["destinations"]] == ["youtube"]


def test_a_held_stream_stays_held_when_the_church_turns_the_setting_off(db, ready):
    c = _app()
    full = _key(c)
    _hold(c)
    _start(c, full)
    _hold(c, False)
    assert _start(c, full).json()["held"] is True                   # this one still needs Go live
    assert c.post("/stream-relay/go-live", json={"business_id": BIZ}).status_code == 200
    assert _start(c, full).json()["held"] is False


# ─── a check is not a sermon ─────────────────────────────────────────


def test_a_check_leaves_no_sermon_draft_however_long_it_ran(db, ready):
    c = _app()
    full = _key(c)
    _hold(c)
    sid = _start(c, full).json()["session_id"]
    r = _end(c, sid, duration=40 * 60)
    assert r.status_code == 200 and r.json()["sermon_id"] is None
    s = _session(db)
    assert s["status"] == "ended" and s["sermon_id"] is None and s["draft_owed"] is False
    assert db.t["sermons"] == [] and db.t["live_sessions"] == []
    assert _end(c, sid, duration=90 * 60).json()["sermon_id"] is None     # a late, longer end changes nothing


def test_a_held_stream_that_went_on_air_is_a_service_with_a_draft(db, ready):
    c = _app()
    full = _key(c)
    _hold(c)
    sid = _start(c, full).json()["session_id"]
    c.post("/stream-relay/go-live", json={"business_id": BIZ})
    r = _end(c, sid, duration=5400)
    assert r.status_code == 200 and r.json()["sermon_id"]
    assert len(db.t["sermons"]) == 1 and db.t["live_sessions"][0]["status"] == "ended"


def test_the_sweep_finishes_a_check_with_no_draft(db, ready):
    c = _app()
    full = _key(c)
    _hold(c)
    _start(c, full, recorded_s=1800)
    s = _session(db)
    s["last_seen_at"] = (datetime.now(timezone.utc) - timedelta(seconds=sr.STALE_S + 60)).isoformat()
    assert sr.sweep_stale(BIZ) == 1
    assert s["status"] == "ended" and db.t["sermons"] == []


def test_whether_it_was_a_check_must_be_read_before_it_is_closed(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    sid = _start(c, full, recorded_s=1800).json()["session_id"]
    real = sh.state
    monkeypatch.setattr(sh, "state", lambda session_id: None)      # can't tell a check from a service
    assert _end(c, sid, duration=1800).status_code == 503          # so nothing is closed, and no draft is made
    assert _session(db)["status"] == "live" and db.t["sermons"] == []
    monkeypatch.setattr(sh, "state", real)
    assert _end(c, sid, duration=1800).json()["sermon_id"] is None


# ─── pure ────────────────────────────────────────────────────────────


def test_held_means_held_and_not_yet_on_air():
    assert sh.is_held({"held": True, "on_air_at": None}) is True
    assert sh.is_held({"held": True, "on_air_at": "2026-12-06T16:00:00+00:00"}) is False
    assert sh.is_held({"held": False, "on_air_at": None}) is False
    assert sh.is_held({}) is False and sh.is_held(None) is False


def test_the_switch_reads_three_words_and_anything_else_is_off(monkeypatch):
    for raw, want in (("on", "on"), (" Owner ", "owner"), ("off", "off"), ("yes", "off"), ("", "owner")):
        monkeypatch.setenv("LIVE_FLOW", raw)
        assert sh.mode() == want
    monkeypatch.delenv("LIVE_FLOW")
    assert sh.mode() == "owner"


# --- will members be told ---


def test_the_check_says_whether_members_will_be_told(db, ready, monkeypatch):
    c = _app()
    _key(c)
    hold = lambda: c.get("/stream-relay", params={"business_id": BIZ}).json()["hold"]   # noqa: E731
    assert hold()["alert_on"] is False                              # the church never switched "Live now" on
    db.t["businesses"][0]["settings"] = {"member_portal": {"notifications": {"live": True}}}
    assert hold()["alert_on"] is True
    db.t["businesses"][0]["settings"] = {"member_portal": {"notifications": {"live": False, "news": True}}}
    assert hold()["alert_on"] is False
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, real=db.get: None if path.startswith("/businesses") else real(path))
    assert sh.alert_on(BIZ) is None                                 # couldn't be read: never a tick on a guess


def test_whats_new_can_wait_on_the_live_flow_switch(monkeypatch):
    import platform_updates
    assert platform_updates.SWITCHES["live_flow"] == "stream_hold"
    for raw, want in (("on", "on"), ("owner", "owner"), ("off", "off")):
        monkeypatch.setenv("LIVE_FLOW", raw)
        assert platform_updates.switch_mode("live_flow") == want


# ─── a stream that comes back is not a new check (the cross-review's M3) ──


def _on_air_then_over(db, c, full, monkeypatch, *, ended, run=RUN_A):
    """A service that went on air at 11:02 and whose stream ended at `ended`."""
    _plan(db, SUNDAY_11, minutes=65)                               # its window closes at 12:20
    _clock(monkeypatch, SUNDAY_11 + timedelta(minutes=2))
    assert _start(c, full, run=run).json()["held"] is False        # a late On Air is live at once
    s = _session(db)
    assert _end(c, s["id"]).status_code == 200
    s.update(started_at=(SUNDAY_11 + timedelta(minutes=2)).astimezone(timezone.utc).isoformat(),
             ended_at=ended.astimezone(timezone.utc).isoformat())
    return s


def test_a_stream_that_comes_back_after_the_plans_window_is_on_air_at_once(db, ready, monkeypatch):
    """The review's probe: plan at 11:00 for 65 minutes, on air at 11:02, the
    sermon runs long, the internet drops for eleven minutes and the relay
    opens a new stream at 12:25. It must not be held: the room would be shut
    and YouTube stopped for the rest of the service."""
    c = _app()
    full = _key(c)
    _with_youtube(c)
    _hold(c)
    back = SUNDAY_11 + timedelta(minutes=85)
    _on_air_then_over(db, c, full, monkeypatch, ended=back - timedelta(minutes=1))
    _clock(monkeypatch, back)
    r = _start(c, full, run=RUN_B).json()
    assert r["held"] is False and [d["name"] for d in r["destinations"]] == ["youtube"]
    assert _session(db)["held"] is False and len([x for x in db.t["live_sessions"] if x["status"] == "live"]) == 1


def test_a_check_after_a_check_is_still_a_check(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    _clock(monkeypatch, SUNDAY_11 - timedelta(days=1))
    assert _start(c, full).json()["held"] is True
    first = _session(db)
    _end(c, first["id"])
    first.update(ended_at=(SUNDAY_11 - timedelta(days=1)).astimezone(timezone.utc).isoformat())
    _clock(monkeypatch, SUNDAY_11 - timedelta(days=1) + timedelta(minutes=5))
    assert _start(c, full, run=RUN_B).json()["held"] is True       # the first was held to its end: nothing was on air
    assert db.t["live_sessions"] == []


def test_long_after_the_service_a_stream_is_a_new_check(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    over = SUNDAY_11 + timedelta(minutes=80)
    _on_air_then_over(db, c, full, monkeypatch, ended=over)
    _clock(monkeypatch, over + timedelta(minutes=sh.REARRIVE_MIN + 1))
    assert _start(c, full, run=RUN_B).json()["held"] is True


def test_with_another_service_still_to_come_it_is_that_services_check(db, ready, monkeypatch):
    """Two services. The 9:00 ends at 10:20 and the 11:00's stream arrives
    at 10:40 for its check: held, though the church was on air 20 minutes ago."""
    c = _app()
    full = _key(c)
    _hold(c)
    nine = SUNDAY_11 - timedelta(hours=2)
    _plan(db, nine, minutes=65)
    _clock(monkeypatch, nine + timedelta(minutes=2))
    assert _start(c, full).json()["held"] is False
    s = _session(db)
    _end(c, s["id"])
    s.update(started_at=(nine + timedelta(minutes=2)).astimezone(timezone.utc).isoformat(),
             ended_at=(nine + timedelta(minutes=80)).astimezone(timezone.utc).isoformat())
    _plan(db, SUNDAY_11, minutes=65)
    _clock(monkeypatch, SUNDAY_11 - timedelta(minutes=20))
    assert _start(c, full, run=RUN_B).json()["held"] is True
    _clock(monkeypatch, SUNDAY_11 + timedelta(seconds=30))
    assert _start(c, full, run=RUN_B).json()["held"] is False      # and it goes on air by itself at 11:00


def test_after_the_team_ended_the_stream_on_purpose_the_next_one_is_a_check(db, ready, monkeypatch):
    """End stream (its own PR) stamps church_streams.closed_at. A stream that
    arrives after that is not one that came back."""
    c = _app()
    full = _key(c)
    _hold(c)
    over = SUNDAY_11 + timedelta(minutes=85)
    _on_air_then_over(db, c, full, monkeypatch, ended=over)
    db.t["church_streams"][0]["closed_at"] = over.astimezone(timezone.utc).isoformat()
    _clock(monkeypatch, over + timedelta(minutes=6))
    assert _start(c, full, run=RUN_B).json()["held"] is True


def test_when_it_cannot_be_told_whether_it_came_back_it_is_held_and_asked_again(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _with_youtube(c)
    _hold(c)
    back = SUNDAY_11 + timedelta(minutes=85)
    _on_air_then_over(db, c, full, monkeypatch, ended=back - timedelta(minutes=1))
    _clock(monkeypatch, back)
    db.fail[("GET", "stream_sessions")] = 1                        # "was it on air a moment ago?" fails
    r = _start(c, full, run=RUN_B).json()
    assert r["held"] is True and r["destinations"] == []           # a failed read holds
    r = _start(c, full, run=RUN_B).json()
    assert r["held"] is False and [d["name"] for d in r["destinations"]] == ["youtube"]    # the next heartbeat puts it back on air
    assert _session(db)["on_air_at"]


def test_a_stream_that_goes_on_air_by_itself_is_public_at_once(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _hold(c)
    _plan(db, SUNDAY_11)
    _clock(monkeypatch, SUNDAY_11 - timedelta(minutes=10))
    assert _start(c, full).json()["held"] is True
    sid = _session(db)["id"]
    with sr._cache.lock:
        sr._cache.access[sid] = (10 ** 12, {"public": False})       # what a member's player was told a moment ago
    _clock(monkeypatch, SUNDAY_11 + timedelta(seconds=5))
    assert _start(c, full).json()["held"] is False
    assert sid not in sr._cache.access

