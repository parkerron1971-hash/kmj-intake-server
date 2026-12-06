# __tests__/test_sms_numbers_inbound.py
#
# Dedicated SMS numbers, phase B (2026-09-02): the To number IS the
# routing, and the business's own line is what it sends from.
#
#   1. A text to a business's own number routes straight to that
#      business — no keyword, no disambiguation, no reply.
#   2. STOP / START / HELP on an own number scope to that business
#      (sms_opt_outs.business_id), never platform-wide.
#   3. A To number nobody claims falls through to the shared path;
#      nothing is dropped.
#   4. sender_for prefers the own active line, else the platform number.
#   5. is_opted_out honors both the platform-wide row and the scoped one.
#   6. The webhook hands To to the router (source-pinned).

from __future__ import annotations

import asyncio
import inspect
import pathlib

import pytest

import sms_routing
import sms_service
import twilio_sms

BIZ_A = "aaaaaaaa-0000-0000-0000-000000000001"
OWN_A = "+15557770001"
PLATFORM = "+15550000000"
CUSTOMER = "+15559998888"


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def routed(monkeypatch):
    """A router whose DB is in memory: BIZ_A owns OWN_A; nothing else
    is bound or claimed. Records every side effect."""
    calls = {"bind": [], "contact": [], "inbound": [], "post": [], "keyword": [], "bindings": []}

    async def business_for_number(client, to):
        return {"business_id": BIZ_A, "status": "active"} if to == OWN_A else None

    async def _bind(client, phone, business_id):
        calls["bind"].append((phone, business_id))

    async def _ensure_contact(client, business_id, phone):
        calls["contact"].append((business_id, phone))

    async def record_inbound_sms(client, **kw):
        calls["inbound"].append(kw)
        return {"id": "m1"}

    async def _sb_post(client, path, body):
        calls["post"].append((path, body))
        return [body]

    async def _biz_name(client, business_id):
        return "Glow Studio"

    async def _keyword_lookup(client, word):
        calls["keyword"].append(word)
        return None

    async def _bindings_for(client, phone):
        calls["bindings"].append(phone)
        return []

    async def _recent_threads(client, phone):
        return {}

    for name, fn in {
        "business_for_number": business_for_number, "_bind": _bind,
        "_ensure_contact": _ensure_contact, "record_inbound_sms": record_inbound_sms,
        "_sb_post": _sb_post, "_biz_name": _biz_name,
        "_keyword_lookup": _keyword_lookup, "_bindings_for": _bindings_for,
        "_recent_threads": _recent_threads,
    }.items():
        monkeypatch.setattr(sms_routing, name, fn)
    monkeypatch.setenv("TWILIO_PLATFORM_NUMBER", PLATFORM)
    return calls


# ─── 1. own number → direct ───────────────────────────────────────────

def test_text_to_own_number_routes_direct(routed):
    res = _run(sms_routing.route_inbound(
        from_number=CUSTOMER, text="hey are you open saturday", to_number=OWN_A))
    assert res == {"action": "routed_direct", "business_id": BIZ_A, "reply": None}
    assert routed["inbound"][0]["business_id"] == BIZ_A
    assert routed["inbound"][0]["text"] == "hey are you open saturday"
    # Bound + contact ensured, so the shared number finds them later too.
    assert routed["bind"] == [(CUSTOMER, BIZ_A)]
    assert routed["contact"] == [(BIZ_A, CUSTOMER)]
    # The keyword/binding machinery never ran.
    assert routed["keyword"] == [] and routed["bindings"] == []


def test_a_keyword_shaped_first_word_still_routes_direct(routed):
    """'GLOW hi' to an own number is a message, not a keyword claim."""
    res = _run(sms_routing.route_inbound(
        from_number=CUSTOMER, text="GLOW hi", to_number=OWN_A))
    assert res["action"] == "routed_direct"
    assert routed["keyword"] == []


# ─── 2. consent words scope to the business ───────────────────────────

def test_stop_on_own_number_is_scoped(routed):
    res = _run(sms_routing.route_inbound(
        from_number=CUSTOMER, text="STOP", to_number=OWN_A))
    assert res["action"] == "opt_out" and res["business_id"] == BIZ_A
    path, body = routed["post"][0]
    assert path.startswith("/sms_opt_outs")
    assert body == {"phone": CUSTOMER, "business_id": BIZ_A}   # NOT null
    assert routed["inbound"] == []


def test_help_on_own_number_names_the_business(routed):
    res = _run(sms_routing.route_inbound(
        from_number=CUSTOMER, text="HELP", to_number=OWN_A))
    assert res["action"] == "help" and res["business_id"] == BIZ_A
    assert "Glow Studio" in res["reply"]
    assert res["reply"].startswith(sms_routing.sender_brand())   # Direct model: platform is the sender
    assert "STOP" in res["reply"]


# ─── 3. unknown To falls through ──────────────────────────────────────

def test_unclaimed_to_number_falls_through_to_shared_path(routed, caplog):
    with caplog.at_level("WARNING", logger="sms_routing"):
        res = _run(sms_routing.route_inbound(
            from_number=CUSTOMER, text="hello", to_number="+15557779999"))
    # Shared path ran: keyword looked up, bindings checked, prompt returned.
    assert res["action"] == "prompt_keyword"
    assert routed["keyword"] == ["HELLO"]
    assert routed["bindings"] == [CUSTOMER]
    assert any("unknown To" in r.message for r in caplog.records)


def test_platform_number_takes_the_shared_path_quietly(routed, caplog):
    with caplog.at_level("WARNING", logger="sms_routing"):
        res = _run(sms_routing.route_inbound(
            from_number=CUSTOMER, text="hello", to_number=PLATFORM))
    assert res["action"] == "prompt_keyword"
    assert not any("unknown To" in r.message for r in caplog.records)


def test_no_to_number_is_the_old_path_exactly(routed):
    """Callers that predate To (tests, tools) see no change."""
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text="hello"))
    assert res["action"] == "prompt_keyword"


# ─── 4. sender_for prefers the own line ───────────────────────────────

def test_sender_for_prefers_own_active_number(monkeypatch):
    monkeypatch.setenv("TWILIO_PLATFORM_NUMBER", PLATFORM)

    async def active_number_for(client, business_id):
        return OWN_A if business_id == BIZ_A else None

    monkeypatch.setattr(sms_service, "active_number_for", active_number_for)
    assert _run(sms_service.sender_for(None, BIZ_A)) == OWN_A
    assert _run(sms_service.sender_for(None, "someone-else")) == PLATFORM
    assert _run(sms_service.sender_for(None, None)) == PLATFORM


def test_sender_for_degrades_to_platform_on_db_blip(monkeypatch):
    monkeypatch.setenv("TWILIO_PLATFORM_NUMBER", PLATFORM)

    async def _sb_get(client, path):
        return None   # what _sb_get returns on any 4xx/5xx or network error

    monkeypatch.setattr(sms_service, "_sb_get", _sb_get)
    assert _run(sms_service.sender_for(None, BIZ_A)) == PLATFORM


# ─── 5. is_opted_out honors the scoped row ────────────────────────────

def test_is_opted_out_query_scopes_to_business(monkeypatch):
    seen = []

    async def _sb_get(client, path):
        seen.append(path)
        return []

    monkeypatch.setattr(sms_service, "_sb_get", _sb_get)
    _run(sms_service.is_opted_out(None, CUSTOMER))
    _run(sms_service.is_opted_out(None, CUSTOMER, BIZ_A))
    assert "business_id=is.null" in seen[0] and "or=(" not in seen[0]
    assert f"or=(business_id.is.null,business_id.eq.{BIZ_A})" in seen[1]


@pytest.mark.parametrize("module, fn", [
    (sms_service, "send_sms_core"),
    # broadcast sends through announce, and announce and the leaders note's
    # text through the shared send loop
    (sms_routing, "_text_each"),
])
def test_outbound_gates_pass_the_business_to_is_opted_out(module, fn):
    src = inspect.getsource(getattr(module, fn))
    assert "is_opted_out(client, " in src
    line = next(l for l in src.splitlines() if "is_opted_out(client, " in l)
    assert line.rstrip(":").rstrip(")").count(",") >= 2, (
        f"{module.__name__}.{fn} checks opt-out without the business — a "
        f"STOP texted to the business's own number would not be honored:\n  {line.strip()}")


# ─── 6. the webhook hands To to the router ────────────────────────────

def test_webhook_passes_to_number():
    src = inspect.getsource(twilio_sms.twilio_inbound_sms)
    assert 'to_number=params.get("To"' in src


def test_migration_is_filed_and_in_the_ledger():
    root = pathlib.Path(__file__).resolve().parent.parent
    sql = (root / "supabase" / "APPLY-2026-09-02-sms-numbers.sql").read_text(encoding="utf-8")
    assert "create table if not exists public.sms_numbers" in sql
    assert "sms_numbers_one_live_per_business" in sql
    ledger = (root / "docs" / "MIGRATIONS.md").read_text(encoding="utf-8")
    assert "APPLY-2026-09-02-sms-numbers.sql" in ledger


# ─── 7. Text GIVE to the church's own number (Subsplash exit, step 2) ─

@pytest.fixture
def giving(routed, monkeypatch):
    """BIZ_A gives online at its site; the texter hasn't opted out."""
    state = {"link": {"name": "Love City Church", "url": "https://lovecityc.com/give"},
             "own_name": None, "asked": []}

    def give_link(business_id, phone, word="", amount=None):
        state["asked"].append((business_id, phone))
        state["words"] = state.get("words", []) + [(word, amount)]
        return state["link"]

    async def own_registration(client, business_id):
        return state["own_name"]

    monkeypatch.setattr(sms_routing, "give_link", give_link)
    monkeypatch.setattr(sms_routing, "own_registration", own_registration)
    return state


@pytest.mark.parametrize("text", ["GIVE", "give", "Give!", " tithe. ", "Donate"])
def test_give_on_own_number_replies_with_the_give_page(routed, giving, text):
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text=text, to_number=OWN_A))
    assert res["action"] == "give_link" and res["business_id"] == BIZ_A
    assert "https://lovecityc.com/give" in res["reply"] and "STOP" in res["reply"]
    # Still the church's conversation: bound, a contact, the text kept.
    assert routed["bind"] == [(CUSTOMER, BIZ_A)]
    assert routed["inbound"][0]["text"] == text.strip()
    assert giving["asked"] == [(BIZ_A, CUSTOMER)]


def test_give_reply_is_under_the_platform_brand_until_the_church_registers(routed, giving):
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text="GIVE", to_number=OWN_A))
    assert res["reply"].startswith(sms_routing.sender_brand() + ": Thank you for giving to Love City Church!")
    giving["own_name"] = {"number": OWN_A}
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text="GIVE", to_number=OWN_A))
    assert res["reply"].startswith("Love City Church: Thank you for giving!")


def test_a_sentence_with_give_in_it_is_just_a_message(routed, giving):
    res = _run(sms_routing.route_inbound(
        from_number=CUSTOMER, text="can I give my tithe by check?", to_number=OWN_A))
    assert res["action"] == "routed_direct" and res["reply"] is None
    assert giving["asked"] == []


def test_no_give_page_means_no_reply_and_the_message_still_arrives(routed, giving):
    giving["link"] = None
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text="GIVE", to_number=OWN_A))
    assert res == {"action": "routed_direct", "business_id": BIZ_A, "reply": None}
    assert routed["inbound"][0]["text"] == "GIVE"


def test_give_on_the_shared_number_is_not_text_to_give(routed, giving):
    _run(sms_routing.route_inbound(from_number=CUSTOMER, text="GIVE", to_number=PLATFORM))
    assert giving["asked"] == []


def _link_db(monkeypatch, *, biz=None, opted_out=False, site=True):
    import sb_clients
    import business_marketing_links as links

    def get(path):
        if path.startswith("/businesses?"):
            return [biz] if biz else []
        if path.startswith("/sms_opt_outs?"):
            return [{"phone": CUSTOMER}] if opted_out else []
        return []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(links, "site_for", lambda b: {"slug": "love-city-church", "domain": "lovecityc.com"} if site else None)


def _church(**over):
    b = {"id": BIZ_A, "name": "Love City Church", "type": "church", "stripe_account_id": "acct_1",
         "settings": {"giving": {"enabled": True}}}
    b.update(over)
    return b


@pytest.mark.parametrize("text,word,amount", [
    ("GIVE 50", "GIVE", "50"), ("give $25.50", "GIVE", "25.50"), ("Tithe 1,000", "TITHE", "1000"),
    ("OFFERING 20!", "OFFERING", "20"), ("GIVE", "GIVE", None), ("give 10%", "GIVE", None),
    ("give 50 60", "GIVE", None), ("give 0", "GIVE", None), ("give 30000", "GIVE", None)])
def test_an_amount_in_the_give_text_rides_to_the_give_page(routed, giving, text, word, amount):
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text=text, to_number=OWN_A))
    assert res["action"] == "give_link"
    assert giving["words"] == [(word, amount)]


def test_give_amount_reads_dollars_the_way_the_page_takes_them():
    assert sms_routing.give_amount("GIVE 50") == "50"
    assert sms_routing.give_amount("give $50.00") == "50"
    assert sms_routing.give_amount("give 25.5") == "25.50"
    assert sms_routing.give_amount("GIVE 25,000") == "25000"
    for none in ("GIVE", "give 0.50", "give 25001", "give 10%", "give 5 and 6", ""):
        assert sms_routing.give_amount(none) is None


def test_the_give_link_carries_the_amount_and_the_fund_the_word_names(monkeypatch):
    funds = _church(settings={"giving": {"enabled": True, "funds": ["Tithes", "Outreach", "Youth Department", "Offering"]}})
    _link_db(monkeypatch, biz=funds)
    base = "https://lovecityc.com/give"
    assert sms_routing.give_link(BIZ_A, CUSTOMER, "GIVE", "50")["url"] == base + "?amount=50"
    assert sms_routing.give_link(BIZ_A, CUSTOMER, "TITHE", "100")["url"] == base + "?amount=100&fund=Tithes"
    assert sms_routing.give_link(BIZ_A, CUSTOMER, "OFFERING", None)["url"] == base + "?fund=Offering"
    assert sms_routing.give_link(BIZ_A, CUSTOMER, "DONATE", None)["url"] == base
    # A church without a fund by that name: the amount still rides, no fund.
    _link_db(monkeypatch, biz=_church(settings={"giving": {"enabled": True, "funds": ["General", "Missions"]}}))
    assert sms_routing.give_link(BIZ_A, CUSTOMER, "TITHE", "100")["url"] == base + "?amount=100"


def test_give_link_needs_giving_on_and_no_opt_out(monkeypatch):
    _link_db(monkeypatch, biz=_church())
    assert sms_routing.give_link(BIZ_A, CUSTOMER) == {"name": "Love City Church",
                                                       "url": "https://lovecityc.com/give"}
    _link_db(monkeypatch, biz=_church(stripe_account_id=None))
    assert sms_routing.give_link(BIZ_A, CUSTOMER) is None
    _link_db(monkeypatch, biz=_church(settings={"giving": {"enabled": False}}))
    assert sms_routing.give_link(BIZ_A, CUSTOMER) is None
    _link_db(monkeypatch, biz=_church(), opted_out=True)
    assert sms_routing.give_link(BIZ_A, CUSTOMER) is None
    _link_db(monkeypatch, biz=_church(), site=False)
    assert sms_routing.give_link(BIZ_A, CUSTOMER) is None


# ─── DAILY: the devotional by text (devotional_daily.py) ─────────────

@pytest.fixture
def daily(routed, giving, monkeypatch):
    import devotional_daily
    state = {"joined": {"name": "Love City Church", "url": "https://lovecityc.com/daily"}, "asked": []}

    def join_by_text(business_id, phone):
        state["asked"].append((business_id, phone))
        return state["joined"]
    monkeypatch.setattr(devotional_daily, "join_by_text", join_by_text)
    return state


@pytest.mark.parametrize("text", ["DAILY", "daily", "Daily!", " devotional. "])
def test_daily_on_own_number_signs_up_and_sends_the_page(routed, giving, daily, text):
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text=text, to_number=OWN_A))
    assert res["action"] == "daily_join" and res["business_id"] == BIZ_A
    assert res["reply"].startswith(sms_routing.sender_brand() + ": You're signed up for Love City Church's daily devotional")
    # what the person agreed to: how often, rates, HELP and STOP
    for words in ("https://lovecityc.com/daily", "1 text each evening at 7:30", "Msg & data rates may apply",
                  "HELP", "STOP"):
        assert words in res["reply"]
    assert daily["asked"] == [(BIZ_A, CUSTOMER)] and routed["inbound"][0]["text"] == text.strip()
    giving["own_name"] = {"number": OWN_A}
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text="DAILY", to_number=OWN_A))
    assert res["reply"].startswith("Love City Church: You're signed up for the daily devotional: 1 text")


def test_daily_with_nothing_to_send_is_just_a_message(routed, giving, daily):
    daily["joined"] = None
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text="DAILY", to_number=OWN_A))
    assert res == {"action": "routed_direct", "business_id": BIZ_A, "reply": None}
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text="our daily bread", to_number=OWN_A))
    assert res["action"] == "routed_direct"
    _run(sms_routing.route_inbound(from_number=CUSTOMER, text="DAILY", to_number=PLATFORM))
    assert daily["asked"] == [(BIZ_A, CUSTOMER)]          # never on the shared number


# ─── 7. YES to the Welcome Path's question (M-5, 2026-11-27) ──────────

@pytest.fixture
def asked(routed, monkeypatch):
    import new_here
    seen = []

    def on_yes(biz, phone):
        seen.append((biz, phone))
        return {"contact_ids": ["c1"]} if phone == CUSTOMER else None
    monkeypatch.setattr(new_here, "on_yes", on_yes)
    return seen


@pytest.mark.parametrize("text", ["YES", "yes", "Yes!", "Y", "yes please"])
def test_yes_to_the_question_starts_the_path_and_shows_in_the_thread(routed, asked, text):
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text=text, to_number=OWN_A))
    assert res == {"action": "new_here_yes", "business_id": BIZ_A, "reply": None}
    assert asked == [(BIZ_A, CUSTOMER)]
    assert routed["inbound"][0]["text"] == text and routed["bind"] == [(CUSTOMER, BIZ_A)]


def test_yes_from_someone_nobody_asked_is_the_old_start(routed, asked, monkeypatch):
    res = _run(sms_routing.route_inbound(from_number="+15550001111", text="YES", to_number=OWN_A))
    assert res["action"] == "opt_in" and routed["inbound"] == []


def test_a_sentence_that_starts_with_yes_is_a_message(routed, asked):
    res = _run(sms_routing.route_inbound(
        from_number=CUSTOMER, text="Yes! We loved it and will be back Sunday", to_number=OWN_A))
    assert res["action"] != "new_here_yes" and asked == []


def test_a_yes_after_stop_clears_the_stop_before_the_question_is_answered(routed, monkeypatch):
    """The review of #2100, should-fix 5: the scoped STOP is cleared first,
    so on_yes doesn't read a STOP the same text is taking back."""
    import new_here
    order = []

    class _Client:
        async def delete(self, url, **kw):
            order.append("clear")

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False
    monkeypatch.setattr(sms_routing.httpx, "AsyncClient", lambda *a, **kw: _Client())
    monkeypatch.setattr(new_here, "on_yes", lambda biz, phone: order.append("yes") or {"contact_ids": ["c1"]})
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text="YES", to_number=OWN_A))
    assert res["action"] == "new_here_yes" and order == ["clear", "yes"]


def test_a_yes_whose_welcome_waits_is_told_they_are_in(routed, monkeypatch):
    import new_here
    from datetime import datetime, timedelta, timezone

    async def own(client, biz):
        return False
    monkeypatch.setattr(sms_routing, "own_registration", own)
    later = (datetime.now(timezone.utc) + timedelta(hours=9)).isoformat()
    monkeypatch.setattr(new_here, "on_yes", lambda biz, phone: {"contact_ids": ["c1"], "welcome_at": later})
    res = _run(sms_routing.route_inbound(from_number=CUSTOMER, text="yes", to_number=OWN_A))
    assert res["reply"].endswith(sms_routing.YES_THANKS) and "Glow Studio" in res["reply"]
    assert "HELP" in res["reply"] and "STOP" in res["reply"]
    soon = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    monkeypatch.setattr(new_here, "on_yes", lambda biz, phone: {"contact_ids": ["c1"], "welcome_at": soon})
    assert _run(sms_routing.route_inbound(from_number=CUSTOMER, text="yes", to_number=OWN_A))["reply"] is None
