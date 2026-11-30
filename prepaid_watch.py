"""
prepaid_watch.py — Kevin hears before a prepaid balance runs dry.

Two balances can take the system down (M-10 ops-money review). Twilio is
prepaid: when it reaches zero, church texts, pickup codes and sign-in codes
stop. Anthropic is prepaid too: on 2026-10-07 it ran dry and Chief stopped
answering. Neither told anyone first.

Every three hours this looks at both:

  * TWILIO: the account's balance, read from Twilio's own Balance resource
    (the same credentials platform_money reads usage with). Under
    TWILIO_LOW_BALANCE_USD (default $20) Kevin is told; under
    TWILIO_URGENT_BALANCE_USD (default $5) he is told again as urgent,
    which breaks through his quiet hours.
  * AI: Anthropic has no simple balance read, so the measure is this
    calendar month's Anthropic spend in the api_usage ledger (every page,
    strict: a failed read is no reading, never a smaller total) against a
    monthly budget, AI_MONTHLY_BUDGET_USD (default $150). He is told when
    spend passes each share in AI_BUDGET_ALERT_PCTS (default 80 and 100).

Told means his phone AND his email: one alert on the owner alert channel
(dev_alerts, source "money": a push that opens Mission Control → Money, the
inbox, his quiet hours for anything not urgent) and one plain email to
PLATFORM_OWNER_EMAIL with the numbers and what to do.

Once, not every three hours. A Twilio alert repeats at most once a day
while the balance stays low; an AI alert goes once a month per share. The
record is the alert inbox itself (a dev_alerts row with this key means
told), so there is no new table, and a restart or a second replica tells
nobody twice. Turning the "money" source off in the alert settings quiets
the email too.

Every threshold is a Railway variable, read at call time. A reading that
can't be taken (no Twilio credentials, Twilio down, a ledger page failing)
alerts nobody and is printed.

Switch: PREPAID_WATCH=on|off (default on).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

logger = logging.getLogger("prepaid_watch")

TZ = ZoneInfo("America/New_York")
SOURCE = "money"
NAV = "studio:platform-money-month"

TWILIO_LOW_USD = 20.0
TWILIO_URGENT_USD = 5.0
AI_BUDGET_USD = 150.0
AI_ALERT_PCTS = (80, 100)


def enabled() -> bool:
    return (os.environ.get("PREPAID_WATCH") or "on").strip().lower() != "off"


def _usd(env: str, default: float) -> float:
    """A dollar dial. A value that isn't a number, or is below zero, falls
    back to the default and says so: a typo never turns the watch off."""
    raw = (os.environ.get(env) or "").strip().lstrip("$")
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        print(f"[prepaid] {env} isn't a number; using {default:g}", flush=True)
        return default
    if value <= 0 and env.startswith("TWILIO_LOW"):
        # A line of $0 would quietly turn the check off. Off has its own switch.
        print(f"[prepaid] {env} is {value:g}; using {default:g} (PREPAID_WATCH=off stops the check)",
              flush=True)
        return default
    return value if value >= 0 else default


def twilio_low_usd() -> float:
    return _usd("TWILIO_LOW_BALANCE_USD", TWILIO_LOW_USD)


def twilio_urgent_usd() -> float:
    """Never above the low line: a typo can't make every low alert urgent."""
    return min(_usd("TWILIO_URGENT_BALANCE_USD", TWILIO_URGENT_USD), twilio_low_usd())


def ai_budget_usd() -> float:
    return _usd("AI_MONTHLY_BUDGET_USD", AI_BUDGET_USD)


def ai_alert_pcts() -> List[int]:
    """The shares of the budget that alert, lowest first. Anything that
    isn't a whole percent from 1 to 500 is dropped; nothing left, and the
    defaults stand."""
    raw = (os.environ.get("AI_BUDGET_ALERT_PCTS") or "").strip()
    out = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip().rstrip("%")
        if part.isdigit() and 1 <= int(part) <= 500:
            out.add(int(part))
    return sorted(out) or list(AI_ALERT_PCTS)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _money(dollars: float) -> str:
    return f"${dollars:,.2f}"


def _whole(dollars: float) -> str:
    return f"${dollars:,.0f}" if float(dollars).is_integer() else _money(dollars)


# ─── Readings ────────────────────────────────────────────────────────

def read_twilio_balance() -> Optional[float]:
    """Twilio's balance in dollars. None when Twilio isn't set up here;
    raises when it is and can't be read. Blocking."""
    import platform_money as pm
    creds = pm._twilio_auth()
    if creds is None:
        return None
    sid, auth = creds
    body = pm._http_json("GET", f"{pm.TWILIO_BASE}/{quote(sid, safe='')}/Balance.json", auth=auth)
    if not isinstance(body, dict) or body.get("balance") is None:
        raise pm.ReadFailed("twilio: no balance")
    try:
        return float(body["balance"])
    except (TypeError, ValueError):
        raise pm.ReadFailed("twilio: balance isn't a number")


def twilio_cents_a_day(now: datetime) -> Optional[float]:
    """What Twilio has cost a day so far this month, for "about N days
    left". None when it can't be read: the alert goes without the guess.
    Blocking."""
    try:
        import platform_money as pm
        got = pm.read_twilio(now)
        so_far = ((got or {}).get("twilio") or {}).get("so_far_cents")
        if not so_far:
            return None
        start, _ = pm.month_bounds(now)
        days = max(1.0, (now - start).total_seconds() / 86400)
        return float(so_far) / days
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[prepaid] twilio pace not read: {type(e).__name__}")
        return None


def read_ai_spend_cents(now: datetime) -> float:
    """This calendar month's Anthropic spend, in cents, from api_usage.
    Raises when any page of the ledger can't be read. Blocking."""
    import platform_money as pm
    start, end = pm.month_bounds(now)
    return float(pm._api_usage_by_provider(start, end).get("anthropic", 0.0))


# ─── A reading that keeps failing ────────────────────────────────────
# Broken credentials look exactly like a healthy balance: nothing is read,
# so nothing is ever low (M-12 review). Two failed reads in a row, six hours
# apart, and Kevin is told, once a day while it lasts. Counted in this
# process: a restart starts the count again, which only delays the telling.

FAILS_BEFORE_TELLING = 2
_fails: Dict[str, int] = {"twilio": 0, "ai": 0}
_READING = {"twilio": ("the Twilio balance", "Check TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN on the worker."),
            "ai": ("this month's AI spend", "Check the worker's database connection.")}


def note_reading(what: str, ok: bool) -> int:
    """Count a reading that failed (or clear the count). Returns the count."""
    _fails[what] = 0 if ok else _fails.get(what, 0) + 1
    return _fails[what]


def unread_finding(what: str, now: datetime) -> Optional[Dict[str, Any]]:
    """The alert for a reading that has failed twice running, else None."""
    if _fails.get(what, 0) < FAILS_BEFORE_TELLING:
        return None
    name, fix = _READING[what]
    title = f"Can't read {name}"
    body = (f"The last {_fails[what]} checks couldn't read {name}, so a low balance would go "
            f"unseen. {fix}")
    return {"kind": "prepaid_unread", "level": "warn",
            "key": f"prepaid:unread:{what}:{now.astimezone(TZ).date().isoformat()}",
            "title": title, "body": body,
            "email": f"{title}.\n\n{body}\n\nThis repeats once a day until a check reads it again."}


# ─── Anthropic says it is out of credit ──────────────────────────────
# The budget above watches spend, not the balance: on 2026-10-07 the credit
# ran dry while spend was ordinary. Anthropic has no balance to read, but it
# says so on every call once the credit is gone, and the one seam every AI
# call goes through (llm_call._meter) hands that answer here. Urgent: Chief
# is down for everyone until credit is added.

OUT_OF_CREDIT = "credit balance is too low"
_credit_told_at = 0.0


def credit_finding(now: datetime) -> Dict[str, Any]:
    title = "Anthropic is out of credit: Chief has stopped"
    body = ("Anthropic refused a call: the credit balance is too low. Chief and every AI feature "
            "are down for every church until credit is added in the Anthropic Console, Billing.")
    return {"kind": "anthropic_out", "level": "urgent",
            "key": f"prepaid:anthropic:out:{now.astimezone(TZ).date().isoformat()}",
            "title": title, "body": body,
            "email": (f"{title}.\n\n{body}\n\nTurn on auto-reload on the same page so it can't "
                      f"happen again. You are told once a day while it lasts.")}


def note_ai_refusal(status: Any, text: Any) -> bool:
    """Called by llm_call for a refused Anthropic call. When the refusal is
    "credit balance is too low", Kevin is told at once (urgent: it breaks
    quiet hours). Never raises, never blocks the call: the alert runs on its
    own. Returns whether this was that refusal."""
    global _credit_told_at
    try:
        if not enabled() or int(status or 0) not in (400, 402, 403):
            return False
        if OUT_OF_CREDIT not in str(text or "")[:4000].lower():
            return False
        import time
        if time.time() - _credit_told_at < 600:        # this process told it minutes ago
            return True
        _credit_told_at = time.time()
        finding = credit_finding(_now())
        try:
            asyncio.get_running_loop().create_task(tell(finding))
        except RuntimeError:                           # a sync caller, off the loop
            import threading
            threading.Thread(target=lambda: asyncio.run(tell(finding)), daemon=True).start()
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[prepaid] out-of-credit note failed: {type(e).__name__}", flush=True)
        return False


# ─── What is worth telling ───────────────────────────────────────────

def twilio_finding(balance: Optional[float], now: datetime,
                   cents_a_day: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The alert for this Twilio balance, or None when it is fine."""
    if balance is None:
        return None
    low, urgent = twilio_low_usd(), twilio_urgent_usd()
    if balance >= low:
        return None
    is_urgent = balance < urgent
    day = now.astimezone(TZ).date().isoformat()
    left = ""
    if cents_a_day and cents_a_day > 0 and balance > 0:
        days = int(balance * 100 / cents_a_day)
        left = (" That is less than a day of texts at this month's pace." if days < 1 else
                f" That is about {days} day{'' if days == 1 else 's'} of texts at this month's pace.")
    if is_urgent:
        title = f"Twilio is almost out: {_money(balance)} left"
        body = (f"Texts, pickup codes and sign-in codes stop at $0.{left} "
                f"Add funds in Twilio now.")
    else:
        title = f"Twilio balance is low: {_money(balance)} left"
        body = (f"It is under your {_whole(low)} line.{left} Add funds in Twilio so texts, "
                f"pickup codes and sign-in codes keep going.")
    return {
        "kind": "twilio_low", "level": "urgent" if is_urgent else "warn",
        "key": f"prepaid:twilio:{'urgent' if is_urgent else 'low'}:{day}",
        "title": title, "body": body,
        "email": (f"{title}.\n\n{body}\n\n"
                  f"Where: Twilio Console, Billing, Add funds. Auto-recharge is on the same page, "
                  f"and it would keep this from happening again.\n\n"
                  f"You are told when the balance is under {_whole(low)}, and again as urgent under "
                  f"{_whole(urgent)}, at most once a day each. To move those lines, set "
                  f"TWILIO_LOW_BALANCE_USD and TWILIO_URGENT_BALANCE_USD on the worker in Railway."),
    }


def ai_finding(spent_cents: Optional[float], now: datetime) -> Optional[Dict[str, Any]]:
    """The alert for this month's AI spend, or None when it is under every
    share. Only the highest share passed is told: a month first read at
    105% sends one alert, not two."""
    budget = ai_budget_usd()
    if spent_cents is None or budget <= 0:
        return None
    spent = spent_cents / 100.0
    pct_now = spent * 100.0 / budget
    passed = [p for p in ai_alert_pcts() if pct_now >= p]
    if not passed:
        return None
    share = passed[-1]
    import platform_money as pm
    start, end = pm.month_bounds(now)
    month = f"{start:%B}"
    days_left = max(0, (end - now).days)
    rest = (f"with {days_left} day{'' if days_left == 1 else 's'} of {month} left"
            if days_left else f"on the last day of {month}")
    if share >= 100:
        title = f"AI spend passed this month's budget: {_whole(round(spent))} of {_whole(budget)}"
    else:
        title = f"AI spend is at {int(pct_now)}% of this month's budget"
    body = (f"{_money(spent)} of {_whole(budget)} spent on Anthropic so far, {rest}. "
            f"Check the Anthropic credit balance so Chief keeps answering.")
    return {
        "kind": "ai_budget", "level": "warn",
        "key": f"prepaid:ai:{start:%Y-%m}:{share}",
        "title": title, "body": body,
        "email": (f"{title}.\n\n{body}\n\n"
                  f"Where: Anthropic Console, Billing, to see the credit balance and add to it; "
                  f"auto-reload is on the same page. Mission Control, Money, AI costs shows which "
                  f"church or business the spend is for.\n\n"
                  f"Anthropic has no simple balance to read, so this watches the month's spend "
                  f"against a budget of {_whole(budget)}. You are told once a month at each of: "
                  f"{', '.join(f'{p}%' for p in ai_alert_pcts())}. To change them, set "
                  f"AI_MONTHLY_BUDGET_USD and AI_BUDGET_ALERT_PCTS on the worker in Railway."),
    }


# ─── Telling Kevin ───────────────────────────────────────────────────

def _hashed(key: str) -> str:
    """The key as dev_alerts stores it (raise_alert hashes it)."""
    return hashlib.sha256(key.encode()).hexdigest()


async def _told(c: httpx.AsyncClient, key: str) -> bool:
    """Whether Kevin already has this alert: its row is in the inbox."""
    import dev_relay as store
    rows = await store.get(c, "dev_alerts", {"source": f"eq.{SOURCE}", "key": f"eq.{_hashed(key)}",
                                             "select": "id", "limit": "1"})
    return bool(rows)


async def _email(finding: Dict[str, Any]) -> bool:
    to = (os.environ.get("PLATFORM_OWNER_EMAIL") or "").strip()
    if not to:
        return False
    try:
        from email_sender import send_via_resend
        await send_via_resend(
            to_email=to, to_name=None,
            from_email=(os.environ.get("RESEND_FROM_EMAIL") or "noreply@mysolutionist.app").strip(),
            from_name="Solutionist Money", subject=finding["title"], body=finding["email"],
            reply_to=None, idempotency_key="prepaid-" + _hashed(finding["key"])[:40])
        return True
    except Exception as e:  # noqa: BLE001 — the inbox and the push still hold it
        print(f"[prepaid] email for {finding['kind']} not sent: {type(e).__name__}", flush=True)
        return False


async def tell(finding: Dict[str, Any]) -> str:
    """One alert and one email for this finding, unless Kevin already has
    it. Returns what happened. Never raises."""
    try:
        import dev_alerts
        async with httpx.AsyncClient(timeout=15.0) as c:
            if await _told(c, finding["key"]):
                return "already_told"
            outcome = await dev_alerts.raise_alert(
                c, source=SOURCE, kind=finding["kind"], key=finding["key"], level=finding["level"],
                title=finding["title"], body=finding["body"], nav=NAV)
    except Exception as e:  # noqa: BLE001
        print(f"[prepaid] alert for {finding.get('kind')} failed: {type(e).__name__}", flush=True)
        return "failed"
    if outcome in ("off", "deduped"):
        return str(outcome)
    emailed = await _email(finding)
    print(f"[prepaid] {finding['kind']} told: {outcome}, email {'sent' if emailed else 'not sent'}",
          flush=True)
    return "told"


async def tick(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Every three hours. Never raises."""
    out: Dict[str, Any] = {"ok": True, "twilio_usd": None, "ai_spent_usd": None, "told": []}
    if not enabled():
        return {**out, "ok": False, "reason": "off"}
    now = now or _now()
    findings: List[Dict[str, Any]] = []
    try:
        balance = await asyncio.to_thread(read_twilio_balance)
        out["twilio_usd"] = balance
        note_reading("twilio", True)
        if balance is not None and balance < twilio_low_usd():
            pace = await asyncio.to_thread(twilio_cents_a_day, now)
            finding = twilio_finding(balance, now, pace)
            if finding:
                findings.append(finding)
    except Exception as e:  # noqa: BLE001
        print(f"[prepaid] twilio balance not read: {type(e).__name__} "
              f"({note_reading('twilio', False)} in a row)", flush=True)
    try:
        spent = await asyncio.to_thread(read_ai_spend_cents, now)
        out["ai_spent_usd"] = round(spent / 100.0, 2)
        note_reading("ai", True)
        finding = ai_finding(spent, now)
        if finding:
            findings.append(finding)
    except Exception as e:  # noqa: BLE001
        print(f"[prepaid] ai spend not read: {type(e).__name__} "
              f"({note_reading('ai', False)} in a row)", flush=True)
    for what in ("twilio", "ai"):
        finding = unread_finding(what, now)
        if finding:
            findings.append(finding)
    for finding in findings:
        outcome = await tell(finding)
        if outcome == "told":
            out["told"].append(finding["key"])
    return out
