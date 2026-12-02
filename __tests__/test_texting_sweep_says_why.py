"""The texting sweep says what it did, where Railway's log shows it (2026-12-01).

A church's brand was approved at 19:11 UTC and its campaign was never sent.
For hours the sweep left no trace: texting_registration's warnings had no
handler of their own, and platform_watchdog's ring on the root logger kept
Python's last-resort printer from running, so they reached only the worker's
memory. Pinned here:
  1. The texting loggers print for themselves (and still reach the ring),
     with phone numbers down to their last four.
  2. Every sweep run logs one line, and every registration one line: where
     it went and why it stopped there. Every way out of advance() says why.
  3. A failure is said, never raised, and never counted as moved.
  4. The sweep job still runs when it starts late.
"""
from __future__ import annotations

import asyncio
import logging
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import texting_isv  # noqa: E402
import texting_registration as tr  # noqa: E402

BIZ = "0a1b2c3d-4e5f-4a6b-8c7d-8e9f0a1b2c3d"
BUSINESS = {"id": BIZ, "name": "Northside Cuts", "owner_id": "u1", "settings": {}}
SENT = {"account_sid": "AC" + "2" * 32, "brand_sid": "BN1", "service_sid": "MG1", "campaign_words": {}}


def run(x):
    return asyncio.run(x)


@pytest.fixture
def rig(monkeypatch):
    """One registration on its way, a fake Twilio, and a recorded owner."""
    state = {"row": {"status": "brand_pending", "twilio": dict(SENT)}, "told": []}

    def patch(bid, fields, *, when=None):
        if when and state["row"].get("status") not in when:
            return []
        state["row"].update(fields)
        return [dict(state["row"])]

    async def tell(biz, status, reasons=None, **kw):
        state["told"].append(status)
        return {}

    async def not_sample(bid):
        return False

    import sample_church
    monkeypatch.setattr(sample_church, "is_sample_async", not_sample)
    monkeypatch.setattr(tr, "_patch", patch)
    monkeypatch.setattr(tr, "_tell_owner", tell)
    monkeypatch.setattr(tr, "_saver", lambda bid: (lambda t: None))
    monkeypatch.setattr(tr, "registration", lambda bid: state["row"])
    monkeypatch.setattr(tr, "_business", lambda bid: BUSINESS)
    monkeypatch.setattr(tr, "_read", lambda path: [{"business_id": BIZ, "status": state["row"]["status"]}])
    return state


def _lines(caplog):
    return [r.getMessage() for r in caplog.records if r.name == "texting_registration"]


# ── 1. the loggers print for themselves ──────────────────────────────

@pytest.mark.parametrize("name", ["texting_registration", "texting_isv"])
def test_the_texting_loggers_print_for_themselves_and_still_reach_the_ring(name):
    log = logging.getLogger(name)
    assert any(isinstance(h, logging.StreamHandler) for h in log.handlers), \
        "a handler of its own: the root ring stops Python's last-resort printer"
    assert log.propagate and log.isEnabledFor(logging.INFO)


def test_visible_logger_adds_its_handler_once():
    a = texting_isv.visible_logger("texting_test_once")
    b = texting_isv.visible_logger("texting_test_once")
    assert a is b and len(a.handlers) == 1


@pytest.mark.parametrize("raw,shown", [
    ("+15555550123", "…0123"),
    ("call (915) 278-2000 now", "call …2000 now"),
    ("to 231-555-0100.", "to …0100."),
    ("5555550123", "…0123"),
])
def test_phone_numbers_are_masked_to_their_last_four(raw, shown):
    assert texting_isv.masked(raw) == shown


@pytest.mark.parametrize("kept", [
    "AC" + "1234" * 8, "BN" + "5678" * 8,
    "2026-12-01T19:11:20Z", "400 21717: Message samples are too short", "1 registration(s)",
])
def test_ids_dates_and_codes_are_left_alone(kept):
    assert texting_isv.masked(kept) == kept


def test_the_printed_line_is_masked():
    fmt = tr.logger.handlers[0].formatter
    rec = logging.LogRecord("texting_registration", logging.WARNING, __file__, 1,
                            "refused: %s", ("The number +15555550123 isn't valid",), None)
    out = fmt.format(rec)
    assert "…0123" in out and "5555550123" not in out


# ── 2. every run and every registration says what happened ───────────

def test_a_refused_campaign_is_said_in_the_sweeps_line(rig, monkeypatch, caplog):
    def refused(t, save):
        raise texting_isv.TwilioRefused(400, 21717, "Message samples are too short")

    monkeypatch.setattr(texting_isv, "check", refused)
    with caplog.at_level(logging.INFO, logger="texting_registration"):
        assert run(tr.sweep_tick()) == {"checked": 1, "moved": 0}
    lines = _lines(caplog)
    assert "texting sweep: 1 registration(s) on their way" in lines
    assert any(l.startswith("texting sweep: 0a1b2c3d brand_pending -> brand_pending: Twilio refused the next step "
                            "(400 21717: Message samples are too short)") for l in lines), lines


def test_a_sent_campaign_is_said_and_counted(rig, monkeypatch, caplog):
    def sends(t, save):
        t["campaign_sid"] = "QE1"
        return {"stage": "campaign", "reasons": []}

    monkeypatch.setattr(texting_isv, "check", sends)
    with caplog.at_level(logging.INFO, logger="texting_registration"):
        assert run(tr.sweep_tick()) == {"checked": 1, "moved": 1}
    said = [l for l in _lines(caplog) if "0a1b2c3d" in l]
    assert said == ["texting sweep: 0a1b2c3d brand_pending -> campaign_pending: brand approved: the campaign was "
                    "sent to Twilio; Twilio: the campaign is in the carriers' review"]
    assert rig["told"] == ["campaign_pending"]


def test_a_brand_still_in_review_says_so(rig, monkeypatch, caplog):
    monkeypatch.setattr(texting_isv, "check", lambda t, save: {"stage": "brand", "reasons": []})
    with caplog.at_level(logging.INFO, logger="texting_registration"):
        run(tr.sweep_tick())
    assert "texting sweep: 0a1b2c3d brand_pending -> brand_pending: Twilio: the brand is still in review" \
        in _lines(caplog)


def test_a_run_with_nothing_on_its_way_still_says_it_ran(rig, monkeypatch, caplog):
    monkeypatch.setattr(tr, "_read", lambda path: [])
    with caplog.at_level(logging.INFO, logger="texting_registration"):
        assert run(tr.sweep_tick()) == {"checked": 0, "moved": 0}
    assert _lines(caplog) == ["texting sweep: 0 registration(s) on their way"]


def test_an_unreadable_list_is_said(rig, monkeypatch, caplog):
    def boom(path):
        raise RuntimeError("read failed")

    monkeypatch.setattr(tr, "_read", boom)
    with caplog.at_level(logging.INFO, logger="texting_registration"):
        assert run(tr.sweep_tick()) == {"read": False}
    assert _lines(caplog) == ["texting sweep: couldn't read the registrations"]


def _why(monkeypatch, **over):
    notes = []
    for name, value in over.items():
        monkeypatch.setattr(tr, name, value)
    new = run(tr.advance(BIZ, notes))
    return new, notes


def test_every_way_out_of_advance_says_why(rig, monkeypatch):
    def unreadable(bid):
        raise RuntimeError("read failed")

    assert _why(monkeypatch, registration=unreadable) == (None, ["couldn't read its registration or the business"])
    assert _why(monkeypatch, registration=lambda bid: None) == (None, ["no registration"])
    monkeypatch.setattr(tr, "registration", lambda bid: rig["row"])
    assert _why(monkeypatch, _business=lambda bid: None) == (None, ["no such business"])
    monkeypatch.setattr(tr, "_business", lambda bid: BUSINESS)

    import sample_church

    async def sample(bid):
        return True

    monkeypatch.setattr(sample_church, "is_sample_async", sample)
    assert _why(monkeypatch) == (None, ["a sample church: never registered"])

    async def not_sample(bid):
        return False

    monkeypatch.setattr(sample_church, "is_sample_async", not_sample)
    rig["row"] = {"status": "brand_pending", "twilio": {}}
    assert _why(monkeypatch) == ("brand_pending", ["no brand on record to ask Twilio about"])
    rig["row"] = {"status": "submitted", "updated_at": tr._now().isoformat(), "twilio": {}}
    assert _why(monkeypatch) == ("submitted", ["a send is under way"])
    rig["row"] = {"status": "draft", "twilio": {}}
    assert _why(monkeypatch) == ("draft", ["draft: nothing for the sweep to do"])


def test_twilio_down_is_said_as_paused(rig, monkeypatch):
    def down(t, save):
        raise texting_isv.TwilioDown("GET BrandRegistrations: 503")

    monkeypatch.setattr(texting_isv, "check", down)
    assert _why(monkeypatch) == ("brand_pending", [
        "paused, Twilio or our database didn't answer (GET BrandRegistrations: 503)"])


def test_a_rejection_carries_twilios_reasons(rig, monkeypatch):
    monkeypatch.setattr(texting_isv, "check",
                        lambda t, save: {"stage": "failed", "reasons": ["Opt-in names a different business."]})
    assert _why(monkeypatch) == ("failed", ["Twilio: not approved: Opt-in names a different business."])


# ── 3. a failure is said, never raised, never counted ────────────────

def test_a_failure_is_said_and_ends_where_it_began(rig, monkeypatch, caplog):
    def broken(t, save):
        raise KeyError("campaign_words")

    monkeypatch.setattr(texting_isv, "check", broken)
    with caplog.at_level(logging.INFO, logger="texting_registration"):
        assert run(tr.sweep_tick()) == {"checked": 1, "moved": 0}
    assert any(l.startswith("texting sweep failed for 0a1b2c3d: ") for l in _lines(caplog))


def test_twilios_ping_says_what_it_did_too(rig, monkeypatch, caplog):
    monkeypatch.setattr(texting_isv, "check", lambda t, save: {"stage": "brand", "reasons": []})
    with caplog.at_level(logging.INFO, logger="texting_registration"):
        assert run(tr._advance_and_say(BIZ, "status ping")) == "brand_pending"
    assert "texting status ping: 0a1b2c3d ? -> brand_pending: Twilio: the brand is still in review" in _lines(caplog)


# ── 4. a late start still runs ───────────────────────────────────────

def test_the_sweep_job_runs_when_it_starts_late():
    src = (pathlib.Path(__file__).resolve().parent.parent / "kmj_intake_automation.py").read_text(encoding="utf-8")
    at = src.index('id="texting_registration_sweep"')
    call = src[src.rindex("scheduler.add_job(", 0, at): src.index(")\n", at)]
    assert "misfire_grace_time=600" in call and "coalesce=True" in call and "max_instances=1" in call
