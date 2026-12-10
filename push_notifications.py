# push_notifications.py
# ─────────────────────────────────────────────────────────────────────
# Chief-in-your-pocket (2026-06-12) — Web Push for the installed PWA.
#
#   POST /push/subscribe     — store this device's PushSubscription
#   POST /push/unsubscribe   — remove it
#   GET  /push/vapid-public  — the public key the frontend subscribes with
#   POST /push/test          — send a test push to the caller's devices
#
# send_to_user()/send_to_business() are the internal senders other
# modules call (morning brief tick below; rules_engine proposal pushes).
# Dead subscriptions (404/410 from the push service) are pruned on send.
#
# Env (Kevin sets on Railway):
#   VAPID_PRIVATE_KEY  — base64url private key
#   VAPID_PUBLIC_KEY   — matching public key (served to the frontend)
#   VAPID_SUBJECT      — mailto:kmjcreativesolution@gmail.com
# Generate once with:  npx web-push generate-vapid-keys
#
# Quiet-by-default: if the keys are unset, every endpoint reports
# {"enabled": false} and senders no-op — nothing breaks.
# ─────────────────────────────────────────────────────────────────────

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import sb_clients
from auth_supabase import AuthedUser, require_user

log = logging.getLogger("push")

router = APIRouter(prefix="/push", tags=["push"])

VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "")
VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "")
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:kmjcreativesolution@gmail.com")


def push_enabled() -> bool:
    return bool(VAPID_PRIVATE_KEY and VAPID_PUBLIC_KEY)


# ─── Models ──────────────────────────────────────────────────────────

class SubscribeBody(BaseModel):
    business_id: str
    subscription: Dict[str, Any]   # the browser PushSubscription.toJSON()
    user_agent: Optional[str] = None


class UnsubscribeBody(BaseModel):
    endpoint: str


# ─── Endpoints ───────────────────────────────────────────────────────

@router.get("/vapid-public")
def vapid_public() -> Dict[str, Any]:
    return {"enabled": push_enabled(), "key": VAPID_PUBLIC_KEY or None}


@router.post("/subscribe")
def subscribe(body: SubscribeBody, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    if not push_enabled():
        return {"ok": False, "enabled": False}
    # business_id arrives in the BODY and decides who gets fanned out to:
    # send_to_business() pushes to every subscription row carrying it. So
    # a signed-in stranger naming someone else's business would start
    # receiving that practitioner's morning brief, overdue invoices and
    # session alerts. assert_access, not the dependency, because a
    # dependency's parameters resolve from the QUERY STRING.
    import business_access
    business_access.assert_access(str(body.business_id), user, "member")
    endpoint = str(body.subscription.get("endpoint") or "")
    if not endpoint:
        raise HTTPException(status_code=422, detail="subscription.endpoint required")
    sb_clients.sb_post_as_service(
        "/push_subscriptions?on_conflict=endpoint",
        {
            "user_id": user.id,
            "business_id": body.business_id,
            "endpoint": endpoint,
            "subscription": body.subscription,
            "user_agent": (body.user_agent or "")[:300],
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
        prefer="resolution=merge-duplicates",
    )
    return {"ok": True, "enabled": True}


@router.post("/unsubscribe")
def unsubscribe(body: UnsubscribeBody, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    from urllib.parse import quote
    sb_clients.sb_delete_as_service(
        f"/push_subscriptions?endpoint=eq.{quote(body.endpoint, safe='')}&user_id=eq.{user.id}"
    )
    return {"ok": True}


@router.post("/test")
def send_test(user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    if not push_enabled():
        return {"ok": False, "enabled": False, "sent": 0}
    sent = send_to_user(
        user.id,
        title="Solutionist",
        body="Alerts are on for this device. New mail and updates show up just like this.",
        nav="home",
    )
    return {"ok": True, "enabled": True, "sent": sent}


# ─── Senders ─────────────────────────────────────────────────────────

def _send_one(sub_row: Dict[str, Any], payload: Dict[str, Any],
              table: str = "push_subscriptions") -> bool:
    """Send to a single stored subscription; prune it when the push
    service says it's gone (404/410). Returns True when delivered.
    `table` is where the row lives: staff devices here, members' devices
    in member_push_subscriptions (member_push.py)."""
    try:
        from pywebpush import webpush, WebPushException
    except Exception:  # pragma: no cover — dependency missing
        log.warning("pywebpush not installed; push disabled")
        return False
    try:
        webpush(
            subscription_info=sub_row.get("subscription") or {},
            data=json.dumps(payload),
            vapid_private_key=VAPID_PRIVATE_KEY,
            vapid_claims={"sub": VAPID_SUBJECT},
            ttl=3600,
            # High: the push service delivers it now, even to a phone asleep
            # (Android's Doze held normal ones back). Every push here shows a
            # notification, which is what high is for (2026-12-10).
            headers={"Urgency": "high"},
        )
        return True
    except WebPushException as e:  # type: ignore[misc]
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status in (404, 410):
            from urllib.parse import quote
            endpoint = str(sub_row.get("endpoint") or "")
            if endpoint:
                sb_clients.sb_delete_as_service(
                    f"/{table}?endpoint=eq.{quote(endpoint, safe='')}"
                )
            log.info("pruned dead push subscription (%s)", status)
        else:
            log.warning("push send failed: %s", e)
        return False
    except Exception as e:  # pragma: no cover
        log.warning("push send error: %s", e)
        return False


def _payload(title: str, body: str, nav: str, tag: Optional[str] = None,
             actions: Optional[List[Dict[str, str]]] = None,
             data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The wire shape the service worker reads. `actions` become the
    notification's buttons (sw.js shows them; a tap carries `data` into
    the app). Nothing executes from a notification — the app does the
    work through its usual authenticated doors."""
    out: Dict[str, Any] = {"title": title, "body": body, "nav": nav, "tag": tag or "solutionist"}
    if actions:
        out["actions"] = [{"action": str(a.get("action")), "title": str(a.get("title"))}
                          for a in actions if a.get("action") and a.get("title")][:2]
    if data:
        out["data"] = {k: v for k, v in data.items() if isinstance(v, (str, int, float, bool))}
    return out


def send_to_user(user_id: str, *, title: str, body: str, nav: str = "home",
                 tag: Optional[str] = None,
                 actions: Optional[List[Dict[str, str]]] = None,
                 data: Optional[Dict[str, Any]] = None,
                 business_id: Optional[str] = None) -> int:
    """`business_id`: only the devices this person signed up from that
    business (someone on two businesses hears each one's notes on its own)."""
    if not push_enabled():
        return 0
    # Nothing is sent on a sample church's behalf (sample_church.py, BE-3).
    # A person-level note (no business_id) is its sweep's to skip.
    import sample_church
    if business_id and sample_church.skip_id(business_id):
        return 0
    from urllib.parse import quote
    one = f"&business_id=eq.{quote(str(business_id), safe='')}" if business_id else ""
    rows = sb_clients.sb_get_as_service(
        f"/push_subscriptions?user_id=eq.{user_id}{one}&select=endpoint,subscription&limit=10"
    ) or []
    return sum(1 for r in rows if _send_one(r, _payload(title, body, nav, tag, actions, data)))


def active_seats(business_id: str, users: Iterable[str]) -> Optional[Dict[str, Dict[str, Any]]]:
    """user id → that person's active seat on the business, for the ids
    given. None when the read failed."""
    from urllib.parse import quote
    ids = ",".join(quote(u, safe="") for u in sorted(set(users)) if u)
    if not ids:
        return {}
    rows = sb_clients.sb_get_as_service(
        f"/business_users?business_id=eq.{quote(str(business_id), safe='')}&user_id=in.({ids})"
        "&status=eq.active&select=user_id,role,invited_email&limit=50"
    )
    if not isinstance(rows, list):
        return None
    return {str(r["user_id"]): r for r in rows if r.get("user_id")}


def _who_hears(business_id: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The devices a business push may reach: the owner's and its active
    seats'. Nothing clears push_subscriptions when a seat is removed, so a
    removed login's phone went on hearing every new email and booking.
    On a church with Church Areas on, a login that works only some areas
    hears its own week instead (church_morning). A read that fails sends
    as before; a device with no person on it (none are written that way)
    is left as it was."""
    users = {str(r["user_id"]) for r in rows if r.get("user_id")}
    if not users:
        return rows
    from urllib.parse import quote
    biz = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{quote(str(business_id), safe='')}&select=id,type,owner_id,settings&limit=1")
    seats = active_seats(business_id, users)
    if not isinstance(biz, list) or not biz or seats is None:
        return rows
    owner = str(biz[0].get("owner_id") or "")
    try:
        import church_morning
        own_week = church_morning.limited(biz[0], seats)
    except Exception as e:
        log.warning("church push narrowing for %s failed: %s", business_id, e)
        own_week = {}

    def hears(r: Dict[str, Any]) -> bool:
        uid = str(r.get("user_id") or "")
        if not uid:
            return True
        return (uid == owner or uid in seats) and uid not in own_week

    return [r for r in rows if hears(r)]


def send_to_business(business_id: str, *, title: str, body: str, nav: str = "home",
                     tag: Optional[str] = None) -> int:
    if not push_enabled():
        return 0
    # Nothing is sent on a sample church's behalf (sample_church.py, BE-3).
    import sample_church
    if sample_church.skip_id(business_id):
        return 0
    rows = sb_clients.sb_get_as_service(
        f"/push_subscriptions?business_id=eq.{business_id}&select=user_id,endpoint,subscription&limit=20"
    ) or []
    rows = _who_hears(business_id, rows)
    return sum(1 for r in rows if _send_one(r, _payload(title, body, nav, tag)))


# ─── Morning brief tick (scheduler) ──────────────────────────────────
# v1 runs once per day at a fixed UTC hour (13:00 UTC ≈ morning across
# US timezones). Per-business timezones are a follow-on — businesses
# don't store one yet (surfaced in the ship report).

async def morning_brief_tick() -> None:
    if not push_enabled():
        return
    try:
        subs = sb_clients.sb_get_as_service(
            "/push_subscriptions?select=business_id&limit=500"
        ) or []
        biz_ids = sorted({str(r.get("business_id")) for r in subs if r.get("business_id")})
        today = datetime.now(timezone.utc).date().isoformat()
        # Z form — '+00:00' reads as a space in a PostgREST query string.
        yesterday = (datetime.now(timezone.utc)
                     - timedelta(hours=24)).isoformat().replace("+00:00", "Z")
        for biz_id in biz_ids:
            try:
                # The whole row: the setup-brief check below reads the
                # same fields the plug-in probes do.
                biz_rows = sb_clients.sb_get_as_service(
                    f"/businesses?id=eq.{biz_id}&select=*"
                ) or []
                if not biz_rows:
                    continue
                # select=* carries is_sample: a sample church gets no brief
                # and its people no notes (sample_church.py, BE-3).
                import sample_church
                if sample_church.skip(biz_rows[0]):
                    continue
                settings = (biz_rows[0].get("settings") or {})
                notif = settings.get("notifications") or {}
                if notif.get("morning_brief_enabled") is False:
                    continue
                # A church's office logins that work only some areas hear
                # their own week (church_morning); send_to_business below
                # leaves their phones out of the church-wide brief.
                try:
                    import church_morning
                    church_morning.notes(biz_rows[0], today=today)
                except Exception as e:
                    log.warning("church morning notes for %s failed: %s", biz_id, e)

                sessions = sb_clients.sb_get_as_service(
                    f"/sessions?business_id=eq.{biz_id}"
                    f"&scheduled_for=gte.{today}T00:00:00&scheduled_for=lte.{today}T23:59:59"
                    f"&select=id&limit=50"
                ) or []
                # The onboarding welcome note is not a draft waiting.
                import onboarding_welcome
                drafts = onboarding_welcome.without_welcome(sb_clients.sb_get_as_service(
                    f"/agent_queue?business_id=eq.{biz_id}&status=eq.draft"
                    f"&select=id,{onboarding_welcome.SELECT_COLUMNS}&limit=50"
                )) or []
                overdue = sb_clients.sb_get_as_service(
                    f"/invoices?business_id=eq.{biz_id}&status=eq.overdue&select=id&limit=50"
                ) or []
                # Leads. This brief reported sessions, invoices and
                # drafts and never once mentioned the people who had
                # just asked to become customers — the single most
                # time-sensitive thing on a small business's morning.
                new_leads = sb_clients.sb_get_as_service(
                    f"/contacts?business_id=eq.{biz_id}&status=eq.lead"
                    f"&created_at=gte.{yesterday}&select=id&limit=50"
                ) or []
                hot_leads = sb_clients.sb_get_as_service(
                    f"/contacts?business_id=eq.{biz_id}&status=eq.lead"
                    f"&lead_score=gte.70&select=id&limit=50"
                ) or []

                bits: List[str] = []
                # Leads lead. A new enquiry outranks a draft that has
                # been sitting there for a week.
                if new_leads:
                    bits.append(f"{len(new_leads)} new lead"
                                f"{'s' if len(new_leads) != 1 else ''}")
                if hot_leads:
                    bits.append(f"{len(hot_leads)} worth calling first")
                if sessions:
                    bits.append(f"{len(sessions)} session{'s' if len(sessions) != 1 else ''} today")
                if overdue:
                    bits.append(f"{len(overdue)} overdue invoice{'s' if len(overdue) != 1 else ''}")
                if drafts:
                    bits.append(f"{len(drafts)} draft{'s' if len(drafts) != 1 else ''} waiting")
                if not bits:
                    # "Clear runway" is the wrong thing to tell a business
                    # in its first days with nothing plugged in. The
                    # setup brief speaks for those mornings, with its own
                    # push, on the business's own clock
                    # (notification_engine + setup_brief).
                    try:
                        import setup_brief
                        if setup_brief.owns_morning(biz_rows[0]):
                            continue
                    except Exception as e:
                        log.warning("setup brief check for %s failed: %s", biz_id, e)
                    bits.append("clear runway — go do the deep work")

                send_to_business(
                    biz_id,
                    title="Good morning ✦ Chief here",
                    body=" · ".join(bits) + ".",
                    nav="home",
                    tag=f"morning-{today}",
                )
            except Exception as e:
                log.warning("morning brief for %s failed: %s", biz_id, e)
    except Exception as e:
        log.warning("morning_brief_tick failed: %s", e)
