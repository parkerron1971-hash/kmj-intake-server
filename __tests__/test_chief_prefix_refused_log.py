"""The early sentence check logs which sentence it held, so the next call can be read.

Kevin's second test call, 2026-11-29 (kai/reviews/chief-test-call-2.md): both turns' first sentences were held
early (`[chief prefix review] reason=action_guard`, then `not_supported`), so nothing streamed before the full
review and he heard 11.6 s and 17.3 s of silence. Nothing kept those sentences, so the review couldn't say
which words did it.

Pins:
  * the line is only for the platform owner's own businesses (CHIEF_LOG_REFUSED = owner, the default, from
    the owner answer the replica keeps) or everywhere on `on`; any other church's early-check lines stay
    content-free (test_chief_connected_stream)
  * a held sentence gets one `[chief prefix refused]` line: request, reason, the sentence's first 120
    characters with figures as #, and for action_guard the words that read as work done
  * a sentence that streams gets no line; the line never costs the answer
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402

import chief_truth as truth  # noqa: E402
import member_asks  # noqa: E402

BIZ = "009e9a2c-0000-4000-8000-000000000001"


@pytest.fixture(autouse=True)
def _log_on(monkeypatch):
    monkeypatch.setenv("CHIEF_LOG_REFUSED", "on")


def _refused(caplog, prefix, monkeypatch=None, reviewer=None, business_id=BIZ):
    if reviewer is not None:
        monkeypatch.setattr(truth, "review_reply", reviewer)
    caplog.clear()
    with caplog.at_level("INFO", logger="chief.truth"):
        ok = asyncio.run(truth.review_stream_prefix(None, prefix, sources={}, message="What can you do?",
                                                    business_id=business_id))
    rows = [json.loads(r.getMessage().split("[chief prefix refused] ", 1)[1])
            for r in caplog.records if "[chief prefix refused]" in r.getMessage()]
    return ok, rows


def test_work_done_is_logged_with_the_words_that_read_as_done(caplog):
    ok, rows = _refused(caplog, "Sure. I changed the leaders map for you.")
    assert not ok and len(rows) == 1
    assert rows[0]["reason"] == "action_guard"
    assert rows[0]["sentence"] == "I changed the leaders map for you."
    assert rows[0]["words"].lower() in ("changed", "i changed")


def test_the_sentence_is_kept_short_with_figures_hidden(caplog):
    long = ("You gave $1,250 on the 22nd and you can reach Gloria at gloria@example.org or "
            "https://example.org/x, and " + "then more words " * 20 + "until the end.")
    ok, rows = _refused(caplog, long)
    assert not ok and rows
    s = rows[0]["sentence"]
    assert len(s) <= truth.REFUSED_SENTENCE_CHARS
    assert "1,250" not in s and "22" not in s and "$#,###" in s
    assert "gloria@example.org" not in s and "[email]" in s and "[link]" in s


def test_a_sentence_that_streams_gets_no_line(caplog, monkeypatch):
    async def reviewer(client, system, messages, **kwargs):
        payload = json.loads(messages[0]["content"])
        cap = payload["sources"].get("system:chief_actions")
        line = next(ln for ln in cap["text"].splitlines() if ln.startswith("- "))
        return json.dumps({"supported": True, "source_id": "system:chief_actions",
                           "quote": line.split(": ", 1)[1][:40]})

    ok, rows = _refused(caplog, "I can ask someone into a leader role, and they say yes on their member page.",
                        monkeypatch, reviewer)
    assert ok and rows == []


def test_a_held_sentence_logs_the_reason_the_check_gave(caplog, monkeypatch):
    async def reviewer(client, system, messages, **kwargs):
        return json.dumps({"supported": False, "source_id": "", "quote": ""})

    ok, rows = _refused(caplog, "I can ask someone into a leader role.", monkeypatch, reviewer)
    assert not ok and rows and rows[0]["reason"] == "not_supported"
    assert rows[0]["sentence"] == "I can ask someone into a leader role." and "words" not in rows[0]


def test_the_log_line_never_costs_the_answer(caplog, monkeypatch):
    def boom(prefix):
        raise RuntimeError("log is gone")
    monkeypatch.setattr(truth, "_log_refused", boom)
    ok, _ = _refused(caplog, "I changed the leaders map.")
    assert ok is False


def test_by_default_only_the_platform_owners_own_business_logs_the_sentence(caplog, monkeypatch):
    monkeypatch.delenv("CHIEF_LOG_REFUSED", raising=False)
    monkeypatch.setattr(member_asks, "_OWNER_CACHE", {})
    _, rows = _refused(caplog, "I changed the leaders map.")
    assert rows == [], "nothing kept: no read, no line"
    import time
    member_asks._OWNER_CACHE[BIZ] = (time.monotonic(), False)
    assert _refused(caplog, "I changed the leaders map.")[1] == [], "another owner's church: content-free"
    member_asks._OWNER_CACHE[BIZ] = (time.monotonic(), True)
    assert len(_refused(caplog, "I changed the leaders map.")[1]) == 1, "the platform owner's own"
    assert _refused(caplog, "I changed the leaders map.", business_id=None)[1] == []


def test_off_never_logs_the_sentence(caplog, monkeypatch):
    monkeypatch.setenv("CHIEF_LOG_REFUSED", "off")
    assert _refused(caplog, "I changed the leaders map.")[1] == []
