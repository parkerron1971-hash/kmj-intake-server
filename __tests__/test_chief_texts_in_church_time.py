"""
test_chief_texts_in_church_time.py: Chief reads a text's time on the church's own clock.

Kevin's thirteenth test call (2026-12-06). Thank-you texts that went out at 12:02 PM in Michigan were listed
in Chief's TEXT MESSAGES block as "2026-12-06T17:02" (the stored UTC time), and Chief told him they went out
"around 5 PM". The block now says "Sun Dec 6, 12:02 PM", and says which clock; without the church's clock it
labels the time UTC instead of leaving a bare 17:02. A made-up church and made-up people.
"""
from __future__ import annotations

import asyncio
import pathlib
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

import chief_of_staff as cos  # noqa: E402

_BIZ = {"id": "biz-tz-1", "name": "Grace Hill Church", "type": "church", "owner_id": "user-tz-1",
        "settings": {}, "created_at": "2026-01-01T00:00:00Z"}
_TEXTS = [
    {"id": "t2", "direction": "inbound", "phone_number": "+15550100002", "message": "Thank you!",
     "status": "received", "created_at": "2026-12-06T17:08:41.52+00:00", "read": False, "contact_id": None},
    {"id": "t1", "direction": "outbound", "phone_number": "+15550100002", "message": "Thanks for visiting today.",
     "status": "delivered", "created_at": "2026-12-06T17:02:13.123456+00:00", "read": True, "contact_id": None},
]


def test_a_text_time_is_said_on_the_churchs_clock():
    assert cos._text_when("2026-12-06T17:02:13.123456+00:00", "America/Detroit") == "Sun Dec 6, 12:02 PM"
    assert cos._text_when("2026-12-06T04:30:00Z", "America/Detroit") == "Sat Dec 5, 11:30 PM"
    assert cos._text_when("2026-07-04T15:05:00+00:00", "America/Los_Angeles") == "Sat Jul 4, 8:05 AM"


def test_without_the_churchs_clock_the_time_says_it_is_utc():
    assert cos._text_when("2026-12-06T17:02:13+00:00", None) == "2026-12-06 17:02 UTC"
    assert cos._text_when("2026-12-06T17:02:13+00:00", "Not/AZone") == "2026-12-06 17:02 UTC"
    assert cos._text_when("", "America/Detroit") == ""
    assert cos._text_when("not a time", "America/Detroit") == "not a time"


def test_the_text_block_shows_the_churchs_time_and_names_the_clock():
    block = cos._format_sms_block({"sms_messages": _TEXTS, "clock_zone": "America/Detroit"})
    assert "(Sun Dec 6, 12:02 PM)" in block and "(Sun Dec 6, 12:08 PM)" in block
    assert "17:02" not in block and "17:08" not in block
    assert "church's own clock (America/Detroit)" in block
    bare = cos._format_sms_block({"sms_messages": _TEXTS})
    assert "(2026-12-06 17:02 UTC)" in bare and "Times are UTC" in bare


@pytest.fixture
def gathered(monkeypatch):
    """The real _gather_context against a church with two texts, its clock read as Michigan's."""
    import chief_memory_semantic
    import sb_clients
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-key")

    async def _sb(client, method, path, body=None):
        if path.startswith("/businesses"):
            return [dict(_BIZ)]
        if path.startswith("/sms_messages"):
            return [dict(t) for t in _TEXTS]
        return []

    async def _count(client, path):
        return 0

    monkeypatch.setattr(cos, "_sb", _sb)
    monkeypatch.setattr(cos, "_sb_count", _count)
    for name in ("sb_get_as_service", "sb_get_current_context", "sb_get_as_user", "sb_get_as_anon"):
        monkeypatch.setattr(sb_clients, name, lambda *a, **k: [])
    for name in ("sb_patch_as_service", "sb_post_as_service", "sb_patch_current_context",
                 "sb_post_current_context"):
        monkeypatch.setattr(sb_clients, name, lambda *a, **k: None)
    monkeypatch.setattr(chief_memory_semantic, "match", lambda *a, **k: [])
    seen = []

    def _clock(biz_id, biz=None):
        seen.append((biz_id, (biz or {}).get("id")))
        return ZoneInfo("America/Detroit")

    monkeypatch.setattr(cos, "_business_clock", _clock)
    return seen


def test_a_turn_carries_the_churchs_clock_into_its_text_block(gathered):
    ctx = asyncio.run(cos._gather_context(None, _BIZ["id"], query_text="Did anyone text back?"))
    assert ctx["clock_zone"] == "America/Detroit"
    assert gathered and gathered[0] == (_BIZ["id"], _BIZ["id"]), "read from the turn's own business row"
    assert "(Sun Dec 6, 12:02 PM)" in cos._format_sms_block(ctx)


def test_a_clock_that_cannot_be_read_leaves_the_turn_whole(gathered, monkeypatch):
    def _broken(biz_id, biz=None):
        raise RuntimeError("profile read failed")

    monkeypatch.setattr(cos, "_business_clock", _broken)
    ctx = asyncio.run(cos._gather_context(None, _BIZ["id"], query_text="Did anyone text back?"))
    assert ctx.get("business") and ctx["clock_zone"] is None
    assert "(2026-12-06 17:02 UTC)" in cos._format_sms_block(ctx)
