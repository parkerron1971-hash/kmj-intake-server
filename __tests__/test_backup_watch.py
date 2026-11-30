"""The backup watch (backup_watch.py): the owner hears when a backup is missing.

No network: GitHub's answer, the owner alert and the run row are faked.
The promises under test:
  - a good backup last night is silence;
  - a failed one is told the same hour, a job that never started within
    38 hours (GitHub starts scheduled jobs late; 24 would cry wolf);
  - a run still going is neither good nor bad;
  - one alert a day per problem (the day is in the dedupe key), urgent for
    the backup, warn for the drill, in words that fit the alert's limits;
  - GitHub unreadable is "could not check", never "fine", and a day of it
    is told once;
  - the switch turns it all off; nothing here can raise into the scheduler.
"""
from __future__ import annotations

import asyncio
import pathlib
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import backup_watch as bw  # noqa: E402

NOW = datetime(2026, 11, 30, 14, 0, tzinfo=timezone.utc)


def run(hours_ago: float, conclusion: str = "success", status: str = "completed"):
    return {"status": status, "conclusion": conclusion if status == "completed" else None,
            "created_at": (NOW - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")}


NIGHT = timedelta(hours=38)


def test_a_good_backup_last_night_is_silence():
    assert bw.judge([run(6), run(30), run(54)], NOW, NIGHT) is None


def test_a_failed_backup_is_told_at_once_with_the_last_good_one():
    got = bw.judge([run(1, "failure"), run(25), run(49)], NOW, NIGHT)
    assert got["kind"] == "failed"
    assert got["last_good"] == NOW - timedelta(hours=25)


def test_a_good_run_after_a_failed_one_clears_it():
    assert bw.judge([run(1), run(3, "failure"), run(25)], NOW, NIGHT) is None


def test_a_job_that_never_started_is_missing_after_38_hours_not_24():
    assert bw.judge([run(30), run(54)], NOW, NIGHT) is None          # GitHub is late, not gone
    got = bw.judge([run(39), run(63)], NOW, NIGHT)
    assert got["kind"] == "missing" and got["last_good"] == NOW - timedelta(hours=39)


def test_no_run_on_record_is_missing():
    assert bw.judge([], NOW, NIGHT) == {"kind": "missing", "last_good": None}


def test_a_run_still_going_is_neither_good_nor_bad():
    assert bw.judge([run(0.1, status="in_progress"), run(24)], NOW, NIGHT) is None
    assert bw.judge([run(0.1, status="in_progress"), run(40)], NOW, NIGHT)["kind"] == "missing"


def test_a_cancelled_run_is_not_a_backup():
    assert bw.judge([run(2, "cancelled"), run(26)], NOW, NIGHT)["kind"] == "failed"


def test_the_words_fit_the_alert_and_say_what_to_open():
    for w in bw.WATCHED:
        for finding in ({"kind": "failed", "last_good": NOW - timedelta(hours=25)},
                        {"kind": "missing", "last_good": None}):
            say = bw.words(w, finding)
            assert 0 < len(say["title"]) <= 90 and 0 < len(say["body"]) <= 220
            assert "GitHub, Actions" in say["body"]
    said = bw.words(bw.WATCHED[0], {"kind": "missing", "last_good": None})
    assert "never" in said["body"] and said["title"] == "The nightly backup did not run"


class Harness:
    def __init__(self, monkeypatch, answers):
        self.alerts, self.rows = [], []
        self.answers = answers

        async def read_runs(client, workflow):
            return self.answers[workflow]

        async def tell(client, **kw):
            self.alerts.append(kw)
            return "pushed"

        monkeypatch.setattr(bw, "read_runs", read_runs)
        monkeypatch.setattr(bw, "_tell", tell)
        monkeypatch.setattr(bw.sb_clients, "sb_post_as_service", lambda path, body, *a, **k: self.rows.append((path, body)))
        monkeypatch.setitem(bw._state, "blind", 0)
        monkeypatch.delenv("BACKUP_WATCH", raising=False)

    def tick(self):
        return asyncio.run(bw.tick(NOW))


def test_all_good_tells_nobody_and_keeps_a_run_row(monkeypatch):
    h = Harness(monkeypatch, {"backup.yml": [run(6)], "restore-drill.yml": [run(48)]})
    out = h.tick()
    assert out["findings"] == [] and h.alerts == []
    (path, row), = h.rows
    assert path == "/platform_agent_runs" and row["agent"] == "backup_watch"
    assert row["ok"] and row["findings"] == 0 and "both good" in row["summary"]


def test_a_failed_backup_is_urgent_and_once_a_day(monkeypatch):
    h = Harness(monkeypatch, {"backup.yml": [run(1, "failure"), run(25)], "restore-drill.yml": [run(48)]})
    h.tick()
    (alert,) = h.alerts
    assert alert["level"] == "urgent" and alert["kind"] == "backup_failed"
    assert alert["key"] == "backup-watch:backup:2026-11-30"          # the day: one a day while broken
    assert h.rows[0][1]["findings"] == 1


def test_a_stale_drill_is_a_warning(monkeypatch):
    h = Harness(monkeypatch, {"backup.yml": [run(6)], "restore-drill.yml": [run(24 * 10)]})
    h.tick()
    (alert,) = h.alerts
    assert alert["level"] == "warn" and alert["kind"] == "drill_missing"


def test_github_unreadable_is_not_fine_and_a_day_of_it_is_told_once(monkeypatch):
    h = Harness(monkeypatch, {"backup.yml": None, "restore-drill.yml": None})
    out = h.tick()
    assert out["unread"] == ["backup", "drill"] and h.alerts == []
    assert h.rows[0][1]["ok"] is False and "could not read GitHub" in h.rows[0][1]["summary"]
    for _ in range(bw.BLIND_AFTER + 3):
        h.tick()
    blind = [a for a in h.alerts if a["kind"] == "watch_blind"]
    assert len(blind) == 1 and blind[0]["level"] == "warn"
    # Seeing again resets the count.
    h.answers = {"backup.yml": [run(6)], "restore-drill.yml": [run(48)]}
    h.tick()
    assert bw._state["blind"] == 0


def test_the_switch_turns_it_off(monkeypatch):
    h = Harness(monkeypatch, {"backup.yml": [], "restore-drill.yml": []})
    monkeypatch.setenv("BACKUP_WATCH", "off")
    assert h.tick() == {"skipped": "off"} and not h.alerts and not h.rows


def test_a_crash_inside_never_reaches_the_scheduler(monkeypatch):
    h = Harness(monkeypatch, {})          # read_runs raises KeyError
    out = h.tick()
    assert out["error"] == "KeyError"


def test_only_runs_on_main_count(monkeypatch):
    """A run someone started on a branch proves nothing about last night."""
    seen = {}

    class Client:
        async def get(self, url, params=None, headers=None):
            seen.update(url=url, params=params, headers=headers)

            class R:
                status_code = 200

                @staticmethod
                def json():
                    return {"workflow_runs": [run(6)]}
            return R()

    monkeypatch.setenv("GITHUB_TOKEN", "t")
    runs = asyncio.run(bw.read_runs(Client(), "backup.yml"))
    assert len(runs) == 1 and seen["params"]["branch"] == "main"
    assert seen["url"].endswith("/actions/workflows/backup.yml/runs")


def test_a_refused_token_is_tried_again_without_it(monkeypatch):
    calls = []

    class Client:
        async def get(self, url, params=None, headers=None):
            calls.append("Authorization" in headers)

            class R:
                status_code = 401 if "Authorization" in headers else 200

                @staticmethod
                def json():
                    return {"workflow_runs": []}
            return R()

    monkeypatch.setenv("GITHUB_TOKEN", "expired")
    assert asyncio.run(bw.read_runs(Client(), "backup.yml")) == []
    assert calls == [True, False]


def test_it_is_scheduled_and_listed():
    root = pathlib.Path(__file__).resolve().parent.parent
    main = (root / "kmj_intake_automation.py").read_text(encoding="utf-8")
    assert 'g("backup_watch", _backup_watch.tick)' in main
    import agents_live
    import platform_console
    assert any(a["id"] == "backup_watch" for a in platform_console.AGENT_REGISTRY)
    assert any(a["id"] == "backup_watch" and a["source"] == "backend" for a in agents_live.AGENTS)
    import dev_alerts
    assert dev_alerts.SOURCES["database"] == "push" and bw.NAV in dev_alerts.OTHER_NAV
