"""
church_win_back.py — one kind note, a month after a church leaves.

Kevin, 2026-11-28 (via KAI): yes to a win-back note. When a church
cancels, send ONE email 30 days later: what's new since it left, that its
records are still there to download, a link to come back, and the reason
it left asked but optional. One email only, never repeated, and it
respects unsubscribes.

  * Who: a church (vertical "ministry") whose plan was cancelled because
    someone ASKED to cancel it (Stripe's cancellation_details.reason
    "cancellation_requested"). A plan Stripe ended after a failed card is
    not a church that chose to leave, and is not written to here.
  * When: 30 days after the plan ended (the subscription's ended_at), on
    the daily run, up to WINDOW_DAYS later if a run was missed. A church
    that came back (status no longer canceled) is never written to.
  * Once: the durable delivery key business/<id>/win_back
    (lifecycle_delivery.send_once), the same rail every lifecycle email
    uses, so a retried run, a second replica or next month's run sends
    nothing more.
  * Unsubscribes and bounces: send_via_resend refuses a suppressed address,
    and every email carries the one-click List-Unsubscribe.
  * What's new: the What's New ledger (platform_updates), the newest
    updates a church owner would see dated after the plan ended, in the
    church's own words, three at most. None: the line is left out.
  * The reason: asked in the email, answered by replying (to the support
    address). When the church already gave one in the Billing portal, it
    isn't asked again.

Switch: WIN_BACK_EMAIL=off|on (default off; a new email switches on on a
Thursday). LIFECYCLE_EMAILS=off also stops it.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger("church_win_back")

AFTER_DAYS = 30
WINDOW_DAYS = 14             # a missed run still sends, up to day 44
MOST_UPDATES = 3
CHOSE_TO_LEAVE = "cancellation_requested"


def enabled() -> bool:
    return (os.environ.get("WIN_BACK_EMAIL") or "off").strip().lower() == "on"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ─── What's new since it left ────────────────────────────────────────

def news_since(left_on: str, business: Dict[str, Any]) -> List[Dict[str, str]]:
    """The newest updates a church owner sees, dated after `left_on`
    (YYYY-MM-DD), in the church's words. Never raises: no news is a note
    without the list, never no note."""
    try:
        import platform_updates as pu
        import vertical_registry
        # The kind the app's own What's New uses (platform_updates.viewer_for).
        kind = vertical_registry.resolve(str(business.get("type") or "")) or "ministry"
        # Its own id, so an update that waits on a switch (needs) is told only where it is on there.
        viewer = pu.Viewer(kind=kind, church=True,
                           role="owner", areas=None, joined=left_on, business_id=business.get("id"))
        out = []
        for e in pu.rank(pu.published(), viewer, _now().date().isoformat())[:MOST_UPDATES]:
            words = pu.words_for(e, True)
            title = " ".join(words["title"].split())
            if title:
                out.append({"title": title, "line": " ".join(words["line"].split())})
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[win-back] what's new not read: {type(e).__name__}")
        return []


# ─── The words ───────────────────────────────────────────────────────

def _app() -> str:
    from app_base import app_base_url
    return app_base_url()


def _support() -> str:
    try:
        import platform_addresses
        return platform_addresses.public_contact_email()
    except Exception:
        return "info@mysolutionist.app"


def words(*, name: str, news: List[Dict[str, str]], ask_reason: bool = True) -> tuple:
    """(subject, body). Plain text, like every lifecycle email."""
    app = _app()
    parts = [f"Hi there,",
             f"It's been a month since {name}'s plan ended. We wanted to write once, and only once."]
    if news:
        lines = "\n".join(f"  - {n['title']}" + (f": {n['line']}" if n.get("line") else "")
                          for n in news)
        parts.append(f"Here is what's new since then:\n{lines}")
    parts.append(f"Everything {name} kept here is still here, and nothing has been deleted. You can "
                 f"download all of it any time: sign in and open Settings, then Your Data.\n   {app}/")
    parts.append(f"If you'd like to come back, choose a plan and pick up where you left off:\n"
                 f"   {app}/?settings=billing")
    if ask_reason:
        parts.append("One question, and it's optional: what made you leave? Reply with a word or "
                     "two, or don't reply at all. A person reads every answer.")
    parts.append("This is the only note we'll send about it. Thank you for the time you spent "
                 "with us.")
    parts.append(f"The Solutionist System\n{_support()}")
    return f"What's new at Solutionist since {name} left", "\n\n".join(parts)


# ─── Who is due ──────────────────────────────────────────────────────

def due(sub: Optional[Dict[str, Any]], now: datetime) -> Optional[datetime]:
    """When the plan ended, if this subscription is one to write about
    today; else None."""
    if not sub or sub.get("status") != "canceled":
        return None
    details = sub.get("cancellation_details") or {}
    if details.get("reason") != CHOSE_TO_LEAVE:
        return None
    ended = sub.get("ended_at") or sub.get("canceled_at")
    try:
        ended_at = datetime.fromtimestamp(int(ended), timezone.utc)
    except (TypeError, ValueError):
        return None
    age = now - ended_at
    if timedelta(days=AFTER_DAYS) <= age < timedelta(days=AFTER_DAYS + WINDOW_DAYS):
        return ended_at
    return None


async def _send_one(biz: Dict[str, Any], sub: Dict[str, Any], ended_at: datetime) -> str:
    import lifecycle_emails
    to = await lifecycle_emails._owner_email(str(biz.get("owner_id") or ""))
    if not to:
        return "no_email"
    name = (biz.get("name") or "Your church").strip()
    gave_reason = bool(((sub.get("cancellation_details") or {}).get("feedback"))
                       or ((sub.get("cancellation_details") or {}).get("comment")))
    subject, body = words(name=name, news=news_since(ended_at.date().isoformat(), biz),
                          ask_reason=not gave_reason)
    try:
        from lifecycle_delivery import send_once
        sent = await send_once(f"business/{biz['id']}/win_back", dict(
            to_email=to, to_name=None,
            from_email=lifecycle_emails._from_email(), from_name=lifecycle_emails.FROM_NAME,
            subject=subject, body=body, reply_to=_support()))
    except Exception as e:  # noqa: BLE001 — a suppressed address raises here
        logger.warning(f"[win-back] {str(biz['id'])[:8]} not sent: {type(e).__name__}")
        return "not_sent"
    return "already_sent" if sent.get("already_sent") else "sent"


async def tick(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Daily. Never raises."""
    out: Dict[str, Any] = {"ok": True, "scanned": 0, "sent": 0}
    import lifecycle_emails
    if not enabled() or not lifecycle_emails.enabled():
        return {**out, "ok": False, "reason": "off"}
    now = now or _now()
    # Narrowed in the database by the period end the webhook stored (a plan
    # cancelled at the period end ends then; one ended early, before it),
    # then read exactly from Stripe.
    lo, hi = now - timedelta(days=AFTER_DAYS + WINDOW_DAYS + 31), now - timedelta(days=AFTER_DAYS - 1)
    try:
        import sb_clients
        rows = sb_clients.sb_get_as_service(
            "/businesses?subscription_status=eq.canceled&stripe_subscription_id=not.is.null"
            "&is_sample=not.is.true"
            f"&and=(current_period_end.gte.{_iso(lo)},current_period_end.lte.{_iso(hi)})"
            "&select=id,name,type,owner_id,stripe_subscription_id,current_period_end&limit=500")
    except Exception as e:  # noqa: BLE001
        return {**out, "ok": False, "reason": f"read_failed: {type(e).__name__}"}
    if rows is None:
        return {**out, "ok": False, "reason": "read_failed"}
    import stripe_billing as sb
    for biz in rows:
        out["scanned"] += 1
        try:
            if not lifecycle_emails._is_church(biz):
                continue
            sub = await sb._current_subscription(biz["stripe_subscription_id"])
            ended_at = due(sub, now)
            if ended_at and await _send_one(biz, sub, ended_at) == "sent":
                out["sent"] += 1
                print(f"[win-back] sent for {str(biz['id'])[:8]}", flush=True)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[win-back] {str(biz.get('id'))[:8]}: {type(e).__name__}: {e}")
    return out
