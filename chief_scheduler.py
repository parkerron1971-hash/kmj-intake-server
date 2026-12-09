"""
chief_scheduler.py — "schedule anything" (2026-07-10, Kevin's
adaptive-Chief directive).

Chief's action toolkit could only act NOW; a real assistant's power is
deferring and composing. This module executes chief_scheduled_actions
rows when they come due: any ACTION_HANDLERS verb, one-shot or
recurring, with the outcome delivered back to the login that asked as a
Web Push + activity-rail entry (M-23: not the shared notifications).

Tick: every minute on the scheduler leader (gl_drain precedent).
Kill switch: CHIEF_SCHEDULER=off.

Safety: verbs that only make sense in a live client session (navigate,
set_timer) and self-nesting (schedule_action & friends) are refused at
SCHEDULING time in chief_of_staff.handle_schedule_action — by the time
a row exists here it's executable. A handler crash marks the row
failed with the error preserved; recurrence reschedules instead of
completing; every outcome is visible, nothing fails dark.
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import httpx

import sb_clients

logger = logging.getLogger("chief_scheduler")

MAX_PER_TICK = 25

# Denylist mirrored from chief_of_staff.handle_schedule_action —
# belt-and-suspenders in case a row is inserted by other means.
CLIENT_ONLY_OR_NESTING = {"navigate", "set_timer", "schedule_action",
                          "cancel_scheduled", "list_scheduled"}

# Whose run this is (M-23): the login that asked, set by the server on the stored action
# (chief_strategy_actions.ASKED_BY). Rows without one were made by the server itself, or before it was kept: those
# are the owner's, as they always were.
_RUN_FOR: contextvars.ContextVar[str] = contextvars.ContextVar("chief_scheduled_run_for", default="")


def run_for() -> str:
    """The login a scheduled run is for, inside the run; "" outside one."""
    return _RUN_FOR.get()


def _asker(biz: Dict[str, Any], row: Dict[str, Any]) -> str:
    action = row.get("action") if isinstance(row.get("action"), dict) else {}
    return str(action.get("_asked_by") or (biz or {}).get("owner_id") or "")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _next_run(run_at: datetime, recurrence: str) -> Optional[datetime]:
    """The next occurrence AFTER now, stepping from the scheduled time so
    a delayed tick doesn't drift the schedule."""
    step = {"daily": timedelta(days=1), "weekly": timedelta(weeks=1),
            "weekdays": timedelta(days=1)}.get(recurrence)
    if not step:
        return None
    nxt = run_at
    while nxt <= _now():
        nxt += step
        if recurrence == "weekdays":
            while nxt.weekday() >= 5:   # Sat/Sun roll to Monday
                nxt += timedelta(days=1)
    return nxt


async def _notify_outcome(biz: Dict[str, Any], row: Dict[str, Any],
                          ok: bool, detail: str) -> None:
    """Deliver the outcome to the login that asked (M-23): a push to their own devices and a line in their own Chief
    activity. The business's shared notifications, which every seat reads, carry only the owner's own, as before.
    Best-effort on every leg: a delivery hiccup never fails the run."""
    title = ("⏰ " + str(row.get("label") or "Scheduled action")) if ok else \
            ("⚠️ Scheduled action failed: " + str(row.get("label") or ""))
    body = detail[:240]
    owner = _asker(biz, row)
    if owner and owner == str(biz.get("owner_id") or ""):
        try:
            await asyncio.to_thread(sb_clients.sb_post_as_service, "/chief_notifications", {
                "business_id": biz["id"], "type": "reminder",
                "title": title[:120], "body": body, "priority": "normal",
            })
        except Exception as e:
            logger.warning(f"[scheduler] notification insert failed: {e}")
    if owner:
        try:
            import push_notifications
            await asyncio.to_thread(
                push_notifications.send_to_user, str(owner),
                title=title[:80], body=body[:160], nav="home")
        except Exception as e:
            logger.warning(f"[scheduler] push failed (non-fatal): {e}")
        try:
            await asyncio.to_thread(sb_clients.sb_post_as_service, "/chief_activity", {
                "user_id": str(owner), "business_id": biz["id"],
                "source": "system",
                "action_type": f"scheduled:{(row.get('action') or {}).get('type')}",
                "label": title[:120], "summary": body,
            })
        except Exception as e:
            logger.warning(f"[scheduler] activity log failed: {e}")


async def _execute_row(row: Dict[str, Any]) -> None:
    rid = row.get("id")
    action = row.get("action") if isinstance(row.get("action"), dict) else {}
    atype = str(action.get("type") or "")

    biz_rows = await asyncio.to_thread(
        sb_clients.sb_get_as_service,
        f"/businesses?id=eq.{row.get('business_id')}"
        "&select=id,name,type,settings,owner_id&limit=1")
    biz = (biz_rows or [None])[0]
    if not biz:
        await asyncio.to_thread(sb_clients.sb_patch_as_service,
            f"/chief_scheduled_actions?id=eq.{rid}",
            {"status": "failed", "last_error": "business not found",
             "last_run_at": _now().isoformat()})
        return
    # A sample church's scheduled moves never run: nothing in it is sent or
    # done for real, and its owner is not told about it (sample_church.py,
    # BE-3). Closed, so it isn't picked up again every minute.
    import sample_church
    if await sample_church.is_sample_async(biz.get("id")):
        await asyncio.to_thread(sb_clients.sb_patch_as_service,
            f"/chief_scheduled_actions?id=eq.{rid}",
            {"status": "failed", "last_error": "sample church",
             "last_run_at": _now().isoformat()})
        return

    recurrence_raw = str(row.get("recurrence") or "").strip().lower()
    asker = _asker(biz, row)
    owners = bool(asker) and asker == str(biz.get("owner_id") or "")
    # Set by someone other than the owner (M-23, part 2): it runs as them, under their seat now, or not at all.
    for_someone_else = bool(asker) and not owners
    scope: Optional[Dict[str, Any]] = None

    # LEDGER STAGE 0 (2026-08-03) — the scheduler consults the registry.
    # It used to run ANY handler verb at its due time with only a 5-verb
    # client-only denylist: a class-C verb scheduled once in chat then
    # fired unprompted, forever, on a recurrence, with the chat path's
    # _gate_class_c nowhere near it.
    #
    # Recurring class C keeps running only when it's the owner's (M-23): a
    # row the owner asked for, or one the server made with no asker (both
    # are the owner's, _asker). Only then does the call name
    # owner_scheduled, so the engine's unattended-class-C refusal
    # (2026-10-11) lets it through with that rule on the ledger. A row
    # someone else asked for names no owner authority: an action that
    # can't be undone doesn't run for them unattended (and isn't scheduled
    # for them in the first place, chief_strategy_actions.later_refusal).
    # What this gate also enforces is the registry's own standing rule
    # that BULK verbs are never autonomy-eligible at any class, which
    # this path has been quietly violating. Unknown/unclassified fails
    # closed, matching _gate_class_c.
    # STAGE 3: one evaluator instead of a local registry read. It adds the
    # regulated-vertical gate (a scheduled client-facing send for a
    # therapist is unattended client contact) on top of the bulk and
    # drift refusals this path already made.
    authorized_by = "scheduled"
    gate_refusal: Optional[str] = None
    # An announcement scheduled from Text (sms_routing.ANNOUNCEMENT) is not
    # a Chief verb and never passes through Chief: a person who can send
    # announcements wrote it and picked the time, and its runner checks
    # again at send time that they still can. It skips the verb registry,
    # which knows only Chief's verbs (and would refuse it as unknown).
    announcement = atype == "sms_announcement"
    # A New here text (new_here.KIND) is the same: the church wrote it and
    # turned it on, a guest asked for it by texting the church's word, and
    # its runner reads all of that again at send time.
    new_here_text = atype == "new_here_text"
    if announcement or new_here_text:
        authorized_by = "practitioner_scheduled"
    if atype not in CLIENT_ONLY_OR_NESTING and not announcement and not new_here_text:
        try:
            import policy_engine
            verdict = policy_engine.evaluate(
                str(biz.get("id") or ""), verb=atype, surface="scheduled",
                prompted=False, biz_row=biz, user_id=(asker if for_someone_else else None),
                owner_authority=("owner_scheduled" if owners else None))
            # Cadence is NOT appended to the rule: "scheduled" already
            # implies unattended, and payload.recurrence carries the
            # once-vs-recurring fact in a queryable field.
            authorized_by = verdict.rule
            if not verdict.allowed:
                gate_refusal = verdict.reason
        except Exception as e:
            logger.warning(f"[scheduler] policy check failed for {atype}: {e}")
            gate_refusal = "action safety check unavailable"
        if not gate_refusal:
            # Who may set it for later is read again when it runs (M-23), a mission's steps included, and so is
            # the seat of whoever set it, if not the owner.
            try:
                import chief_strategy_actions
                gate_refusal, scope = await asyncio.to_thread(chief_strategy_actions.run_refusal, biz, action, asker)
            except Exception as e:
                logger.warning(f"[scheduler] who-asked check failed for {atype}: {e}")
                gate_refusal = "the check of who set this could not be made"

    ok, detail = False, ""
    if gate_refusal:
        detail = gate_refusal
    elif announcement:
        try:
            import sms_routing
            ok, detail = await sms_routing.run_scheduled_announcement(biz, action)
        except Exception as e:
            ok, detail = False, f"announcement raised: {e}"
    elif new_here_text:
        try:
            import new_here
            ok, detail = await new_here.run_scheduled(biz, action)
        except Exception as e:
            ok, detail = False, f"New here text raised: {e}"
    elif atype in CLIENT_ONLY_OR_NESTING:
        detail = f"'{atype}' can't run server-side"
    else:
        # Lazy import (workflow_engine precedent) — Chief's whole verb
        # set is the scheduler's verb set, no second registry to drift.
        from chief_of_staff import ACTION_HANDLERS
        handler = ACTION_HANDLERS.get(atype)
        if not handler:
            detail = f"unknown action '{atype}'"
        else:
            try:
                # Every run from here is unattended by definition. Set
                # rather than defaulted, and set on the dict the handler
                # actually receives, so a stored payload cannot arrive
                # claiming otherwise: a schedule that could declare
                # itself prompted would be a schedule that approves its
                # own irreversible actions. Handlers that don't care
                # ignore it; publish_post uses it to demand a recorded
                # human approval before posting in public.
                # A copy without who asked: the verb runs for that login (run_for), it doesn't read it.
                action = {k: v for k, v in action.items() if k not in ("_asked_by", "_seat")}
                action["_unattended"] = True
                token = _RUN_FOR.set(asker)
                # Someone other than the owner: the run is theirs, as a chat turn of theirs is: their login and
                # their areas. The owner's own keeps no login, as before, so nothing reads a run as the owner
                # being there in person (chief_of_staff._owner_signed_in).
                turn: list = []
                if for_someone_else:
                    import chief_areas
                    from chief_of_staff import _TURN_USER_ID
                    turn = [(_TURN_USER_ID, _TURN_USER_ID.set(asker)), (chief_areas.TURN, chief_areas.TURN.set(scope))]
                try:
                    async with httpx.AsyncClient() as client:
                        result = await handler(client, biz, action)
                finally:
                    for var, tok in reversed(turn):
                        var.reset(tok)
                    _RUN_FOR.reset(token)
                res_text = str((result or {}).get("result") or "")
                # "failed": True is the machine-readable failure seam
                # (PR #345); the "failed…" result-text prefix is the
                # older convention. Honor both — a failed handler that
                # audits as ok=true is worse than no audit row.
                ok = not ((result or {}).get("failed") is True
                          or res_text.lower().startswith("failed"))
                detail = (str((result or {}).get("label") or "") or res_text
                          or "done")[:240]
            except Exception as e:
                detail = f"handler raised: {e}"

    recurrence = recurrence_raw
    nxt = _next_run(_parse_ts(row.get("run_at")), recurrence) if ok and recurrence else None
    patch: Dict[str, Any] = {"last_run_at": _now().isoformat()}
    if nxt:
        patch["run_at"] = nxt.isoformat()          # stays queued
    else:
        patch["status"] = "done" if ok else "failed"
        if not ok:
            patch["last_error"] = detail[:300]
    await asyncio.to_thread(sb_clients.sb_patch_as_service,
        f"/chief_scheduled_actions?id=eq.{rid}", patch)

    # S11 audit coverage — EVERY scheduled execution lands in the
    # unified audit log with the ok/failed truth, not just the ones
    # that also managed to notify. actor_type must pass the table's
    # CHECK ('user','chief','agent','system'), so the scheduler's
    # identity rides actor_id + source. Fail-soft by construction:
    # audit_log.record never raises, and a False return is logged.
    try:
        import audit_log
        wrote = await asyncio.to_thread(
            audit_log.record, biz["id"],
            actor_type="system", actor_id="scheduler",
            verb=(atype or "unknown")[:80],
            ok=ok, error=(detail[:500] if not ok else None),
            summary=(str(row.get("label") or "") or detail)[:240],
            payload={"scheduled_action_id": str(rid),
                     "asked_by": asker or None,
                     "recurrence": recurrence or None,
                     "authorized_by": authorized_by},
            source="scheduler")
        if not wrote:
            logger.warning(f"[scheduler] audit write failed for {atype} ({str(rid)[:8]})")
    except Exception as e:
        logger.warning(f"[scheduler] audit write failed for {atype}: {e}")

    await _notify_outcome(biz, row, ok, detail)
    logger.info(f"[scheduler] {('ok' if ok else 'FAIL')} {atype} "
                f"({str(rid)[:8]}) — {detail[:80]}"
                + (f" — next {nxt.isoformat()}" if nxt else ""))


def _parse_ts(v: Any) -> datetime:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return _now()


async def due_tick() -> None:
    """Scheduler tick (leader-gated, every minute)."""
    if (os.environ.get("CHIEF_SCHEDULER") or "on").lower() == "off":
        return
    try:
        rows = await asyncio.to_thread(
            sb_clients.sb_get_as_service,
            f"/chief_scheduled_actions?status=eq.queued"
            # Z form — '+00:00' reads as a space in query strings.
            f"&run_at=lte.{_now().isoformat().replace('+00:00', 'Z')}"
            f"&order=run_at.asc&limit={MAX_PER_TICK}&select=*")
    except Exception as e:  # pragma: no cover
        logger.warning(f"[scheduler] due fetch failed: {e}")
        return
    for row in rows or []:
        try:
            await _execute_row(row)
        except Exception as e:  # pragma: no cover
            logger.warning(f"[scheduler] row {str(row.get('id'))[:8]} crashed: {e}")
