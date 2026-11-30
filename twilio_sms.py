"""
twilio_sms.py — Twilio SMS: outbound send + inbound webhook.

Built to Kevin's spec (2026-07-04). Coexists with the Telnyx-backed
sms_service.py — this module is the Twilio rail; nothing else changes
until the routing layer decides which provider owns which traffic.

═══════════════════════════════════════════════════════════════════════
ENV (Railway) — never hardcoded, never sent to any client
═══════════════════════════════════════════════════════════════════════

    TWILIO_ACCOUNT_SID            AC…   (account)
    TWILIO_API_KEY_SID            SK…   (API key)
    TWILIO_API_KEY_SECRET               (API key secret)
    TWILIO_MESSAGING_SERVICE_SID  MG…   (Messaging Service — sender pool)
    TWILIO_PLATFORM_NUMBER        +1…   (the shared platform number, E.164.
                                         Every send PINS a from_ number;
                                         this is the default. Unset → the
                                         service picks from its pool, with
                                         a loud warning — see send_sms.)
    TEST_SMS_TO                   +1…   (verified cell, E.164, test sends)
    TWILIO_AUTH_TOKEN                   (OPTIONAL but strongly recommended:
                                         inbound signature validation needs
                                         the ACCOUNT auth token — an API-key
                                         secret cannot validate webhooks.
                                         Until it's set, inbound requests are
                                         processed with a LOUD warning.)

═══════════════════════════════════════════════════════════════════════
ENDPOINTS
═══════════════════════════════════════════════════════════════════════

    POST /twilio/test-send        (platform owner only)
        → { status, message_sid } — one SMS to TEST_SMS_TO.

    POST /webhooks/twilio/sms     (Twilio → us; form-encoded)
        Validates X-Twilio-Signature (when TWILIO_AUTH_TOKEN is set),
        honoring Railway's proxy headers when reconstructing the public
        URL. Valid → logs From/Body, returns empty TwiML. Invalid → 403.

Twilio Messaging Service → Integration → "Send a webhook":
    https://kmj-intake-server-production.up.railway.app/webhooks/twilio/sms
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Dict, Optional

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from lead_admin import require_owner
import pii_mask

logger = logging.getLogger("twilio_sms")
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] twilio: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)

router = APIRouter(tags=["twilio-sms"])

EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'


# ─── Plain-text encoding ───────────────────────────────────────────────
# A text is billed per segment. In the GSM-7 alphabet a segment holds 160
# characters (153 when the message is split). ONE character outside that
# alphabet switches the whole message to UCS-2, where a segment holds 70
# (67 split) — so a single em dash turned the 173-character appointment
# reminder from 2 segments into 3, on every reminder. The usual culprits
# are typography (dashes, curly quotes, an ellipsis) that has an exact
# plain stand-in, so those are swapped right before a text leaves.
# Emoji and anything without an unambiguous stand-in are left alone: a
# sender who chose them meant them.

_GSM_BASIC = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà")
_GSM_EXTENDED = frozenset("^{}\\[~]|€")  # allowed; each counts as two characters

_PLAIN_STAND_INS = str.maketrans({
    "—": "-", "–": "-", "‒": "-", "‐": "-", "‑": "-", "−": "-",
    "‘": "'", "’": "'", "‚": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "″": '"',
    "…": "...",
    " ": " ", " ": " ", " ": " ", " ": " ", " ": " ",
    "•": "*",
})


def gsm_safe(text: str) -> str:
    """The same words, with typography that has an exact plain stand-in
    swapped for it, so the text stays in GSM-7 when nothing else needs
    UCS-2."""
    return (text or "").translate(_PLAIN_STAND_INS)


def is_gsm7(text: str) -> bool:
    return all(c in _GSM_BASIC or c in _GSM_EXTENDED for c in (text or ""))


def segments(text: str) -> int:
    """How many billable segments Twilio will count for this body."""
    text = text or ""
    if is_gsm7(text):
        n = sum(2 if c in _GSM_EXTENDED else 1 for c in text)
        return 1 if n <= 160 else -(-n // 153)
    n = sum(2 if ord(c) > 0xFFFF else 1 for c in text)  # astral chars take two UTF-16 units
    return 1 if n <= 70 else -(-n // 67)


# ─── Service layer ─────────────────────────────────────────────────────

def _require_env(name: str) -> str:
    val = (os.environ.get(name) or "").strip()
    if not val:
        raise RuntimeError(
            f"Twilio SMS is not configured — the {name} environment variable is missing"
        )
    return val


@lru_cache(maxsize=1)
def _twilio_client():
    """Lazily-initialized Twilio client — API Key SID + Secret + Account
    SID, per Twilio's API-key auth pattern. Cached for the process
    lifetime; env problems surface as loud RuntimeErrors on first use,
    never at import (so a missing var can't block app boot)."""
    from twilio.rest import Client  # import here so the dep is only needed when used
    account_sid = _require_env("TWILIO_ACCOUNT_SID")
    api_key_sid = _require_env("TWILIO_API_KEY_SID")
    api_key_secret = _require_env("TWILIO_API_KEY_SECRET")
    return Client(api_key_sid, api_key_secret, account_sid)


def platform_number() -> str:
    """The shared platform number (E.164) — the sender every business
    texts from until it has a number of its own."""
    return (os.environ.get("TWILIO_PLATFORM_NUMBER") or "").strip()


_warned_unpinned = False

# ─── Numbers in a business's own sub-account (ISV plan step 4) ─────────
# Once a business is registered under its own name, its number lives in
# its own Twilio sub-account, on its own Messaging Service (its own
# campaign). sms_numbers.account_sid says so (NULL = our main account).
# Sends from such a number go through that account and service; Twilio
# signs its webhooks with that account's token.

_ROUTE_TTL = 300.0
_ROUTES: Dict[str, tuple] = {}


def own_account_route(number: str) -> Optional[Dict[str, str]]:
    """{account_sid, service_sid} when this number lives in a business's
    sub-account, else None. Cached five minutes; an unreadable lookup is
    not cached (and reads as our main account)."""
    import time as _time
    hit = _ROUTES.get(number)
    if hit and hit[1] > _time.monotonic():
        return hit[0]
    from urllib.parse import quote
    import sb_clients
    try:
        rows = sb_clients.sb_get_as_service(
            f"/sms_numbers?phone_number=eq.{quote(number, safe='')}&account_sid=not.is.null"
            f"&status=in.(active,suspended)&select=account_sid,messaging_service_sid&limit=1")
    except Exception as e:
        logger.warning(f"own-account lookup failed for a sender: {e}")
        return None
    if not isinstance(rows, list):
        return None
    route = ({"account_sid": rows[0]["account_sid"], "service_sid": rows[0]["messaging_service_sid"]}
             if rows and rows[0].get("messaging_service_sid") else None)
    _ROUTES[number] = (route, _time.monotonic() + _ROUTE_TTL)
    return route


def _account_client(account_sid: str):
    """A client acting in a sub-account: our account's credentials, the
    sub-account's id in every path (Twilio lets a parent act for its
    sub-accounts on the 2010 API)."""
    from twilio.rest import Client
    return Client(_require_env("TWILIO_ACCOUNT_SID"), _require_env("TWILIO_AUTH_TOKEN"), account_sid)


def webhook_token(account_sid: Optional[str]) -> Optional[str]:
    """The token Twilio signed this webhook with: ours for our account (and
    for a request that names none), the sub-account's for a business's own
    number. None for an account we don't know: the request is refused."""
    ours = (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip()
    parent = (os.environ.get("TWILIO_ACCOUNT_SID") or "").strip()
    if not account_sid or account_sid == parent:
        return ours
    import sb_clients
    if not (account_sid.startswith("AC") and account_sid.isalnum()):
        return None
    try:
        rows = sb_clients.sb_get_as_service(f"/sms_numbers?account_sid=eq.{account_sid}&select=id&limit=1")
    except Exception as e:
        logger.warning(f"sub-account lookup failed: {e}")
        return None
    if not rows:
        return None
    try:
        import texting_isv
        return texting_isv.sub_token(account_sid)
    except Exception as e:
        logger.warning(f"sub-account token unread for {account_sid[:8]}: {e}")
        return None


def send_sms(to: str, body: str, *, from_number: Optional[str] = None,
             business_id: Optional[str] = None, kind: str = "message") -> str:
    """Send one SMS through the Messaging Service, PINNED to a sender.
    Returns the created Message SID. Blocking — call via
    run_in_threadpool from async handlers.

    Every text Twilio accepts writes one cost row against `business_id`
    (the business whose line sent it; None for the platform's own texts),
    tagged with `kind` (sms_usage.py). A send that raises writes nothing.

    Why pinned (2026-09-02, dedicated numbers phase A): a send through
    a Messaging Service with no from_ lets Twilio pick ANY number in
    the service's pool. That is fine while the pool holds one number.
    The moment a practitioner's own number joins the pool, an unpinned
    booking alert for Business A can go out from Business B's line. So
    every send names its sender — the business's own number when it
    has one, else the platform number — and Twilio honors from_ +
    messaging_service_sid together (the specific number is used; the
    service's opt-out handling and status callbacks still apply).

    TWILIO_PLATFORM_NUMBER unset → today's behavior (pool pick) with a
    warning, so a missing env var degrades to the old path rather than
    stopping texts; provisioning a dedicated number refuses to run in
    that state, which is what keeps the old path safe."""
    global _warned_unpinned
    import sms_usage
    # Nothing in a sample church is ever sent, and no text goes to a number
    # set aside for fiction (555-01xx), whoever sends it (sample_church.py,
    # BE-3). Raises before Twilio is touched; every caller treats a raise
    # as a failed send, and no cost row is written.
    import sample_church
    sample_church.refuse_send("sms", business_id, phone=to)
    # A paused church sends no texts until it resumes (plan_pause.py); a
    # text with no business (the platform's own) is never refused there.
    import plan_pause
    plan_pause.refuse_send("sms", business_id)
    text = gsm_safe(body)
    sender = (from_number or "").strip() or platform_number()
    route = own_account_route(sender) if sender and sender != platform_number() else None
    if route:
        # The business's own number, in its own sub-account and campaign.
        message = _account_client(route["account_sid"]).messages.create(
            to=to, body=text, messaging_service_sid=route["service_sid"], from_=sender)
        logger.info(f"sent SMS to={to} from={sender} (own account) sid={message.sid}")
        sms_usage.record_send(business_id, text, sid=message.sid, kind=kind)
        return message.sid
    messaging_service_sid = _require_env("TWILIO_MESSAGING_SERVICE_SID")
    kwargs = dict(to=to, body=text, messaging_service_sid=messaging_service_sid)
    if sender:
        kwargs["from_"] = sender
    elif not _warned_unpinned:
        _warned_unpinned = True
        logger.warning(
            "TWILIO_PLATFORM_NUMBER is not set — sends are UNPINNED and the "
            "Messaging Service picks the sender. Set it before any dedicated "
            "number joins the pool.")
    message = _twilio_client().messages.create(**kwargs)
    logger.info(f"sent SMS to={to} from={sender or 'pool'} sid={message.sid}")
    sms_usage.record_send(business_id, text, sid=message.sid, kind=kind)
    return message.sid


# ─── Number lifecycle (dedicated numbers, phase C) ─────────────────────
# Blocking — call via run_in_threadpool. All on the platform account;
# every number bought here is attached to the one Messaging Service so
# it rides the registered 10DLC campaign. sms_numbers_router owns the
# order of operations and the rollback.

@lru_cache(maxsize=1)
def _twilio_admin_client():
    """The client for number LIFECYCLE calls (search, buy, attach,
    release). The platform's API key is a restricted one — it can send
    (messages.create) and that is all; proven 2026-09-02 against the
    live account: listing the sender pool with it returns 401 "required
    permission twilio/messaging/services.phonenumbers/list is missing",
    and active-numbers/list the same. The ACCOUNT auth token can do all
    of it, and it is already in Railway for inbound signature
    validation. So lifecycle uses the token when present, and the key
    otherwise — a key that has been granted the permissions works too.
    Sending stays on the key: least privilege for the hot path."""
    from twilio.rest import Client
    account_sid = _require_env("TWILIO_ACCOUNT_SID")
    token = (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip()
    if token:
        return Client(account_sid, token)
    return _twilio_client()


def search_numbers(area_code: Optional[str], limit: int = 10) -> list:
    """Local, SMS-capable US numbers in an area code."""
    kwargs = dict(sms_enabled=True, limit=max(1, min(int(limit), 20)))
    if area_code:
        kwargs["area_code"] = int(area_code)
    found = _twilio_admin_client().available_phone_numbers("US").local.list(**kwargs)
    return [{
        "phone_number": n.phone_number,
        "friendly_name": n.friendly_name,
        "locality": getattr(n, "locality", None),
        "region": getattr(n, "region", None),
    } for n in found]


def webhook_base() -> str:
    """Where Twilio reaches us. The public host, no trailing slash."""
    return (os.environ.get("SMS_WEBHOOK_BASE")
            or "https://kmj-intake-server-production.up.railway.app").rstrip("/")


def buy_number(phone_number: str) -> dict:
    """Buy the number WITH its inbound webhook set. Found on the first
    real provision (2026-09-02): the Messaging Service was configured
    with use_inbound_webhook_on_number=true and no inbound URL of its
    own — inbound is per NUMBER on this account, and a freshly bought
    number has none, so a reply to it went nowhere. The service has
    since been pointed at /webhooks/twilio/sms for the whole pool; the
    per-number URL is set here as well so a line answers the door under
    either service mode."""
    base = webhook_base()
    pn = _twilio_admin_client().incoming_phone_numbers.create(
        phone_number=phone_number, friendly_name="Solutionist private line",
        sms_url=f"{base}/webhooks/twilio/sms", sms_method="POST",
        status_callback=f"{base}/webhooks/twilio/status", status_callback_method="POST",
    )
    logger.info(f"bought {pn.phone_number} sid={pn.sid} sms_url={base}/webhooks/twilio/sms")
    return {"sid": pn.sid, "phone_number": pn.phone_number}


def attach_to_service(pn_sid: str) -> str:
    """Add a bought number to the Messaging Service's sender pool.
    Returns the service SID it joined."""
    mg = _require_env("TWILIO_MESSAGING_SERVICE_SID")
    _twilio_admin_client().messaging.v1.services(mg).phone_numbers.create(phone_number_sid=pn_sid)
    logger.info(f"attached {pn_sid} to {mg}")
    return mg


def detach_from_service(pn_sid: str, account_sid: Optional[str] = None) -> None:
    """Best effort — a number already out of the pool is fine. A number in
    a business's own sub-account isn't in our pool: releasing it takes it
    off its own service, so there is nothing to detach here."""
    if account_sid:
        return
    mg = _require_env("TWILIO_MESSAGING_SERVICE_SID")
    try:
        _twilio_admin_client().messaging.v1.services(mg).phone_numbers(pn_sid).delete()
    except Exception as e:
        logger.warning(f"detach {pn_sid} from {mg}: {e}")


def release_number(pn_sid: str, account_sid: Optional[str] = None) -> None:
    """Hand the number back to Twilio, from whichever account holds it."""
    client = _account_client(account_sid) if account_sid else _twilio_admin_client()
    client.incoming_phone_numbers(pn_sid).delete()
    logger.info(f"released {pn_sid}{' (own account)' if account_sid else ''}")


# ─── Test send ─────────────────────────────────────────────────────────

@router.post("/twilio/test-send")
async def twilio_test_send(_owner=Depends(require_owner)):
    """One SMS to TEST_SMS_TO — confirms auth + Messaging Service wiring.
    Owner-gated: it's an operator probe, not a public surface."""
    try:
        to = _require_env("TEST_SMS_TO")
        sid = await run_in_threadpool(
            send_sms, to,
            "The Solutionist System: Twilio SMS is wired up correctly. ✔",
            kind="test",
        )
        return {"status": "sent", "message_sid": sid}
    except Exception as e:
        # Clear error JSON — the message never includes credentials.
        logger.error(f"test-send failed: {e}")
        return JSONResponse(status_code=502, content={"status": "error", "detail": str(e)[:300]})


# ─── Inbound webhook ───────────────────────────────────────────────────

def _public_url(request: Request) -> str:
    """The exact URL Twilio signed. Railway terminates TLS at its proxy,
    so request.url says http://… — honor X-Forwarded-Proto/-Host, which
    Railway sets to the values the outside world (and Twilio) used."""
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    url = f"{proto}://{host}{request.url.path}"
    if request.url.query:
        url += f"?{request.url.query}"
    return url


@router.post("/webhooks/twilio/sms")
async def twilio_inbound_sms(request: Request):
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}

    auth_token = (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip()
    if auth_token:
        from twilio.request_validator import RequestValidator
        # A business's own number (its sub-account) is signed with that
        # account's token; ours with ours; an account we don't know, refused.
        token = await run_in_threadpool(webhook_token, params.get("AccountSid"))
        if not token:
            logger.warning("inbound SMS REJECTED — unknown account")
            return Response(status_code=403)
        validator = RequestValidator(token)
        signature = request.headers.get("x-twilio-signature", "")
        if not validator.validate(_public_url(request), params, signature):
            logger.warning("inbound SMS REJECTED — invalid X-Twilio-Signature")
            return Response(status_code=403)
    else:
        # API-key setups can't validate signatures — that needs the
        # ACCOUNT auth token. An unvalidated inbound body reaches Chief's
        # prompt and Chief can send, so drop it rather than trust it.
        import webhook_guard
        if not webhook_guard.unsigned_allowed("twilio"):
            webhook_guard.reject_unsigned("twilio", "TWILIO_AUTH_TOKEN is not set")
            return Response(status_code=403)

    from_number = params.get("From", "")
    body = params.get("Body", "")
    logger.info(f"inbound SMS from={pii_mask.mask_phone(from_number)} len={len(body)}")

    # Routing (2026-07-04, Kevin's architecture; own numbers 2026-09-02):
    # a business's OWN number routes by To. Otherwise ONE platform number —
    # Chief routes every inbound BINDING FIRST, KEYWORD SECOND
    # (sms_routing.route_inbound: STOP/START/HELP → keyword bind +
    # connection/consent confirmation → binding route → disambiguate →
    # keyword prompt). Auto-replies go back as TwiML on this response —
    # same number, no extra API call.
    if from_number and body.strip():
        try:
            from sms_routing import route_inbound
            media = []
            n_media = int(params.get("NumMedia") or 0)
            for i in range(min(n_media, 10)):
                url = params.get(f"MediaUrl{i}")
                if url:
                    media.append({"url": url})
            result = await route_inbound(
                from_number=from_number,
                text=body,
                provider_id=params.get("MessageSid", ""),
                media=media,
                # The number the customer texted. A business's own
                # line routes straight to it; the platform number
                # takes the keyword/binding path.
                to_number=params.get("To", ""),
            )
            reply = result.get("reply")
            if reply:
                from xml.sax.saxutils import escape
                twiml = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    f"<Response><Message>{escape(gsm_safe(reply))}</Message></Response>"
                )
                # Twilio sends (and bills) this reply like any other text.
                import sms_usage
                await sms_usage.record_send_async(result.get("business_id"), gsm_safe(reply), kind="reply")
                return Response(content=twiml, media_type="application/xml")
        except Exception as e:
            # Never bounce Twilio — a failed insert would trigger
            # retries and double-processing. Log loudly instead.
            logger.error(f"inbound SMS processing failed: {e}")

    return Response(content=EMPTY_TWIML, media_type="application/xml")


# ─── Delivery status callback ──────────────────────────────────────────
# Twilio Messaging Service → Integration → "Delivery Status Callback":
#   https://<this-host>/webhooks/twilio/status
# Maps Twilio statuses onto the strings the SMS Hub renders as ticks
# (sent ✓ / delivered ✓✓ / failed ✗).

_STATUS_MAP = {
    "queued": "sent", "accepted": "sent", "sending": "sent", "sent": "sent",
    "delivered": "delivered",
    "undelivered": "failed", "failed": "failed",
}


# A text is usually delivered within a second of Twilio taking it, and
# the report can reach us before the send path has saved the row
# (measured 2026-10-02: 12 of 14 outbound texts read `sent` forever while
# Twilio had delivered them). A report that finds no row is retried for a
# few seconds instead of dropped, and Hermes' hourly pass asks Twilio for
# anything still `sent` (reconcile_sent).
_RETRY_DELAYS = (2.0, 4.0, 8.0)


async def _apply_status(sid: str, status: str) -> bool:
    """Write a delivery status onto the row with this provider id. A late
    `sent` never overwrites `delivered` or `failed`. True when the row
    exists (whether or not it needed the change)."""
    from sms_service import _sb_headers, _sb_url
    params = {"telnyx_id": f"eq.{sid}"}
    if status == "sent":
        params["status"] = "not.in.(delivered,failed)"
    async with httpx.AsyncClient(timeout=15.0) as c:
        r = await c.patch(f"{_sb_url()}/rest/v1/sms_messages", headers=_sb_headers(),
                          params=params, json={"status": status})
        if r.status_code < 400 and r.json():
            return True
        if r.status_code >= 400:
            logger.warning(f"status write {r.status_code}: {r.text[:200]}")
        g = await c.get(f"{_sb_url()}/rest/v1/sms_messages", headers=_sb_headers(),
                        params={"select": "id", "telnyx_id": f"eq.{sid}", "limit": "1"})
        return g.status_code < 400 and bool(g.json())


async def _apply_status_later(sid: str, status: str) -> None:
    for delay in _RETRY_DELAYS:
        await asyncio.sleep(delay)
        try:
            if await _apply_status(sid, status):
                return
        except Exception as e:
            logger.warning(f"status retry failed: {e}")
    logger.warning(f"delivery report for {sid} ({status}) found no message row; "
                   "Hermes' reconcile pass will pick it up")


@router.post("/webhooks/twilio/status")
async def twilio_status_callback(request: Request, background: BackgroundTasks):
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}

    auth_token = (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip()
    if auth_token:
        from twilio.request_validator import RequestValidator
        token = await run_in_threadpool(webhook_token, params.get("AccountSid"))
        if not token:
            return Response(status_code=403)
        validator = RequestValidator(token)
        if not validator.validate(_public_url(request), params,
                                  request.headers.get("x-twilio-signature", "")):
            return Response(status_code=403)

    sid = params.get("MessageSid", "")
    status = _STATUS_MAP.get((params.get("MessageStatus") or "").lower())
    if sid and status:
        if status == "failed":
            logger.warning(f"delivery FAILED sid={sid} code={params.get('ErrorCode', '')}")
        try:
            landed = await _apply_status(sid, status)
        except Exception as e:
            logger.warning(f"status update failed: {e}")
            landed = False
        if not landed:
            background.add_task(_apply_status_later, sid, status)

    return Response(status_code=204)


async def reconcile_sent(max_age_days: int = 120, limit: int = 50,
                         now: Optional[datetime] = None) -> Dict[str, Any]:
    """Ask Twilio for the real outcome of outbound texts still marked
    `sent` (older than 5 minutes, so live reports have had their chance)
    and write it. Read-only toward Twilio. Never raises."""
    acct = (os.environ.get("TWILIO_ACCOUNT_SID") or "").strip()
    key = (os.environ.get("TWILIO_API_KEY_SID") or "").strip()
    secret = (os.environ.get("TWILIO_API_KEY_SECRET") or "").strip()
    if not (acct and key and secret):
        return {"skipped": "twilio not configured"}
    from sms_service import _sb_headers, _sb_url
    now = now or datetime.now(timezone.utc)
    z = "%Y-%m-%dT%H:%M:%SZ"
    out: Dict[str, Any] = {"checked": 0, "delivered": 0, "failed": 0}
    try:
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.get(f"{_sb_url()}/rest/v1/sms_messages", headers=_sb_headers(), params={
                "select": "telnyx_id", "direction": "eq.outbound", "status": "eq.sent",
                "and": f"(created_at.gte.{(now - timedelta(days=max_age_days)).strftime(z)},"
                       f"created_at.lt.{(now - timedelta(minutes=5)).strftime(z)})",
                "order": "created_at.desc", "limit": str(limit)})
            rows = r.json() if r.status_code < 400 else []
            for row in rows or []:
                sid = row.get("telnyx_id") or ""
                if not sid.startswith("SM"):
                    continue
                out["checked"] += 1
                t = await c.get(f"https://api.twilio.com/2010-04-01/Accounts/{acct}/Messages/{sid}.json",
                                auth=(key, secret))
                if t.status_code >= 400:
                    continue
                status = _STATUS_MAP.get((t.json().get("status") or "").lower())
                if status in ("delivered", "failed") and await _apply_status(sid, status):
                    out[status] += 1
    except Exception as e:
        logger.warning(f"reconcile failed: {e}")
        out["error"] = str(e)[:200]
    return out
