"""
sms_routing.py — Chief's SMS routing brain (2026-07-04 architecture).

THE MODEL: one Twilio number for the whole platform. Every inbound is
routed internally: BINDING FIRST, KEYWORD SECOND. The keyword
introduces the relationship; the stored binding sustains it.

THREADS (2026-10-11): a business that texts someone from the shared
number (a booking confirmation, a reminder, a note) never made a binding,
so their reply ("running 10 min late") was told to text a keyword. Now
the businesses this person has texted with in the last THREAD_DAYS are
candidates too, alongside their bindings: one candidate takes the reply,
the most recent conversation within CONTINUITY_HOURS wins among several,
otherwise they choose. Threads are read from sms_messages and never
written to sms_bindings, because a binding is also consent for automated
alerts (sms_alerts.has_sms_consent) and texting someone is not their
consent.

Trust-layer handler (per the Chief handler discipline):
  (a) FIRST-PASS NARRATION — every branch logs what it saw and why it
      chose its path (the [ROUTE] lines).
  (b) ACTION RETURN — route_inbound() returns a structured
      {action, business_id?, reply?} describing exactly what happened.
  (c) SECOND-PASS REPLY — the auto-reply text (connection+consent
      confirmation, disambiguation prompt, help) is composed here and
      sent by the caller AFTER the action is durably recorded.
  (d) DEFLECTION — invalid/reserved keywords, opted-out senders,
      unbound bare messages, and undecidable multi-bindings each hit
      an explicit filter branch; nothing routes silently to the wrong
      practitioner.

SENDER IDENTITY (compliance-critical, Direct model): every outbound is
sent BY the registered brand — sender_brand() is the single seam that
resolves it. Today it always returns the platform brand; under ISV it
resolves per-practitioner. Never present a message as being FROM a
practitioner's own identity under Direct; their name may appear in the
body only.

Tables (supabase/sms-routing-migration.sql): sms_keywords,
sms_bindings, sms_opt_outs. Everything is keyed on the business id
(practitioner) so the Direct→ISV migration is configuration, not a
rewrite.

Endpoints (mounted in kmj_intake_automation.py):
  GET  /sms/keyword?business_id=…      the practitioner's routing keyword
  POST /sms/keyword                    claim/change it (validated, unique)
  POST /sms/broadcast                  send to the practitioner's OWN list
                                       (scoped by business_id; opt-outs
                                       skipped; platform-brand copy)
"""

from __future__ import annotations

from merged_contacts import NOT_MERGED
import asyncio
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from auth_supabase import require_user, AuthedUser
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from sms_service import (
    _pq, _sb_get, _sb_post, _sb_patch, _sb_headers, _store_sms, _log_event,
    _find_contact_by_phone, normalize_phone, record_inbound_sms,
    _twilio_configured, is_opted_out, sender_for, business_for_number,
)

logger = logging.getLogger("sms_routing")


def _support_email() -> str:
    """The address a HELP reply prints: SUPPORT_EMAIL when set, else the
    platform's public address (platform_addresses, info@mysolutionist.app),
    never the owner's own mailbox (Kevin, 2026-11-28)."""
    override = (os.environ.get("SUPPORT_EMAIL") or "").strip()
    if override:
        return override
    import platform_addresses
    return platform_addresses.public_contact_email()
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] route: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)

router = APIRouter(tags=["sms-routing"])

# ─── Sender identity seam (Direct now, ISV later) ─────────────────────

PLATFORM_BRAND = "Solutionist System"


def sender_brand(business_id: Optional[str] = None) -> str:
    """The registered sender identity for the SHARED number's own copy
    (keyword replies, connection confirmations): always the platform
    brand. A business registered under its own name texts from its own
    number instead, under its own name: see own_registration."""
    return PLATFORM_BRAND


async def own_registration(client: httpx.AsyncClient, business_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """{number, since} when this business texts under its OWN registered
    name (ISV plan step 4: its number lives in its own Twilio sub-account,
    on its own approved campaign), else None. `since` is when its
    registration went to Twilio, the moment its booking page started asking
    for texts in its own name (Kevin, 2026-10-11, the mixed rule: texts it
    writes and offers go only to people who agreed under its name since, or
    who have texted it since; confirmations and reminders keep their rule).
    A failed read is None: the business's texts then go as they do today."""
    if not business_id:
        return None
    rows = await _sb_get(
        client,
        f"/sms_numbers?business_id=eq.{business_id}&account_sid=not.is.null"
        f"&status=in.(active,suspended)&select=phone_number&limit=1",
    ) or []
    if not rows:
        return None
    reg = await _sb_get(client, f"/texting_registrations?business_id=eq.{business_id}&select=twilio&limit=1") or []
    since = ((reg[0].get("twilio") or {}) if reg else {}).get("sent_at")
    return {"number": rows[0].get("phone_number"), "since": since}


async def agreed_under_own_name(client: httpx.AsyncClient, business_id: str, phone: str,
                                since: Optional[str], *, source: Optional[str] = None) -> bool:
    """The mixed rule's test: this person agreed to texts from this business
    since its booking page asked in the business's own name (`source` narrows
    it, e.g. 'booking_marketing' for offers), or has texted it since. No
    `since` on record reads as any agreement at all."""
    from urllib.parse import quote
    when = f"&consented_at=gte.{quote(since, safe='')}" if since else ""
    kind = f"&source=eq.{source}" if source else ""
    rows = await _sb_get(
        client, f"/sms_consents?phone=eq.{_pq(phone)}&business_id=eq.{business_id}{when}{kind}&select=id&limit=1") or []
    if rows:
        return True
    if source:
        return False                      # an offer needs the offers box, not a reply
    sent = f"&created_at=gte.{quote(since, safe='')}" if since else ""
    rows = await _sb_get(
        client, f"/sms_messages?business_id=eq.{business_id}&phone_number=eq.{_pq(phone)}"
                f"&direction=eq.inbound{sent}&select=id&limit=1") or []
    return bool(rows)


# Platform consent keywords (carrier-level semantics) — reserved; never
# valid as practitioner routing keywords, never treated as routing.
STOP_WORDS = {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"}
START_WORDS = {"START", "YES", "JOIN", "UNSTOP"}
HELP_WORDS = {"HELP", "INFO"}
# Text-to-give on a church's OWN number (Subsplash exit, step 2). Never on
# the shared number: there a word belongs to one business at a time, and
# Subsplash's shared 1-888 GIVE line is exactly what we don't copy.
GIVE_WORDS = {"GIVE", "GIVING", "TITHE", "DONATE", "OFFERING"}


def is_give_word(body: str) -> bool:
    """'give', 'GIVE!', ' Tithe. ', 'give 50' — one word, punctuation and
    numbers ignored."""
    words = re.sub(r"[^A-Za-z ]", " ", body or "").split()
    return len(words) == 1 and words[0].upper() in GIVE_WORDS


# The give page fills itself in from ?amount= within these dollars
# (giving_router's link prefill); anything outside is left for the giver.
GIVE_AMOUNT_MIN, GIVE_AMOUNT_MAX = 1, 25000
# A give word that names a fund opens the page on that fund, when the
# church has one by that name ("TITHE" → its "Tithes").
GIVE_FUND_WORDS = {"TITHE": "tithe", "OFFERING": "offering"}


def give_amount(body: str) -> Optional[str]:
    """The dollars in a give text, as the give link carries them: 'GIVE 50'
    → '50', 'tithe $25.50' → '25.50', 'Give 1,000' → '1000'. None when
    there is no amount, more than one, a percent, or it's out of range:
    the link then opens with nothing filled in, as plain GIVE does."""
    text = body or ""
    if "%" in text:
        return None
    found = re.findall(r"\d[\d,]*(?:\.\d+)?", text)
    if len(found) != 1:
        return None
    raw = found[0].replace(",", "")
    try:
        dollars = float(raw)
    except ValueError:
        return None
    if not (GIVE_AMOUNT_MIN <= dollars <= GIVE_AMOUNT_MAX):
        return None
    cents = round(dollars * 100)
    return str(cents // 100) if cents % 100 == 0 else f"{cents / 100:.2f}"


def give_word(body: str) -> str:
    """The give word itself, upper-cased ('' when there isn't one)."""
    words = re.sub(r"[^A-Za-z ]", " ", body or "").split()
    return words[0].upper() if len(words) == 1 else ""


def give_link(business_id: str, phone: str, word: str = "",
              amount: Optional[str] = None) -> Optional[Dict[str, str]]:
    """{name, url} for the reply to GIVE on a business's own number, or None when it
    shouldn't answer: giving isn't on (no give page to send), the texter
    has opted out of this business, or a read failed. `amount` (from
    give_amount) and a fund the word names ride in the link, so 'TITHE 100'
    opens the page with $100 to its Tithes; the giver still presses Give.
    Sync; call it in a thread."""
    import sb_clients
    import giving_router
    import business_marketing_links as links
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{business_id}&select=id,name,type,settings,stripe_account_id&limit=1")
    if not rows or not giving_router.giving_is_active(rows[0]):
        return None
    out = sb_clients.sb_get_as_service(
        f"/sms_opt_outs?phone=eq.{_pq(phone)}&business_id=eq.{business_id}&select=phone&limit=1")
    if out is None or out:
        return None
    try:
        site = links.site_for(business_id)
    except Exception:
        return None
    if not site:
        return None
    name = (rows[0].get("name") or "").strip() or "the church"
    query: Dict[str, str] = {}
    if amount:
        query["amount"] = amount
    hint = GIVE_FUND_WORDS.get((word or "").upper())
    if hint:
        funds = giving_router.configured_funds(giving_router.giving_settings(rows[0].get("settings")))
        fund = next((f for f in funds if f.lower().startswith(hint)), None)
        if fund:
            query["fund"] = fund
    url = f"{links.origin(site)}/give"
    if query:
        from urllib.parse import urlencode
        url += "?" + urlencode(query)
    return {"name": name, "url": url}
RESERVED_WORDS = STOP_WORDS | START_WORDS | HELP_WORDS

KEYWORD_RE = re.compile(r"^[A-Z0-9]{3,20}$")

# Bare replies keep flowing to the same practitioner within this window
# when a customer is bound to several (conversation continuity).
CONTINUITY_HOURS = 72
# A reply to the shared number goes to a business that has been texting
# this person within this many days (a reminder, a confirmation, a note),
# even without a keyword (2026-10-11). Routing only, never consent.
THREAD_DAYS = 30


# ─── Outbound (single seam for auto-replies + broadcast) ──────────────

async def _send_platform_sms(to_number: str, body: str, *,
                             business_id: str,
                             client: Optional[httpx.AsyncClient] = None) -> str:
    """Send one SMS as the platform brand via Twilio's Messaging
    Service, FROM the number that business texts from (sender_for —
    the platform number until the business has its own). business_id
    is keyword-only and required: every caller has it, and a send that
    cannot name its business cannot name its sender. Returns the
    provider message id; raises on hard failure.

    This used to fall through to Telnyx when Twilio was unconfigured.
    That branch was only reachable in an environment with no Twilio
    credentials — where it then failed on the missing Telnyx ones. So
    the fallback's real effect was to answer a Twilio misconfiguration
    with an error naming a provider nobody uses. An unconfigured
    platform should say so in the words of the provider it actually has.
    """
    if not _twilio_configured():
        raise RuntimeError(
            "SMS is not configured — set the TWILIO_* vars in Railway.")
    from starlette.concurrency import run_in_threadpool
    import twilio_sms
    from_number = await sender_for(client, business_id)
    return await run_in_threadpool(
        twilio_sms.send_sms, to_number, body, from_number=from_number,
        business_id=business_id, kind="automated")


# ─── Routing helpers ──────────────────────────────────────────────────

async def _keyword_lookup(client: httpx.AsyncClient, word: str) -> Optional[Dict[str, Any]]:
    rows = await _sb_get(
        client, f"/sms_keywords?keyword=eq.{word}&select=business_id,keyword&limit=1",
    ) or []
    return rows[0] if rows else None


async def _bindings_for(client: httpx.AsyncClient, phone: str) -> List[Dict[str, Any]]:
    return await _sb_get(
        client,
        f"/sms_bindings?customer_phone=eq.{_pq(phone)}"
        f"&select=id,business_id,bound_at,last_routed_at&order=bound_at.asc",
    ) or []


async def _bind(client: httpx.AsyncClient, phone: str, business_id: str) -> None:
    """Create or refresh a binding (explicit keyword = clear intent)."""
    now = datetime.now(timezone.utc).isoformat()
    res = await _sb_post(client, "/sms_bindings?on_conflict=customer_phone,business_id", {
        "customer_phone": phone,
        "business_id": business_id,
        "last_routed_at": now,
    })
    if res is None:
        # Conflict path on older PostgREST — refresh the timestamp.
        await _sb_patch(
            client,
            f"/sms_bindings?customer_phone=eq.{_pq(phone)}&business_id=eq.{business_id}",
            {"last_routed_at": now},
        )


async def _recent_threads(client: httpx.AsyncClient, phone: str) -> Dict[str, str]:
    """{business_id: its latest message with this phone (ISO)} over the last
    THREAD_DAYS, either direction (sms_messages). Routing only: unlike a
    binding, a thread is never consent. A failed read is {} (the router
    then asks, as before), never a guess."""
    since = (datetime.now(timezone.utc) - timedelta(days=THREAD_DAYS)).isoformat()
    try:
        rows = await _sb_get(
            client,
            f"/sms_messages?phone_number=eq.{_pq(phone)}&business_id=not.is.null"
            f"&created_at=gte.{_pq(since)}&select=business_id,created_at"
            f"&order=created_at.desc&limit=200",
        ) or []
    except Exception as e:
        logger.warning(f"[ROUTE] threads unread for {phone}: {e}")
        return {}
    out: Dict[str, str] = {}
    for r in rows:
        bid = str(r.get("business_id") or "")
        if bid and bid not in out:
            out[bid] = str(r.get("created_at") or "")
    return out


def _when(value: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _candidates(bindings: List[Dict[str, Any]], threads: Dict[str, str]) -> List[Dict[str, Any]]:
    """Every business this person may be answering, with its latest activity
    (`last`, a datetime or None): keyword bindings first, oldest first, then
    businesses that have only been texting with them, by id. A stable order,
    so "Reply 1" means the same business when the answer comes back."""
    out: List[Dict[str, Any]] = []
    for b in bindings:
        bid = str(b["business_id"])
        times = [t for t in (_when(b.get("last_routed_at")), _when(threads.get(bid))) if t is not None]
        out.append({"business_id": bid, "bound": True, "last": max(times) if times else None})
    bound = {c["business_id"] for c in out}
    for bid in sorted(threads):
        if bid not in bound:
            out.append({"business_id": bid, "bound": False, "last": _when(threads[bid])})
    return out


async def _touch_binding(client: httpx.AsyncClient, phone: str, business_id: str) -> None:
    await _sb_patch(
        client,
        f"/sms_bindings?customer_phone=eq.{_pq(phone)}&business_id=eq.{business_id}",
        {"last_routed_at": datetime.now(timezone.utc).isoformat()},
    )


async def _biz_name(client: httpx.AsyncClient, business_id: str) -> str:
    rows = await _sb_get(
        client, f"/businesses?id=eq.{business_id}&select=name&limit=1",
    ) or []
    return (rows[0].get("name") if rows else None) or "the business"


async def _ensure_contact(client: httpx.AsyncClient, business_id: str, phone: str) -> None:
    """A bound customer should exist as a contact in the practitioner's
    list (that list is what group sends iterate)."""
    existing = await _find_contact_by_phone(client, business_id, phone)
    if existing:
        return
    from sms_service import new_texter_status
    await _sb_post(client, "/contacts", {
        "business_id": business_id,
        "name": phone,          # practitioner renames later
        "phone": phone,
        # A church's new texter is a guest, never a Member (new_texter_status).
        "status": await new_texter_status(client, business_id),
    })


# ─── The inbound router (called by the Twilio webhook) ────────────────

YES_THANKS = "Thanks, you're in. Your first text comes when our texting hours open. Reply STOP to end, HELP for help."


async def _yes_thanks(client: httpx.AsyncClient, business_id: str, confirmed: Dict[str, Any]) -> Optional[str]:
    """The reply to a YES to the Welcome Path's question: None when the
    welcome goes within a few minutes (it says it all), else one line that
    they're in, under the church's name as New here's welcome is."""
    when = None
    try:
        raw = str((confirmed or {}).get("welcome_at") or "")
        when = datetime.fromisoformat(raw.replace("Z", "+00:00")) if raw else None
    except ValueError:
        when = None
    if when is None or when <= datetime.now(timezone.utc) + timedelta(minutes=10):
        return None
    name = await _biz_name(client, business_id)
    own_name = await own_registration(client, business_id)
    return (f"{name}: " if own_name else f"{sender_brand()} for {name}: ") + YES_THANKS


async def route_inbound(
    *,
    from_number: str,
    text: str,
    provider_id: str = "",
    media: Optional[List[Dict[str, Any]]] = None,
    to_number: str = "",
) -> Dict[str, Any]:
    """Layered per the module docstring. Order:
    OWN NUMBER? (the To number is the routing) → STOP/START/HELP →
    keyword? bind+confirm → binding(s)? route → disambiguate → prompt.
    Returns {action, ...}; the caller has already validated the Twilio
    signature (layer 0)."""
    phone = normalize_phone(from_number) or from_number
    body = (text or "").strip()
    first_word = body.split()[0].upper() if body.split() else ""

    async with httpx.AsyncClient() as client:
        # ── Dedicated number (2026-09-02): To IS the routing ──
        # A customer who texts a business's own line has already said
        # which business — no keyword, no disambiguation. Consent words
        # scope to that business (sms_opt_outs.business_id was built
        # for exactly this). The customer is also bound, so a later
        # text to the SHARED number still finds them.
        own = await business_for_number(client, to_number) if to_number else None
        if own:
            business_id = own["business_id"]
            if first_word in STOP_WORDS:
                logger.info(f"[ROUTE] STOP from {phone} on biz {business_id[:8]}'s own number — scoped opt-out")
                await _sb_post(client, "/sms_opt_outs?on_conflict=phone,business_id", {
                    "phone": phone, "business_id": business_id,
                })
                return {"action": "opt_out", "business_id": business_id, "reply": None}
            # The Welcome Path's one question (new_here CONFIRM, M-5): a box
            # ticked on a web page starts no texts until the phone itself
            # says YES. "Yes!", "y" count too, but only as that answer.
            yes_word = re.sub(r"[^A-Z]", "", first_word)
            if first_word in START_WORDS:
                # Cleared FIRST: a YES after a STOP is a yes to the question
                # too (otherwise the question would read "Said STOP").
                logger.info(f"[ROUTE] START from {phone} on biz {business_id[:8]}'s own number — scoped opt-out cleared")
                try:
                    await client.delete(
                        f"{os.environ.get('SUPABASE_URL', '').rstrip('/')}/rest/v1"
                        f"/sms_opt_outs?phone=eq.{_pq(phone)}&business_id=eq.{business_id}",
                        headers=_sb_headers(),
                    )
                except Exception as e:
                    logger.warning(f"[ROUTE] scoped opt-out clear failed: {e}")
            confirmed = None
            if len(body.split()) <= 3 and (yes_word in START_WORDS or yes_word == "Y"):
                import new_here
                confirmed = await asyncio.to_thread(new_here.on_yes, business_id, phone)
            if confirmed:
                # Their welcome is queued (inside the church's hours); the YES
                # itself shows in the church's Text room. When the welcome
                # waits for the morning, one line says they're in.
                logger.info(f"[ROUTE] New here YES from {phone} on biz {business_id[:8]}'s own number")
                await _bind(client, phone, business_id)
                await record_inbound_sms(
                    client, from_number=phone, text=body,
                    provider_id=provider_id, media=media, business_id=business_id,
                )
                return {"action": "new_here_yes", "business_id": business_id,
                        "reply": await _yes_thanks(client, business_id, confirmed)}
            if first_word in START_WORDS:
                return {"action": "opt_in", "business_id": business_id, "reply": None}
            if first_word in HELP_WORDS:
                name = await _biz_name(client, business_id)
                logger.info(f"[ROUTE] HELP from {phone} on biz {business_id[:8]}'s own number")
                return {"action": "help", "business_id": business_id, "reply": (
                    f"{sender_brand()}: You've reached {name}. Email "
                    f"{_support_email()} for help. "
                    f"Msg & data rates may apply. Reply STOP to opt out."
                )}
            if is_give_word(body):
                link = await asyncio.to_thread(give_link, business_id, phone, give_word(body), give_amount(body))
                if link:
                    # Same sender rule as HELP: under the platform's brand
                    # until the church texts under its own registered name.
                    own_name = await own_registration(client, business_id)
                    reply = ((f"{link['name']}: Thank you for giving!" if own_name else
                              f"{sender_brand()}: Thank you for giving to {link['name']}!")
                             + f" Give securely here:\n{link['url']}\nReply STOP to opt out.")
                    logger.info(f"[ROUTE] GIVE from {phone} on biz {business_id[:8]}'s own number")
                    await _bind(client, phone, business_id)
                    await _ensure_contact(client, business_id, phone)
                    await record_inbound_sms(
                        client, from_number=phone, text=body,
                        provider_id=provider_id, media=media, business_id=business_id,
                    )
                    return {"action": "give_link", "business_id": business_id, "reply": reply}
            # DAILY: the devotional the church reads together, tomorrow's
            # day each evening (devotional_daily.py). Like GIVE, only on the
            # church's own number; with nothing to send it's an ordinary text.
            import devotional_daily
            if devotional_daily.is_daily_word(body):
                joined = await asyncio.to_thread(devotional_daily.join_by_text, business_id, phone)
                if joined:
                    own_name = await own_registration(client, business_id)
                    reply = ((f"{joined['name']}: You're signed up for the daily devotional" if own_name else
                              f"{sender_brand()}: You're signed up for {joined['name']}'s daily devotional")
                             + f": 1 text each evening at {devotional_daily.SEND_AT} with the next day."
                             + f" Today's is here:\n{joined['url']}\n"
                             + "Msg & data rates may apply. Reply HELP for help, STOP to opt out.")
                    logger.info(f"[ROUTE] DAILY from {phone} on biz {business_id[:8]}'s own number")
                    await _bind(client, phone, business_id)
                    await _ensure_contact(client, business_id, phone)
                    await record_inbound_sms(
                        client, from_number=phone, text=body,
                        provider_id=provider_id, media=media, business_id=business_id,
                    )
                    return {"action": "daily_join", "business_id": business_id, "reply": reply}
            # New here (new_here.py): the church's word for a first-time
            # guest, NEW unless it picked another. Like GIVE and DAILY, only
            # on the church's own number; not its word, or not on: an
            # ordinary text. on_text makes them a guest and schedules the
            # thank-you and the week's texts; the welcome goes back here.
            import new_here
            hit = await asyncio.to_thread(new_here.on_text, business_id, phone, body)
            if hit:
                own_name = await own_registration(client, business_id)
                reply = (f"{hit['name']}: " if own_name else f"{sender_brand()} for {hit['name']}: ") + hit["text"]
                logger.info(f"[ROUTE] New here from {phone} on biz {business_id[:8]}'s own number")
                await _bind(client, phone, business_id)
                await record_inbound_sms(
                    client, from_number=phone, text=body,
                    provider_id=provider_id, media=media, business_id=business_id,
                )
                return {"action": "new_here", "business_id": business_id, "reply": reply}
            logger.info(f"[ROUTE] own-number {phone} → biz {business_id[:8]} (direct)")
            await _bind(client, phone, business_id)
            await _ensure_contact(client, business_id, phone)
            await record_inbound_sms(
                client, from_number=phone, text=body,
                provider_id=provider_id, media=media, business_id=business_id,
            )
            # The Welcome Path (guest_replies.py): a guest on the path who
            # texts back holds the automatic texts until a person answers,
            # and whoever has them hears. In a thread of its own, after the
            # text is kept: it never slows or breaks routing.
            try:
                import guest_replies
                guest_replies.later(guest_replies.on_reply, business_id, phone, body)
            except Exception:  # noqa: BLE001
                logger.info("[ROUTE] guest reply hand-off skipped", exc_info=True)
            return {"action": "routed_direct", "business_id": business_id, "reply": None}

        if to_number:
            import twilio_sms
            to_clean = normalize_phone(to_number)
            if to_clean and twilio_sms.platform_number() and to_clean != twilio_sms.platform_number():
                # A number in the pool that no live row claims — a
                # released line, or a race with provisioning. Never
                # dropped: it takes the shared path and says so.
                import pii_mask
                logger.warning(
                    f"[ROUTE] unknown To {pii_mask.mask_phone(to_clean)} — not in sms_numbers "
                    f"and not the platform number; falling through to the shared path")

        # ── Consent keywords (platform-level, before any routing) ──
        if first_word in STOP_WORDS:
            logger.info(f"[ROUTE] STOP from {phone} — platform-wide opt-out recorded")
            await _sb_post(client, "/sms_opt_outs?on_conflict=phone,business_id", {
                "phone": phone, "business_id": None,
            })
            # Twilio Advanced Opt-Out sends the carrier-compliant
            # confirmation; we only record. (Deflection: no routing.)
            return {"action": "opt_out", "reply": None}

        if first_word in START_WORDS:
            logger.info(f"[ROUTE] START from {phone} — opt-out cleared")
            try:
                await client.delete(
                    f"{os.environ.get('SUPABASE_URL', '').rstrip('/')}/rest/v1"
                    f"/sms_opt_outs?phone=eq.{_pq(phone)}",
                    # Same identity as every other SMS write (service
                    # role via sms_service._sb_headers) — this was the
                    # one inline anon-header holdout.
                    headers=_sb_headers(),
                )
            except Exception as e:
                logger.warning(f"[ROUTE] opt-out clear failed: {e}")
            return {"action": "opt_in", "reply": None}

        if first_word in HELP_WORDS:
            logger.info(f"[ROUTE] HELP from {phone}")
            return {"action": "help", "reply": (
                f"{sender_brand()}: We're here - email "
                f"{_support_email()}. "
                f"Msg & data rates may apply. Reply STOP to opt out."
            )}

        # ── Routing keyword? (introduces / re-binds) ──
        if KEYWORD_RE.match(first_word) and first_word not in RESERVED_WORDS:
            kw = await _keyword_lookup(client, first_word)
            if kw:
                business_id = kw["business_id"]
                logger.info(f"[ROUTE] keyword {first_word} from {phone} → biz {business_id[:8]} (bind)")
                await _bind(client, phone, business_id)
                await _ensure_contact(client, business_id, phone)
                # Record the remainder (if they wrote more than the keyword).
                remainder = body[len(first_word):].strip()
                if remainder:
                    await record_inbound_sms(
                        client, from_number=phone, text=remainder,
                        provider_id=provider_id, media=media,
                        business_id=business_id,
                    )
                name = await _biz_name(client, business_id)
                # The keyword text IS the opt-in action; this reply
                # confirms connection AND consent in one message.
                return {"action": "bound", "business_id": business_id, "reply": (
                    f"{sender_brand()}: You're now connected with {name}. "
                    f"Msg frequency varies. Msg & data rates may apply. "
                    f"Reply HELP for help, STOP to opt out."
                )}
            # Not a known keyword — fall through to binding routing
            # (it's probably just the first word of a sentence).

        # ── Who they may be answering (sustains the relationship) ──
        # Keyword bindings, and every business that has been texting with
        # them lately (threads): a client who replies "running late" to the
        # reminder a business sent from the shared number reaches that
        # business, without ever having texted its keyword. A thread is
        # routing only: it is never consent (has_sms_consent counts
        # bindings, so threads are kept out of sms_bindings).
        bindings = await _bindings_for(client, phone)
        threads = await _recent_threads(client, phone)
        candidates = _candidates(bindings, threads)

        async def _route(c: Dict[str, Any], how: str) -> Dict[str, Any]:
            business_id = c["business_id"]
            logger.info(f"[ROUTE] {how} {phone} → biz {business_id[:8]}")
            if c["bound"]:
                await _touch_binding(client, phone, business_id)
            await record_inbound_sms(
                client, from_number=phone, text=body,
                provider_id=provider_id, media=media, business_id=business_id,
            )
            return {"action": "routed", "business_id": business_id, "reply": None}

        if len(candidates) == 1:
            return await _route(candidates[0], "bound" if candidates[0]["bound"] else "thread")

        if len(candidates) > 1:
            # Continuity: an active conversation wins.
            now = datetime.now(timezone.utc)
            recent = sorted(
                (c for c in candidates
                 if c["last"] is not None and (now - c["last"]) <= timedelta(hours=CONTINUITY_HOURS)),
                key=lambda c: c["last"], reverse=True,
            )
            if recent:
                return await _route(recent[0], "continuity")

            # Numeric selection reply? ("1" / "2" — the order the prompt listed)
            if body.isdigit() and 1 <= int(body) <= min(len(candidates), 5):
                chosen = candidates[int(body) - 1]
                business_id = chosen["business_id"]
                name = await _biz_name(client, business_id)
                reply = f"{sender_brand()}: Connected with {name} - send your message."
                if chosen["bound"]:
                    await _touch_binding(client, phone, business_id)
                else:
                    # The choice is kept in their thread with that business
                    # (so the next message continues there), not as a
                    # binding: choosing is not consent.
                    await _store_sms(client, business_id, None, phone, reply, "outbound", sent_by="system")
                logger.info(f"[ROUTE] multi {phone} selected {int(body)} → biz {business_id[:8]}")
                return {"action": "selected", "business_id": business_id, "reply": reply}

            # Undecidable — never route silently to the wrong one.
            names = []
            for i, c in enumerate(candidates[:5], start=1):
                names.append(f"{i} for {await _biz_name(client, c['business_id'])}")
            logger.info(f"[ROUTE] multi {phone} — disambiguation prompt")
            return {"action": "disambiguate", "reply": (
                f"{sender_brand()}: You're connected with more than one business. "
                f"Reply {', '.join(names)}."
            )}

        # ── Unbound, no keyword — prompt (deflection, nothing stored) ──
        logger.info(f"[ROUTE] unbound {phone}, no keyword — prompt")
        return {"action": "prompt_keyword", "reply": (
            f"{sender_brand()}: Which business are you trying to reach? "
            f"Text their keyword (the word they shared with you) to connect. "
            f"Msg & data rates may apply. Reply STOP to opt out."
        )}


# ─── Public web-form opt-in (the /sms page's endpoint) ────────────────

_OPTIN_HITS: Dict[str, List[float]] = {}


class OptInBody(BaseModel):
    phone: str
    name: Optional[str] = None
    consent: bool = False


@router.post("/api/sms/opt-in")
async def sms_opt_in(body: OptInBody, request: Request):
    """Records a web-form SMS consent (sms_consents audit row). Public —
    it backs the crawlable /sms page that A2P reviewers verify. Light
    in-memory rate limit (same approach as the intake endpoint).

    Per IP as well as per phone (2026-09-04): the per-phone limit is
    keyed on a value the caller chooses, and the rows this writes are
    the carrier-facing consent audit trail — poisoning it has
    regulatory cost, not just storage cost. Strict."""
    import time as _time
    import rate_limit
    if not rate_limit.allow_strict("sms_opt_in", rate_limit.trusted_client_ip(request)):
        return JSONResponse({"error": "Too many attempts — try again in a little while."}, 429)
    if not body.consent:
        return JSONResponse({"error": "The consent box must be checked to sign up."}, 400)
    phone = normalize_phone(body.phone)
    if not phone:
        return JSONResponse({"error": "That phone number doesn't look valid — use +1XXXXXXXXXX."}, 400)

    # 5 submissions/minute per phone — enough for humans, boring for bots.
    now = _time.time()
    hits = [t for t in _OPTIN_HITS.get(phone, []) if now - t < 60]
    if len(hits) >= 5:
        return JSONResponse({"error": "Too many attempts — try again in a minute."}, 429)
    hits.append(now)
    _OPTIN_HITS[phone] = hits

    async with httpx.AsyncClient() as client:
        res = await _sb_post(client, "/sms_consents", {
            "phone": phone,
            "name": (body.name or "").strip()[:120] or None,
            "source": "web_form",
        })
        if res is None:
            logger.warning("[ROUTE] consent insert failed — sms-consents migration applied?")
            return JSONResponse({"error": "Could not save right now — please try again later."}, 502)
    logger.info(f"[ROUTE] web-form consent recorded for {phone}")
    return {"ok": True}


# ─── Practitioner keyword management ──────────────────────────────────

class KeywordBody(BaseModel):
    business_id: str
    keyword: str


@router.get("/sms/keyword")
async def get_keyword(business_id: str, user: AuthedUser = Depends(require_user)):
    # See the note on /sms/send: `require_user` proves the caller is
    # signed in, not that this business is theirs. A keyword is the word
    # a stranger texts to reach a practitioner — reading someone else's
    # is reading the key to their front door.
    import business_access
    business_access.assert_access(str(business_id), user, "viewer")
    async with httpx.AsyncClient() as client:
        rows = await _sb_get(
            client, f"/sms_keywords?business_id=eq.{business_id}&select=keyword&limit=1",
        ) or []
    return {"keyword": rows[0]["keyword"] if rows else None}


@router.post("/sms/keyword")
async def set_keyword(body: KeywordBody, user: AuthedUser = Depends(require_user)):
    # Admin, not member: under the one-number model the keyword IS the
    # business's inbound identity, and the uniqueness check below made
    # this look safe from the wrong angle — it stops you STEALING a
    # keyword somebody else claimed, and did nothing about setting or
    # rewriting the keyword of a business that is not yours.
    import business_access
    business_access.assert_access(str(body.business_id), user, "admin")
    word = (body.keyword or "").strip().upper()
    if not KEYWORD_RE.match(word):
        return JSONResponse({"error": "Keyword must be 3-20 letters/numbers."}, 400)
    if word in RESERVED_WORDS:
        return JSONResponse({"error": f"{word} is a reserved carrier word — pick another."}, 400)
    async with httpx.AsyncClient() as client:
        taken = await _keyword_lookup(client, word)
        if taken and taken.get("business_id") != body.business_id:
            return JSONResponse({"error": f"{word} is already taken — pick another."}, 409)
        existing = await _sb_get(
            client, f"/sms_keywords?business_id=eq.{body.business_id}&select=id&limit=1",
        ) or []
        if existing:
            await _sb_patch(client, f"/sms_keywords?business_id=eq.{body.business_id}", {
                "keyword": word, "updated_at": datetime.now(timezone.utc).isoformat(),
            })
        else:
            res = await _sb_post(client, "/sms_keywords", {
                "business_id": body.business_id, "keyword": word,
            })
            if res is None:
                return JSONResponse(
                    {"error": "Could not save — is the sms-routing migration applied?"}, 502)
    logger.info(f"[ROUTE] keyword {word} claimed by biz {body.business_id[:8]}")
    return {"ok": True, "keyword": word}


# ─── Broadcast (per-practitioner scoped list — the safety mechanism) ──

class BroadcastBody(BaseModel):
    business_id: str
    message: str
    # One group's members (a church's groups); everyone on the list when empty.
    group_id: Optional[str] = None
    # A church's roll: everyone (the default), members, guests or leaders
    # (AUDIENCES). Anything but everyone is refused off a church.
    audience: Optional[str] = None
    # Later: an ISO time with its offset. Saved as a chief_scheduled_actions
    # row of type ANNOUNCEMENT, which chief_scheduler sends when it's due.
    send_at: Optional[str] = None


# Not a Chief verb: only POST /sms/broadcast with send_at writes these rows
# (Chief's schedule_action takes ACTION_HANDLERS verbs only, and Chief has
# no broadcast verb, test_chief_sms_actions.test_no_broadcast_verb_exists).
ANNOUNCEMENT = "sms_announcement"
MAX_AHEAD_DAYS = 60
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
WEEKLY_TEXT = "weekly_text"          # the church duty that sends announcements (church_duties)


def _is_church(biz: Dict[str, Any]) -> bool:
    import church_follow_up as cfu
    return cfu.is_church(biz)


def _church(business_id: str) -> bool:
    """Whether this business is a church. A read that fails is a 503:
    never a guess either way."""
    import sb_clients
    if not _UUID.match(str(business_id or "")):
        return False
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{business_id}&select=id,type&limit=1")
    if not isinstance(rows, list):
        raise HTTPException(503, "Couldn't check who can send announcements just now. Try again in a minute.")
    return bool(rows) and _is_church(rows[0])


def _may_announce(business_id: str, user: AuthedUser) -> str:
    """Who sends announcements, sees who one would reach and keeps the ones
    waiting: the owner or an admin. In a church, also an office login that
    does the weekly text (church_duties: the Office & Leadership lane's by
    default, or whoever it was given to). Any other business keeps its admin
    gate exactly. A duty that can't be read is a 503, never a yes."""
    import business_access
    biz = str(business_id)
    try:
        return business_access.assert_access(biz, user, "admin")
    except HTTPException as below_admin:
        if below_admin.status_code != 404 or not _church(biz):
            raise
    # A church's Manager seat (below that it's the same 404 as before), and
    # only while it does the weekly text.
    role = business_access.assert_access(biz, user, "manager")
    from church_duties import require
    require(biz, user, WEEKLY_TEXT)
    return role


# ─── Who gets it: a church's roll (church_roll.STATUS) ────────────────
# Kevin, 2026-12-09: "create a way for mass group messages can be sent to
# just members, guest, etc... buy a toggle this was for text blast." A
# church's announcement goes to Everyone, its Members, Guests or Leaders, by
# the roll's own words for contacts.status (active = member, lead = guest,
# vip = leader). Members includes leaders. Inactive people (inactive,
# churned) never get one, Everyone included. With a group, only that
# group's people of that kind. Still only the numbers that said yes. Any
# other business keeps today's list, and can't pick one.
AUDIENCES: Dict[str, Optional[Tuple[str, ...]]] = {
    "everyone": None, "members": ("active", "vip"), "guests": ("lead",), "leaders": ("vip",)}
INACTIVE = ("inactive", "churned")
NOT_A_CHURCH = "Only a church sends an announcement to its members, guests or leaders."
NO_AUDIENCE = "That isn't one of Everyone, Members, Guests or Leaders."


def clean_audience(raw: Any) -> Optional[str]:
    """'everyone' when empty, one of AUDIENCES, None for anything else."""
    a = str(raw or "").strip().lower() or "everyone"
    return a if a in AUDIENCES else None


def in_audience(contact: Dict[str, Any], audience: str) -> bool:
    """Whether a church's announcement to `audience` goes to this person
    (before who said yes): never someone inactive."""
    status = str(contact.get("status") or "").strip().lower()
    if status in INACTIVE:
        return False
    want = AUDIENCES.get(audience)
    return want is None or status in want


async def _church_of(client: httpx.AsyncClient, business_id: str) -> Optional[bool]:
    """Whether the business is a church, None when that couldn't be read
    (then nothing is counted or sent: never a guess)."""
    rows = await _sb_get(client, f"/businesses?id=eq.{business_id}&select=id,type&limit=1")
    if not isinstance(rows, list):
        return None
    return bool(rows) and _is_church(rows[0])


async def _audience_filter(client: httpx.AsyncClient, business_id: str,
                           audience: str) -> Tuple[Optional[str], Optional[Tuple[int, str]]]:
    """(what _bulletin_list filters by, or None for a business that isn't a
    church; (status, why) when nothing should go)."""
    church = await _church_of(client, business_id)
    if church is None:
        return None, (503, "Couldn't check who gets it just now. Try again in a minute.")
    if not church:
        return None, ((400, NOT_A_CHURCH) if audience != "everyone" else None)
    return audience, None


async def _read_every(client: httpx.AsyncClient, path: str, key: str = "id") -> Optional[List[Dict[str, Any]]]:
    """Every row `path` matches, page by page in `key` order (`key` unique
    within the filter, in the select; the path carries no limit or order).
    PostgREST hands back at most 1,000 rows whatever `limit` asks for, so a
    single read of a big church's list quietly stopped short: the whole-church
    announcement asked for 500 and texted those, in no set order, and nobody
    else. None when any page fails, so the caller sends nothing rather than
    texting part of the list."""
    from sb_clients import PAGE_ROWS
    rows: List[Dict[str, Any]] = []
    after: Optional[str] = None
    while True:
        cursor = f"&{key}=gt.{after}" if after is not None else ""
        page = await _sb_get(client, f"{path}&order={key}.asc&limit={PAGE_ROWS}{cursor}")
        if not isinstance(page, list):
            return None
        rows.extend(page)
        if len(page) < PAGE_ROWS:
            return rows
        after = page[-1].get(key)
        if after is None or len(rows) >= _EVERY_CEILING:
            return None


_EVERY_CEILING = 100_000


async def _group_ids(client: httpx.AsyncClient, business_id: str, group_id: str) -> Optional[set]:
    """The contacts in one of this business's active groups; None when the
    group isn't this business's (or couldn't be read)."""
    if not _UUID.match(str(group_id or "")):
        return None
    g = await _sb_get(client, f"/groups?id=eq.{group_id}&business_id=eq.{business_id}&active=eq.true&select=id&limit=1")
    if not g:
        return None
    rows = await _read_every(client, f"/group_members?business_id=eq.{business_id}&group_id=eq.{group_id}"
                                     f"&select=contact_id", key="contact_id")
    if rows is None:
        return None
    return {str(r["contact_id"]) for r in rows}


async def _bulletin_list(client: httpx.AsyncClient, business_id: str, group_id: Optional[str] = None, *,
                         audience: Optional[str] = None):
    """(everyone on this business's list with a number, or everyone in one
    of its groups with a number; the numbers that said yes to its texts).
    The second is None when that couldn't be checked
    (sms_alerts.said_yes_to_texts) or the group isn't this business's.
    `audience` (a church's, from _audience_filter): only that kind of person
    and never anyone inactive (in_audience); None keeps everyone."""
    import sms_alerts
    if group_id:
        ids = await _group_ids(client, business_id, group_id)
        if ids is None:
            return [], None
        contacts: List[Dict[str, Any]] = []
        members = sorted(ids)
        for k in range(0, len(members), 100):
            chunk = ",".join(members[k:k + 100])
            got = await _sb_get(client, f"/contacts?business_id=eq.{business_id}&id=in.({chunk})"
                                        f"&phone=not.is.null&select=id,name,phone,status&limit=100")
            if got is None:
                return [], None
            contacts += got
    else:
        # Everyone, not the first 500 (it read `limit=500` with no order, so
        # a church past about 500 numbers texted an arbitrary 500 of them).
        contacts = await _read_every(
            client, f"/contacts?business_id=eq.{business_id}&phone=not.is.null{NOT_MERGED}&select=id,name,phone,status")
        if contacts is None:
            return [], None
    if audience is not None:
        contacts = [c for c in contacts if in_audience(c, audience)]
    yes = await sms_alerts.said_yes_to_texts(
        client, business_id, [c.get("phone") for c in contacts])
    return contacts, yes


@router.get("/sms/broadcast/reach")
async def broadcast_reach(business_id: str, group_id: Optional[str] = None, audience: Optional[str] = None,
                          user: AuthedUser = Depends(require_user)):
    """Who the bulletin would reach right now, before anything is written:
    how many numbers are on the list (or in the group, of the church's
    audience) and how many of them said yes."""
    _may_announce(str(business_id), user)
    who = clean_audience(audience)
    if who is None:
        return JSONResponse({"error": NO_AUDIENCE}, 400)
    async with httpx.AsyncClient() as client:
        filt, stop = await _audience_filter(client, business_id, who)
        if stop:
            return JSONResponse({"error": stop[1]}, stop[0])
        contacts, yes = await _bulletin_list(client, business_id, group_id, audience=filt)
        plan_rows = await _sb_get(client, f"/businesses?id=eq.{business_id}&select=comp_tier,subscription_plan&limit=1")
    if yes is None:
        return JSONResponse({"error": "Couldn't check who has said yes to your texts. Try again in a minute."}, 503)
    phones = {normalize_phone(c.get("phone")) for c in contacts} - {""}
    # What this send does to the church's texts this month (church_texts.py),
    # so the composer can say so. Shown, never enforced; None off a church plan.
    texts = None
    try:
        import church_texts
        plan = church_texts.church_plan_of(plan_rows[0]) if isinstance(plan_rows, list) and plan_rows else None
        texts = await asyncio.to_thread(church_texts.summary, str(business_id), plan)
    except Exception:  # noqa: BLE001
        texts = None
    return {"with_phone": len(phones), "said_yes": len(phones & yes), "texts": texts,
            "audience": who, "church": filt is not None}


@router.get("/sms/groups")
async def announcement_groups(business_id: str, user: AuthedUser = Depends(require_user)):
    """A church's active groups, each with how many members have a number
    and how many of those said yes: who an announcement to one group would
    reach. An empty list for a business without groups."""
    import sms_alerts
    _may_announce(str(business_id), user)
    async with httpx.AsyncClient() as client:
        groups = await _sb_get(client, f"/groups?business_id=eq.{business_id}&active=eq.true"
                                       f"&select=id,name&order=name.asc&limit=100")
        if groups is None:
            return JSONResponse({"error": "Couldn't read your groups. Try again in a minute."}, 503)
        if not groups:
            return {"groups": []}
        # One group at a time, every member (a single read stopped at 1,000
        # rows across all groups, and a failed read counted as nobody).
        members: List[Dict[str, Any]] = []
        for g in groups:
            rows = await _read_every(client, f"/group_members?business_id=eq.{business_id}&group_id=eq.{g['id']}"
                                             f"&select=group_id,contact_id", key="contact_id")
            if rows is None:
                return JSONResponse({"error": "Couldn't read your groups. Try again in a minute."}, 503)
            members += rows
        ids = sorted({str(m["contact_id"]) for m in members})
        phone_of: Dict[str, str] = {}
        for k in range(0, len(ids), 100):
            got = await _sb_get(client, f"/contacts?business_id=eq.{business_id}&id=in.({','.join(ids[k:k + 100])})"
                                        f"&phone=not.is.null&select=id,phone,status&limit=100")
            if got is None:
                return JSONResponse({"error": "Couldn't read your groups. Try again in a minute."}, 503)
            for c in got:
                p = normalize_phone(c.get("phone"))
                if p and in_audience(c, "everyone"):          # never someone inactive (AUDIENCES)
                    phone_of[str(c["id"])] = p
        yes = await sms_alerts.said_yes_to_texts(client, business_id, list(set(phone_of.values())))
    if yes is None:
        return JSONResponse({"error": "Couldn't check who has said yes to your texts. Try again in a minute."}, 503)
    out = []
    for g in groups:
        phones = {phone_of[str(m["contact_id"])] for m in members
                  if str(m["group_id"]) == str(g["id"]) and str(m["contact_id"]) in phone_of}
        out.append({"id": g["id"], "name": g.get("name") or "", "with_phone": len(phones),
                    "said_yes": len(phones & yes)})
    return {"groups": out}


@router.post("/sms/broadcast")
async def broadcast(body: BroadcastBody, user: AuthedUser = Depends(require_user)):
    """Send to everyone on THIS practitioner's list who said yes to its
    texts (sms_alerts.said_yes_to_texts). Scoping by business_id is what
    makes cross-contamination structurally impossible; a number that
    never said yes, or texted STOP, is skipped, and a number shared by
    two contacts gets one text."""
    # THE ONE THIS MATTERS MOST FOR. The docstring says scoping by
    # business_id is "what makes cross-contamination structurally
    # impossible" — but the business_id was the CALLER'S to choose. Any
    # signed-in account could text up to 500 of another practitioner's
    # contacts, from the shared platform number, under that
    # practitioner's brand name, billed to the platform and charged
    # against their 10DLC standing. The scoping was real; the
    # authorisation for it was missing. Admin, because this is bulk
    # outbound to the whole list; in a church, also whoever does the weekly
    # text (_may_announce).
    _may_announce(str(body.business_id), user)
    # No card on file yet (no_card_trial.py): refuse once, up front, rather
    # than fail at sender_for once per contact.
    import billing_limits
    billing_limits.require_card(str(body.business_id), "texts")
    msg = (body.message or "").strip()
    if not msg:
        return JSONResponse({"error": "Message body required"}, 400)
    if len(msg) > 1200:
        return JSONResponse({"error": "Keep broadcasts under 1200 characters."}, 400)
    group_id = (body.group_id or "").strip() or None
    who = clean_audience(body.audience)
    if who is None:
        return JSONResponse({"error": NO_AUDIENCE}, 400)

    if body.send_at:
        try:
            when = datetime.fromisoformat(str(body.send_at).replace("Z", "+00:00"))
        except ValueError:
            return JSONResponse({"error": "That time isn't one we can read."}, 400)
        if when.tzinfo is None:
            return JSONResponse({"error": "Send the time with its time zone."}, 400)
        now = datetime.now(timezone.utc)
        if when <= now + timedelta(minutes=1):
            return JSONResponse({"error": "Pick a time at least a few minutes from now, or send it now."}, 400)
        if when > now + timedelta(days=MAX_AHEAD_DAYS):
            return JSONResponse({"error": f"Pick a time in the next {MAX_AHEAD_DAYS} days."}, 400)
        async with httpx.AsyncClient() as client:
            if group_id and await _group_ids(client, body.business_id, group_id) is None:
                return JSONResponse({"error": "That group isn't one of yours."}, 404)
            if who != "everyone":
                # A church's audience, checked now; who's in it is read when it goes (announce).
                _filt, stop = await _audience_filter(client, body.business_id, who)
                if stop:
                    return JSONResponse({"error": stop[1]}, stop[0])
            row = await _sb_post(client, "/chief_scheduled_actions", {
                "business_id": str(body.business_id),
                "label": f"Announcement: {msg[:60]}",
                "action": {"type": ANNOUNCEMENT, "message": msg, "group_id": group_id,
                           **({"audience": who} if who != "everyone" else {}),
                           "scheduled_by": str(user.id)},
                "run_at": when.astimezone(timezone.utc).isoformat(),
            })
        if not isinstance(row, list) or not row:
            return JSONResponse({"error": "Couldn't save the announcement for later. Try again in a minute."}, 503)
        return {"ok": True, "scheduled": True, "id": row[0].get("id"), "run_at": row[0].get("run_at")}

    out = await announce(str(body.business_id), msg, group_id, who)
    if out.get("error"):
        return JSONResponse({"error": out["error"]}, out.get("status", 503))
    return out


async def announce(business_id: str, message: str, group_id: Optional[str] = None,
                   audience: Optional[str] = "everyone") -> Dict[str, Any]:
    """Text everyone on the list (or in one group, of a church's audience)
    who said yes. The send behind POST /sms/broadcast and a scheduled
    announcement alike; the caller has checked who may send. {"error",
    "status"} when nothing went."""
    msg = (message or "").strip()
    who = clean_audience(audience)
    if who is None:
        return {"error": NO_AUDIENCE + " Nothing was sent.", "status": 400}
    async with httpx.AsyncClient() as client:
        filt, stop = await _audience_filter(client, business_id, who)
        if stop:
            return {"error": stop[1] + (" Nothing was sent." if stop[0] == 400 else ""), "status": stop[0]}
        # Only the people who said yes (Kevin, 2026-10-28). It used to text
        # every number on the list and skip only STOP.
        contacts, yes = await _bulletin_list(client, business_id, group_id, audience=filt)
        if yes is None:
            if group_id and await _group_ids(client, business_id, group_id) is None:
                return {"error": "That group isn't one of yours, so nothing was sent.", "status": 404}
            return {"error": "Couldn't check who has said yes to your texts, so nothing was sent. "
                             "Try again in a minute.", "status": 503}

        # Sender identity. A broadcast goes to people who may not have
        # texted in for months, from a number shared with every other
        # business on the platform — it is the single most likely outbound
        # to be read as spam. So it leads with the business name, the same
        # way send_sms_core does for one-to-one sends.
        #
        # Composed ONCE outside the loop: the body is identical for every
        # recipient, and the opt-out tail is unconditional here rather than
        # first-contact-only. A broadcast is bulk unsolicited-feeling
        # traffic; every one of them carries the way out.
        biz_name = await _biz_name(client, business_id)
        from sms_service import compose_outbound_body
        msg = compose_outbound_body(biz_name, msg, include_optout=True)
        went = await _text_each(client, business_id, contacts, yes, msg)
        counts = {k: went[k] for k in ("sent", "skipped", "failed", "not_yes")}

        await _log_event(client, business_id, None, "sms_broadcast", {
            "preview": msg[:200], **counts, "group_id": group_id, "audience": who,
        })
    logger.info(f"[ROUTE] broadcast biz {business_id[:8]}: sent={counts['sent']} skipped={counts['skipped']} "
                f"failed={counts['failed']} not_yes={counts['not_yes']}")
    await _after_texts(business_id, counts["sent"])
    return {"ok": True, **counts, "total_contacts": len(contacts), "audience": who}


async def _text_each(client: httpx.AsyncClient, business_id: str, contacts: List[Dict[str, Any]],
                     yes: set, msg: str) -> Dict[str, Any]:
    """The send to many: one text a number (a number two people share gets
    one), only a number that said yes (`yes`, sms_alerts.said_yes_to_texts),
    STOP checked again right before each, gently paced. `msg` is the whole
    body as it leaves. The counts, and the numbers it went to and didn't."""
    sent, skipped, failed, not_yes = 0, 0, 0, 0
    texted: set = set()
    sent_to: set = set()
    failed_to: set = set()
    for c in contacts:
        phone = normalize_phone(c.get("phone"))
        if not phone or phone in texted:
            skipped += 1
            continue
        if phone not in yes:
            not_yes += 1
            continue
        texted.add(phone)
        if await is_opted_out(client, phone, business_id):
            skipped += 1
            continue
        try:
            sid = await _send_platform_sms(
                phone, msg, business_id=business_id, client=client)
            await _store_sms(
                client, business_id=business_id, contact_id=c.get("id"),
                phone_number=phone, message=msg, direction="outbound",
                telnyx_id=sid, status="sent", sent_by="practitioner",
            )
            sent += 1
            sent_to.add(phone)
        except Exception as e:
            failed += 1
            failed_to.add(phone)
            logger.warning(f"[ROUTE] broadcast send failed to {phone}: {e}")
        await asyncio.sleep(0.25)   # gentle pacing — carrier-friendly
    return {"sent": sent, "skipped": skipped, "failed": failed, "not_yes": not_yes,
            "sent_to": sent_to, "failed_to": failed_to}


async def _after_texts(business_id: str, sent: int) -> None:
    """A big send is what crosses a church plan's 80% or 100%: say so now
    rather than at tomorrow's check (church_texts.py). After the send, never
    before it: the count never holds a text back."""
    if not sent:
        return
    try:
        import church_texts
        await asyncio.to_thread(church_texts.check_allowance, business_id)
    except Exception:  # noqa: BLE001
        logger.info("[ROUTE] text allowance check didn't run", exc_info=True)


async def text_people(business_id: str, contacts: List[Dict[str, Any]], message: str, *,
                      event: str) -> Dict[str, Any]:
    """Text these people of this business's (each {id, name, phone}) the
    way an announcement goes: only a number that said yes
    (sms_alerts.said_yes_to_texts), one text a number, STOP always winning,
    the church's name first and the way out last (compose_outbound_body),
    counted on the church's texts like any other. For a list someone else
    drew: the leaders note's "Text it too" (church_leaders_note), the
    leaders room. Logged as `event`, never as an announcement (My week reads
    those for the weekly text, church_work_checks.texts). The caller has
    checked who may send, the card and the hour. {"error", "status"} when
    nothing could go."""
    import sms_alerts
    msg = (message or "").strip()
    if not msg:
        return {"error": "The text was empty, so nothing was sent.", "status": 400}
    async with httpx.AsyncClient() as client:
        yes = await sms_alerts.said_yes_to_texts(client, business_id, [c.get("phone") for c in contacts])
        if yes is None:
            return {"error": "Couldn't check who has said yes to your texts, so no text was sent. "
                             "Try again in a minute.", "status": 503}
        from sms_service import compose_outbound_body
        body = compose_outbound_body(await _biz_name(client, business_id), msg, include_optout=True)
        went = await _text_each(client, business_id, contacts, yes, body)
        counts = {k: went[k] for k in ("sent", "skipped", "failed", "not_yes")}
        await _log_event(client, business_id, None, event, {"preview": body[:200], **counts})
    logger.info(f"[ROUTE] {event} biz {business_id[:8]}: sent={counts['sent']} skipped={counts['skipped']} "
                f"failed={counts['failed']} not_yes={counts['not_yes']}")
    await _after_texts(business_id, counts["sent"])
    return {"ok": True, **counts, "body": body, "sent_to": went["sent_to"], "failed_to": went["failed_to"]}


async def said_yes_count(business_id: str, since: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """How many numbers on this business's list get its texts now: the
    whole-list announcement's reach (broadcast_reach's said_yes, the same
    rule). With `since` (an ISO time), `new` is how many of those first said
    yes then or later: none of their yeses is older. `new` is None when that
    part couldn't be read; the whole is None when the count couldn't be."""
    import sms_alerts
    async with httpx.AsyncClient() as client:
        contacts, yes = await _bulletin_list(client, business_id)
        if yes is None:
            return None
        now = ({normalize_phone(c.get("phone")) for c in contacts} - {""}) & yes
        new: Optional[int] = None
        if since:
            before = (await sms_alerts.said_yes_to_texts(client, business_id, sorted(now), before=since)
                      if now else set())
            new = None if before is None else len(now - before)
    return {"said_yes": len(now), "new": new}


async def run_scheduled_announcement(biz: Dict[str, Any], action: Dict[str, Any]):
    """chief_scheduler's runner for an announcement someone scheduled from
    Text. At send time it checks again what sending now checks: the person
    who scheduled it can still send announcements (the owner or an admin,
    or in a church a Manager who still does the weekly text), a card is on
    file, and who said yes is read fresh (announce). (ok, what happened)."""
    biz_id = str(biz.get("id") or "")
    who = str(action.get("scheduled_by") or "")
    import business_access
    try:
        role = business_access._resolve_role(biz_id, who) if who else None
    except Exception:
        return False, "Couldn't check who scheduled this announcement, so it wasn't sent."
    if not role or business_access._rank(role) < business_access._rank("admin"):
        still = False
        if role == "manager" and _is_church(biz):
            from church_duties import holds
            try:
                still = holds(biz_id, AuthedUser(id=who, email=None, role="authenticated"), WEEKLY_TEXT)
            except Exception:
                return False, "Couldn't check who scheduled this announcement, so it wasn't sent."
        if not still:
            return False, "The person who scheduled this announcement can't send announcements now, so it wasn't sent."
    import billing_limits
    try:
        billing_limits.require_card(biz_id, "texts")
    except Exception as e:
        return False, f"Not sent: {getattr(e, 'detail', None) or 'add a card to send texts'}"
    message = str(action.get("message") or "").strip()
    if not message:
        return False, "The announcement was empty, so nothing was sent."
    out = await announce(biz_id, message, action.get("group_id") or None, action.get("audience") or "everyone")
    if out.get("error"):
        return False, out["error"]
    parts = [f"{out['sent']} sent"]
    if out.get("not_yes"):
        parts.append(f"{out['not_yes']} haven't said yes")
    if out.get("failed"):
        parts.append(f"{out['failed']} didn't go through")
    return out["sent"] > 0 or not out.get("failed"), "Announcement sent: " + " · ".join(parts)


@router.get("/sms/scheduled")
async def scheduled_announcements(business_id: str, user: AuthedUser = Depends(require_user)):
    """The announcements waiting to go out, soonest first."""
    _may_announce(str(business_id), user)
    async with httpx.AsyncClient() as client:
        rows = await _sb_get(client, f"/chief_scheduled_actions?business_id=eq.{business_id}"
                                     f"&status=eq.queued&action->>type=eq.{ANNOUNCEMENT}"
                                     f"&select=id,run_at,action&order=run_at.asc&limit=50")
        if rows is None:
            return JSONResponse({"error": "Couldn't read what's scheduled. Try again in a minute."}, 503)
        gids = sorted({str((r.get("action") or {}).get("group_id")) for r in rows
                       if (r.get("action") or {}).get("group_id")})
        names: Dict[str, str] = {}
        if gids:
            got = await _sb_get(client, f"/groups?business_id=eq.{business_id}&id=in.({','.join(gids)})"
                                        f"&select=id,name&limit=100") or []
            names = {str(g["id"]): g.get("name") or "" for g in got}
    out = []
    for r in rows:
        a = r.get("action") or {}
        gid = str(a.get("group_id") or "")
        out.append({"id": r["id"], "run_at": r.get("run_at"), "message": a.get("message") or "",
                    "group_id": gid or None, "group_name": names.get(gid) if gid else None,
                    "audience": clean_audience(a.get("audience")) or "everyone"})
    return {"scheduled": out}


@router.delete("/sms/scheduled/{schedule_id}")
async def cancel_announcement(schedule_id: str, business_id: str, user: AuthedUser = Depends(require_user)):
    """Cancel an announcement that hasn't gone out. Only this business's,
    only announcements, only while queued."""
    _may_announce(str(business_id), user)
    if not _UUID.match(str(schedule_id or "")):
        return JSONResponse({"error": "That isn't one of your announcements."}, 404)
    async with httpx.AsyncClient() as client:
        rows = await _sb_get(client, f"/chief_scheduled_actions?id=eq.{schedule_id}&business_id=eq.{business_id}"
                                     f"&status=eq.queued&action->>type=eq.{ANNOUNCEMENT}&select=id&limit=1")
        if rows is None:
            return JSONResponse({"error": "Couldn't cancel it right now. Try again in a minute."}, 503)
        if not rows:
            return JSONResponse({"error": "That announcement has already gone out or been cancelled."}, 404)
        await _sb_patch(client, f"/chief_scheduled_actions?id=eq.{schedule_id}&business_id=eq.{business_id}"
                                f"&status=eq.queued", {"status": "cancelled"})
    return {"ok": True}
