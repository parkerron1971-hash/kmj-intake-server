"""End stream ends the stream, everywhere (stream_end.py, mission M-14).
Kevin, 2026-11-30: "End stream stops every destination".

Driven through the real stream router against the stream tests' own small
database (test_stream_relay.DB), with the one filter these writes add
(not.is.null).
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
import stream_end as se  # noqa: E402
import stream_relay_router as sr  # noqa: E402
import test_stream_relay as base  # noqa: E402
from test_stream_relay import (BIZ, EDT, OWNER, RELAY, RUN_A, RUN_B, STRANGER, _app, _end, _key,  # noqa: E402,F401
                               _parts, _start, _verify, ready)

T0 = datetime(2026, 12, 6, 17, 10, tzinfo=timezone.utc)


class DB(base.DB):
    def _match(self, row, q):
        for k, vals in q.items():
            if k in ("select", "order", "limit", "on_conflict"):
                continue
            for v in vals:
                if v == "not.is.null":
                    if row.get(k) is None:
                        return False
                elif not super()._match(row, {k: [v]}):
                    return False
        return True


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
    se.forget_ready()
    return d


def _clock(monkeypatch, when):
    monkeypatch.setattr(se, "now_utc", lambda: when)


def _press_end(c):
    return c.post("/stream-relay/end", json={"business_id": BIZ})


def _church(db):
    return db.t["church_streams"][0]


# ─── end ─────────────────────────────────────────────────────────────


def test_end_closes_the_room_makes_the_draft_and_turns_the_relay_away(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    sid = _start(c, full, recorded_s=5400, bytes=4_000_000).json()["session_id"]
    assert db.t["live_sessions"][0]["status"] == "live"
    r = _press_end(c)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True and body["ended"] is True and body["sermon_id"] and body["closed"] is True
    assert body["until"] == (T0 + timedelta(seconds=se.QUIET_S)).isoformat()
    s = db.t["stream_sessions"][0]
    assert s["status"] == "ended" and s["sermon_id"] == body["sermon_id"]
    assert db.t["live_sessions"][0]["status"] == "ended"            # the members' room is closed now
    assert len(db.t["sermons"]) == 1 and db.t["sermons"][0]["published"] is False
    assert _church(db)["closed_by"] == OWNER and _church(db)["closed_at"] == T0.isoformat()
    # the relay's next heartbeat, and a switcher trying to come back, are both refused
    assert _start(c, full).status_code == 403
    assert _verify(c, full).status_code == 403
    assert c.get(f"/stream-relay/watch/{sid}").status_code == 404   # over: no longer public as live


def test_the_relays_own_end_still_lands_and_adds_the_last_minute(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    sid = _start(c, full, recorded_s=5400).json()["session_id"]
    draft = _press_end(c).json()["sermon_id"]
    r = _end(c, sid, duration=5455)                                 # the relay, a minute later, closed or not
    assert r.status_code == 200 and r.json()["sermon_id"] == draft
    assert db.t["stream_sessions"][0]["duration_s"] == 5455 and len(db.t["sermons"]) == 1


def test_a_stream_ended_in_its_first_minutes_gets_its_draft_from_the_relays_end(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    sid = _start(c, full, recorded_s=120).json()["session_id"]       # the last heartbeat knew two minutes
    assert _press_end(c).json()["sermon_id"] is None
    assert _end(c, sid, duration=3600).json()["sermon_id"]           # the relay knew an hour
    assert len(db.t["sermons"]) == 1


def test_end_with_nothing_live_still_closes_the_stream(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    r = _press_end(c).json()
    assert r["ended"] is False and r["sermon_id"] is None and r["closed"] is True
    assert _verify(c, full).status_code == 403


def test_end_twice_is_one_draft(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    _start(c, full, recorded_s=5400)
    first = _press_end(c).json()["sermon_id"]
    again = _press_end(c).json()
    assert again["ended"] is False and len(db.t["sermons"]) == 1 and db.t["sermons"][0]["id"] == first


# ─── the close holds while the switcher keeps trying, then lifts ─────


def test_a_switcher_left_on_keeps_being_refused(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    _start(c, full, recorded_s=5400)
    _press_end(c)
    for minutes in range(1, 41):                                    # it retries for forty minutes, once a minute
        _clock(monkeypatch, T0 + timedelta(minutes=minutes))
        assert _verify(c, full).status_code == 403, minutes
    assert se._ts(_church(db)["closed_until"]) > T0 + timedelta(minutes=40)


def test_the_close_lifts_by_itself_once_the_switcher_has_gone_quiet(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    _start(c, full, recorded_s=5400)
    _press_end(c)
    _clock(monkeypatch, T0 + timedelta(seconds=se.QUIET_S + 1))      # nobody tried for three minutes
    assert _verify(c, full).status_code == 200
    r = _start(c, full, run=RUN_B)                                   # the second service, with no extra press
    assert r.status_code == 200 and r.json()["session_id"] != db.t["stream_sessions"][0]["id"]
    assert len(db.t["live_sessions"]) == 2 and db.t["live_sessions"][-1]["status"] == "live"
    assert c.get("/stream-relay", params={"business_id": BIZ}).json()["end"]["closed"] is False


def test_a_refused_call_costs_at_most_one_write_a_minute(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    _press_end(c)
    writes = []
    real = db.patch
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda path, body: (writes.append(path), real(path, body))[1])
    for s in (5, 10, 20, 40, 59):                                    # plenty of time left: no write
        _clock(monkeypatch, T0 + timedelta(seconds=s))
        assert _verify(c, full).status_code == 403
    assert writes == []
    _clock(monkeypatch, T0 + timedelta(seconds=70))                  # under two minutes left: pushed out once
    assert _verify(c, full).status_code == 403
    _clock(monkeypatch, T0 + timedelta(seconds=75))
    assert _verify(c, full).status_code == 403
    assert len(writes) == 1
    assert _church(db)["closed_until"] == (T0 + timedelta(seconds=70 + se.QUIET_S)).isoformat()


def test_a_push_out_that_fails_still_refuses(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    _press_end(c)
    _clock(monkeypatch, T0 + timedelta(seconds=100))

    def boom(path, body):
        raise RuntimeError("down")
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", boom)
    assert _verify(c, full).status_code == 403


def test_open_the_stream_again_lifts_the_close_now(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    _start(c, full, recorded_s=5400)
    _press_end(c)
    assert _verify(c, full).status_code == 403
    r = c.post("/stream-relay/reopen", json={"business_id": BIZ})
    assert r.status_code == 200 and r.json() == {"ok": True, "closed": False, "until": None, "closed_at": None}
    assert _verify(c, full).status_code == 200


def test_the_overview_says_the_stream_is_closed(db, ready, monkeypatch):
    c = _app()
    _key(c)
    assert c.get("/stream-relay", params={"business_id": BIZ}).json()["end"] == {
        "available": True, "closed": False, "until": None, "closed_at": None}
    _clock(monkeypatch, T0)
    _press_end(c)
    assert c.get("/stream-relay", params={"business_id": BIZ}).json()["end"] == {
        "available": True, "closed": True, "until": (T0 + timedelta(seconds=se.QUIET_S)).isoformat(),
        "closed_at": T0.isoformat()}


# ─── fails safe ──────────────────────────────────────────────────────


def test_a_close_that_did_not_save_ends_nothing(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    _start(c, full, recorded_s=5400)
    db.fail[("PATCH", "church_streams")] = 1
    assert _press_end(c).status_code == 503
    assert db.t["stream_sessions"][0]["status"] == "live" and db.t["live_sessions"][0]["status"] == "live"
    assert _start(c, full).status_code == 200                        # and the relay carries on


def test_a_finish_that_failed_is_a_503_and_the_second_press_finishes_it(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _clock(monkeypatch, T0)
    _start(c, full, recorded_s=5400)
    db.fail[("RPC", "stream_relay_close")] = 1
    r = _press_end(c)
    assert r.status_code == 503 and "closed" in r.json()["detail"]
    assert _verify(c, full).status_code == 403                       # already refused: nothing new goes out
    r = _press_end(c)
    assert r.status_code == 200 and r.json()["sermon_id"] and db.t["stream_sessions"][0]["status"] == "ended"


def test_only_the_church_may_end_or_reopen_its_stream(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _start(c, full)
    for path in ("/stream-relay/end", "/stream-relay/reopen"):
        assert _app(STRANGER).post(path, json={"business_id": BIZ}).status_code in (403, 404)
    assert _church(db).get("closed_until") is None and db.t["stream_sessions"][0]["status"] == "live"


def test_end_before_a_key_exists_says_so(db, ready):
    r = _press_end(_app())
    assert r.status_code == 409 and "key" in r.json()["detail"]


# ─── off is exactly today ────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["off", "nonsense"])
def test_switched_off_the_routes_are_not_there(db, ready, monkeypatch, mode):
    c = _app()
    full = _key(c)
    _start(c, full)
    monkeypatch.setenv("LIVE_FLOW", mode)
    assert _press_end(c).status_code == 404
    assert c.post("/stream-relay/reopen", json={"business_id": BIZ}).status_code == 404
    assert c.get("/stream-relay", params={"business_id": BIZ}).json()["end"]["available"] is False
    assert _start(c, full).status_code == 200


def test_owner_mode_is_the_platform_owners_churches_only(db, ready, monkeypatch):
    import member_asks
    monkeypatch.setenv("LIVE_FLOW", "owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda biz: False)
    c = _app()
    _key(c)
    assert _press_end(c).status_code == 404
    monkeypatch.setattr(member_asks, "platform_church", lambda biz: True)
    assert _press_end(c).status_code == 200


def test_before_the_columns_exist_nothing_is_refused_and_the_routes_are_not_there(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    real = db.get
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path: None if "closed_until" in path else real(path))
    se.forget_ready()
    assert se.ready() is False
    assert _press_end(c).status_code == 404
    assert _start(c, full).status_code == 200 and _verify(c, full).status_code == 200


def test_a_church_that_never_pressed_end_costs_the_relay_nothing_more(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    reads, writes = [], []
    real_get, real_patch = db.get, db.patch
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: (reads.append(path), real_get(path))[1])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service",
                        lambda path, body: (writes.append(path), real_patch(path, body))[1])
    assert _verify(c, full).status_code == 200
    assert len(reads) == 1 and writes == []                         # the key's own row, as always


# ─── pure ────────────────────────────────────────────────────────────


def test_closed_means_a_time_still_ahead():
    assert se.closed_until({"closed_until": (T0 + timedelta(seconds=1)).isoformat()}, T0) is not None
    assert se.closed_until({"closed_until": T0.isoformat()}, T0) is None
    assert se.closed_until({"closed_until": None}, T0) is None
    assert se.closed_until({}, T0) is None and se.closed_until(None, T0) is None
    assert se.closed_until({"closed_until": "nonsense"}, T0) is None
