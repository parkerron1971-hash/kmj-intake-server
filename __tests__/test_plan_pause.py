"""A paused church is read-only, and one check says so (plan_pause.py).

Kevin, 2026-11-30, "pause with limits": while a plan is paused the church
can look at everything, take gifts, keep its public site and export its
data. Chief and all AI, outgoing texts and emails, adding or editing
anything, inviting office logins, clips and live streaming, website edits,
the bank-feed sync and kids check-in all wait until it resumes. Each
stopped thing is shown refusing here, and each kept thing working. Ids
and names are made up."""
from __future__ import annotations

import asyncio
import inspect
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

import plan_pause as pp

PAUSED = "0a0a0a0a-0000-4000-8000-00000000000a"
OPEN = "0b0b0b0b-0000-4000-8000-00000000000b"
SOON = "0c0c0c0c-0000-4000-8000-00000000000c"      # paused, but its paid period hasn't ended
PERSON = "0d0d0d0d-0000-4000-8000-00000000000d"    # some other row's id, never a business
NOW = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)
UNTIL = datetime(2027, 2, 15, 17, 0, tzinfo=timezone.utc)


def _row(business_id, starts, until=UNTIL):
    return {"business_id": business_id, "subscription_id": "sub_1", "starts_at": starts.isoformat(),
            "until": until.isoformat(), "months": 2, "by": "owner"}


@pytest.fixture
def paused(monkeypatch):
    """One paused church, one about to pause, one untouched; the table is
    faked at the one read plan_pause makes."""
    w = {"rows": [_row(PAUSED, NOW - timedelta(days=5)), _row(SOON, NOW + timedelta(days=5))],
         "reads": [], "fail": False}

    def get(path, **k):
        w["reads"].append(path)
        if w["fail"]:
            raise RuntimeError("database is down")
        assert path.startswith("/plan_pauses?business_id=in.(") and "ended_at=is.null" in path
        return [r for r in w["rows"] if r["business_id"] in path]

    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(pp, "_now", lambda: NOW)
    monkeypatch.delenv("PLAN_PAUSE_LIMITS", raising=False)
    pp.forget()
    yield w
    pp.forget()


# ─── The one check ───────────────────────────────────────────────────

def test_the_window_is_the_unpaid_months_and_time_decides(paused):
    assert pp.is_paused(PAUSED) and not pp.is_paused(OPEN)
    # Paid to the end of its period: everything works until then.
    assert not pp.is_paused(SOON) and pp.state_of(pp.window(SOON)) == "scheduled"
    assert pp.is_paused(SOON, NOW + timedelta(days=6))
    # The day the next bill is due it is whole again, with nothing to run.
    assert pp.is_paused(PAUSED, UNTIL - timedelta(minutes=1))
    assert not pp.is_paused(PAUSED, UNTIL)


def test_the_refusal_is_friendly_and_says_how_to_resume(paused):
    with pytest.raises(HTTPException) as caught:
        pp.refuse(PAUSED, "ai")
    assert caught.value.status_code == 409
    d = caught.value.detail
    assert d["error"] == "plan_paused" and d["what"] == "ai" and d["until"] == "2027-02-15T17:00:00Z"
    assert d["message"] == "Your plan is paused until Monday, February 15. Resume now to turn everything back on."
    assert d["resume_url"].endswith("/?settings=billing")
    pp.refuse(OPEN, "ai")
    pp.refuse(SOON, "ai")
    pp.refuse(None, "ai")
    asyncio.run(pp.refuse_async(OPEN, "ai"))
    with pytest.raises(HTTPException):
        asyncio.run(pp.refuse_async(PAUSED, "ai"))


def test_the_banner_words_for_paused_and_about_to_pause(paused):
    now = pp.describe(PAUSED)
    assert now["state"] == "paused" and now["until"] == "2027-02-15T17:00:00Z" and now["months"] == 2
    assert now["message"].startswith("Your plan is paused until Monday, February 15.")
    soon = pp.describe(SOON)
    assert soon["state"] == "scheduled"
    assert soon["message"] == ("Your plan pauses on Friday, December 25 and starts again on Monday, "
                               "February 15. Everything works as usual until then.")
    assert pp.describe(OPEN) is None


def test_reads_are_remembered_briefly_and_fail_open(paused):
    for _ in range(5):
        pp.is_paused(PAUSED)
        pp.is_paused(OPEN)
    assert len(paused["reads"]) == 2, "one read an id, then memory"
    pp.forget()
    paused["fail"] = True
    assert not pp.is_paused(PAUSED), "an unreadable answer refuses nobody"
    assert pp.guard([PAUSED], "POST", "/contacts") is None
    pp.forget()
    paused["fail"] = False
    assert pp.is_paused(PAUSED)
    assert not pp.is_paused("not-an-id") and not pp.is_paused("")


def test_the_switch_turns_every_refusal_off(paused, monkeypatch):
    monkeypatch.setenv("PLAN_PAUSE_LIMITS", "off")
    assert not pp.is_paused(PAUSED) and pp.guard([PAUSED], "POST", "/contacts") is None
    pp.refuse(PAUSED, "ai")
    pp.refuse_send("sms", PAUSED)


# ─── The write wall: adding or editing anything stops ────────────────

@pytest.fixture
def client(paused):
    """A small app behind the same ASGI wall production uses."""
    from sample_church_guard import SampleChurchGuard
    app = FastAPI()

    @app.api_route("/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def anything(rest: str, request: Request):
        raw = await request.body()
        return {"reached": "/" + rest, "bytes": len(raw)}

    app.add_middleware(SampleChurchGuard)
    return TestClient(app)


STOPPED = [
    ("POST", "/contacts", {"business_id": PAUSED, "name": "Ruth"}),                 # adding a person
    ("PUT", f"/church/groups/{PERSON}/leads", {"business_id": PAUSED}),            # editing a group
    ("POST", "/academy/courses", {"business_id": PAUSED}),                         # a class
    ("POST", "/events", {"biz": PAUSED}),                                          # an event
    ("POST", f"/worship/services?business_id={PAUSED}", {}),                       # a This Sunday plan
    ("POST", f"/business-users/{PAUSED}/invite", {"email": "new@example.org"}),    # inviting an office login
    ("POST", "/sites/publish", {"business_id": PAUSED}),                           # website edits
    ("PATCH", "/stream-relay/settings", {"business_id": PAUSED}),                  # live streaming settings
    ("POST", "/clips/find", {"business_id": PAUSED}),                              # sermon clips
    ("POST", "/plaid/sync", {"business_id": PAUSED}),                              # the bank feed, by hand
    ("POST", "/agents/chief/chat", {"business_id": PAUSED, "message": "hi"}),      # Chief
    ("POST", "/agents/chief/chat/stream", {"business_id": PAUSED, "message": "hi"}),
    ("POST", "/sms/broadcast", {"business_id": PAUSED}),                           # bulk texts
    ("DELETE", f"/contacts/{PERSON}?business_id={PAUSED}", None),
    ("POST", "/kids/checkin", {"business_id": PAUSED}),                            # a NEW kids check-in
    # Under /billing, but they sell something: free with the bills voided.
    ("POST", "/billing/church/extra-logins", {"business_id": PAUSED}),
    ("POST", "/billing/church/extra-storage", {"business_id": PAUSED}),
    ("POST", "/billing/church/move", {"business_id": PAUSED}),
]

KEPT = [
    ("POST", f"/giving/{PAUSED}/gifts", {"amount": 50}),                           # a recorded gift
    ("POST", "/giving-deposits/match", {"business_id": PAUSED}),
    ("POST", "/church/giving/pledges", {"business_id": PAUSED}),
    ("POST", "/public/giving/first-light/checkout", {"business_id": PAUSED}),      # the give page
    ("POST", "/payments/refund", {"business_id": PAUSED}),                         # the church's own Stripe
    ("POST", "/billing/cancel/keep", {"business_id": PAUSED}),                     # Resume now
    ("POST", "/billing/portal", {"business_id": PAUSED}),
    ("POST", "/platform/billing/resume", {"business_id": PAUSED}),                 # Kevin, from Mission Control
    ("DELETE", f"/account/business/{PAUSED}", None),                               # leaving is still theirs
    ("POST", "/support/tickets", {"business_id": PAUSED}),                         # writing to us
    # A child who was checked in is always given back (M-12 review).
    ("POST", "/kids/checkout/lookup", {"business_id": PAUSED}),
    ("POST", "/kids/checkout", {"business_id": PAUSED}),
    ("DELETE", f"/kids/checkins/{PERSON}?business_id={PAUSED}", None),
]


@pytest.mark.parametrize("method,path,body", STOPPED)
def test_a_write_that_names_a_paused_church_is_refused(client, method, path, body):
    r = client.request(method, path, json=body)
    assert r.status_code == 409, (method, path)
    d = r.json()["detail"]
    assert d["error"] == "plan_paused" and "Resume now" in d["message"] and d["resume_url"]


@pytest.mark.parametrize("method,path,body", KEPT)
def test_giving_billing_and_leaving_still_work_while_paused(client, method, path, body):
    r = client.request(method, path, json=body)
    assert r.status_code == 200 and r.json()["reached"] == path.split("?")[0], (method, path)


def test_reading_everything_still_works_while_paused(client):
    for path in (f"/contacts?business_id={PAUSED}", f"/reports/{PAUSED}/giving", "/account/export",
                 f"/public/site/{PAUSED}", f"/bookkeeping/overview?biz={PAUSED}"):
        assert client.get(path).status_code == 200, path
    # A POST that only reads (a search, a preview) is a read.
    import sample_church
    read_post = next(iter(sample_church.READ_POSTS)).replace("{business_id}", PAUSED)
    read_post = "/".join(PAUSED if seg.startswith("{") else seg for seg in read_post.split("/")).rstrip("*").rstrip("/")
    assert client.post(read_post, json={"business_id": PAUSED}).status_code == 200, read_post


def test_other_churches_and_a_church_not_yet_paused_are_untouched(client):
    for method, path, body in STOPPED:
        for other in (OPEN, SOON):
            p = path.replace(PAUSED, other)
            b = {k: (other if v == PAUSED else v) for k, v in (body or {}).items()} or None
            assert client.request(method, p, json=b).status_code == 200, (method, p)


def test_the_body_reaches_the_route_byte_for_byte(client):
    raw = b'{"business_id": "%s",  "name": "Ruth"}' % OPEN.encode()
    r = client.post("/contacts", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 200 and r.json()["bytes"] == len(raw)


def test_a_sample_church_is_still_refused_its_own_way(client, monkeypatch):
    import sample_church
    monkeypatch.setattr(sample_church, "prime", lambda ids: None)
    monkeypatch.setattr(sample_church, "is_sample", lambda i: i == OPEN)
    monkeypatch.setattr(sample_church, "_KIND", {})
    r = client.post("/contacts", json={"business_id": OPEN})
    assert r.status_code == 409 and r.json()["detail"]["error"] == "sample_church"


# ─── Chief and all AI ────────────────────────────────────────────────

def test_chief_and_every_ai_gate_refuse(paused):
    import billing_limits
    with pytest.raises(HTTPException) as caught:
        billing_limits.require_units(PAUSED)
    assert caught.value.status_code == 409 and caught.value.detail["error"] == "plan_paused"
    # The answer every background AI job reads.
    assert billing_limits.chief_can_send(PAUSED) is False
    import ai_proxy
    import chief_keep_warm
    assert 'plan_pause.refuse_async(str(_cap_biz), "ai")' in inspect.getsource(ai_proxy)
    assert "plan_pause.skip(business_id)" in inspect.getsource(chief_keep_warm)


def test_background_ai_stops_at_the_one_seam_every_job_calls_through(paused, monkeypatch):
    """M-12 review, must-fix 3: the morning brief, insights, study drafts,
    captions and covers call llm_call with no route in front of them."""
    import billing_context
    import llm_call
    import sample_church
    monkeypatch.setattr(sample_church, "sample_chief_allowed", lambda: False)
    monkeypatch.setattr(sample_church, "spend_refused", lambda b: False)

    async def not_a_sample(b):
        return False
    monkeypatch.setattr(sample_church, "is_sample_async", not_a_sample)
    assert llm_call._sample_refused(PAUSED) is True
    assert llm_call._sample_refused(OPEN) is False and llm_call._sample_refused(SOON) is False
    assert asyncio.run(llm_call._sample_refused_async(PAUSED)) is True
    assert asyncio.run(llm_call._sample_refused_async(OPEN)) is False
    # A job that only set the billing tenant is refused too.
    with billing_context.bill_to(PAUSED):
        assert llm_call._sample_refused(None) is True
    assert llm_call._sample_refused(None) is False
    # And the refusal is a response every caller already handles.
    assert llm_call._refused_response().status_code == 403
    # Every job that only asks the spend guard.
    import spend_guard
    monkeypatch.setattr(spend_guard, "_enabled", lambda: True)
    assert spend_guard.over_budget(PAUSED) is True


def test_voice_transcription_and_reading_aloud_ask_for_themselves():
    """The wall is HTTP and reads JSON: a websocket and a form upload never
    reach it."""
    import devotional_voice
    import speech_stream
    import voice_stream
    import whisper_proxy
    assert "plan_pause.skip_async(biz)" in inspect.getsource(voice_stream)
    assert "plan_pause.skip_async(biz)" in inspect.getsource(speech_stream)
    assert 'plan_pause.refuse_async(business_id, "ai")' in inspect.getsource(whisper_proxy.transcribe)
    assert 'plan_pause.skip_async(biz["id"])' in inspect.getsource(devotional_voice.listen)


def test_no_pause_is_remembered_longer_and_a_dead_table_is_asked_rarely(paused, monkeypatch):
    import time as _time
    clock = {"t": 1000.0}
    monkeypatch.setattr(_time, "monotonic", lambda: clock["t"])
    pp.forget()
    pp.is_paused(OPEN)
    pp.is_paused(PAUSED)
    reads = len(paused["reads"])
    clock["t"] += pp.TTL + 1
    pp.is_paused(OPEN)
    pp.is_paused(PAUSED)
    assert len(paused["reads"]) == reads + 1, "a paused church is re-read; 'no pause' is kept five minutes"
    clock["t"] += pp.NO_TTL
    pp.is_paused(OPEN)
    assert len(paused["reads"]) == reads + 2
    # The table missing (or the database down): one read, then quiet.
    pp.forget()
    paused["fail"] = True
    before = len(paused["reads"])
    for i in range(50):
        pp.guard([f"0f0f0f0f-0000-4000-8000-{i:012d}"], "POST", "/contacts")
    assert len(paused["reads"]) == before + 1
    # And the memory is bounded however many ids a write names.
    pp.forget()
    paused["fail"] = False
    monkeypatch.setattr(pp, "MOST_KEPT", 40)
    for i in range(200):
        pp.is_paused(f"0f0f0f0f-0000-4000-8000-{i:012d}")
    assert len(pp._cache) <= 41


# ─── Outgoing texts and emails ───────────────────────────────────────

def test_texts_and_emails_for_a_paused_church_are_not_sent(paused):
    import sample_church
    for channel in ("sms", "email"):
        with pytest.raises(sample_church.SendRefused):
            pp.refuse_send(channel, PAUSED)
        with pytest.raises(sample_church.SendRefused):
            asyncio.run(pp.refuse_send_async(channel, PAUSED))
        pp.refuse_send(channel, OPEN)
        pp.refuse_send(channel, SOON)
    # The platform's own billing and account mail names no business.
    pp.refuse_send("email", None)
    asyncio.run(pp.refuse_send_async("email", None))


def test_the_text_sender_refuses_before_twilio_is_touched(paused, monkeypatch):
    import sample_church
    import twilio_sms
    monkeypatch.setattr(sample_church, "refuse_send", lambda *a, **k: None)
    monkeypatch.setattr(twilio_sms, "platform_number", lambda: (_ for _ in ()).throw(AssertionError("reached Twilio")))
    with pytest.raises(sample_church.SendRefused) as caught:
        twilio_sms.send_sms("+13125550199", "Sunday at 10", business_id=PAUSED)
    assert "paused" in str(caught.value)


def test_the_email_senders_ask_the_same_check():
    import church_mail
    import email_sender
    src = inspect.getsource(email_sender.send_via_resend)
    assert 'await plan_pause.refuse_send_async("email", business_id)' in src
    assert 'await plan_pause.refuse_send_async("email", _routed["id"])' in src, "a routed reply-to names a business too"
    assert src.index("plan_pause.refuse_send_async") < src.index('os.environ.get("RESEND_API_KEY")')
    assert 'plan_pause.refuse_send_async("email", business_id)' in inspect.getsource(church_mail)


def test_a_gifts_receipt_and_a_giving_statement_still_go(paused):
    import contextvars
    import giving_router
    import giving_statement_mail

    def in_a_gift():
        pp.keep_for_this_task()
        pp.refuse_send("email", PAUSED)
        pp.refuse_send("sms", PAUSED)
        asyncio.run(pp.refuse_send_async("email", PAUSED))
    contextvars.copy_context().run(in_a_gift)
    # And it never reaches another request.
    import sample_church
    with pytest.raises(sample_church.SendRefused):
        pp.refuse_send("email", PAUSED)
    assert "plan_pause.keep_for_this_task()" in inspect.getsource(giving_router.send_gift_receipt)
    assert "plan_pause.keep_for_this_task()" in inspect.getsource(giving_statement_mail)


# ─── Clips, live streaming, the bank feed, kids check-in ─────────────

def test_clips_and_videos_are_not_made(paused):
    import clip_finder
    import video_studio_worker
    assert "plan_pause.skip(run.get('business_id'))" in inspect.getsource(clip_finder)
    assert "plan_pause.skip(job.get('business_id'))" in inspect.getsource(video_studio_worker)


def test_the_relay_takes_no_stream_from_a_paused_church():
    import stream_relay_router as sr
    src = inspect.getsource(sr.church_from_stream_key)
    assert 'plan_pause.skip(rows[0].get("business_id"))' in src
    assert src.index("unknown stream key") < src.index("plan_pause.skip"), "a bad key learns nothing about a pause"


def test_the_bank_feed_waits_without_moving_its_cursor(paused, monkeypatch):
    import plaid_router
    # Returns before Plaid's client is built or asked for anything.
    monkeypatch.setattr(plaid_router.plaid_helpers, "get_plaid_client",
                        lambda: (_ for _ in ()).throw(AssertionError("reached Plaid")))
    assert plaid_router._sync_transactions_for_item("item_1", PAUSED, "token") == 0


def test_a_child_is_always_released_and_only_new_check_ins_wait(paused, monkeypatch):
    import kids_station
    import sample_church
    import sb_clients
    token = "t" * 40
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, **k: ([{"id": "st_1", "business_id": PAUSED, "last_seen_at": "9999"}]
                                           if path.startswith("/checkin_stations") else
                                           [_row(PAUSED, NOW - timedelta(days=5))]))
    monkeypatch.setattr(sample_church, "skip_id", lambda business_id: False)
    pp.forget()
    # The station itself still answers: lookup, release and undo all go
    # through this door, and none of them is ever refused.
    st = kids_station.station_from_token(token)
    assert st["business_id"] == PAUSED
    # Only starting a NEW check-in waits, with the way back said.
    with pytest.raises(HTTPException) as caught:
        kids_station.no_new_checkins_while_paused(st)
    assert caught.value.status_code == 409 and caught.value.detail["what"] == "kids_checkin"
    assert "Resume now" in caught.value.detail["message"]
    src = inspect.getsource(kids_station)

    def body_of(route):
        at = src.index(route)
        return src[at:src.index("@router.", at + 10)] if "@router." in src[at + 10:] else src[at:]
    for route in ('@router.post("/station/checkin")', '@router.post("/station/self/find")',
                  '@router.post("/station/self/checkin")'):
        assert "no_new_checkins_while_paused(st)" in body_of(route), route
    for route in ('@router.post("/station/checkout/lookup")', '@router.post("/station/checkout")',
                  '@router.delete("/station/checkins/{checkin_id}")', '@router.get("/station/families")',
                  '@router.post("/station/unlock")'):
        assert "no_new_checkins_while_paused" not in body_of(route), f"{route} must never be refused"
    assert "plan_pause" not in inspect.getsource(kids_station.station_from_token)


# ─── The app is told ─────────────────────────────────────────────────

def test_the_apps_access_read_carries_the_pause():
    import stripe_billing
    src = inspect.getsource(stripe_billing.billing_access)
    assert 'out["pause"] = await _asyncio.to_thread(plan_pause.describe, business.get("id"), fresh=True)' in src


def test_the_apps_read_is_fresh_and_a_resumed_church_is_refused_for_seconds_at_most(paused):
    """After Resume now the app asks at once; another replica must not go on
    saying "paused" from memory (M-12 review, Part 3)."""
    assert pp.describe(PAUSED)["state"] == "paused"
    paused["rows"] = [r for r in paused["rows"] if r["business_id"] != PAUSED]     # resumed elsewhere
    assert pp.describe(PAUSED)["state"] == "paused", "this replica's memory, for a few seconds"
    assert pp.describe(PAUSED, fresh=True) is None, "the app's own read never trusts it"
    assert pp.TTL <= 5.0, "and the write wall catches up within seconds"


# ─── Starting and ending the row ─────────────────────────────────────

def test_the_row_is_written_once_a_church_and_a_failed_write_is_a_no(monkeypatch):
    import sb_clients
    calls = []

    def post(path, body, prefer=None, **k):
        calls.append((path, body, prefer))
        return [body]
    monkeypatch.setattr(sb_clients, "sb_post_as_service", post)
    ok = pp.start(PAUSED, subscription_id="sub_1", starts_at=NOW, until=UNTIL, months=2, by="owner")
    assert ok is True
    (path, body, prefer), = calls
    assert path == "/plan_pauses?on_conflict=business_id" and "return=representation" in prefer
    assert body["starts_at"] == "2026-12-20T15:00:00Z" and body["until"] == "2027-02-15T17:00:00Z"
    assert body["ended_at"] is None and body["by"] == "owner"
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda *a, **k: None)
    assert pp.start(PAUSED, subscription_id="sub_1", starts_at=NOW, until=UNTIL, months=2, by="owner") is False
    assert pp.start("not-an-id", subscription_id="s", starts_at=NOW, until=UNTIL, months=1, by="owner") is False


def test_the_table_is_server_only_and_goes_with_the_business():
    from pathlib import Path
    sql = (Path(__file__).resolve().parent.parent / "supabase" /
           "APPLY-2026-11-30-plan-cancellations.sql").read_text(encoding="utf-8").lower()
    assert "create table if not exists public.plan_pauses" in sql
    assert "references public.businesses(id) on delete cascade" in sql
    assert "alter table public.plan_pauses enable row level security" in sql
    assert "revoke all on public.plan_pauses from public, anon, authenticated" in sql
    import account_lifecycle
    assert "plan_pauses" in account_lifecycle.EXPORT_EXCLUDED
