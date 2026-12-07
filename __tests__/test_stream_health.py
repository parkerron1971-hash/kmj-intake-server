"""What a church's stream looks like right now (stream_health.py and the
relay agent's `health` and `pulse`, mission M-14).

The backend's side runs through the real stream router on the stream tests'
database; the relay's side runs the real agent in the agent tests' harness.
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
import stream_health as hl  # noqa: E402
import stream_relay_router as sr  # noqa: E402
import test_stream_relay as base  # noqa: E402
import test_stream_relay_agent as agent  # noqa: E402
from test_stream_relay import BIZ, EDT, RELAY, RUN_A, RUN_B, _app, _end, _key, _parts, _start, ready  # noqa: E402,F401
from test_stream_relay_agent import KEY, SID, Harness, ra, run, settle  # noqa: E402

T0 = datetime(2026, 12, 6, 16, 0, tzinfo=timezone.utc)
REPORT = {"mbps": 6.13, "up": True, "up_s": 240, "reconnects": 1, "tracks": ["H264", "MPEG-4 Audio"],
          "recording": {"up": True, "restarts": 0, "stopped": ""},
          "copies": {"youtube": {"up": True, "restarts": 0}, "facebook": {"up": False, "restarts": 3}}}


@pytest.fixture
def db(monkeypatch):
    d = base.DB()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", d.get)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", d.post)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", d.patch)
    monkeypatch.setattr(live_router, "_tell_members_live", lambda biz, row: None)
    monkeypatch.setattr(sr, "_church_tz", lambda biz: EDT)
    monkeypatch.setenv("LIVE_FLOW", "on")
    sr._cache.clear()
    hl.forget_ready()
    return d


def _pulse(c, full, health=REPORT, run_id=RUN_A, headers=RELAY):
    stream_id, secret = _parts(full)
    return c.post("/stream-relay/relay/pulse", headers=headers,
                  json={"stream_id": stream_id, "key": secret, "run_id": run_id, "health": health})


def _live(c):
    return c.get("/stream-relay", params={"business_id": BIZ}).json()["live"]


# ─── the backend ─────────────────────────────────────────────────────


def test_a_report_is_saved_and_the_team_sees_it(db, ready, monkeypatch):
    monkeypatch.setattr(hl, "now_utc", lambda: T0)
    c = _app()
    full = _key(c)
    _start(c, full)
    assert _live(c)["health"] is None                               # nothing reported yet
    r = _pulse(c, full)
    assert r.status_code == 200 and r.json() == {"ok": True, "saved": True}
    monkeypatch.setattr(hl, "now_utc", lambda: T0 + timedelta(seconds=7))
    h = _live(c)["health"]
    assert h["mbps"] == 6.13 and h["up"] is True and h["reconnects"] == 1
    assert h["picture"] is True and h["sound"] is True
    assert h["copies"] == {"youtube": {"up": True, "restarts": 0}, "facebook": {"up": False, "restarts": 3}}
    assert h["recording"] == {"up": True, "restarts": 0, "stopped": ""}
    assert h["at"] == T0.isoformat() and h["age_s"] == 7 and h["stale"] is False


def test_the_heartbeat_carries_a_report_too(db, ready):
    c = _app()
    full = _key(c)
    assert _start(c, full, health=REPORT).status_code == 200
    assert _live(c)["health"]["mbps"] == 6.13
    assert _start(c, full).status_code == 200                       # an older relay sends none: nothing is wiped
    assert _live(c)["health"]["mbps"] == 6.13


def test_a_report_gone_quiet_is_said_to_be_old(db, ready, monkeypatch):
    monkeypatch.setattr(hl, "now_utc", lambda: T0)
    c = _app()
    full = _key(c)
    _start(c, full)
    _pulse(c, full)
    monkeypatch.setattr(hl, "now_utc", lambda: T0 + timedelta(seconds=hl.STALE_S + 1))
    h = _live(c)["health"]
    assert h["stale"] is True and h["age_s"] == hl.STALE_S + 1


def test_a_pulse_opens_nothing_and_hands_out_nothing(db, ready):
    c = _app()
    full = _key(c)
    r = _pulse(c, full)                                             # before any heartbeat: no session yet
    assert r.status_code == 200 and r.json() == {"ok": True, "saved": False}
    assert db.t["stream_sessions"] == [] and db.t["live_sessions"] == []
    assert set(r.json()) == {"ok", "saved"}                         # never destinations


def test_a_pulse_checks_the_key_exactly_as_a_heartbeat_does(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _start(c, full)
    assert _pulse(c, full, headers={}).status_code == 401
    assert _pulse(c, full, headers={"x-relay-secret": "wrong"}).status_code == 401
    stream_id, _ = _parts(full)
    unknown = c.post("/stream-relay/relay/pulse", headers=RELAY,
                     json={"stream_id": stream_id, "key": "x" * 43, "run_id": RUN_A, "health": REPORT})
    assert unknown.status_code == 403
    newer = _key(c)                                                 # the church makes a new key
    assert _pulse(c, newer).status_code == 200
    assert _pulse(c, full).status_code == 403                       # the old one is refused, as on a heartbeat
    monkeypatch.delenv("STREAM_INGEST_URL")
    assert _pulse(c, newer).status_code == 403                      # switched off


def test_a_report_is_only_ever_saved_on_a_live_session(db, ready):
    c = _app()
    full = _key(c)
    sid = _start(c, full).json()["session_id"]
    _end(c, sid, duration=5400)
    assert _pulse(c, full).json()["saved"] is False
    assert db.t["stream_sessions"][0].get("health") is None


def test_a_report_never_fails_the_relays_call(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _start(c, full)

    def boom(path, body):
        raise RuntimeError("down")
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", boom)
    assert _pulse(c, full).json() == {"ok": True, "saved": False}
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", db.patch)
    assert _pulse(c, full, health=None).json() == {"ok": True, "saved": False}    # no report: nothing to save
    for junk in ({}, {"mbps": "lots"}, {"copies": 7, "recording": [], "tracks": "H264"}):
        assert _pulse(c, full, health=junk).status_code == 200


def test_before_the_columns_exist_reports_are_dropped_and_nothing_is_shown(db, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _start(c, full)
    real = db.get
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: None if "health" in path else real(path))
    hl.forget_ready()
    assert hl.ready() is False
    assert _pulse(c, full).json() == {"ok": True, "saved": False}
    assert _live(c)["health"] is None


@pytest.mark.parametrize("mode", ["off", "nonsense"])
def test_switched_off_the_team_is_shown_no_health(db, ready, monkeypatch, mode):
    c = _app()
    full = _key(c)
    _start(c, full)
    _pulse(c, full)
    monkeypatch.setenv("LIVE_FLOW", mode)
    assert _live(c)["health"] is None


def test_one_churchs_report_is_never_another_churchs(db, ready):
    c = _app()
    full = _key(c)
    sid = _start(c, full).json()["session_id"]
    _pulse(c, full)
    assert hl.view(base.OTHER, sid) is None


# ─── a report, cleaned ───────────────────────────────────────────────


def test_a_report_is_bounded_and_keeps_only_what_it_knows():
    got = hl.clean({"mbps": 9e9, "up": "yes", "up_s": -5, "reconnects": 2.9, "tracks": ["H264", {"x": 1}, "A" * 99],
                    "recording": {"up": True, "restarts": "3", "stopped": "rm -rf"},
                    "copies": {"youtube": {"up": True}, "tiktok": {"up": True}, "facebook": "down"},
                    "secret": "rtmps://a.rtmp.youtube.com/live2/abcd"})
    assert got == {"mbps": 1000.0, "up": False, "up_s": 0, "reconnects": 2, "tracks": ["H264", "A" * 40],
                   "recording": {"up": True, "restarts": 3, "stopped": "other"},
                   "copies": {"youtube": {"up": True, "restarts": 0}, "facebook": {"up": False, "restarts": 0}}}
    assert hl.clean(None) is None and hl.clean("x") is None and hl.clean([]) is None
    assert hl.clean({})["tracks"] is None and hl.clean({"mbps": float("nan")})["mbps"] == 0.0


def test_picture_and_sound_are_read_from_what_the_stream_carries():
    assert hl.carries(["H264", "MPEG-4 Audio"]) == {"picture": True, "sound": True}
    assert hl.carries(["H265", "Opus"]) == {"picture": True, "sound": True}
    assert hl.carries(["H264"]) == {"picture": True, "sound": False}      # a camera with no audio feed
    assert hl.carries(["MPEG-4 Audio"]) == {"picture": False, "sound": True}
    assert hl.carries([]) == {"picture": False, "sound": False}
    assert hl.carries(None) == {"picture": None, "sound": None}            # the relay couldn't tell: not "no"


# ─── the relay ───────────────────────────────────────────────────────


class _Proc:
    returncode = None


def test_the_relay_reports_what_it_sees(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch, pulse_s=10)
    a = h.a

    async def tracks(stream_id):
        return ["H264", "MPEG-4 Audio"]
    a.tracks_of = tracks

    async def go():
        h.answers["verify"] = (200, {"destinations": [agent.YT]})
        await a.may_publish(SID, KEY)
        h.publish(nbytes=0)
        await a.tick()
        await settle()
        live = a.lives[SID]
        live.hls.proc, live.fwd["youtube"].proc = _Proc(), _Proc()
        for i in range(1, 11):                                      # ten seconds at 6 Mbps
            h.later(1)
            h.publish(nbytes=i * 750_000)
            await a.tick()
        await settle()
        report = h.said("pulse")[-1]["health"]
        assert report["up"] is True and report["mbps"] == pytest.approx(6.0, abs=0.05)
        assert report["tracks"] == ["H264", "MPEG-4 Audio"] and report["reconnects"] == 0
        assert report["recording"] == {"up": True, "restarts": 0, "stopped": ""}
        assert report["copies"] == {"youtube": {"up": True, "restarts": 0}}
        assert h.said("started")[-1]["health"]["up"] is True         # the heartbeat carries one too
        for body in h.said("pulse"):
            assert set(body) == {"stream_id", "key", "run_id", "health"} and "url" not in str(body["health"])
    run(go())


def test_the_relay_pulses_about_every_ten_seconds_and_not_at_all_when_switched_off(tmp_path, monkeypatch):
    for pulse_s, want in ((10, 3), (0, 0)):
        h = Harness(tmp_path / str(pulse_s), monkeypatch, pulse_s=pulse_s)
        a = h.a

        async def go():
            h.publish()
            await a.tick()
            await settle()
            for _ in range(25):
                h.later(1)
                await a.tick()
                await settle()
        run(go())
        assert len(h.said("pulse")) == want, pulse_s


def test_a_drop_and_a_return_is_counted(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch, pulse_s=10)
    a = h.a

    async def go():
        h.publish()
        await a.tick()
        await settle()
        h.later(5)
        h.pubs.clear()                                              # the switcher drops...
        await a.tick()
        h.later(20)
        h.publish()                                                 # ...and comes back
        await a.tick()
        await settle()
        assert a.health(a.lives[SID])["reconnects"] == 1 and a.health(a.lives[SID])["up_s"] == 0
    run(go())


def test_a_403_on_a_pulse_cuts_the_stream_like_a_heartbeat_refusal(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch, pulse_s=10)
    a = h.a

    async def go():
        h.publish()
        await a.tick()
        await settle()
        assert "hls" in h.running(a.lives[SID])
        h.answers["pulse"] = (403, {"detail": "the team ended this stream"})
        h.later(10)
        await a.tick()
        await settle()
        live = a.lives[SID]
        assert live.revoked and h.running(live) == [] and h.kicks == [SID]
    run(go())


@pytest.mark.parametrize("status", [404, 401, 422, 400, 500, 0])
def test_any_other_answer_to_a_pulse_changes_nothing(tmp_path, monkeypatch, status):
    """A backend that doesn't know the call yet answers 404: it must never cut a stream."""
    h = Harness(tmp_path, monkeypatch, pulse_s=10)
    a = h.a

    async def go():
        h.publish()
        await a.tick()
        await settle()
        h.answers["pulse"] = (status, {})
        for _ in range(3):
            h.later(10)
            await a.tick()
            await settle()
        live = a.lives[SID]
        assert not live.revoked and "hls" in h.running(live) and h.kicks == []
    run(go())


def test_what_the_stream_carries_is_unknown_when_mediamtx_cant_say(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch, pulse_s=10)
    a = h.a

    async def go():
        h.publish()
        await a.tick()
        await settle()
        h.later(10)
        await a.tick()
        await settle()
        assert h.said("pulse")[-1]["health"]["tracks"] is None       # unknown, not "nothing"
    run(go())


def test_a_copy_that_fell_over_is_counted(monkeypatch):
    c = ra.Copy("youtube", "rtmps://x")
    assert c.running() is False and c.restarts == 0
    c.proc = _Proc()
    assert c.running() is True
    c.proc.returncode = 1
    assert c.running() is False
    c.proc = _Proc()
    c.stopped = True
    assert c.running() is False
