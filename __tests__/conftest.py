# __tests__/conftest.py
import os

# The easel step (canvas self-review, Director's Cut arc 2) launches
# real chromium screenshots and a vision call when left on — unit tests
# must never pay for either (a local playwright install made the whole
# canvas suite take 60s+ and would have burned API tokens with a key in
# the env). Tests that exercise the switch itself re-enable it via
# mock.patch.dict.
os.environ.setdefault("CANVAS_VISION_LOOP", "off")

# Same rule for builder v2's vision loop (the eyes): screenshots + a
# vision call belong to real builds, never to unit tests.
os.environ.setdefault("SITE_V2_VISION_LOOP", "off")

# And for builder v2's tool loop (builder_loop, on by default since
# 2026-11-17): it is a model conversation. Tests that author a page
# through run_builder_v2 test the one-pass author unless they turn the
# loop on themselves; the loop's own tests call run_loop directly.
os.environ.setdefault("BUILDER_V2_LOOP", "off")

# Lead scoring fires on a worker thread from four capture paths. A
# detached thread outliving a test's mock.patch block would reach the
# real network, and would do it non-deterministically. "off" here; the
# wiring tests flip it to "sync" via mock.patch.dict, which is also the
# only mode in which they can assert anything.
os.environ.setdefault("LEAD_SCORING_MODE", "off")

# The rail's practice (chief_rail) reads records on a worker thread after
# every streamed Chief turn. Same rule as lead scoring: off here; its own
# tests call it directly with the reads faked.
os.environ.setdefault("CHIEF_RAIL", "off")

# The leaders map is on for every church in production (church_map.mode()
# defaults to on since M-8, Kevin 2026-11-28). The tests written before that
# fake the database without the map's tables and columns, so they keep it to
# the platform owner's church, as production ran then; a test about the map
# sets CHURCH_MAP itself (church_three.build follows map_on).
os.environ.setdefault("CHURCH_MAP", "owner")

# Every group has a leader is on for every church too (church_group_leads.mode()
# defaults to on, Kevin 2026-11-28). Same rule: the older tests keep it to the
# platform owner's church; a test about it sets GROUP_LEADS itself.
os.environ.setdefault("GROUP_LEADS", "owner")

# Switches whose code default became `on` on 2026-12-01 to match production
# (Railway had each of them on; kai/reviews/love-city-only-switches.md, section
# 3), so a lost Railway variable can't roll a launched feature back. The suite
# was written while each still defaulted to the value below, so it keeps that
# value: exactly what these tests ran before. A test about the switch itself
# deletes or sets it (its own test pins that unset is now on). Moving the older
# tests onto production's values is follow-up work, like CHURCH_MAP above.
# SUNDAY_HUB matters most: church_duties builds its catalog at import from it,
# and the suite's counts are the catalog without ministry_ops.
for _name, _was in (("SUNDAY_HUB", "off"), ("GUEST_PATH", "owner"), ("CHURCH_MOVE_IN", "owner"),
                    ("GIVING_SERVICES", "owner"), ("CHURCHSAVVY_SUNDAY_TOOLS", "owner"),
                    ("CHURCH_STORAGE", "off"), ("CHURCH_STORAGE_SMALL_COPY", "off"),
                    ("MEMBER_LUMEN", "preview"), ("MEMBER_MINI_PLAYER", "preview"),
                    ("INBOUND_SAFETY", "off"), ("CHIEF_DECISIONS", "off"),
                    ("CHIEF_COMPUTER_DECISIONS", "off")):
    os.environ.setdefault(_name, _was)

# Pushed to every church on 2026-12-01 (kai/reviews/love-city-only-switches.md,
# group a): their code defaults became on. The suite was written while they
# defaulted as below, so it keeps that; each switch's own test pins that unset
# is now on.
for _name, _was in (("NEW_HERE", "owner"), ("CHURCH_TELLS", "owner"), ("CHURCHSAVVY_BILLING", "off")):
    os.environ.setdefault(_name, _was)

# Chief's side of group leaders and This Sunday, pushed to every church on 2026-12-07 (M-15 push list, rows 3
# and 4): their code defaults became on. The suite was written while they defaulted to owner, so it keeps that;
# each switch's own test pins that unset is now on.
for _name in ("CHIEF_GROUP_LEADS", "CHIEF_SUNDAY_HUB"):
    os.environ.setdefault(_name, "owner")

# Reach, redesigned, launched for every church on 2026-12-08 (REACH_SOCIAL's code default went from off to on).
# The suite was written while it was built dark, so it keeps off; test_reach_social pins that unset is on.
os.environ.setdefault("REACH_SOCIAL", "off")

# The member app's main alert kinds are on by default for every church from
# member_push.DEFAULT_ON_FROM (Kevin, 2026-11-24). The many tests written
# against "a kind is on only where the church turned it on" run that way
# whatever the date; the defaults' own tests (test_member_alerts_default)
# turn them on with monkeypatch.setenv.
os.environ.setdefault("MEMBER_ALERTS_DEFAULTS", "off")

# Chief builds and durable event delivery are on by the code's default
# (since 2026-11-17), and both read their own tables on every turn and every
# event run: the build jobs (chief_build_runtime.context) and the delivery
# leases (chief_event_delivery). The many turn and agent tests fake the
# tables they were written against, not those, so unit tests run the off
# path unless they switch a feature on themselves (test_chief_builds,
# test_chief_follow_through); each file's default test unsets it.
os.environ.setdefault("CHIEF_BUILDS", "off")
os.environ.setdefault("CHIEF_DURABLE_EVENTS", "off")

# Members' quiet hours (member_push) follow the church's clock: left on, a
# test's notification would wait or not depending on the hour it runs. The
# quiet-hours tests turn it on with monkeypatch.setenv and a fixed clock.
os.environ.setdefault("MEMBER_QUIET_HOURS", "off")
# A shared prayer's notices (church_prayer.notices_mode) go on a thread the
# moment it's handed out or answered; that thread must never outlive a
# test's fakes. Its own tests switch it on and catch what it sends.
os.environ.setdefault("PRAYER_NOTICES", "off")

# The sample church's made-up-recipient guard (sample_church.py, BE-3): no
# text to 555-01xx and no mail to example.com, *.test … for any business in
# production. Tests address their fake mail to exactly those domains, so it
# is off here; the sample church's own tests turn it on with monkeypatch.
os.environ.setdefault("MADE_UP_RECIPIENT_GUARD", "off")
# The sample church's seed (sample_church_seed) runs on a background thread
# when ensure() finds a sample due. Same rule as lead scoring: a detached
# thread must never outlive a test's fakes. Its own tests call it directly.
os.environ.setdefault("SAMPLE_CHURCH_SEED", "off")
# My week's texts count (church_my_week.texts_fact) reads on a thread too:
# off here, and its own tests turn it on with the count faked.
os.environ.setdefault("MY_WEEK_TEXT_COUNT", "off")
# The five starting jobs (church_job_defs.uses_presets) show only at a
# church that uses them; the suites written before that read them at every
# fake church, so they are "on" here. test_church_starting_jobs sets "used".
os.environ.setdefault("CHURCH_STARTING_JOBS", "on")

# Billing is enforced by the code's default since 2026-11-17 (it had been on
# in production through Railway for months). Most tests were written while
# the default was off: their fake businesses have no plan, so with
# enforcement on a Chief turn, a write or a sourcing run answers 402 before
# reaching what the test is about. Unit tests run with it off unless they
# turn it on (the billing tests do, and test_phasee_billing pins the default
# by unsetting it).
os.environ.setdefault("BILLING_ENFORCE", "off")

# The proven set, pushed to every church on 2026-12-01
# (kai/reviews/love-city-only-switches.md, b1): their code defaults became on.
# The suite was written while they defaulted to owner, so it keeps that; each
# switch's own test pins that unset is now on.
for _name in ("FUNDS", "BANK_STATEMENTS", "GIVING_DEPOSITS", "HOUSING_ALLOWANCE", "CHIEF_BANK_SEARCH",
              "CHURCH_THREADS", "PAYMENTS_OVERVIEW", "SERMON_PICTURES"):
    os.environ.setdefault(_name, "owner")

# Chief's who's who, the role playbooks ("teach me my role") and the member app's "Your role", pushed to every
# church on 2026-12-02 (M-15): the same, the suite keeps owner and their own tests pin that unset is on.
for _name in ("CHIEF_WHOS_WHO", "CHIEF_ROLE_PLAYBOOKS", "CHURCH_APP_PLAYBOOKS"):
    os.environ.setdefault(_name, "owner")

# Sunday plans, Church Savvy runs (SUNDAY_SPLIT, M-16), pushed to every church on 2026-12-05 straight from
# off (it was built dark): the suite keeps off, as it was written, and test_sunday_split pins that unset is on.
os.environ.setdefault("SUNDAY_SPLIT", "off")

# Church documents (CHURCH_DOCUMENTS, M-17), pushed to every church at once straight from off (it was built
# dark), after Kevin applied both SQL files: the suite keeps off, as it was written, and test_church_documents'
# test_the_switch pins that unset is on.
os.environ.setdefault("CHURCH_DOCUMENTS", "off")

# Every office login has areas its church picked (PICK_AREAS, M-23 step 2), on for every church from the start on
# 2026-12-09 (Kevin's call): the suite keeps owner, so an invite elsewhere in it goes as written, and
# test_church_pick_areas pins that unset is on.
os.environ.setdefault("PICK_AREAS", "owner")

# Someone over teachers runs a church's classes (CLASS_LEADS, M-21), owner on 2026-12-08, then on for every church
# on 2026-12-09 (Kevin's yes): the suite keeps owner, as it ran before, and test_academy_lead pins that unset is on.
os.environ.setdefault("CLASS_LEADS", "owner")

# A login's own timed events (OWN_EVENTS, M-19), set to owner on 2026-12-08 straight from off (Kevin: "turn on
# my calendar"), then on for every church the same day (Kevin: "push the calendar to every church"): the suite
# keeps off, as it was written, and test_own_events pins that unset is on.
os.environ.setdefault("OWN_EVENTS", "off")

# Post to the whole church from the member app's Home (CHURCH_HOME_POST), owner on 2026-12-08, then on for
# every church the same night (Kevin: "push for everyone"): the suite keeps off, as Home's other tests were
# written (a pastor's moment card, the members' box), and test_member_home_post pins that unset is on.
os.environ.setdefault("CHURCH_HOME_POST", "off")

# Connect, Coming up and Find a group, redesigned (CONNECT_LOOK), preview for the platform owner on
# 2026-12-09, then on for every church the same day (Kevin: "yes push to everyone"): the suite keeps
# off, as Connect's, the events' and the groups' tests were written; test_member_connect_look pins unset = on.
os.environ.setdefault("CONNECT_LOOK", "off")

# Messages, redesigned (MSG_LOOK), preview for the platform owner on 2026-12-09, then on for every
# church the same day (Kevin: "turn new message on for everyone"): the suite keeps it
# off, as Messages', the directory's and the chats' tests were written; test_member_messages_look turns it on.
os.environ.setdefault("MSG_LOOK", "off")


# Chief's per-turn state lives in contextvars that a real turn resets at
# its start and that a test which calls the door or the tool loop
# directly never does. The taint counter was the one that bit: a
# grounding test that defuses a poisoned email bumped it, and every
# trust-gate test after it in the same process saw "suspicious content
# in inbox" and held a batch email (six order-dependent failures on
# trunk, 2026-09-14). Every test starts from a fresh turn.
import pytest


# CHIEF_FLOW's code default is on (chief_flow.py, pushed for every church 2026-12-07; owner before, under
# which every Chief turn asked who owns the business). The suite was written with it off, so tests run with it
# off unless they set it; test_chief_flow_question_line.test_the_switch pins that unset is on.
@pytest.fixture(autouse=True)
def _chief_flow_off_unless_set(monkeypatch):
    import os as _os
    if "CHIEF_FLOW" not in _os.environ:
        monkeypatch.setenv("CHIEF_FLOW", "off")
    yield


@pytest.fixture(autouse=True)
def _fresh_chief_turn():
    try:
        import chief_of_staff as _cos
        _cos._UNTRUSTED_TAINT.set(0)
    except Exception:  # pragma: no cover - a test that never imports Chief
        pass
    try:
        import chief_tool_loop as _loop
        _loop.reset_turn()
    except Exception:  # pragma: no cover
        pass
    yield


# church_duties keeps a login's duties a minute per process, keyed by the
# church and the login. The job gates ask it (board, rooms, sign-ups, the
# leaders note, the weekly text, chat rules), and test files share church
# and login ids, so one file's fake office would answer the next's. Only a
# module already imported is cleared: importing it here would bind it to
# whatever sb_clients a test file had not stubbed yet.
@pytest.fixture(autouse=True)
def _fresh_rate_windows():
    """Each test starts with empty in-process rate windows (rate_limit), so
    one file's submissions never spend another's budget. M-5, 2026-11-27:
    the website form door's per-email window made that visible."""
    import sys as _sys
    _rl = _sys.modules.get("rate_limit")
    if _rl is not None:
        _rl._buckets.clear()
    yield


@pytest.fixture(autouse=True)
def _fresh_church_duties():
    import sys as _sys
    _cd = _sys.modules.get("church_duties")
    if _cd is not None:
        _cd._CACHE.clear()
        _cd._FAILED.clear()
    # church_map remembers, per process, that the map's columns answered:
    # every test asks its own fake again.
    _cm = _sys.modules.get("church_map")
    if _cm is not None:
        _cm._READY.clear()
    yield


# bank_money caches "does plaid_transactions.money_kind exist?" for five
# minutes. In one test process that cache would carry one test's fake
# database into the next, so every test starts unprobed.
@pytest.fixture(autouse=True)
def _fresh_money_kind_probe():
    try:
        import time as _time
        import bank_money as _bm
        # A definite "not yet", cached, so no test probes the network. Tests
        # of the after-migration behaviour monkeypatch bank_money.supported.
        _bm._probe.update(at=_time.monotonic(), ok=False)
    except Exception:  # pragma: no cover
        pass


# bookkeeping_close caches "does accounting_periods.close_checklist exist?"
# the same way; same pin, same reason.
@pytest.fixture(autouse=True)
def _fresh_close_checklist_probe():
    try:
        import time as _time
        import bookkeeping_close as _bc
        _bc._probe.update(at=_time.monotonic(), ok=False)
    except Exception:  # pragma: no cover
        pass


# sample_church keeps "is this business a sample?" for good (ids are never
# reused in production) and owners' emails for ten minutes. Test files share
# business ids, so one file's fake sample would answer the next's: every test
# starts with nothing remembered. Only a module already imported is cleared.
@pytest.fixture(autouse=True)
def _fresh_sample_church():
    import sys as _sys
    _sc = _sys.modules.get("sample_church")
    if _sc is not None:
        _sc._reset_for_tests()
    # BE-3: every test starts with the sample columns "not there yet", pinned
    # in the shared probe's cache like the probes above, so a test file that
    # set SUPABASE_URL can't make the next one's sweeps ask which of its fake
    # businesses are samples (an extra read a read-counting test would see).
    # The sample church's tests patch sample_church._columns_ready to True.
    try:
        import time as _time
        import schema_probe as _sp
        _sp._cache[_sp._key("businesses", ("is_sample", "sample_of"))] = (False, _time.monotonic())
    except Exception:  # pragma: no cover
        pass
    yield


# serve_dates asks once whether worship_services has its event-date columns
# (kind, place, event_entry_id) and keeps the answer for minutes. Every test
# starts with them "not there yet", so the many suites that fake
# worship_services read exactly as before the migration (no kind filter, no
# extra columns, no probe read). The event-date tests set _FORCE = True.
@pytest.fixture(autouse=True)
def _event_dates_columns_pinned():
    try:
        import serve_dates as _sd
        _sd._FORCE = False
        _sd._STATE.update(yes=None, at=0.0)
    except Exception:  # pragma: no cover
        pass
    yield


# A Chief chat turn asks the database, as the login, whether the money rows
# open for it (chief_areas.money_view). Every test starts with "they do" and
# nothing kept, so the suites that fake a chat turn read and prompt exactly as
# before (no extra reads, no "couldn't be checked" line).
# __tests__/test_chief_money_hidden.py puts the real read back. The same for
# the texts and email replies (chief_areas.inbox_view): every test starts with
# "they open", and __tests__/test_texts_reach_chief.py puts the real read back.
@pytest.fixture(autouse=True)
def _money_view_pinned(monkeypatch):
    try:
        import chief_areas as _ca
        _ca._MONEY_CACHE.clear()
        _ca._INBOX_CACHE.clear()
        monkeypatch.setattr(_ca, "_read_money_view", lambda business_id, user_id: None)
        monkeypatch.setattr(_ca, "_read_inbox_view", lambda business_id, user_id: None)
    except Exception:  # pragma: no cover
        pass
    yield


# The Texts routes ask who a church's texts open for (texts_reach.standing:
# the business row, the seat, its duties) after their own seat check. Every test
# starts with "no rule in front" (a business behind no church wall), so the suites
# that fake a Texts route read and answer exactly as before.
# __tests__/test_texts_reach.py puts the real read back.
@pytest.fixture(autouse=True)
def _texts_reach_pinned(monkeypatch):
    try:
        import texts_reach as _ctr
        monkeypatch.setattr(_ctr, "standing", lambda business_id, user_id: None)
    except Exception:  # pragma: no cover
        pass
    yield


# event_volunteers asks once whether worship_services.needs and
# event_volunteer_requests are there (supabase/APPLY-2026-11-21-event-
# volunteers.sql) and keeps the answer for minutes. Every test starts with
# them "not there yet", so no serving read selects `needs` and every other
# suite reads as before that migration. The event volunteers' tests set
# _FORCE = True.
@pytest.fixture(autouse=True)
def _fresh_starting_jobs():
    try:
        import church_job_defs as _cj
        _cj._USES_CACHE.clear()
    except Exception:  # pragma: no cover
        pass
    yield


@pytest.fixture(autouse=True)
def _event_volunteers_pinned():
    try:
        import event_volunteers as _ev
        _ev._FORCE = False
        _ev._STATE.update(yes=None, at=0.0)
    except Exception:  # pragma: no cover
        pass
    yield


# church_schedule asks once whether the leaders schedule's tables are there
# and keeps the answer for minutes. Every test starts with them "not there
# yet", so no other suite gains a read (the default `owner` mode would add a
# platform-church lookup wherever a reader asks church_schedule.on): the
# routes answer 404 and every reader outside them reads as before the
# migration. The schedule's own tests set _FORCE = True.
@pytest.fixture(autouse=True)
def _leaders_schedule_tables_pinned():
    try:
        import church_schedule as _cs
        _cs._FORCE = False
        _cs._STATE.update(yes=None, at=0.0)
        _cs._KEPT.clear()
        _cs._WAITING.clear()
        _cs._OPEN.clear()
        _cs._LAST.clear()
    except Exception:  # pragma: no cover
        pass
    yield


# church_schedule_limits asks once whether step 2's tables (the limit on how
# many can be away at once) are there, and keeps the answer for minutes.
# Every test starts with them "not there yet", so no other suite gains a
# read and every step 1 suite runs on a database with step 1's file alone:
# church_schedule then behaves exactly as step 1. The limits' own tests set
# _FORCE = True (church_schedule_fake.build(limits=True)).
@pytest.fixture(autouse=True)
def _leaders_schedule_limits_tables_pinned():
    try:
        import church_schedule_limits as _csl
        _csl._FORCE = False
        _csl._STATE.update(yes=None, at=0.0)
    except Exception:  # pragma: no cover
        pass
    yield


# member_cache keeps a church's site row a minute per address, a member's
# record 30 s and their Lead and Board tabs a minute. Test files share hosts,
# churches and members, so one file's fake church would answer the next's:
# every test starts with nothing kept.
@pytest.fixture(autouse=True)
def _fresh_member_cache():
    import sys as _sys
    _mc = _sys.modules.get("member_cache")
    if _mc is not None:
        _mc.forget_all()
    _mlp = _sys.modules.get("member_lumen_plans")
    if _mlp is not None:
        _mlp.forget_everything()
    _mpp = _sys.modules.get("member_plan_prefs")
    if _mpp is not None:
        _mpp.forget_everything()
    yield
