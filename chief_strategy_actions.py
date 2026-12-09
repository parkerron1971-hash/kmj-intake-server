"""
chief_strategy_actions.py — the Strategy Track, and the standing handlers
that grew beside it.

Split out of chief_of_staff.py on 2026-09-04 ("split the monolith along
the registry", the Astra brief). This was the largest fully
self-contained family still inside the 19,000-line file: eighteen
verbs, their own constants and private helpers, and no shared turn
state — it reached back into chief_of_staff for exactly four things
(_sb, _fail, _nav, _call_claude) plus the handler registry, all of
which it reaches at call time through chief_host, the way
chief_time_actions and chief_sms_actions already do. Nothing about
any verb's behaviour changed; the bodies are byte-identical.

WHY DELEGATE INSTEAD OF COPY. chief_time_actions carries its own
_fail; that copy has already drifted from chief_of_staff's (which
genericises anything that looks technical before it reaches the
practitioner). Resolving the real helper at call time keeps one
definition, keeps every test that monkeypatches `cos._sb` working for
these handlers, and costs one attribute lookup.

WHAT LIVES HERE
  The Strategy Track (save_phase / advance_phase, the eight phase
  deliverables, session_summary, complete_strategy_track and the site +
  module seeding it triggers), the business picture (set_business_policy,
  add_faq), scheduling (schedule_action, cancel_scheduled,
  list_scheduled, notify_practitioner), and three site/insight reads
  and runs (site_health, restore_previous_site, analyze_trends,
  run_market_research).

REGISTRATION. chief_of_staff imports every handle_* by name, so
`chief_of_staff.handle_save_phase` is still the same function object
this module defines — monkeypatchable and getsource-able through either
name. __tests__/test_action_registry.py pins that every registered
verb has exactly one definition and is reachable as a chief_of_staff
attribute.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import sb_clients
import business_profile_agent

# Same logger name as the file this came from, so nothing about log
# capture or the Railway filters changes.
logger = logging.getLogger("chief_of_staff")


# The host helpers resolve into chief_of_staff at call time — see chief_host.
from chief_host import _sb, _fail, _nav, _call_claude, _handlers


# ═══════════════════════════════════════════════════════════════════════
# STRATEGY TRACK HANDLERS
# ═══════════════════════════════════════════════════════════════════════

STRATEGY_PHASES = [
    "discovery", "market_research", "business_model", "pricing_strategy",
    "service_packages", "financial_projections", "swot", "launch_plan",
]

# Map a phase to the column it lives in (phases is a catch-all for unstructured phases)
STRATEGY_PHASE_COLUMN = {
    "discovery": "phases",
    "market_research": "market_research",
    "business_model": "business_model",
    "pricing_strategy": "pricing_strategy",
    "service_packages": "service_packages",
    "financial_projections": "financial_projections",
    "swot": "swot",
    "launch_plan": "launch_plan",
}


async def _get_or_create_strategy_track(client, biz_id: str, first: str = "discovery") -> Optional[Dict]:
    rows = await _sb(client, "GET",
        f"/strategy_tracks?business_id=eq.{biz_id}&order=created_at.desc&limit=1&select=*")
    if rows:
        return rows[0]
    created = await _sb(client, "POST", "/strategy_tracks", {
        "business_id": biz_id,
        "status": "in_progress",
        "current_phase": first,
        "phases": {},
    })
    return (created or [None])[0] if isinstance(created, list) else created


# ─── A church's planning course (church_plan_course) ──────────────────
# The same page, the same row and the same verbs as a business's course,
# with a church's own eight parts. Parts 1 to 7 are kept in the row's
# `phases` under their own ids; the next 90 days are kept in launch_plan.
# Finishing it marks the plan written and builds nothing: no site, no
# products page, no intake form, no settings write.

def _church_course(biz) -> bool:
    import church_plan_course
    return church_plan_course.is_church(biz)


def _not_a_churchs(verb: str) -> Dict:
    return _fail(verb, "that belongs to the business course. A church's plan is saved one part at a time "
                       "with save_phase, and its next 90 days with save_launch_plan")


_PLAN_NAV = {"tab": "build", "page": "strategy-track"}


async def _church_track(client, biz) -> Optional[Dict]:
    import church_plan_course as plan
    return await _get_or_create_strategy_track(client, biz["id"], plan.FIRST)


async def _save_church_part(client, biz, phase: str, data) -> Dict:
    import church_plan_course as plan
    if phase == plan.LAST:
        weeks = data.get("weeks") if isinstance(data, dict) else data
        return await _save_church_weeks(client, biz, weeks, "save_phase")
    if phase not in plan.ids():
        return _fail("save_phase", f"'{phase}' is not a part of the church planning course. "
                                   f"Its parts are: {', '.join(plan.ids())}")
    kept = plan.clean(phase, data)
    if not kept:
        return _fail("save_phase", f"nothing to keep for {plan.title(phase)} yet: its fields were empty")
    track = await _church_track(client, biz)
    if not track:
        return _fail("save_phase", "could not open the church's plan")
    phases = dict(track.get("phases") or {})
    phases[phase] = kept
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}", {"phases": phases})
    return {"type": "save_phase", "result": "saved",
            "label": f"Saved {plan.title(phase)} to the church's plan", "nav": _PLAN_NAV}


async def _save_church_weeks(client, biz, weeks, verb: str) -> Dict:
    import church_plan_course as plan
    kept = plan.clean_weeks(weeks)
    if not kept:
        return _fail(verb, "the next 90 days need at least one week with a step in it")
    track = await _church_track(client, biz)
    if not track:
        return _fail(verb, "could not open the church's plan")
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}", {"launch_plan": {"weeks": kept}})
    steps = sum(len(w["actions"]) for w in kept)
    return {"type": verb, "result": f"{len(kept)} weeks, {steps} steps saved",
            "label": "Saved the next 90 days to the church's plan", "nav": _PLAN_NAV}


async def _finish_church_plan(client, biz) -> Dict:
    import church_plan_course as plan
    track = await _church_track(client, biz)
    if not track:
        return _fail("complete_strategy_track", "could not open the church's plan")
    if not plan.page(track, plan.LAST):
        return _fail("complete_strategy_track", "the next 90 days are not written yet, so the plan is not finished")
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}", {
        "status": "completed",
        "completed_at": datetime.now(timezone.utc).isoformat(),
    })
    return {"type": "complete_strategy_track", "result": "the plan is written",
            "label": "The church's plan is written", "nav": _PLAN_NAV}


async def handle_save_phase(client, biz, action) -> Dict:
    """Save a phase deliverable. For structured phases (market_research,
    business_model, etc.) the data lands in the dedicated column. For
    discovery it goes into phases.discovery."""
    phase = (action.get("phase") or "").lower().strip()
    data = action.get("data")
    if _church_course(biz):
        return await _save_church_part(client, biz, phase, data)
    if phase not in STRATEGY_PHASES:
        return _fail("save_phase", f"unknown phase '{phase}'")
    if data is None:
        return _fail("save_phase", "data required")

    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("save_phase", "could not load strategy track")

    column = STRATEGY_PHASE_COLUMN[phase]
    patch: Dict[str, Any] = {}

    if column == "phases":
        phases = dict(track.get("phases") or {})
        phases[phase] = data
        patch["phases"] = phases
    else:
        patch[column] = data

    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}", patch)
    return {
        "type": "save_phase",
        "result": "saved",
        "label": f"Saved {phase.replace('_', ' ')} deliverable",
        "nav": {"tab": "build", "page": "strategy-track"},
    }


async def handle_advance_phase(client, biz, action) -> Dict:
    to_phase = (action.get("to") or "").lower().strip()
    if _church_course(biz):
        import church_plan_course as plan
        if to_phase not in plan.ids():
            return _fail("advance_phase", f"'{to_phase}' is not a part of the church planning course")
        track = await _church_track(client, biz)
        if not track:
            return _fail("advance_phase", "could not open the church's plan")
        await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}", {"current_phase": to_phase})
        return {"type": "advance_phase", "result": "advanced",
                "label": f"Now on: {plan.title(to_phase)}", "nav": _PLAN_NAV}
    if to_phase not in STRATEGY_PHASES:
        return _fail("advance_phase", f"unknown phase '{to_phase}'")
    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("advance_phase", "could not load strategy track")
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}",
              {"current_phase": to_phase})
    return {
        "type": "advance_phase",
        "result": "advanced",
        "label": f"Now on: {to_phase.replace('_', ' ').title()}",
        "nav": {"tab": "build", "page": "strategy-track"},
    }


async def handle_notify_practitioner(client, biz, action) -> Dict:
    """Adaptive-Chief primitive (2026-07-10): a message to the OWNER —
    in-app notification + push. The 'remind me' verb, and the delivery
    leg of any scheduled action that just needs to say something."""
    title = str(action.get("title") or action.get("message") or "").strip()
    body = str(action.get("body") or "").strip()
    if not title:
        return _fail("notify_practitioner", "title (or message) required")
    owner = str(biz.get("owner_id") or "")
    # A reminder set for later goes to the login that asked (chief_scheduler.run_for, M-23). The business's shared
    # notifications, which every seat reads, carry only the owner's own.
    import chief_scheduler
    to = chief_scheduler.run_for() or owner
    if to == owner:
        await _sb(client, "POST", "/chief_notifications", {
            "business_id": biz["id"], "type": "reminder",
            "title": title[:120], "body": body[:300] or title[:300],
            "priority": "normal",
        })
    if to:
        try:
            import push_notifications
            await asyncio.to_thread(
                push_notifications.send_to_user, str(to),
                title=title[:80], body=(body or title)[:160], nav="home")
        except Exception as e:  # push is best-effort
            logger.warning(f"notify push failed (non-fatal): {e}")
    return {"type": "notify_practitioner",
            "result": f"notification sent: {title[:80]}",
            "label": f"🔔 {title[:80]}", "nav": None}


# Verbs that cannot run server-side later (live-client-only) or would
# nest the scheduler into itself.
_UNSCHEDULABLE = {"navigate", "set_timer", "schedule_action",
                  "cancel_scheduled", "list_scheduled", "set_chat_window"}

# WHO ASKED (M-23). The server writes it on the stored action when the schedule is made, so a run later knows whose it
# is: its outcome goes to that login, and the owner-only rule below is read again when it runs. Server-set only: a
# value arriving with the action is dropped.
ASKED_BY = "_asked_by"
# THE ASKER'S SEAT (M-23, part 2): kept beside who asked, for anyone but the owner. A run later goes ahead only while
# that login holds the same seat (role, areas and money tick), and it runs as that login, its areas applied.
SEAT = "_seat"
_SERVER_KEYS = (ASKED_BY, SEAT, "_unattended")

# ONLY THE OWNER SETS THESE FOR LATER (M-23). Everyone else does them now, under their own access: approvals and
# suggestions, invoices and balances, deletes, Chief's notes (remember, forget), standing permissions, releasing a
# paused automation, undo, work orders and enrollments. Who may do these rests on the login's own sign-in, which a
# run later doesn't have, so they stay the owner's until it does. A search of past chats isn't here: a run later
# for someone else searches their own chats only (chief_of_staff._recall_whose, with the login set).
OWNER_ONLY_LATER = frozenset({
    "enroll_student",
    "approve_draft", "dismiss_draft", "save_draft", "rewrite_draft",
    "create_invoice", "send_invoice", "mark_invoice_paid", "void_invoice", "delete_invoice",
    "consume_balance", "grant_balance",
    "delete_contact", "delete_module_entry", "remember", "forget",
    "grant_standing_permission",
    "confirm_workflow_step", "undo_last", "submit_work_order", "respond_work_order",
})
# Only the owner or an Admin sets these for later: the business's own settings, site, store, goals and plans.
OWNER_OR_ADMIN_LATER = frozenset({
    "add_testimonial", "remove_testimonial", "update_voice_profile", "set_site_capability",
    "create_goal", "add_reminder", "plan_content", "capture_idea",
})
# A mission started later can't be undone, so it's the owner's to set for later (later_refusal). For anyone else it's
# read first, both when it's scheduled and when it runs, so the refusal says why: named, readable, no step above.
MISSION_RUNS = frozenset({"start_mission", "advance_mission"})
_LATER_WORDS = {"enroll_student": "Only the owner can set an enrollment for later, so nothing was scheduled. "
                                  "Enroll them now instead."}


def later_refusal(biz: Dict[str, Any], inner: Dict[str, Any], asker: str) -> Optional[str]:
    """Why this login may not set this action for later, or None. Read when the schedule is made and again when it
    runs. Blocking (one read for a mission): call it off the event loop."""
    owner = str((biz or {}).get("owner_id") or "")
    if asker and owner and str(asker) == owner:
        return None
    itype = str((inner or {}).get("type") or "").strip()
    if itype in OWNER_ONLY_LATER:
        return _LATER_WORDS.get(itype) or ("Only the owner can set this for later, so nothing was scheduled. "
                                           "Do it now instead.")
    if itype in MISSION_RUNS:
        why = _mission_refusal(biz, inner)
        if why:
            return why
    # Anything that can't be undone runs on its own only on the owner's word (policy_engine, 2026-10-11), so only
    # the owner sets it for later: said now, rather than as a failure when it comes due.
    import action_registry
    if action_registry.reversibility(itype) == "C":
        return ("Only the owner can set something that can't be undone for later, so nothing was scheduled. "
                "Do it now instead.")
    return None


def _mission_refusal(biz: Dict[str, Any], inner: Dict[str, Any]) -> Optional[str]:
    """A mission set for later by anyone but the owner: named, readable, and holding no owner-only step."""
    import uuid
    try:
        mid = str(uuid.UUID(str((inner or {}).get("mission_id") or "").strip()))
    except ValueError:
        return "Name the mission to set it for later, or start it now. Nothing was scheduled."
    rows = sb_clients.sb_get_as_service(
        f"/chief_missions?business_id=eq.{(biz or {}).get('id')}&id=eq.{mid}&select=steps&limit=1")
    if rows is None:
        return "I couldn't read that mission just now, so nothing was scheduled. Try again in a minute."
    if not rows:
        return "I couldn't find that mission, so nothing was scheduled."
    verbs = {str((s.get("action") or {}).get("type") or "").strip()
             for s in (rows[0].get("steps") or []) if isinstance(s, dict) and isinstance(s.get("action"), dict)}
    if verbs & OWNER_ONLY_LATER:
        return "That mission has a step only the owner can set for later, so nothing was scheduled. Start it now instead."
    return None


def read_seat(biz: Dict[str, Any], user_id: str) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], str]:
    """This login's seat here now: (seat, areas scope, ""), or (None, None, why) with why "gone" (no active seat) or
    "unread" (it couldn't be told). seat = {role, areas, money}: what a schedule keeps and a run compares. The scope
    is chief_areas' (None: every area). Blocking: call it off the event loop."""
    owner = str((biz or {}).get("owner_id") or "")
    uid, bid = str(user_id or ""), str((biz or {}).get("id") or "")
    if uid and uid == owner:
        return {"role": "owner", "areas": None, "money": None}, None, ""
    import business_users_router
    if not business_users_router.safe_id(uid) or not business_users_router.safe_id(bid):
        return None, None, "gone"
    try:
        rows = sb_clients.sb_get_as_service(
            f"/business_users?business_id=eq.{bid}&user_id=eq.{uid}&status=eq.active&select=role&limit=1")
    except Exception:  # noqa: BLE001 — a seat that can't be read is never taken as one that can
        rows = None
    if rows is None:
        return None, None, "unread"
    if not rows:
        return None, None, "gone"
    import chief_areas
    scope = chief_areas.scope_for(bid, uid, owner)
    seat = {"role": str(rows[0].get("role") or "").strip().lower(),
            "areas": list(scope["areas"]) if scope else None,
            "money": dict(scope["money"]) if scope and scope.get("money") else None}
    return seat, scope, ""


def seat_refusal(biz: Dict[str, Any], inner: Dict[str, Any], seat: Dict[str, Any]) -> Optional[str]:
    """Why this seat may not have this action done for it later, or None: a login that only looks sets nothing that
    changes anything; settings and plans are the owner's or an Admin's; and a church login Chief can't place in its
    areas yet sets only reads. Blocking (the church read): call it off the event loop."""
    role = str((seat or {}).get("role") or "")
    if role == "owner":
        return None
    import action_registry
    itype = str((inner or {}).get("type") or "").strip()
    reads = (action_registry.classification(itype) or {}).get("effect") in ("read", "ui")
    if reads:
        return None
    if role not in ("admin", "manager", "member"):
        return "This login looks but doesn't change anything, so nothing was scheduled."
    if itype in OWNER_OR_ADMIN_LATER and role != "admin":
        return "Only the owner or an admin can set this for later, so nothing was scheduled. Do it now instead."
    import church_areas
    if role not in church_areas.KEEPS_ALL and (seat or {}).get("areas") is None and church_areas.mode() == "on":
        import church_follow_up
        if church_follow_up.is_church(biz):
            return ("Chief can't tell which areas are this login's yet, so nothing was scheduled. "
                    "Do it now instead.")
    return None


def run_refusal(biz: Dict[str, Any], action: Dict[str, Any], asker: str
                ) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Read when a scheduled action runs: (why it may not, or None; the asker's areas scope to run under). The owner's
    own, and a row the server made, need only the owner-only rule. Anyone else's needs the seat kept with it, the
    same seat now, and the rules it was set under. Blocking: call it off the event loop."""
    owner = str((biz or {}).get("owner_id") or "")
    if not asker or asker == owner:
        return later_refusal(biz, action, asker or owner), None
    seat, scope, why = read_seat(biz, asker)
    if not seat:
        if why == "gone":
            return "The person who set this no longer has a seat here, so it didn't run.", None
        return "the check of who set this could not be made", None
    kept = (action or {}).get(SEAT)
    if not isinstance(kept, dict):
        return "This was set before Chief kept the seat with it, so it didn't run. It can be set again.", None
    if kept != seat:
        return "The seat of the person who set this has changed since, so it didn't run. It can be set again.", None
    why_not = later_refusal(biz, action, asker) or seat_refusal(biz, action, seat)
    if not why_not:
        import chief_areas
        why_not = chief_areas.refusal(str((action or {}).get("type") or ""), action, scope)
    return why_not, scope


# What a scheduled action is, said to the person who asked for it.
_SCHEDULED_AS = {
    "notify_practitioner": "a reminder to your phone and the app",
    "send_sms": "a text",
}


def run_at_moment(biz: Any, raw: str) -> datetime:
    """A run_at as a moment in time.

    WRITTEN PLAINLY, IT IS ON THE BUSINESS'S OWN CLOCK: "2026-12-01T09:00:00" is nine in the morning where the
    business is. Until 2026-12-01 a plain time was read as UTC, and Chief was told to do the sum itself. It was
    told today's date in UTC too, so in the evening "tomorrow at 9" was scheduled a day late 2 of 3 times on
    the real prompt, and with the date corrected it said the sum out loud ("9 AM on your clock is 14:00 UTC")
    3 of 3. Chief now writes the time as the person said it and the server places it.

    Written with a Z or an offset, it is exactly that moment, as before.

    ValueError: not a time. LookupError: a plain time, and the business's clock can't be read (never guessed)."""
    text = str(raw or "").strip()
    at = datetime.fromisoformat(text.replace("Z", "+00:00").replace("z", "+00:00"))
    if at.tzinfo is not None:
        return at
    zone = None
    try:
        import group_gatherings
        zone = group_gatherings.zone(biz if isinstance(biz, dict) else {})
    except Exception:  # noqa: BLE001
        zone = None
    if zone is None:
        raise LookupError("clock unread")
    return at.replace(tzinfo=zone).astimezone(timezone.utc)


def when_words(biz: Any, at: datetime) -> str:
    """A moment on the business's own clock, as a person says it: "Tuesday, December 1 at 8:00 AM". The
    business's zone is the one the rest of the system uses (business_marketing.business_tz, by way of
    group_gatherings.zone). When it can't be read the time is still said in words, and says it is UTC:
    never a guessed clock, never a bare timestamp."""
    zone = None
    try:
        import group_gatherings
        zone = group_gatherings.zone(biz if isinstance(biz, dict) else {})
    except Exception:  # noqa: BLE001 — the clock unread: say UTC
        zone = None
    local = at.astimezone(zone) if zone is not None else at.astimezone(timezone.utc)
    hour = local.hour % 12 or 12
    said = f"{local.strftime('%A')}, {local.strftime('%B')} {local.day} at {hour}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"
    return said if zone is not None else said + " UTC"


async def handle_schedule_action(client, biz, action) -> Dict:
    """Adaptive-Chief meta-verb (2026-07-10, Kevin's directive: "Chief
    should do anything within the system, even things never built"):
    schedule ANY toolkit action for later — one-shot or recurring. One
    primitive × the whole verb set = 'remind me tomorrow', 'text Marcus
    Friday 9am', 'send the report every Monday' with zero new code."""
    inner = action.get("action") if isinstance(action.get("action"), dict) else None
    if not inner or not str(inner.get("type") or "").strip():
        return _fail("schedule_action", "an inner action {type: ...} is required")
    itype = str(inner.get("type")).strip()
    if itype in _UNSCHEDULABLE:
        return _fail("schedule_action", f"'{itype}' can't be scheduled "
                     f"(client-only or self-nesting)")
    if itype == "post_clip":
        # A scheduled run is unattended, and an unattended clip post is
        # always held (chief_clip_actions). Its time goes with the post
        # instead, where it can be cancelled in Video Clips.
        return _fail("schedule_action", "a clip post is scheduled with its own time: "
                     "use post_clip with \"when\" instead, so nothing was scheduled")
    if itype == "post_image":
        # The same rule for a picture or words-only post (chief_social_actions):
        # its time goes with the post, cancellable in Build, Social Media.
        return _fail("schedule_action", "a post is scheduled with its own time: "
                     "use post_image with \"when\" instead, so nothing was scheduled")
    if itype.startswith("marketing_") and itype != "marketing_desk":
        # The marketing desk (B10) keeps its own times: a post's time is on
        # the post, and every change is the owner's on a chat turn, which a
        # scheduled run is not (chief_marketing_actions).
        return _fail("schedule_action", "the marketing desk keeps its own times: give the post its time "
                     "with marketing_new_post or marketing_edit_post \"when\" instead, so nothing was scheduled")
    if itype in ("make_offer", "change_offer", "set_refer_a_friend"):
        # Offers change what customers pay: only on the owner's word in a
        # chat turn, which a scheduled run is not (chief_offer_actions).
        return _fail("schedule_action", "offers change only when the owner asks in chat, so nothing was "
                     "scheduled: make or change it now, and give it a start or end day instead")
    if itype not in _handlers():
        return _fail("schedule_action", f"unknown action '{itype}'")
    from chief_of_staff import _TURN_USER_ID
    asker = str(_TURN_USER_ID.get() or "")
    why_not = await asyncio.to_thread(later_refusal, biz, inner, asker)
    if why_not:
        return _fail("schedule_action", why_not)
    seat: Optional[Dict[str, Any]] = None
    if asker and asker != str((biz or {}).get("owner_id") or ""):
        seat, _scope, why = await asyncio.to_thread(read_seat, biz, asker)
        if not seat:
            return _fail("schedule_action", "This login holds no seat here, so nothing was scheduled." if why == "gone"
                         else "I couldn't check this login's seat just now, so nothing was scheduled. Try again in a "
                              "minute.")
        why_not = await asyncio.to_thread(seat_refusal, biz, inner, seat)
        if why_not:
            return _fail("schedule_action", why_not)
    if itype == "send_sms":
        # A scheduled "text me" (chief_text_me) is settled NOW into the asker's own record: the run that
        # sends it later has nobody signed in, so "me" would be nobody.
        import chief_text_me
        if chief_text_me.asked(inner):
            from chief_of_staff import _TURN_USER_ID
            own_id, why_not = await asyncio.to_thread(chief_text_me.own_record, biz, _TURN_USER_ID.get() or "")
            if not own_id:
                return _fail("schedule_action", f"{why_not} Nothing was scheduled.")
            inner = chief_text_me.to_record(inner, own_id)

    run_at_raw = str(action.get("run_at") or "").strip()
    run_at: Optional[datetime] = None
    if run_at_raw:
        try:
            run_at = await asyncio.to_thread(run_at_moment, biz, run_at_raw)
        except ValueError:
            return _fail("schedule_action", f"run_at not ISO-8601: {run_at_raw}")
        except LookupError:
            return _fail("schedule_action", "I couldn't read this business's clock just now, so I can't place "
                                            "that time. Nothing was scheduled; try again in a minute.")
    elif action.get("in_minutes") is not None:
        try:
            mins = max(1, int(action["in_minutes"]))
        except (TypeError, ValueError):
            return _fail("schedule_action", "in_minutes must be a number")
        run_at = datetime.now(timezone.utc) + timedelta(minutes=mins)
    if not run_at:
        return _fail("schedule_action", "need run_at (ISO) or in_minutes")
    if run_at <= datetime.now(timezone.utc) - timedelta(minutes=1):
        return _fail("schedule_action", "run_at is in the past")

    recurrence = str(action.get("recurrence") or "").strip().lower() or None
    if recurrence and recurrence not in ("daily", "weekdays", "weekly"):
        return _fail("schedule_action",
                     "recurrence must be daily, weekdays, or weekly")
    label = str(action.get("label") or "").strip() or f"Scheduled: {itype}"
    inner = {k: v for k, v in inner.items() if k not in _SERVER_KEYS}
    if asker:
        inner[ASKED_BY] = asker
    if seat:
        inner[SEAT] = seat

    row = await asyncio.to_thread(sb_clients.sb_post_as_service,
        "/chief_scheduled_actions", {
            "business_id": biz["id"], "owner_id": biz.get("owner_id"),
            "label": label[:120], "action": inner,
            "run_at": run_at.isoformat(), "recurrence": recurrence,
        })
    if not row:
        return _fail("schedule_action", "could not save the schedule")
    # THE RECEIPT IS READ BY A PERSON, and on a call it is read aloud (Kevin's seventh test call, 2026-11-30,
    # heard "two thousand twenty-six, twelve, oh one, thirteen hundred U T C"). So the time is said on the
    # business's own clock, in words, and `say` is the one plain sentence of what was scheduled.
    when = await asyncio.to_thread(when_words, biz, run_at)
    rec = f", repeating {recurrence}" if recurrence else ""
    what = _SCHEDULED_AS.get(itype) or f"\"{label[:70]}\""
    about = str(inner.get("title") or inner.get("message") or "").strip() if itype in _SCHEDULED_AS else ""
    say = f"I scheduled {what} for {when}{rec}" + (f": {about[:120].rstrip('.')}" if about else "") + "."
    return {"type": "schedule_action",
            "result": f"scheduled '{label}' for {when}{rec} — I'll notify "
                      f"you with the outcome when it runs",
            "label": f"⏰ Scheduled: {label[:70]} ({when}{rec})",
            "say": say, "run_at": run_at.isoformat(), "scheduled_type": itype,
            "nav": None}


async def handle_cancel_scheduled(client, biz, action) -> Dict:
    """Cancel a queued scheduled action by id or label match."""
    sid = str(action.get("schedule_id") or "").strip()
    label = str(action.get("label") or "").strip()
    if not sid and not label:
        return _fail("cancel_scheduled", "need schedule_id or label")
    q = f"/chief_scheduled_actions?business_id=eq.{biz['id']}&status=eq.queued"
    if sid:
        q += f"&id=eq.{sid}"
    else:
        safe = label.replace("%", "").replace("*", "")
        q += f"&label=ilike.*{safe}*"
    rows = await asyncio.to_thread(sb_clients.sb_get_as_service,
                                   q + "&select=id,label&limit=5") or []
    if not rows:
        return _fail("cancel_scheduled", "no matching queued schedule")
    for r in rows:
        await asyncio.to_thread(sb_clients.sb_patch_as_service,
            f"/chief_scheduled_actions?id=eq.{r['id']}",
            {"status": "cancelled"})
    names = ", ".join(str(r.get("label") or "")[:40] for r in rows)
    return {"type": "cancel_scheduled",
            "result": f"cancelled {len(rows)} schedule(s): {names}",
            "label": f"🗑 Cancelled: {names[:80]}", "nav": None}


async def handle_list_scheduled(client, biz, action) -> Dict:
    """What's on Chief's calendar for this business."""
    rows = await asyncio.to_thread(sb_clients.sb_get_as_service,
        f"/chief_scheduled_actions?business_id=eq.{biz['id']}"
        "&status=eq.queued&order=run_at.asc&limit=20"
        "&select=id,label,run_at,recurrence") or []
    if not rows:
        return {"type": "list_scheduled", "result": "nothing scheduled",
                "label": "📅 No scheduled actions", "nav": None}
    lines = "; ".join(
        f"{str(r.get('label') or '')[:50]} @ {str(r.get('run_at') or '')[:16]}"
        + (f" ({r['recurrence']})" if r.get("recurrence") else "")
        + f" [id={str(r.get('id'))[:8]}]"
        for r in rows)
    return {"type": "list_scheduled",
            "result": f"{len(rows)} scheduled: {lines}",
            "label": f"📅 {len(rows)} scheduled action(s)", "nav": None}


_VALID_POLICY_KEYS = {"cancellation", "deposit", "lateness", "refunds", "no_show"}


def _save_settings(biz, mutate) -> bool:
    """Read-modify-write settings for the business picture (Arc S). `mutate`
    edits settings in place and returns False to leave them unwritten.

    Written as the server, like Chief's other settings saves, because the
    door has already let this person in and RLS on businesses lets only an
    owner or admin through: a manager's write came back empty and the
    receipt still said it was saved. Read just before the write, so a
    change made since this turn began isn't undone by a whole-object write
    from its older copy. True only when the row came back saved; biz
    follows, so same-turn reads see the change."""
    path = f"/businesses?id=eq.{biz['id']}"
    rows = sb_clients.sb_get_as_service(f"{path}&select=settings&limit=1")
    if not isinstance(rows, list) or not rows:
        return False
    settings = dict(rows[0].get("settings") or {})
    if mutate(settings) is False:
        return True
    if not sb_clients.sb_patch_as_service(path, {"settings": settings}):
        return False
    biz["settings"] = settings
    return True


def _where_it_shows(biz) -> str:
    """Where the FAQ can be seen, said from the site as it stands. A composed
    site holds its FAQ in the stored page, so it re-renders here (no model
    call); a hand-built page reads the list when it's served. Runs after
    the save, so nothing here can turn a saved answer into a failure."""
    import business_faq
    try:
        rows = sb_clients.sb_get_as_service(
            f"/business_sites?business_id=eq.{biz['id']}&order=updated_at.desc&limit=1"
            "&select=status,html_content,site_config")
        site = (rows[0] if rows else {}) if isinstance(rows, list) else None
        if (business_faq.site_shows(site)
                and (site.get("site_config") or {}).get("html_source") != "manual"):
            from site_composer import refresh_if_composed_async
            refresh_if_composed_async(str(biz["id"]))
        return " ".join(business_faq.where_it_shows(biz, site))
    except Exception as e:
        logger.info(f"[chief] FAQ state skipped: {e}")
        return "Your FAQ is listed in Settings → Website concierge."


async def handle_set_business_policy(client, biz, action) -> Dict:
    """Arc S Business Picture — capture a rule of engagement. A website
    that shows the FAQ shows it, and it is what Chief answers when a client
    asks (including by text)."""
    key = (str(action.get("policy") or "").strip().lower()
           .replace("-", "_").replace(" ", "_"))
    text = str(action.get("text") or action.get("value") or "").strip()
    if key not in _VALID_POLICY_KEYS:
        return _fail("set_business_policy",
                     f"policy must be one of {sorted(_VALID_POLICY_KEYS)}")
    if not text:
        return _fail("set_business_policy", "policy text required")

    def _mut(settings):
        bp = dict(settings.get("business_picture") or {})
        pol = dict(bp.get("policies") or {})
        pol[key] = text[:600]
        bp["policies"] = pol
        settings["business_picture"] = bp

    if not await asyncio.to_thread(_save_settings, biz, _mut):
        return _fail("set_business_policy", "That didn't save. Please try again.")
    where = await asyncio.to_thread(_where_it_shows, biz)
    label_key = key.replace("_", "-")
    return {"type": "set_business_policy",
            "result": f"{label_key} policy saved, and I'll answer clients with it. {where}",
            "label": f"📋 {label_key.title()} policy saved",
            "nav": None}


async def handle_add_faq(client, biz, action) -> Dict:
    """Arc S Business Picture — add an owner-authored Q&A to the business's
    one FAQ (business_faq). The receipt carries the answer and says where it
    can be seen, so a later turn never has to guess at either."""
    import business_faq
    q = str(action.get("question") or "").strip()
    a = str(action.get("answer") or "").strip()
    if not q or not a:
        return _fail("add_faq", "both question and answer are required")

    outcome = {}

    def _mut(settings):
        outcome["v"] = business_faq.put(settings, q, a)
        return outcome["v"] != "full"

    if not await asyncio.to_thread(_save_settings, biz, _mut):
        return _fail("add_faq", "That didn't save. Please try again.")
    if outcome.get("v") == "full":
        return _fail("add_faq",
                     f"Your FAQ is full at {business_faq.FAQ_LIMIT} answers, so this one "
                     "wasn't added. Take one off in Settings → Website concierge first.")
    where = await asyncio.to_thread(_where_it_shows, biz)
    return {"type": "add_faq",
            "result": f"FAQ {outcome['v']}: \"{q[:80]}\". {where}",
            "label": f"❓ FAQ {outcome['v']}: {q[:60]}",
            "question": q,
            "answer": a,
            "nav": None}


async def handle_site_health(client, biz, action) -> Dict:
    """Site self-heal (Kevin's directive, 2026-07-10: "make sure Chief
    can fix the things practitioners run into"): one sweep over
    everything that commonly goes wrong with a composed site, each
    issue named WITH its fix. Read-only — the fixes ride existing verbs
    (refine rebuild, restore_previous_site, availability save)."""
    def _read():
        return sb_clients.sb_get_as_service(
            f"/business_sites?business_id=eq.{biz['id']}"
            "&select=site_config,html_content,status&limit=1") or []
    rows = await asyncio.to_thread(_read)
    if not rows:
        return _fail("site_health", "no site yet — compose one first")
    site = rows[0]
    cfg = site.get("site_config") or {}
    htmlc = site.get("html_content") or ""
    issues: List[str] = []
    healthy: List[str] = []

    # A hand-built site (site_adopt.py): the quality gate, the design
    # brief and the banked design all describe the composed page this one
    # REPLACED — reading them here reported the old build's troubles as
    # today's. Its own lines instead; the live checks below still apply.
    hand_built = False
    try:
        import site_adopt
        hand_built = site_adopt.is_hand_built(cfg)
        if hand_built:
            _h, _i = site_adopt.health_lines(cfg)
            healthy.extend(_h)
            issues.extend(_i)
    except Exception:
        hand_built = False

    if not hand_built:
        for c in ((cfg.get("quality_report") or {}).get("checks") or []):
            if not c.get("ok"):
                issues.append(f"gate '{c.get('name')}': {str(c.get('detail'))[:110]}")
        if not any(i.startswith("gate") for i in issues):
            healthy.append("quality gate clean")

    # The saved status is the verdict on the last full compose: when it says
    # the brief ran ("applied", "applied_thin") or the approved blueprint
    # drove the page ("blueprint"), a dro_failure beside it is stale (re-
    # renders used to stamp one), and telling the owner to pay for a
    # recompose over it would be wrong.
    if cfg.get("dro_failure") and not hand_built \
            and cfg.get("dro_status") not in ("applied", "applied_thin", "blueprint"):
        issues.append("last compose ran WITHOUT its design brief "
                      f"({str((cfg.get('dro_failure') or {}).get('detail'))[:80]}) "
                      "— fix: run a recompose (refine keeps the current look)")
    if "/public/booking/" in htmlc:
        issues.append("the site carries the OLD booking link — fix: a "
                      "refine recompose re-stamps the current /book link")
    try:
        from booking_widget_router import booking_is_live
        _settings = biz.get("settings") or {}
        _av = (_settings.get("availability")
               if isinstance(_settings.get("availability"), dict) else {})
        if booking_is_live(biz["id"], _settings) and not _av.get("timezone"):
            issues.append("booking hours carry no timezone (slots can show "
                          "shifted times) — fix: open Availability and Save once")
    except Exception:
        pass
    if cfg.get("previous_compose") and not hand_built:
        healthy.append("a previous design is banked (\"go back\" works)")
    if site.get("status") != "published":
        issues.append(f"site status is '{site.get('status')}' — not published")

    # The last visual check (site_check.py): what the system SAW on the
    # live pages — alignment, overlap, broken images — in plain words.
    # Its findings count as issues; its clean bill counts as health.
    last = cfg.get("last_site_check") if isinstance(cfg.get("last_site_check"), dict) else None
    if last:
        try:
            import site_check
            looked = site_check.describe(last)
        except Exception:
            looked = ""
        if last.get("ok") and not last.get("findings"):
            healthy.append("last visual check found nothing out of place")
        elif last.get("ok"):
            for f in (last.get("findings") or [])[:5]:
                issues.append(f"seen on the live site: {f.get('what')} ({f.get('where')})"
                              " — fix: say 'check my site' after any change to re-check")
        elif last.get("error") and last.get("error") not in ("no_site",):
            healthy.append(f"last visual check could not run ({last.get('summary')})")
    else:
        looked = ""

    if not issues:
        return {"type": "site_health",
                "result": "site healthy — " + "; ".join(healthy or ["no known issues"])
                          + (f"\n{looked}" if looked else ""),
                "label": "✅ Site health: clean", "nav": _nav("build"),
                "signal": {"issues": 0}}
    listing = " | ".join(issues[:6]) + (f" (+{len(issues) - 6} more)"
                                        if len(issues) > 6 else "")
    return {"type": "site_health",
            "result": f"{len(issues)} issue(s) found: {listing}"
                      + (f"\n{looked}" if looked else ""),
            "label": f"🩺 Site health: {len(issues)} issue(s)",
            "nav": _nav("build"),
            "signal": {"issues": len(issues)}}


async def handle_restore_previous_site(client, biz, action) -> Dict:
    """Compose safety net (2026-07-10) — swap the live site back to the
    previous full-compose design. Trust discipline: owner-scoped, no
    external effects, fully reversible (the swap is symmetric — asking
    again switches back). The undo for a redesign roll the owner hates."""
    import site_composer
    try:
        res = await asyncio.to_thread(
            site_composer.restore_previous_compose, biz["id"])
    except Exception as e:
        return _fail("restore_previous_site", f"restore failed: {e}")
    if not isinstance(res, dict) or not res.get("ok"):
        return _fail("restore_previous_site",
                     (res or {}).get("error") or "restore failed")
    return {"type": "restore_previous_site",
            "result": ("previous design restored and live — ask me again "
                       "any time to swap back"),
            "label": "⏪ Previous site design restored",
            "nav": _nav("build")}


async def handle_analyze_trends(client, biz, action) -> Dict:
    """Chief Layers arc — on-demand longitudinal analysis ("how's my
    business trending?"). Runs the weekly insight engine now, bypassing
    the cadence but never the eligibility gate. Per-business data only;
    writes insight memories + an activity row; nothing external sends."""
    import chief_insights
    try:
        res = await asyncio.to_thread(
            chief_insights.run_for_business, biz["id"], True)
    except Exception as e:
        return _fail("analyze_trends", f"analysis failed: {e}")
    if not isinstance(res, dict) or not res.get("ok"):
        return _fail("analyze_trends",
                     (res or {}).get("error") or "analysis failed")
    if res.get("skipped") == "not_enough_history":
        return {
            "type": "analyze_trends",
            "result": ("not enough history yet — the analysis needs a few "
                       "weeks of sessions or paid invoices to find real patterns"),
            "label": "Trend analysis: not enough history yet",
            "nav": None,
        }
    insights = res.get("insights") or []
    if not insights:
        return {
            "type": "analyze_trends",
            "result": ("analysis ran across the last 12 weeks — no significant "
                       "NEW patterns beyond the longitudinal insights already "
                       "in your context"),
            "label": "Trend analysis: no new patterns",
            "nav": None,
        }
    summary = " | ".join(
        f"{i.get('pattern')} Move: {i.get('move')}" for i in insights)
    return {
        "type": "analyze_trends",
        "result": f"{len(insights)} new insight(s): {summary}",
        "label": f"Analyzed 12 weeks of trends — {len(insights)} new insight(s)",
        "nav": None,
    }


async def handle_run_market_research(client, biz, action) -> Dict:
    """v1: synthesize market analysis from an AI plan. v2 will integrate
    real web search. The Chief passes queries it would run; we use them
    as prompt context so the AI produces realistic, grounded output."""
    queries = action.get("queries") or []
    if isinstance(queries, str):
        queries = [queries]
    if not isinstance(queries, list) or not queries:
        return _fail("run_market_research", "queries array required")

    voice = biz.get("voice_profile") or {}
    audience = voice.get("audience") or "unspecified audience"
    practitioner = (biz.get("settings") or {}).get("practitioner_name", "the practitioner")
    biz_name = biz.get("name", "the business")
    biz_type = biz.get("type", "general")
    custom_type = (biz.get("settings") or {}).get("custom_type") or ""

    system = (
        "You are a market analyst generating a grounded, realistic market-research summary "
        "for a practitioner launching a new business. Use typical knowledge of the industry, "
        "likely competitors in their area, standard pricing ranges, and common gaps. Be honest "
        "about challenges. Return STRICT JSON only, no prose outside JSON."
    )
    user_msg = (
        f"Business: {biz_name}\nType: {biz_type}{f' ({custom_type})' if custom_type else ''}\n"
        f"Practitioner: {practitioner}\nAudience: {audience}\n\n"
        f"Search queries the Chief wanted to run:\n" + "\n".join(f"- {q}" for q in queries) + "\n\n"
        "Produce JSON with this exact shape:\n"
        "{\n"
        "  \"competitors\": [{\"name\": str, \"url\": str, \"pricing\": str, \"offerings\": str, \"strengths\": str, \"weaknesses\": str}, ...],\n"
        "  \"market_trends\": str,\n"
        "  \"gaps\": str,\n"
        "  \"local_demand\": str\n"
        "}\n"
        "Return 3-5 competitors. Keep each string concise."
    )
    raw = await _call_claude(client, system, [{"role": "user", "content": user_msg}], max_tokens=1600)
    if not raw:
        return _fail("run_market_research", "AI synthesis failed")

    parsed: Optional[Dict] = None
    try:
        s = raw.find("{")
        e = raw.rfind("}")
        if s >= 0 and e > s:
            parsed = json.loads(raw[s:e + 1])
    except json.JSONDecodeError:
        parsed = None
    if not parsed:
        return _fail("run_market_research", "AI returned unparseable JSON")

    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("run_market_research", "could not load strategy track")
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}",
              {"market_research": parsed})

    comp_count = len(parsed.get("competitors") or [])
    return {
        "type": "run_market_research",
        "result": f"found {comp_count} competitors",
        "label": "Market research completed",
        "nav": {"tab": "build", "page": "strategy-track"},
        "research": parsed,
    }


async def handle_save_business_model(client, biz, action) -> Dict:
    if _church_course(biz):
        return _not_a_churchs("save_business_model")
    canvas = action.get("canvas") or action.get("data")
    if not isinstance(canvas, dict):
        return _fail("save_business_model", "canvas object required")
    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("save_business_model", "could not load strategy track")
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}",
              {"business_model": canvas})
    return {
        "type": "save_business_model",
        "result": "saved",
        "label": "Business Model Canvas saved",
        "nav": {"tab": "build", "page": "strategy-track"},
    }


async def handle_save_pricing(client, biz, action) -> Dict:
    if _church_course(biz):
        return _not_a_churchs("save_pricing")
    payload: Dict[str, Any] = {}
    if "tiers" in action:
        payload["tiers"] = action["tiers"]
    if "rationale" in action:
        payload["rationale"] = action["rationale"]
    if "comparison" in action:
        payload["comparison"] = action["comparison"]
    if not payload:
        payload = action.get("data") or {}
    if not payload:
        return _fail("save_pricing", "pricing payload required")
    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("save_pricing", "could not load strategy track")
    # Merge so rationale/comparison can land in separate turns
    merged = {**(track.get("pricing_strategy") or {}), **payload}
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}",
              {"pricing_strategy": merged})
    return {
        "type": "save_pricing",
        "result": "saved",
        "label": "Pricing strategy saved",
        "nav": {"tab": "build", "page": "strategy-track"},
    }


async def handle_save_packages(client, biz, action) -> Dict:
    if _church_course(biz):
        return _not_a_churchs("save_packages")
    packages = action.get("packages") or action.get("data")
    if not isinstance(packages, list):
        return _fail("save_packages", "packages array required")
    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("save_packages", "could not load strategy track")
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}",
              {"service_packages": packages})
    return {
        "type": "save_packages",
        "result": f"{len(packages)} packages saved",
        "label": "Service packages saved",
        "nav": {"tab": "build", "page": "strategy-track"},
    }


async def handle_save_projections(client, biz, action) -> Dict:
    if _church_course(biz):
        return _not_a_churchs("save_projections")
    payload: Dict[str, Any] = {}
    for k in ("scenarios", "expenses", "break_even", "monthly_net", "notes"):
        if k in action:
            payload[k] = action[k]
    if not payload:
        payload = action.get("data") or {}
    if not payload:
        return _fail("save_projections", "projections payload required")
    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("save_projections", "could not load strategy track")
    merged = {**(track.get("financial_projections") or {}), **payload}
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}",
              {"financial_projections": merged})
    return {
        "type": "save_projections",
        "result": "saved",
        "label": "Financial projections saved",
        "nav": {"tab": "build", "page": "strategy-track"},
    }


async def handle_save_swot(client, biz, action) -> Dict:
    if _church_course(biz):
        return _not_a_churchs("save_swot")
    payload: Dict[str, Any] = {}
    for k in ("strengths", "weaknesses", "opportunities", "threats"):
        if k in action:
            payload[k] = action[k]
    if not payload:
        payload = action.get("data") or {}
    if not payload:
        return _fail("save_swot", "swot payload required")
    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("save_swot", "could not load strategy track")
    merged = {**(track.get("swot") or {}), **payload}
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}",
              {"swot": merged})
    return {
        "type": "save_swot",
        "result": "saved",
        "label": "SWOT analysis saved",
        "nav": {"tab": "build", "page": "strategy-track"},
    }


async def handle_save_launch_plan(client, biz, action) -> Dict:
    weeks = action.get("weeks")
    if not isinstance(weeks, list):
        # Allow a full object that includes weeks
        data = action.get("data") or {}
        weeks = data.get("weeks") if isinstance(data, dict) else None
    if _church_course(biz):
        return await _save_church_weeks(client, biz, weeks, "save_launch_plan")
    if not isinstance(weeks, list):
        return _fail("save_launch_plan", "weeks array required")

    # Normalize — each action gets a `completed: false` default.
    norm_weeks = []
    for w in weeks:
        if not isinstance(w, dict):
            continue
        actions_list = w.get("actions") or []
        norm_actions = []
        for a in actions_list:
            if isinstance(a, str):
                norm_actions.append({"description": a, "completed": False})
            elif isinstance(a, dict):
                na = {"description": a.get("description") or a.get("text") or "",
                      "completed": bool(a.get("completed", False))}
                if a.get("system_link"):
                    na["system_link"] = a["system_link"]
                norm_actions.append(na)
        norm_weeks.append({
            "week": w.get("week") or (len(norm_weeks) + 1),
            "theme": w.get("theme") or "",
            "actions": norm_actions,
        })

    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("save_launch_plan", "could not load strategy track")
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}",
              {"launch_plan": {"weeks": norm_weeks}})
    return {
        "type": "save_launch_plan",
        "result": f"{len(norm_weeks)} weeks saved",
        "label": "Launch plan saved",
        "nav": {"tab": "build", "page": "strategy-track"},
    }


async def _seed_products_module_from_packages(client, biz_id: str, packages: List[Dict]) -> Optional[str]:
    """Create a Products/Services module and entries for each package.
    Returns module_id on success."""
    if not packages:
        return None

    # Reuse if an earlier run created it.
    existing = await _sb(client, "GET",
        f"/custom_modules?business_id=eq.{biz_id}&slug=eq.products-services&limit=1&select=id")
    if existing:
        module_id = existing[0]["id"]
    else:
        created = await _sb(client, "POST", "/custom_modules", {
            "business_id": biz_id,
            "name": "Products & Services",
            "slug": "products-services",
            "description": "Your offerings from the Solutionist Academy",
            "icon": "💼",
            "schema": {
                "fields": [
                    {"name": "name",        "type": "text",     "label": "Name", "required": True},
                    {"name": "description", "type": "textarea", "label": "Description"},
                    {"name": "price",       "type": "text",     "label": "Price"},
                    {"name": "duration",    "type": "text",     "label": "Duration"},
                    {"name": "delivery_format", "type": "text", "label": "Delivery format"},
                    {"name": "included",    "type": "textarea", "label": "What's included"},
                ],
                "default_sort": "created_at",
                "default_view": "list",
                "views": ["list"],
            },
            "agent_config": {"enabled": True, "triggers": []},
            "public_display": {
                "enabled": True, "display_type": "list",
                "title_override": "Services",
                "visible_fields": ["name", "description", "price"],
                "hidden_fields": [],
                "max_display": 20, "sort_by": "created_at",
            },
            "is_active": True,
        })
        if not created or not isinstance(created, list):
            return None
        module_id = created[0]["id"]

    for p in packages:
        if not isinstance(p, dict):
            continue
        included = p.get("included")
        if isinstance(included, list):
            included = "\n".join(f"• {x}" for x in included)
        await _sb(client, "POST", "/module_entries", {
            "module_id": module_id, "business_id": biz_id,
            "data": {
                "name": p.get("name") or "Package",
                "description": p.get("description") or "",
                "price": str(p.get("price") or ""),
                "duration": p.get("duration") or "",
                "delivery_format": p.get("delivery_format") or "",
                "included": included or "",
            },
            "status": "active",
            "created_by": "strategy_track",
            "source": "strategy_track",
        })
    return module_id


async def _seed_default_intake_form(client, biz_id: str, biz_type: str) -> None:
    # Don't seed if the business already has an active intake form.
    existing = await _sb(client, "GET",
        f"/intake_forms?business_id=eq.{biz_id}&is_active=eq.true&limit=1&select=id")
    if existing:
        return
    form_type_map = {
        "church": "connect_card",
        "coaching": "discovery",
        "agency": "consultation",
        "nonprofit": "volunteer",
        "ecommerce": "general",
    }
    form_type = form_type_map.get(biz_type, "general")
    name_map = {
        "church": "Visitor Connect Card",
        "coaching": "Discovery Call Request",
        "agency": "Consultation Request",
        "nonprofit": "Get Involved",
        "ecommerce": "Contact Form",
    }
    await _sb(client, "POST", "/intake_forms", {
        "business_id": biz_id,
        "name": name_map.get(biz_type, "Contact Form"),
        "form_type": form_type,
        "fields": [
            {"name": "name",  "type": "text",     "label": "Your Name", "required": True},
            {"name": "email", "type": "email",    "label": "Email",     "required": True},
            {"name": "phone", "type": "text",     "label": "Phone"},
            {"name": "message", "type": "textarea", "label": "How can we help?"},
        ],
        "settings": {"confirmation_message": "Thanks — we'll be in touch soon.", "auto_score": True},
        "is_active": True,
    })


async def _generate_strategy_site(client, biz: Dict, track: Dict) -> None:
    """Generate an initial site using strategy track context. Soft-fail."""
    biz_id = biz["id"]
    # Skip if a site already exists
    existing = await _sb(client, "GET",
        f"/business_sites?business_id=eq.{biz_id}&limit=1&select=id")
    if existing:
        return

    # CANONICAL ENGINE (DRL arc): the legacy LLM-writes-HTML generator is
    # retired. The initial strategy-launch site is composed by the Module
    # Composer (DRO-driven). Run in a thread so the event loop isn't blocked.
    try:
        from site_composer import compose_site
        await asyncio.to_thread(compose_site, biz_id, "", True)
    except Exception as e:
        logger.warning(f"[strategy] initial site compose failed (non-fatal): {e}")


async def handle_session_summary(client, biz, action) -> Dict:
    """Append a coaching-session summary onto the strategy track row.
    Stored under phases.session_log for the dashboard's Session History."""
    summary = (action.get("summary") or "").strip()
    if not summary:
        return _fail("session_summary", "summary required")
    phases_progressed = action.get("phases_progressed") or []
    if not isinstance(phases_progressed, list):
        phases_progressed = []

    track = await (_church_track(client, biz) if _church_course(biz)
                   else _get_or_create_strategy_track(client, biz["id"]))
    if not track:
        return _fail("session_summary", "could not load strategy track")

    phases = dict(track.get("phases") or {})
    log = list(phases.get("session_log") or [])
    log.append({
        "date": datetime.now(timezone.utc).date().isoformat(),
        "ts": datetime.now(timezone.utc).isoformat(),
        "summary": summary[:1000],
        "phases_progressed": [str(p) for p in phases_progressed][:10],
    })
    # Keep the last 50 — plenty of history without bloating the row.
    phases["session_log"] = log[-50:]
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}",
              {"phases": phases})

    return {
        "type": "session_summary",
        "result": "logged",
        "label": "Session summary saved",
        "nav": {"tab": "build", "page": "strategy-track"},
    }


async def handle_complete_strategy_track(client, biz, action) -> Dict:
    """Finalize the track: create products module + entries from packages,
    seed an intake form, generate the site, flip settings.track to 'launched',
    and mark the track completed.

    A church's planning course finishes differently: the plan is marked
    written and nothing is built or changed (_finish_church_plan)."""
    if _church_course(biz):
        return await _finish_church_plan(client, biz)
    track = await _get_or_create_strategy_track(client, biz["id"])
    if not track:
        return _fail("complete_strategy_track", "could not load strategy track")

    packages = track.get("service_packages") or []
    module_id = await _seed_products_module_from_packages(client, biz["id"], packages)
    await _seed_default_intake_form(client, biz["id"], biz.get("type", "general"))

    # Phase 1: auto-assemble the business-type core module set (blueprint walk).
    # Converges with the Purpose-track path (business_profile_router.seed_from_onboarding)
    # so no practitioner onboards without module auto-assembly (Fork 5). Non-fatal —
    # a provisioning hiccup must never block strategy-track completion.
    try:
        import module_blueprint_agent
        await asyncio.to_thread(
            module_blueprint_agent.provision_modules, biz["id"], biz.get("type", "custom")
        )
    except Exception as e:
        logger.warning(f"[strategy_complete] blueprint provision failed (non-fatal): {e}")

    # Best-effort site generation
    try:
        await _generate_strategy_site(client, biz, track)
    except Exception as e:
        logger.warning(f"Strategy site generation failed: {e}")

    # Flip business track → "launched"
    settings = dict(biz.get("settings") or {})
    settings["track"] = "launched"
    await _sb(client, "PATCH", f"/businesses?id=eq.{biz['id']}", {"settings": settings})

    # Mark track completed
    await _sb(client, "PATCH", f"/strategy_tracks?id=eq.{track['id']}", {
        "status": "completed",
        "completed_at": datetime.now(timezone.utc).isoformat(),
    })

    # Pull service_models / pricing_models into business_profiles from
    # what the Strategy Coach saved. Non-fatal — if the profile import
    # fails for any reason, the track still completes cleanly.
    try:
        await asyncio.to_thread(business_profile_agent.import_from_strategy_track, biz["id"])
    except Exception as e:
        logger.warning(f"[strategy_complete] business_profile import failed (non-fatal): {e}")

    return {
        "type": "complete_strategy_track",
        "result": "launched",
        "label": "Solutionist Academy complete — business is live",
        "nav": {"tab": "build", "page": "strategy-track"},
        "products_module_id": module_id,
    }


