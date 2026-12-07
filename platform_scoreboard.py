"""Mission Control → Money → Scoreboard: the owner's one screen.

Money desk step 4. On one read, for this calendar month (Kevin's, Eastern):

  revenue     what the paying plans bring in a month (platform_money's
              income: founding and kept prices, the owner's own left out;
              his own church paying its plan is shown apart when present)
  churches    gained and lost this month, and those set to leave at the end
              of their period. Gained = a subscription created this month
              and paying (customer.subscription.created, status active or
              past_due), or a trial / unpaid first invoice that turned into a
              paying plan (customer.subscription.updated from trialing or
              incomplete); lost = customer.subscription.deleted this month.
              Live-mode events only. A customer whose owner can't be read
              is counted as `unchecked`, never dropped.
              Both from stripe_webhook_events (stripe_billing records every
              subscription event there, with the event in `raw`); the
              owner's own businesses and samples are left out. Churches
              and businesses are counted apart.
  reasons     why the ones who left left, and why the ones set to leave
              are going: what the church picked and wrote when it cancelled,
              from the cancel flow's own record (plan_cancellations,
              plan_cancel.py: Billing, Stripe's billing portal or Kevin;
              the reason keys are Stripe's feedback codes, the note is the
              church's own words). A church that left with no row there
              falls back to Stripe's cancellation_details on the deleted
              subscription. A plan Stripe ended because the card failed is
              said as such (that is Stripe's own `reason`, never a pick). A
              cancel taken back (undone_at) is left out; "set to leave" is
              only a business still set to end at its period end. If the
              record can't be read, `cancellations_read` is false and the
              reasons are Stripe's alone.
  first wins  for churches that signed up in the last 90 days: how many
              reached each first win and the median days from signup:
              first Sunday planned (worship_services, not a template, not
              an empty placeholder Sunday), first text sent (api_usage
              endpoint sms, sign-in codes left out), first online gift
              (invoices is_gift, paid through Stripe, not imported or
              typed in)
  support     open tickets and the oldest one's age; for tickets opened in
              the last 30 days, the median time to the first human reply
              (support_triage.first_response_at: the automatic "we got
              this" never sets it) and how many still wait

Owner only. Counts and medians only, plus the leavers' reasons (the
church's name is not attached to its words). Every section reads on its
own: one that fails says `ok: false` and the others still answer
(platform_today's rule). Tables are read in full pages (strict): a short
read is said so, never counted as zero.
"""
from __future__ import annotations

import asyncio
import logging
import statistics
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, Query

import platform_money as pm
import sb_clients
from lead_admin import require_owner

logger = logging.getLogger("platform_scoreboard")
router = APIRouter(prefix="/platform/money", tags=["platform-money"],
                   dependencies=[Depends(require_owner)])

COHORT_DAYS = 90
SUPPORT_DAYS = 30
ID_CHUNK = 80
CACHE_SECONDS = 300.0
FAIL_CACHE_SECONDS = 60.0     # a board with a section down is read again sooner
SECTION_TIMEOUT = 30.0

FEEDBACK_WORDS = {
    "too_expensive": "Too expensive",
    "missing_features": "Missing something they needed",
    "switched_service": "Switched to another service",
    "unused": "Not using it enough",
    "customer_service": "Unhappy with support",
    "too_complex": "Too hard to use",
    "low_quality": "Quality wasn't good enough",
    "other": "Other",
}
REASON_WORDS = {
    "payment_failed": "The card failed and payment never came",
    "payment_disputed": "The payment was disputed",
    "cancellation_requested": None,     # they chose to leave: the feedback says why
}

# The cancel flow's record (plan_cancel.py). Only what the reasons need:
# no business_name (the board never puts a name beside a church's words).
CANCEL_FIELDS = "id,created_at,business_id,outcome,ends_at,reason,note"

WINS = (
    ("sunday", "First Sunday planned"),
    ("text", "First text sent"),
    ("gift", "First online gift"),
)


# ─── Helpers ────────────────────────────────────────────────────────────

def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    try:
        return pm._parse_ts(raw)
    except (TypeError, ValueError):
        return None


def month_start(now: datetime) -> datetime:
    local = now.astimezone(pm._EASTERN)
    return datetime(local.year, local.month, 1, tzinfo=pm._EASTERN)


def _is_church(biz: Dict[str, Any]) -> bool:
    try:
        import church_billing
        return church_billing.is_church(biz)
    except Exception:  # noqa: BLE001
        return False


def _median_days(spans: List[float]) -> Optional[float]:
    return round(statistics.median(spans), 1) if spans else None


def _get_all(path: str) -> List[Dict[str, Any]]:
    return sb_clients.sb_get_all_as_service(path, key="id", strict=True, redact=True) or []


def _by_ids(table: str, ids: List[str], select: str, extra: str = "") -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for i in range(0, len(ids), ID_CHUNK):
        chunk = ",".join(ids[i:i + ID_CHUNK])
        out.extend(_get_all(f"/{table}?business_id=in.({chunk}){extra}&select={select}"))
    return out


def _businesses(ids: List[str]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(ids), ID_CHUNK):
        chunk = ",".join(ids[i:i + ID_CHUNK])
        for r in _get_all(f"/businesses?id=in.({chunk})&select=id,type,owner_id,is_sample"):
            out[str(r.get("id"))] = r
    return out


def _counts(biz: Optional[Dict[str, Any]], owner_is_platform: Callable[[Any], Optional[bool]]) -> Optional[str]:
    """'church' | 'business' for a customer that counts; 'unchecked' when its
    owner can't be read (counted apart, never silently dropped); None for the
    owner's own, a sample, or a business that's gone."""
    if biz is None or biz.get("is_sample") is True:
        return None
    mine = owner_is_platform(biz.get("owner_id"))
    if mine is None:
        return "unchecked"
    if mine:
        return None
    return "church" if _is_church(biz) else "business"


def _cancellations(start: datetime) -> Optional[List[Dict[str, Any]]]:
    """Cancels and endings from this month on (a cancel made earlier that
    ends this month or later included), not taken back. None when the
    record can't be read: the reasons then say so and use Stripe's."""
    try:
        return _get_all(f"/plan_cancellations?outcome=in.(cancel,ended)&undone_at=is.null"
                        f"&ends_at=gte.{_iso(start)}&select={CANCEL_FIELDS}")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[scoreboard] plan_cancellations not read: {type(e).__name__}")
        return None


def _said(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Per business, the latest row where the church picked a reason or
    wrote a note (the app's own words land on its cancel row; an ending
    copies what Stripe holds)."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in sorted(rows, key=lambda r: str(r.get("created_at") or ""), reverse=True):
        bid = str(r.get("business_id") or "")
        if bid and bid not in out and (r.get("reason") or (r.get("note") or "").strip()):
            out[bid] = r
    return out


def _why(feedback: Optional[str], stripe_reason: Optional[str]) -> str:
    words = REASON_WORDS.get(stripe_reason) if stripe_reason else None
    return words or FEEDBACK_WORDS.get(feedback or "", None) or "They didn't say"


def memo(fn: Callable[[Any], Optional[bool]]) -> Callable[[Any], Optional[bool]]:
    """One owner lookup per owner per read (each is an auth-admin call)."""
    seen: Dict[Any, Optional[bool]] = {}

    def ask(owner_id: Any) -> Optional[bool]:
        if owner_id not in seen:
            seen[owner_id] = fn(owner_id)
        return seen[owner_id]
    return ask


# ─── Sections (blocking, each on its own) ───────────────────────────────

def churches_section(now: datetime, owner_is_platform: Callable[[Any], Optional[bool]]) -> Dict[str, Any]:
    start = month_start(now)
    events = _get_all(
        # Created and deleted, plus an update that turned a trial (or an
        # unpaid first invoice) into a paying plan. Live mode only.
        "/stripe_webhook_events?or=(type.in.(customer.subscription.created,customer.subscription.deleted),"
        "and(type.eq.customer.subscription.updated,raw->data->previous_attributes->>status.in.(trialing,incomplete)))"
        f"&livemode=is.true&received_at=gte.{_iso(start)}"
        "&select=id,type,business_id,received_at,status:raw->data->object->>status,"
        "was:raw->data->previous_attributes->>status,"
        "reason:raw->data->object->cancellation_details->>reason,"
        "feedback:raw->data->object->cancellation_details->>feedback,"
        "comment:raw->data->object->cancellation_details->>comment")
    leaving = _get_all("/businesses?cancel_at_period_end=is.true&subscription_status=in.(active,past_due)"
                       "&is_sample=not.is.true&select=id,type,owner_id,is_sample")
    record = _cancellations(start)
    said = _said(record or [])
    ids = sorted({str(e["business_id"]) for e in events if e.get("business_id")})
    biz = _businesses(ids)
    gained: Dict[str, set] = {"church": set(), "business": set()}
    lost: Dict[str, set] = {"church": set(), "business": set()}
    reasons: List[Dict[str, Any]] = []
    seen_lost = set()
    unchecked = set()
    for e in sorted(events, key=lambda e: str(e.get("received_at") or "")):
        bid = str(e.get("business_id") or "")
        kind = _counts(biz.get(bid), owner_is_platform) if bid else None
        if kind == "unchecked":
            unchecked.add(bid)
            continue
        if not kind:
            continue
        paying = e.get("status") in ("active", "past_due")
        if e.get("type") == "customer.subscription.created" and paying:
            gained[kind].add(bid)
        elif (e.get("type") == "customer.subscription.updated" and paying
              and e.get("was") in ("trialing", "incomplete")):
            gained[kind].add(bid)                       # a trial (or first invoice) that turned into a plan
        elif e.get("type") == "customer.subscription.deleted":
            lost[kind].add(bid)
            if bid in seen_lost:
                continue
            seen_lost.add(bid)
            reason = e.get("reason") or None             # Stripe's: why it ended
            row = said.get(bid)
            if row:                                       # what the church picked and wrote
                feedback, comment = row.get("reason") or None, row.get("note")
            else:
                feedback, comment = e.get("feedback") or None, e.get("comment")
            reasons.append({"kind": kind, "when": (_ts(e.get("received_at")) or now).date().isoformat(),
                            "why": _why(feedback, reason), "feedback": feedback,
                            "chose": reason != "payment_failed",
                            "comment": (comment or "").strip()[:500] or None,
                            "status": "left", "ends": None})
    leave = {"church": 0, "business": 0}
    for b in leaving:
        kind = _counts(b, owner_is_platform)
        if kind == "unchecked":
            unchecked.add(str(b.get("id")))
        elif kind:
            leave[kind] += 1
            bid = str(b.get("id") or "")
            row = said.get(bid)
            if row and bid not in seen_lost:              # set to leave, and said why
                ends = _ts(row.get("ends_at"))
                reasons.append({"kind": kind, "when": (_ts(row.get("created_at")) or now).date().isoformat(),
                                "why": _why(row.get("reason"), None), "feedback": row.get("reason") or None,
                                "chose": True, "comment": (row.get("note") or "").strip()[:500] or None,
                                "status": "leaving", "ends": ends.date().isoformat() if ends else None})
    tally: Dict[str, int] = {}
    for r in reasons:
        tally[r["why"]] = tally.get(r["why"], 0) + 1
    return {"ok": True,
            "gained": {k: len(v) for k, v in gained.items()},
            "lost": {k: len(v) for k, v in lost.items()},
            "leaving": leave,
            "unchecked": len(unchecked),
            "cancellations_read": record is not None,
            "reasons": sorted(reasons, key=lambda r: r["when"], reverse=True),
            "reason_counts": sorted(({"why": k, "count": n} for k, n in tally.items()), key=lambda x: (-x["count"], x["why"]))}


def wins_section(now: datetime, owner_is_platform: Callable[[Any], Optional[bool]]) -> Dict[str, Any]:
    since = now - timedelta(days=COHORT_DAYS)
    rows = _get_all(f"/businesses?created_at=gte.{_iso(since)}&is_sample=not.is.true"
                    "&select=id,type,owner_id,is_sample,created_at")
    cohort = {str(r["id"]): _ts(r.get("created_at")) for r in rows
              if _counts(r, owner_is_platform) == "church" and _ts(r.get("created_at"))}
    ids = sorted(cohort)
    firsts: Dict[str, Dict[str, datetime]] = {k: {} for k, _ in WINS}

    def first(key: str, found: List[Dict[str, Any]], field: str = "created_at") -> None:
        for r in found:
            bid, at = str(r.get("business_id") or ""), _ts(r.get(field))
            if bid in cohort and at and (bid not in firsts[key] or at < firsts[key][bid]):
                firsts[key][bid] = at

    if ids:
        first("sunday", _by_ids("worship_services", ids, "id,business_id,created_at",
                                "&is_template=is.false&kind=eq.service&archived_at=is.null&items=neq.%5B%5D"))
        first("text", _by_ids("api_usage", ids, "id,business_id,created_at",
                              "&endpoint=eq.sms&task_type=neq.sms_signin_code"))
        first("gift", [r for r in _by_ids("invoices", ids, "id,business_id,paid_at,invoice_number",
                                          "&is_gift=is.true&status=eq.paid&payment_method=eq.stripe")
                       if str(r.get("invoice_number") or "").startswith("GIVE-")
                       and not str(r.get("invoice_number") or "").startswith(("GIVE-manual-", "GIVE-subsplash-"))],
              field="paid_at")
    wins = []
    for key, label in WINS:
        spans = [max(0.0, (at - cohort[bid]).total_seconds() / 86400) for bid, at in firsts[key].items()]
        wins.append({"key": key, "label": label, "reached": len(spans), "of": len(ids),
                     "median_days": _median_days(spans)})
    return {"ok": True, "cohort_days": COHORT_DAYS, "churches": len(ids), "wins": wins}


def support_section(now: datetime) -> Dict[str, Any]:
    open_rows = _get_all("/support_tickets?status=in.(open,in_progress)&select=id,created_at")
    oldest = min((_ts(r.get("created_at")) for r in open_rows if _ts(r.get("created_at"))), default=None)
    since = now - timedelta(days=SUPPORT_DAYS)
    recent = _get_all(f"/support_tickets?created_at=gte.{_iso(since)}&select=id,created_at,replied_at")
    ids = [str(r["id"]) for r in recent]
    triage: Dict[str, Any] = {}
    for i in range(0, len(ids), ID_CHUNK):
        chunk = ",".join(ids[i:i + ID_CHUNK])
        for t in sb_clients.sb_get_all_as_service(
                f"/support_triage?ticket_id=in.({chunk})&select=ticket_id,first_response_at",
                key="ticket_id", strict=True, redact=True) or []:
            triage[str(t.get("ticket_id"))] = t.get("first_response_at")
    hours: List[float] = []
    waiting = 0
    for r in recent:
        opened = _ts(r.get("created_at"))
        answered = _ts(triage.get(str(r["id"])) or r.get("replied_at"))
        if opened and answered:
            hours.append(max(0.0, (answered - opened).total_seconds() / 3600))
        elif opened:
            waiting += 1
    return {"ok": True, "open": len(open_rows),
            "oldest_open_days": round((now - oldest).total_seconds() / 86400, 1) if oldest else None,
            "window_days": SUPPORT_DAYS, "tickets": len(recent), "answered": len(hours), "waiting": waiting,
            "median_first_reply_hours": round(statistics.median(hours), 1) if hours else None}


# ─── The route ──────────────────────────────────────────────────────────

_cache: Dict[str, Any] = {"at": None, "value": None}


def forget() -> None:
    _cache.update(at=None, value=None)


async def _section(name: str, fn: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn), SECTION_TIMEOUT)
    except Exception as e:  # noqa: BLE001 — one section down never takes the board
        logger.warning("scoreboard: %s unread: %s", name, type(e).__name__)
        return {"ok": False}


@router.get("/scoreboard")
async def scoreboard(refresh: bool = Query(False)):
    at = _cache["at"]
    if not refresh and at is not None:
        whole = all(_cache["value"][k].get("ok") for k in ("revenue", "churches", "wins", "support"))
        if time.monotonic() - at < (CACHE_SECONDS if whole else FAIL_CACHE_SECONDS):
            return _cache["value"]
    import church_founding
    now = pm._now()
    owner = memo(church_founding._owner_is_platform)
    income, churches, wins, support = await asyncio.gather(
        pm.income(refresh),
        _section("churches", lambda: churches_section(now, owner)),
        _section("wins", lambda: wins_section(now, owner)),
        _section("support", lambda: support_section(now)))
    revenue: Dict[str, Any] = {"ok": income is not None}
    if income is not None:
        revenue.update(mrr_cents=int(income["mrr_cents"]), paying=int(income["paying"]),
                       founding=int(income["founding"]), comped=int(income["comped"]),
                       own_paying=int(income.get("own_paying") or 0), own_cents=int(income.get("own_cents") or 0),
                       by_plan=income["by_plan"])
    local = now.astimezone(pm._EASTERN)
    value = {"ok": True, "month": f"{local.year:04d}-{local.month:02d}",
             "as_of": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
             "revenue": revenue, "churches": churches, "wins": wins, "support": support}
    _cache.update(at=time.monotonic(), value=value)
    return value
