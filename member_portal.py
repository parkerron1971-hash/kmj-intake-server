"""
member_portal.py — a church member's own page, at <church site>/my.

WHAT IT IS (Kevin, 2026-09-29: "passwordless, permanent address, long
device session"). A member signs in with a 6-digit code sent to the email
the church already has for them — no password, no account in the
practitioner's user pool — and sees their own giving and their year-end
statement. Nothing else about anyone else, except the member directory
(member_directory.py, 2026-10-27): off until the church turns it on, and
only the adult members who said yes, showing only what each one chose.

WHO CAN SIGN IN. Only an email the church has on a contact. Asking for a
code NEVER says whether an address is on the list — the same page comes
back either way, and only a known address is mailed. One person per
email: an address on more than one record is never mailed a code.

THE CODE. 6 digits from `secrets`, stored only as an HMAC under a key
derived for this business (customer_token.derive_key, purpose
"member-code"), 10 minutes, 5 tries, single use; a new code retires every
earlier one. At most MAX_FAILED_PER_DAY wrong codes per address per day,
across all its codes. Asking is limited per network and, per address, to
one a minute and a dozen a day (rate_limit.allow_strict — fail closed).
NOTHING SAYS WHO IS ON THE LIST (review, 2026-09-29): the code page is the
same for any address, the lookup, stored code and email all run after the
reply is sent (so timing is the same too), and every failed verify shows
one message.

THE SESSION. A __Host- cookie on the church's own address (Secure, no
Domain, Path=/, httponly, SameSite=Lax), 180 days: {biz, em, cid, iat,
exp}. Signed with a second derived key (purpose "member-session"), so a
session for one church can never open another's. Re-checked on every
request against the contact rows: change or remove the email on the
person's record and it stops working within 30 s (member_cache keeps the
rows that long, 2026-11-18). The owner can also sign everyone out
(settings.member_portal.epoch), and switching the page back on does the
same: within a minute on every server copy (the church's settings are kept
a minute), at once on the copy that saved it.

SHARED EMAILS (Kevin, 2026-09-29: "1 person per email is right"). An
address on more than MAX_HOUSEHOLD (= 1) record never signs in, and the
page tells them to ask the church office for their own. The chooser and
/my/person remain for a session minted before this rule (it re-checks,
and with one person per email it can only ever pick that one person).

WHERE IT RUNS. GET /my and /my/statement are served from
public_site.subdomain_catch_all (the church's host decides the church);
the POST routes below are registered at the root like /learn/*/mark and
refuse the API host. Every POST also refuses a cross-site Origin.

GATE. A nonprofit-family business (the portal's first page is giving)
whose owner switched it on (settings.member_portal.enabled), on a vertical
allowed a client surface at all. Everyone else gets a plain "not
available" page with a 404 status.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html as _html
import json
import logging
import os
import re
import secrets
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

import sb_clients
from auth_supabase import AuthedUser, require_user
from member_stopwatch import timed as _timed

logger = logging.getLogger("member_portal")

router = APIRouter(tags=["member-portal"])

CODE_TTL_SECONDS = 10 * 60
MAX_CODE_ATTEMPTS = 5
# Wrong codes allowed per church + address per day, across every code
# asked for. Without it the budget was 5 codes × 5 tries every hour.
MAX_FAILED_PER_DAY = 15
# ONE PERSON PER EMAIL (Kevin, 2026-09-29). An email on more than one
# record signs nobody in: whoever reads a shared inbox (a couple's, the
# church office's, a placeholder) must never see another person's giving.
# Each person needs their own address on their own record.
MAX_HOUSEHOLD = 1
SESSION_TTL_SECONDS = 180 * 24 * 60 * 60
# __Host-: Secure, no Domain, Path=/ — so another church's subdomain can
# never plant a cookie this page would read.
SESSION_COOKIE = "__Host-sol_member"
COOKIE_PATH = "/"
SESSION_VERSION = 1

GENERIC_CODE_ERROR = ("That code didn't work. It may be mistyped, expired or already used — "
                      "check it, or send a new one below.")

_SECURE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    # same-origin, not no-referrer: under no-referrer a browser sends a
    # same-origin form post with Origin: null, which _same_origin refuses,
    # so "Send my code" answered {"detail":"Not allowed"} (Kevin,
    # 2026-10-15). Other sites still get no referrer at all.
    "Referrer-Policy": "same-origin",
}

UUID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")


# ─── Pure helpers (unit-tested) ──────────────────────────────────────


def norm_email(value: Any) -> str:
    return str(value or "").strip().lower()


def valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.match(value or "")) and len(value) <= 254


_PHONE_RE = re.compile(r"^\+\d{8,15}$")


def norm_ident(value: Any) -> str:
    """What a member signs in with: an email (lower-cased) or a mobile
    number (E.164, "+15550102030"). "" when it is neither."""
    raw = str(value or "").strip()
    if "@" in raw:
        return norm_email(raw)
    import sms_service
    # Spaces, dots, dashes and brackets out first: the shared normaliser
    # passes anything starting with "+" through as typed.
    phone = sms_service.normalize_phone(re.sub(r"[^\d+]", "", raw))
    return phone if _PHONE_RE.match(phone or "") else ""


def is_phone(ident: str) -> bool:
    return str(ident or "").startswith("+")


def valid_ident(value: str) -> bool:
    return valid_email(value) or bool(_PHONE_RE.match(value or ""))


def show_ident(ident: str) -> str:
    """How to show it back: a US/Canada number as (555) 010-2030."""
    if is_phone(ident) and len(ident) == 12 and ident.startswith("+1"):
        d = ident[2:]
        return f"({d[:3]}) {d[3:6]}-{d[6:]}"
    return ident


def _last10(phone: Any) -> str:
    """The number itself, however it was typed: digits only, an extension
    ("x2", "ext. 12") dropped, the last ten kept."""
    raw = re.split(r"(?i)\s*(?:x|ext)", str(phone or ""), maxsplit=1)[0]
    return re.sub(r"\D", "", raw)[-10:]


def portal_settings(settings: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    raw = (settings or {}).get("member_portal") or {}
    return raw if isinstance(raw, dict) else {}


def portal_eligible(biz: Dict[str, Any]) -> bool:
    """A church (or nonprofit) that COULD switch the page on."""
    import vertical_family
    import vertical_scope
    t = biz.get("type")
    return vertical_family.is_nonprofit_like(t) and vertical_scope.client_surface_allowed(t)


def portal_active(biz: Dict[str, Any]) -> bool:
    """The ONE activation rubric: page, POSTs and the owner panel."""
    return portal_eligible(biz) and bool(portal_settings(biz.get("settings")).get("enabled"))


def sign_in_open(biz: Dict[str, Any]) -> bool:
    """The owner's sign-in switch (Settings → Member page; Kevin 10/04: "a
    turn on and off switch for member sign in"). On unless the owner paused
    it. While paused no code is sent and no code is accepted; anyone already
    signed in stays in ("sign everyone out" is the separate control)."""
    return portal_settings(biz.get("settings")).get("sign_in") is not False


def codes_can_go_out() -> bool:
    """A member signs in with a code sent by email (Resend) or text
    (Twilio): False while neither is set up."""
    if (os.environ.get("RESEND_API_KEY") or "").strip():
        return True
    try:
        import sms_service
        return bool(sms_service._twilio_configured())
    except Exception:
        return False


def _previewing(request: Request, biz: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The owner's live preview claims on this church, or None
    (member_portal_preview.py)."""
    import member_portal_preview as pv
    if not portal_eligible(biz):
        return None
    return pv.read_session(request.cookies.get(pv.PREVIEW_COOKIE) or "", biz["id"], epoch=_epoch(biz))


def _key(purpose: str, business_id: str) -> bytes:
    from customer_token import derive_key
    return derive_key(purpose, str(business_id))


def code_hash(business_id: str, email: str, code: str) -> str:
    return hmac.new(_key("member-code", business_id),
                    f"{norm_ident(email)}|{code}".encode("utf-8"),
                    hashlib.sha256).hexdigest()


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def mint_session(business_id: str, email: str, contact_id: str = "",
                 now: Optional[int] = None) -> str:
    now = int(now if now is not None else time.time())
    payload = _b64(json.dumps({
        "biz": str(business_id), "em": norm_ident(email), "cid": str(contact_id or ""),
        "iat": now, "exp": now + SESSION_TTL_SECONDS, "v": SESSION_VERSION,
    }, separators=(",", ":")).encode("utf-8"))
    sig = _b64(hmac.new(_key("member-session", business_id),
                        payload.encode("ascii"), hashlib.sha256).digest())
    return f"{payload}.{sig}"


def read_session(value: str, business_id: str, now: Optional[int] = None,
                 epoch: int = 0) -> Optional[Dict[str, Any]]:
    """Claims for THIS business, or None. Never raises. A session issued
    before the church's epoch (it signed everyone out, or switched the
    page back on) is over."""
    try:
        payload, sig = (value or "").split(".", 1)
        want = _b64(hmac.new(_key("member-session", business_id),
                             payload.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(want, sig):
            return None
        claims = json.loads(_unb64(payload))
        if claims.get("v") != SESSION_VERSION or str(claims.get("biz")) != str(business_id):
            return None
        if int(claims.get("exp") or 0) <= int(now if now is not None else time.time()):
            return None
        if int(claims.get("iat") or 0) < int(epoch or 0):
            return None
        if not valid_ident(str(claims.get("em") or "")):
            return None
        return claims
    except Exception:
        return None


def first_name(name: str) -> str:
    return (str(name or "").strip().split() or [""])[0]


def money(amount: float) -> str:
    return f"${amount:,.2f}"


def _e(s: Any) -> str:
    return _html.escape(str(s if s is not None else ""), quote=True)


# ─── Data (service role; every read is scoped to one business) ──────


def contacts_for_email(business_id: str, email: str) -> Optional[List[Dict[str, Any]]]:
    """Everyone at this church with exactly this address (a household can
    share one), each with their photo record, their Look in the new look
    (member_lumen_look), where they are in the church's messages
    (member_lumen_watch), their saved posts (member_feed_more) and the
    birthday they gave for posting (member_posts, `bday`): read here
    so a page needs no read for them. An exact, case-insensitive match — wildcards escaped.
    None when the read FAILED: that is "try again", never "not on the
    list". Reads one past MAX_HOUSEHOLD so an over-shared address shows."""
    em = norm_email(email)
    if not valid_email(em):
        return []
    pattern = re.sub(r"([\\%_*])", r"\\\1", em)
    rows = sb_clients.sb_get_as_service(
        f"/contacts?business_id=eq.{quote(str(business_id), safe='')}"
        f"&email=ilike.{quote(pattern, safe='')}"
        f"&select=id,name,email,birthdate,photo:metadata->member_photo,look:metadata->member_look,watch:metadata->member_watch,"
        f"saved:metadata->member_saved,bday:metadata->member_birthdate"
        f"&order=created_at.asc&limit={MAX_HOUSEHOLD + 1}")
    if not isinstance(rows, list):
        return None
    return [r for r in rows if isinstance(r, dict) and norm_email(r.get("email")) == em]


def contacts_for_phone(business_id: str, phone: str) -> Optional[List[Dict[str, Any]]]:
    """Everyone at this church whose phone is this number, however the
    office typed it ("(555) 010-2030", "555.010.2030 x2"). The database
    narrows by the digits in order; the exact last-ten match is made here.
    None when the read failed."""
    digits = _last10(phone)
    if len(digits) < 10:
        return []
    rows = sb_clients.sb_get_as_service(
        f"/contacts?business_id=eq.{quote(str(business_id), safe='')}"
        f"&phone=like.{quote('*' + '*'.join(digits) + '*', safe='')}"
        f"&select=id,name,email,phone,birthdate,photo:metadata->member_photo,look:metadata->member_look,watch:metadata->member_watch,"
        f"saved:metadata->member_saved,bday:metadata->member_birthdate"
        f"&order=created_at.asc&limit=20")
    if not isinstance(rows, list):
        return None
    return [r for r in rows if isinstance(r, dict) and _last10(r.get("phone")) == digits]


def contacts_for_ident(business_id: str, ident: str) -> Optional[List[Dict[str, Any]]]:
    """The people an email or a mobile number belongs to at this church.
    A child under 13 is never one of them: kids come in through a parent's
    Kids space (member_spaces; Kevin, 2026-10-15), so a child's record gets
    no code and no session, and a parent who shares an address with their
    child can still sign in."""
    import member_spaces as msp
    ident = norm_ident(ident)
    rows = contacts_for_phone(business_id, ident) if is_phone(ident) else contacts_for_email(business_id, ident)
    return None if rows is None else [r for r in rows if not msp.is_child(r)]


def failures_today(business_id: str, email: str) -> Optional[int]:
    """Wrong codes for this address in the last day, across every code.
    None when the read failed (the caller refuses rather than guesses)."""
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    rows = sb_clients.sb_get_as_service(
        f"/member_login_codes?business_id=eq.{quote(str(business_id), safe='')}"
        f"&email=eq.{quote(norm_ident(email), safe='')}&created_at=gt.{quote(since, safe='')}"
        f"&select=attempts,succeeded&limit=200")
    if not isinstance(rows, list):
        return None
    return sum(max(0, int(r.get("attempts") or 0) - (1 if r.get("succeeded") else 0)) for r in rows)


def _latest_code(business_id: str, email: str) -> Optional[Dict[str, Any]]:
    rows = sb_clients.sb_get_as_service(
        f"/member_login_codes?business_id=eq.{quote(str(business_id), safe='')}"
        f"&email=eq.{quote(norm_ident(email), safe='')}&consumed_at=is.null"
        f"&select=id,code_hash,expires_at,attempts&order=created_at.desc&limit=1") or []
    return rows[0] if rows else None


def issue_code(business_id: str, email: str) -> str:
    code = new_code()
    expires = datetime.now(timezone.utc) + timedelta(seconds=CODE_TTL_SECONDS)
    # Old rows are not needed for anything: the latest unused code is the
    # only one that counts. A day of history is kept for support.
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        sb_clients.sb_delete_as_service(
            f"/member_login_codes?business_id=eq.{quote(str(business_id), safe='')}"
            f"&created_at=lt.{quote(cutoff, safe='')}")
    except Exception:
        pass
    # A new code retires every earlier one, so a code that was sent before
    # cannot come back to life (with fresh tries) once this one is used.
    sb_clients.sb_patch_as_service(
        f"/member_login_codes?business_id=eq.{quote(str(business_id), safe='')}"
        f"&email=eq.{quote(norm_ident(email), safe='')}&consumed_at=is.null",
        {"consumed_at": datetime.now(timezone.utc).isoformat()})
    saved = sb_clients.sb_post_as_service("/member_login_codes", {
        "business_id": str(business_id), "email": norm_ident(email),
        "code_hash": code_hash(business_id, email, code),
        "expires_at": expires.isoformat(),
    })
    # sb_clients answers None for a failed write; a code that was never
    # stored must not be mailed (it could never work).
    if not saved:
        raise RuntimeError("member code was not stored")
    return code


def check_code(business_id: str, email: str, code: str) -> str:
    """'ok', 'wrong', 'expired' or 'locked'. Each try is counted BEFORE the
    comparison, with a revision guard on the count, so parallel guesses
    cannot share one attempt. The page shows ONE message for every
    failure: a different word for "no code was ever sent" would tell a
    stranger who is on the church's list."""
    code = re.sub(r"\D", "", str(code or ""))
    failed = failures_today(business_id, email)
    if failed is None or failed >= MAX_FAILED_PER_DAY:
        if failed is not None:
            logger.warning("member sign-in: daily wrong-code cap reached for business %s", business_id)
        return "locked"
    row = _latest_code(business_id, email)
    if not row:
        return "expired"
    try:
        exp = datetime.fromisoformat(str(row.get("expires_at")).replace("Z", "+00:00"))
    except ValueError:
        return "expired"
    if exp <= datetime.now(timezone.utc):
        return "expired"
    tries = int(row.get("attempts") or 0)
    if tries >= MAX_CODE_ATTEMPTS:
        return "locked"
    counted = sb_clients.sb_patch_as_service(
        f"/member_login_codes?id=eq.{row['id']}&attempts=eq.{tries}&consumed_at=is.null",
        {"attempts": tries + 1})
    if not counted:
        return "wrong"
    if len(code) != 6 or not hmac.compare_digest(
            code_hash(business_id, email, code), str(row.get("code_hash") or "")):
        return "locked" if tries + 1 >= MAX_CODE_ATTEMPTS else "wrong"
    used = sb_clients.sb_patch_as_service(
        f"/member_login_codes?id=eq.{row['id']}&consumed_at=is.null",
        {"consumed_at": datetime.now(timezone.utc).isoformat(), "succeeded": True})
    return "ok" if used else "expired"


def gifts_for(business_id: str, contact_id: str, year: int) -> List[Dict[str, Any]]:
    """One person's gifts in one year, newest first. Raises (HTTP 503) on
    a failed read — a failed read must never render as $0."""
    import giving_records
    from giving_statements import _net_amount
    rows = giving_records.read_gifts(business_id, f"{year}-01-01", f"{year + 1}-01-01",
                                     contact_id)
    out = [{
        "date": str(r.get("paid_at") or "")[:10],
        "fund": (r.get("gift_fund") or r.get("category") or "").strip() or "General",
        "amount": _net_amount(r),
        "refunded": bool(r.get("refund_amount_cents")),
        "method": str(r.get("payment_method") or ""),
    } for r in rows]
    out.sort(key=lambda g: g["date"], reverse=True)
    return out


# ─── Host → church ───────────────────────────────────────────────────


def _site_row(q: str) -> Optional[Dict[str, Any]]:
    """The site and its church in one read (every member page, its icons and
    its service worker start here; two reads in a row were two waits), kept
    a minute per address (member_cache.py: about 140 ms a page on
    lovecityc.com before). Only a row that was found is kept: a failed read
    and "no such site" are read again next time."""
    import member_cache
    hit, row = member_cache.churches.get(q)
    if hit:
        return row
    sites = sb_clients.sb_get_as_service(
        f"/business_sites?{q}&order=updated_at.desc&limit=1"
        f"&select=slug,business_id,site_config,"
        f"business:businesses(id,name,type,settings,stripe_account_id,is_sample)")
    if not isinstance(sites, list) or not sites or not isinstance(sites[0], dict):
        return None
    row = sites[0]
    biz = row.get("business")
    if isinstance(biz, dict) and biz.get("id"):
        member_cache.churches.put(q, row, tag=str(biz["id"]))
    return row


@_timed("church")      # member_stopwatch: the Server-Timing header's "church"
def _church_for_request(request: Request) -> Optional[Dict[str, Any]]:
    """The church whose address this request arrived on, or None (the API
    host, an unknown host, a site taken offline)."""
    import public_site
    host = public_site.public_host(request)
    if public_site._is_api_host(host):
        return None
    slug = public_site.extract_slug_from_host(request)
    if slug:
        q = f"slug=eq.{quote(slug, safe='')}"
    else:
        domain = (host or "").split(":")[0].lower()
        if domain.startswith("www."):
            domain = domain[4:]
        if "." not in domain:
            return None
        q = f"site_config->>custom_domain=eq.{quote(domain, safe='')}"
    row = _site_row(q)
    if not row or (row.get("site_config") or {}).get("offline"):
        return None
    site = dict(row)
    biz = site.pop("business", None)
    if not isinstance(biz, dict) or not biz.get("id"):
        return None
    # A sample church (sample_church.py, BE-3) has no member app anyone can
    # reach: nothing in it is real, and no sign-in code is ever sent. Only
    # its owner's preview opens it (member_portal_preview.py): the one-time
    # link being opened, or the preview cookie it set.
    # The embedded row carries is_sample, so this costs no read.
    if biz.get("is_sample") is True:
        import member_portal_preview as pv
        opening = (request.url.path.rstrip("/") == "/my/preview"
                   and bool(request.query_params.get("t")))
        if not opening and not pv.read_session(
                request.cookies.get(pv.PREVIEW_COOKIE) or "", biz["id"], epoch=_epoch(biz)):
            return None
    return {"business": biz, "site": site}


def _same_origin(request: Request) -> bool:
    """A POST from another site is refused. Browsers send Origin on POST;
    a missing one (old clients, some privacy modes) falls back to Referer,
    and neither present is allowed — SameSite=Lax already keeps the
    session cookie off cross-site POSTs."""
    import public_site
    host = (public_site.public_host(request) or "").split(":")[0].lower()
    origin = request.headers.get("origin")
    if origin == "null":
        # A page still open from before the referrer fix posts with Origin:
        # null; the browser's own Sec-Fetch-Site (which a page can't set)
        # says whether it came from this very address. Another church's
        # address is "same-site", never "same-origin".
        return (request.headers.get("sec-fetch-site") or "").lower() == "same-origin"
    if origin is not None:
        return (urlparse(origin).hostname or "").lower() == host
    referer = request.headers.get("referer")
    if referer:
        return (urlparse(referer).hostname or "").lower() == host
    return True


def _epoch(biz: Dict[str, Any]) -> int:
    try:
        return int(portal_settings(biz.get("settings")).get("epoch") or 0)
    except (TypeError, ValueError):
        return 0


def _people_for(business_id: str, ident: str) -> Optional[List[Dict[str, Any]]]:
    """contacts_for_ident for a signed-in session, kept 30 s per church and
    address (member_cache.PEOPLE_SECONDS): a member tapping through tabs
    isn't read again on every tap. A removed member, or one whose email
    changed, keeps their session at most that long; a failed read (None) is
    never kept, so "try again" is never remembered."""
    import member_cache
    key = (str(business_id), norm_ident(ident))
    hit, people = member_cache.people.get(key)
    if hit:
        return people
    people = contacts_for_ident(business_id, ident)
    member_cache.people.put(key, people, tag=str(business_id))
    return people


@_timed("session")     # member_stopwatch: the Server-Timing header's "session"
def _session_for(request: Request, church: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The signed-in member, re-checked against today's records.
    {"unavailable": True} when the records could not be read — the page
    says "try again" rather than signing the member out."""
    biz = church["business"]
    preview = _previewing(request, biz)
    if preview:
        import member_portal_preview as pv
        who = pv.load_contact(biz["id"], preview["cid"])
        if who is None:
            return {"unavailable": True}
        if who:
            return {"claims": preview, "people": [who], "me": who, "preview": True}
    claims = read_session(request.cookies.get(SESSION_COOKIE) or "", biz["id"],
                          epoch=_epoch(biz))
    if not claims:
        return None
    people = _people_for(biz["id"], claims["em"])
    if people is None:
        return {"unavailable": True}
    if not people or len(people) > MAX_HOUSEHOLD:
        return None
    me = next((p for p in people if str(p["id"]) == str(claims.get("cid") or "")), None)
    return {"claims": claims, "people": people, "me": me}


def _set_session(resp, value: str) -> None:
    resp.set_cookie(SESSION_COOKIE, value, max_age=SESSION_TTL_SECONDS, path=COOKIE_PATH,
                    httponly=True, secure=True, samesite="lax")


# ─── Pages (pure renderers) ─────────────────────────────────────────


def palette_for(biz: Dict[str, Any], site: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """The member app's colours for this church (member_app_ui.palette)."""
    import member_app_ui as ui
    from public_form_theme import resolve_theme
    return ui.palette(biz, resolve_theme(biz, site))


def _body_class(door: bool, space: str, tab: Optional[str], wide: bool = False) -> str:
    """The sign-in pages' class, a Youth or Kids space's, the colour the
    page's tab wears (member_app_ui.TAB_HUE: Watch violet, Bible gold,
    Connect teal), and `mb-wide` for a page laid out for a computer."""
    import member_app_ui as ui
    if door:
        return ' class="si"'
    names = [f"sp-{space}"] if space != "church" else []
    if wide:
        names.append("mb-wide")
    place = ui.TAB_OF.get(tab or "", "")
    if place in ui.TAB_HUE:
        names.append(f"pg-{place}")
    return f' class="{" ".join(names)}"' if names else ""


def _side(biz: Dict[str, Any], tab: Optional[str], space: str, brand: str,
          who: Optional[Dict[str, Any]], pic: str, board: bool = False) -> Tuple[str, str]:
    """The sidebar's own parts on a computer (member_app_ui: from 1200px
    the tab bar is a sidebar): the church's logo or name at the top; under
    "Your church", the pages with no tab of their own (the Board, for a board
    member whose last tab is Serve: member_portal_board); who's signed in at
    the foot by their first name (a group in first-names mode shows no full
    name anywhere on the page), which opens Me. A phone never shows them
    (mb-side)."""
    import member_app_ui as ui
    head = f'<div class="mb-side mb-side-top"><a class="mb-side-brand" href="/my">{brand}</a></div>'
    links = []
    if space == "church":
        for key, href, ic, label in (("events", "/my/events", "calendar", "Coming up"),
                                     ("prayer", "/my/prayer", "pray", "Prayer")):
            if ui.in_church_bar(biz, key):
                continue
            cur = ' aria-current="page"' if tab == key else ""
            links.append(f'<a href="{href}"{cur}>{ui.icon(ic, 20)}<span>{label}</span></a>')
        if board:
            cur = ' aria-current="page"' if tab == "board" else ""
            links.append(f'<a href="/my/board"{cur}>{ui.icon("users", 20)}<span>Board</span></a>')
    more = (f'<div class="mb-side mb-side-more"><p class="mb-side-h">Your church</p>{"".join(links)}</div>'
            if links else "")
    me = ""
    if who:
        face = f'<img src="{_e(pic)}" alt="">' if pic else _e(ui.initials(who.get("name")))
        cur = ' aria-current="page"' if tab == "me" else ""
        me = (f'<div class="mb-side mb-side-me"><a href="/my/me"{cur}><span class="mb-side-av">{face}</span>'
              f'<span><strong>{_e((who.get("name") or "").split()[0] if (who.get("name") or "").strip() else "Me")}</strong>'
              f'<small>Your account</small></span></a></div>')
    return head, more + me


def _shell(biz: Dict[str, Any], site: Optional[Dict[str, Any]], title: str,
           body: str, *, script: str = "", tab: Optional[str] = None,
           who: Optional[Dict[str, Any]] = None, bare: bool = False, bar: bool = True,
           door: bool = False, back: Optional[Tuple[str, str]] = None, news_n: Optional[int] = None,
           wide: bool = False, inline_css: bool = False, lumen_bar: Tuple[str, str] = ("", ""),
           lumen_head: str = "", lumen_dark: bool = False, lumen_bar_colour: str = "",
           lumen_reader: bool = False, lumen_top: str = "") -> str:
    """Every member page. Signed-in pages pass `tab` (the page's place in
    the tab bar: home, watch, bible, give, connect — the older names map
    over) and `who` (their picture, top right, which opens Me); the
    sign-in pages pass neither and get no bar. `back` = (href, label) puts
    a back link at the top left (else Home shows the church's logo there).
    The page's title moves into the bar as its large title scrolls away.
    `bare` leaves the bar at the top out; `bar=False` keeps it but drops the
    tab bar (a chat, whose box sits at the foot of the screen). `door` is a
    page before sign-in (member_app_signin), which draws its own top and
    foot. `news_n` (Home, when the church has news) puts the bell at the top
    right, with how many posts are new (member_portal_news). `wide` lays
    the page out for a computer (member_app_ui: 1180px beside the sidebar,
    its rows side by side, see band()); a phone never sees a difference.
    The look is member_app_ui's: the shared stylesheet file and the
    church's colours (member_app_ui.head); `inline_css` puts the whole
    sheet in the page instead (the offline page, kept for no connection).
    `lumen_bar` = (middle, right): more in a pushed page's bar under the
    new look (the reader's chapter and Aa); today's look ignores it.
    `lumen_head` (a conversation in the new look: member_lumen_people.thead)
    is its face and name in the bar at the top; today's look ignores it.
    `lumen_top` is a main tab's own top under the new look, in place of the
    church's bar (Look 5.1: Watch's and Connect's large title with its one
    button, the Bible's segmented control); today's look ignores it.
    `lumen_dark` draws the page dark under the new look whatever the
    member's look; today's look ignores it. Every new-look page wears the
    member's look (member_lumen_look: Light, Dark or Same as my phone, the
    phone's bar with it); `lumen_reader` (the Bible reader and a
    devotional's day) lets the reader's moon on this phone turn it either
    way. `lumen_bar_colour` is the phone's bar colour for a page whose bar
    has its own colour under the new look (a devotional's day,
    member_lumen_devotional: its deep green, by day and at night); today's
    look ignores it."""
    import member_app_ui as ui
    import member_app_install as mai
    from public_form_theme import resolve_theme, css_vars
    theme = resolve_theme(biz, site)
    name, logo, word, brand, mine, avatar = _marks(biz, site, theme, tab, who)
    signed_in = tab is not None
    if back is None and not (bare or door):
        # A page's own back link moves up into the bar.
        m = re.search(r'<a class="mb-back" href="([^"]*)"[^>]*>(.*?)</a>', body, re.S)
        if m:
            import html as _html
            back = (_html.unescape(m.group(1)), _html.unescape(re.sub(r"<[^>]+>", "", m.group(2)).strip()))
            body = body[:m.start()] + body[m.end():]
    import member_spaces as msp
    ctx = (msp.CURRENT.get() or {}) if signed_in else {}
    space = ctx.get("space") or "church"
    # A page the church made a tab of its own (Events, Prayer, News,
    # Messages: member_app_ui.church_tabs) is a tab like Watch: no way back
    # to Home at the top, and Messages has no second way in up there.
    own_bar = signed_in and space == "church"
    if own_bar and back and back[0] == "/my" and ui.in_church_bar(biz, tab):
        back = None
    import member_portal_messaging as mpm
    import member_portal_threads as mpt
    # The one door to Messages: chats, and (church threads) the church's
    # conversation and the groups' notes, with one unread count for all.
    chat = ""
    if (signed_in and tab not in ("messages", "connect", "groups")
            and not (own_bar and ui.in_church_bar(biz, "messages")) and mpm.inbox_on(biz)):
        unread = mpt.BADGE.get()
        dot = f'<span class="mb-unread">{unread}</span>' if unread else ""
        said = f"Messages, {unread} new" if unread else "Messages"
        chat = f'<a class="mb-chat-link mp-noprint" href="/my/messages" aria-label="{said}">{ui.icon("chat", 19)}{dot}</a>'
    if signed_in and news_n is not None:
        badge = f'<span class="mb-unread">{news_n}</span>' if news_n else ""
        label = f"News, {news_n} new" if news_n else "News"
        chat = (f'<a class="mb-chat-link mp-noprint" href="/my/news" aria-label="{label}">{ui.icon("bell", 19)}{badge}</a>'
                + chat)
    if back:
        left = f'<a class="mb-back" href="{_e(back[0])}">{ui.icon("back", 24)}{_e(back[1])}</a>'
    elif tab == "home":
        left = msp.switcher(ctx, name) or (
            f'<a class="mb-brand" href="/my"><span class="y-mark"><b>{_e(ui.initials(name))}</b>Youth</span></a>'
            if space == "youth" else f'<a class="mb-brand" href="/my">{brand}</a>')
    else:
        left = ""
    top = "" if bare or door else (
        f'<header class="mb-top"><div class="mb-top-l">{left}</div>'
        f'<span class="mb-top-t" aria-hidden="true">{_e(title)}</span>'
        f'<span class="mb-top-right">{chat}{avatar}</span></header>')
    pal = ui.palette(biz, theme, space)
    body_cls = _body_class(door, space, tab, wide)
    side = _side(biz, tab, space, brand, who, mine, board=bool(ctx.get("board") and ctx.get("lead")))
    tabbar = (ui.nav(tab, space=space, kids_parent=bool(ctx.get("kids_parent")), lead=bool(ctx.get("lead")), biz=biz,
                     board=bool(ctx.get("board")), side=side) if signed_in and bar else '')
    scroll = '' if bare or door else ui.SCROLL_JS
    bar_colour = pal['bg']
    # The new look (member_lumen, MEMBER_LUMEN): a Church page for a signed-in
    # member, when the switch shows it to them. Off, nothing below runs and
    # every page is byte for byte what it was.
    import member_lumen
    # Its type is the church's pairing (member_lumen_fonts), from our own
    # address, in place of today's Google Fonts link.
    fonts = ui.FONTS
    moves = ""
    meta = f'<meta name="theme-color" content="{bar_colour}">'
    if signed_in and member_lumen.page():
        import member_lumen_fonts
        import member_lumen_motion
        fonts = member_lumen_fonts.head(biz)
        # Listening before the page is first revealed (member_lumen_motion.JS).
        moves = "\n" + member_lumen_motion.JS
        # A page with a marked player (the message) keeps it playing while the
        # member moves around, under the mini player (member_mini); '' elsewhere.
        import member_mini
        script = script + member_mini.page_script(body)
        top, body_cls, tabbar, scroll = _lumen_frame(
            biz, theme, title, tab=tab, who=who, back=back, bare=bare, bar=bar, ctx=ctx, name=name, logo=logo,
            word=word, avatar=avatar, side=side, body_cls=body_cls, extra=lumen_bar, head=lumen_head, own=lumen_top)
        # The member's look (member_lumen_look): lm-dark (Dark), lm-auto (Same
        # as my phone), nothing (Light), decided by the server so the page
        # arrives in it. Every page under Watch is a cinema
        # (member_lumen_motion): always dark, in the cinema's black; the
        # reader follows its moon, in its warm night.
        import member_lumen_bible
        import member_lumen_look as mll
        cine = member_lumen_motion.cine(tab)
        look = "dark" if lumen_dark else mll.page_look(reader=lumen_reader, cine=cine)
        if mll.body_class(look):
            body_cls = body_cls[:-1] + f' {mll.body_class(look)}"'
        night = (member_lumen_motion.CINE_BG if cine else
                 member_lumen_bible.NIGHT_BG if lumen_reader or lumen_dark else mll.DARK_BG)
        day = bar_colour
        if lumen_bar_colour:
            day = night = lumen_bar_colour
        meta = mll.theme_meta(look, day, night)
        # The church's button colour on near-black, where its own is too deep
        # for it; Me carries it whatever the look (its control turns the page).
        if mll.here() != "light" or tab == "me":
            moves = mll.dark_tokens(biz, theme) + moves
        # Share (member_lumen_share): the sheet's script, on a page with a
        # share control only; "Send to someone at church" on it while
        # Messages' own count for the page says this member may chat.
        import member_lumen_share
        script = script + member_lumen_share.page_js(body, send=member_lumen_share.send_open())
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="robots" content="noindex, nofollow">
{meta}
{mai.head_tags(biz, theme)}
<title>{_e(title)} — {_e(name)}</title>
{fonts}
<style>{css_vars(theme)}</style>
{ui.head(biz, theme, space, door=door, inline=inline_css or None, lumen=signed_in and member_lumen.page())}{moves}
</head>
<body{body_cls}>
{top}
<main class="mp-shell{' mb-has-nav' if signed_in and bar else ''}{' mb-bare' if bare or door else ''}">
  {body}
  {'' if door else f'<footer class="mp-foot mp-noprint">Your page at {_e(name)} · Powered by Solutionist</footer>'}
</main>
{tabbar}
{ui.early() if signed_in and bar else ''}
{scroll}
{script}
{mai.REGISTER_JS}
{_phone_timing() if signed_in else ''}
</body>
</html>"""


def _marks(biz: Dict[str, Any], site, theme: Dict[str, Any], tab: Optional[str],
           who: Optional[Dict[str, Any]]) -> Tuple[str, str, str, str, str, str]:
    """The church's and the member's marks at the top of a page: (name,
    logo, the site's wordmark, the brand markup, the member's picture, the
    picture's link to Me)."""
    import member_app_ui as ui
    import member_app_photos as photos
    name = (biz.get("name") or "").strip() or "Your church"
    logo = theme.get("logo_url") or ""
    mark = f'<img src="{_e(logo)}" alt="">' if logo else _e(ui.initials(name))
    word = "" if logo else photos.wordmark(site, light=ui.palette(biz, theme)["dark"])
    brand = (f'<img class="mb-wordmark" src="{_e(word)}" alt="{_e(name)}">' if word else
             f'<span class="mb-mark" aria-hidden="true">{mark}</span><p class="mp-church">{_e(name)}</p>')
    # Me lives on the profile picture (Kevin, 10/02: the Bible took a tab).
    here = ' aria-current="page"' if tab == "me" else ""
    import member_photos as ph
    mine = ph.src(who) if who else ""
    avatar = ((f'<a class="mb-avatar has-photo mp-noprint" href="/my/me" aria-label="Me"{here}>'
               f'<img src="{_e(mine)}" alt=""></a>') if mine else
              (f'<a class="mb-avatar mp-noprint" href="/my/me" aria-label="Me"{here}>{_e(ui.initials(who.get("name")))}</a>')
              ) if who else ""
    return name, logo, word, brand, mine, avatar


def lumen_chrome(biz: Dict[str, Any], site, title: str, *, tab: str, who: Optional[Dict[str, Any]],
                 theme: Optional[Dict[str, Any]] = None) -> Tuple[str, str, str, str]:
    """The new look's frame for a member page that draws its own document
    (Give with online giving on: giving_router.render_give_page): (the top
    bar, the body tag's class attribute, the tab bar with the early loading,
    the scroll script), as _shell draws them around a Lumen page. `theme`:
    the page's resolve_theme answer, when it has one already."""
    import member_app_ui as ui
    import member_spaces as msp
    from public_form_theme import resolve_theme
    theme = theme or resolve_theme(biz, site)
    name, logo, word, brand, mine, avatar = _marks(biz, site, theme, tab, who)
    ctx = msp.CURRENT.get() or {}
    space = ctx.get("space") or "church"
    side = _side(biz, tab, space, brand, who, mine, board=bool(ctx.get("board") and ctx.get("lead")))
    top, cls, tabbar, scroll = _lumen_frame(
        biz, theme, title, tab=tab, who=who, back=None, bare=False, bar=True, ctx=ctx, name=name, logo=logo,
        word=word, avatar=avatar, side=side, body_cls=_body_class(False, space, tab, False))
    # The member's look, as _shell wears it (member_lumen_look; the page's
    # head carries the phone's bar: lumen_head_look).
    import member_lumen_look as mll
    if mll.body_class(mll.page_look()):
        cls = cls[:-1] + f' {mll.body_class(mll.page_look())}"'
    # How the page moves (member_lumen_motion). _shell puts it in the <head>;
    # this page draws its own, so it rides at the foot.
    import member_lumen_motion
    return top, cls, tabbar + ui.early(), scroll + member_lumen_motion.JS


def lumen_head_look(biz: Dict[str, Any], theme: Dict[str, Any]) -> str:
    """What a page that draws its own document (lumen_chrome) adds to its
    head for a member whose look isn't Light: the phone's bar in the look
    and the church's lifted button colour (member_lumen_look). '' for Light,
    so that page is what it was."""
    import member_app_ui as ui
    import member_lumen_look as mll
    look = mll.page_look()
    if look == "light":
        return ""
    return mll.theme_meta(look, ui.palette(biz, theme)["bg"], mll.DARK_BG) + mll.dark_tokens(biz, theme)


def _lumen_frame(biz: Dict[str, Any], theme: Dict[str, Any], title: str, *, tab: Optional[str],
                 who: Optional[Dict[str, Any]], back: Optional[Tuple[str, str]], bare: bool, bar: bool,
                 ctx: Dict[str, Any], name: str, logo: str, word: str, avatar: str, side: Tuple[str, str],
                 body_cls: str, extra: Tuple[str, str] = ("", ""), head: str = "",
                 own: str = "") -> Tuple[str, str, str, str]:
    """The new look's frame for one page (member_lumen_ui): (top bar, body
    class attribute, tab bar, scroll script).

    A main tab (Home, Watch, Bible, Connect, Give) with no way back gets the
    full bar: the church's logo and name on the left (Home keeps the space
    switcher for someone with more than one space); on the right, in Look
    5.1's order, the bell (its dot), the message bubble with the unread count
    (member_portal_threads' count, already read for this page) and the
    profile picture. A main tab that draws its own top (`own`, trusted
    markup: Watch's and Connect's large title with its one button, the
    Bible's segmented control, as Look 5.1 draws them) has that in the bar
    instead, and no church bar: .mb-top.lm-own.lm-own-<tab>, still the
    sticky bar with the phone's safe area. Every other page is
    pushed: a plain back bar, its own back link or, with none, Back to the
    tab it was opened over (the browser's history; Home without it).
    `extra` = (middle, right) puts more in a pushed page's bar: the reader's
    chapter in the middle (instead of the title that slides in) and its Aa.
    A conversation (`head`: member_lumen_people.thead) has its face and name
    in the middle of the bar and a plain back arrow, which goes back in the
    browser's history when the page before was ours (else to its link)."""
    import member_lumen
    import member_lumen_fonts as lmf
    import member_lumen_ui as lm
    import member_portal_messaging as mpm
    import member_portal_threads as mpt
    import member_spaces as msp
    main = tab in lm.MAIN and not back and not head
    if head:
        href, label = back or ("/my/messages", "Messages")
        top = "" if bare else (
            f'<header class="mb-top lm-tbar"><div class="mb-top-l"><a class="mb-back" href="{_e(href)}" data-back '
            f'aria-label="{_e(label)}">{lm.ic("back", 24)}</a></div>{head}<span class="mb-top-right">{extra[1]}</span></header>')
        names = re.findall(r'class="([^"]*)"', body_cls)
        cls = " ".join(["lm", "lm-push", "lm-thread"] + lmf.body_class(biz) + (names[0].split() if names else []))
        # The moments (member_lumen_moments): a sent bubble's flight, reactions in place.
        import member_lumen_moments as mlm
        return top, f' class="{cls}"', "", ("" if bare else lm.SCROLL_JS + mlm.JS)
    if main:
        if tab == "home" and msp.switcher(ctx, name):
            left = msp.switcher(ctx, name)
        elif word and not logo:
            left = f'<a class="mb-brand lm-brand" href="/my"><img class="mb-wordmark" src="{_e(word)}" alt="{_e(name)}"></a>'
        else:
            left = lm.brand(name, logo)
        right = (lm.bell(member_lumen.BELL.get()) + (lm.bubble(mpt.BADGE.get()) if mpm.inbox_on(biz) else "")
                 + avatar)
    else:
        href, label = back or ("/my", "Back")
        mark = "" if back else " data-back"
        left = f'<a class="mb-back" href="{_e(href)}"{mark}>{lm.ic("back", 24)}{_e(label)}</a>'
        right = ""
    mid, more = extra if not main else ("", "")
    top = "" if bare else (
        f'<header class="mb-top{" lm-mid" if mid else ""}"><div class="mb-top-l">{left}</div>'
        + (f'<div class="lm-barmid">{mid}</div>' if mid else f'<span class="mb-top-t" aria-hidden="true">{_e(title)}</span>')
        + f'<span class="mb-top-right">{right}{more}</span></header>')
    if main and own and not bare:
        top = f'<header class="mb-top lm-own lm-own-{tab}">{own}</header>'
    names = re.findall(r'class="([^"]*)"', body_cls)
    cls = " ".join(["lm", "lm-tab" if main else "lm-push"] + lmf.body_class(biz) + (names[0].split() if names else []))
    import member_app_ui as ui
    lead = bool(ctx.get("lead"))
    tabbar = (lm.nav(tab, lead=lead, board=bool(ctx.get("board")), serve=lead and ui.serve_mode(), side=side)
              if bar else "")
    return top, f' class="{cls}"', tabbar, ("" if bare else lm.SCROLL_JS)


def _phone_timing() -> str:
    """The phone's timing of this page (member_stopwatch.PHONE_JS)."""
    import member_stopwatch
    return member_stopwatch.phone_js()


GIVE_CSS = """
.gv-shell{max-width:600px;padding:calc(8px + env(safe-area-inset-top,0px)) 20px calc(118px + env(safe-area-inset-bottom,0px));}
.gv-card{border:0;background:transparent;border-radius:0;padding:0;box-shadow:none;}
.gv-label{display:block;color:var(--fg3);font-size:12.5px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;margin:24px 0 10px;}
.gv-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(68px,1fr));gap:8px;}
.gv-amt{border:0;background:var(--s1);border-radius:14px;font-family:var(--mb-ui);font-size:20px;font-weight:700;letter-spacing:-.03em;
  min-height:58px;color:var(--fg);font-variant-numeric:tabular-nums;}
.gv-amt.on{background:var(--fg);color:var(--bg);}
.gv-input{border:1px solid transparent;background:var(--s1);border-radius:14px;min-height:54px;color:var(--fg);font-family:var(--mb-ui);font-size:16px;margin-top:8px;}
.gv-input:focus{outline:none;border-color:var(--acc);box-shadow:0 0 0 4px var(--mb-soft);}
.gv-input option{background:var(--s1);color:var(--fg);}
.gv-freq{border:0;border-radius:12px;background:var(--s1);padding:3px;gap:3px;}
.gv-freq button{border-radius:9px;color:var(--fg2);font-family:var(--mb-ui);min-height:38px;padding:0;font-size:13.5px;}
.gv-freq button.on{background:var(--s3);color:var(--fg);}
.gv-cover{margin-top:16px;color:var(--fg2);font-size:14.5px;}
.gv-cover input{accent-color:var(--acc-fill);}
.gv-give{background:var(--acc-fill);color:var(--on-acc);border-radius:16px;min-height:56px;font-family:var(--mb-ui);font-size:16.5px;font-weight:650;
  letter-spacing:-.01em;margin-top:22px;}
.gv-error{color:var(--error);}
.gv-banner{border:0;background:var(--s1);color:var(--fg);border-radius:14px;}
.gv-msg{color:var(--fg2);}
.gv-note{color:var(--fg3);}
.gv-back{color:var(--acc);font-family:var(--mb-ui);}
.gv-footer{display:none;}
"""


def render_give(biz: Dict[str, Any], site, me: Dict[str, Any], *, preview: bool = False) -> str:
    """Give, a tab of the member app: the give page's own form and
    payment (giving_router.render_give_page), in the app's look, with the
    member's name and email filled in and the tab bar under it. In the
    owner's preview, Give is refused (nothing is charged)."""
    import member_app_ui as ui
    import public_site
    from business_sites_helpers import PUBLIC_DOMAIN
    from giving_router import render_give_page
    from public_form_theme import css_vars, resolve_theme
    theme = resolve_theme(biz, site)
    slug = str((site or {}).get("slug") or "")
    name = (biz.get("name") or "").strip() or "the church"
    top = (f'<div class="mb-lt"><h1>Give</h1></div>'
           f'<p class="mb-sub" style="margin:0 0 4px">To {_e(name)}. Thank you for your generosity.</p>'
           f'<a class="mb-row" href="/my/me#mp-giving" style="margin:16px 0 0"><span class="mb-row-ic">{ui.icon("doc", 20)}</span>'
           f'<span class="mb-row-t"><strong>Your giving</strong><span>This year, each gift and your statement</span></span>'
           f'{ui.icon("chevron", 18)}</a>')
    if preview:
        top += '<p class="mp-flash mp-ok" role="status">This is a preview, so Give won\'t charge anything.</p>'
    import member_lumen
    if member_lumen.page():
        # The new look (member_lumen_give): the same page, payment and
        # script, in the Lumen frame with the form in the mock's layout.
        import giving_router as gr
        import member_lumen_fonts
        import member_lumen_give as mlg
        bar, body, nav, scroll = lumen_chrome(biz, site, "Give", tab="give", who=me, theme=theme)
        funds = gr.configured_funds(gr.giving_settings(biz.get("settings")))
        return render_give_page(
            biz, f"https://{slug}.{PUBLIC_DOMAIN}/give", slug, api_origin=public_site._EMBED_ORIGIN,
            app={"head": (member_lumen_fonts.head(biz) + f"<style>{css_vars(theme)}</style>{ui.head(biz, theme, lumen=True)}"
                          f"<style>{GIVE_CSS}</style>" + lumen_head_look(biz, theme)),
                 "top": mlg.give_top(name, funds, preview=preview), "name": me.get("name") or "",
                 "email": me.get("email") or "", "preview": preview, "form": mlg.give_form(biz, me),
                 "body": body, "bar": bar, "foot": nav + scroll + mlg.GIVE_JS})
    head = (ui.FONTS + f"<style>{css_vars(theme)}</style>{ui.head(biz, theme)}<style>{GIVE_CSS}</style>")
    return render_give_page(biz, f"https://{slug}.{PUBLIC_DOMAIN}/give", slug, api_origin=public_site._EMBED_ORIGIN,
                            app={"head": head, "top": top, "name": me.get("name") or "",
                                 "email": me.get("email") or "", "preview": preview,
                                 "foot": ui.nav("give", biz=biz) + ui.early()})


def _door_page(biz: Dict[str, Any], site, title: str, *, icon: str, heading: str, body: str,
               actions: str = "") -> str:
    """A page before sign-in with one thing to say, in the front door's
    look (member_app_signin.status_body)."""
    import member_app_signin as sg
    from public_form_theme import resolve_theme
    return _shell(biz, site, title, sg.status_body(biz, site, resolve_theme(biz, site), icon=icon, title=heading,
                                                   body=body, actions=actions), door=True)


def render_unavailable(biz: Dict[str, Any], site=None) -> str:
    return _door_page(biz, site, "Not available", icon="lock", heading="This page isn't open yet", body="""
<p>Member sign-in isn't turned on for this church. If you were expecting it, ask the church office.</p>""")


def render_signin_paused(biz: Dict[str, Any], site=None) -> str:
    return _door_page(biz, site, "Sign-in paused", icon="clock", heading="Sign-in is paused for now", body=f"""
<p>{_e(biz.get('name') or 'The church')} has paused new sign-ins to this page, so no code will be sent.
If you're already signed in on another phone or computer, you're still in there.</p>
<p>Ask the church office when it's back on.</p>""")


def render_signin(biz: Dict[str, Any], site=None, *, error: str = "", email: str = "") -> str:
    """The front door (member_app_signin): the church's photo in an open
    doorway, "Welcome home.", and the form in a sheet below."""
    import member_app_signin as sg
    import member_join as mj
    from public_form_theme import resolve_theme
    return _shell(biz, site, "Sign in", sg.signin_body(biz, site, resolve_theme(biz, site), error=error, email=email,
                                                       join=mj.join_open(biz)),
                  script=sg.SIGNIN_JS, door=True)


def render_code(biz: Dict[str, Any], site=None, *, email: str, error: str = "", join: str = "") -> str:
    """`join`: member_join's signed pass, for someone joining."""
    import member_app_signin as sg
    return _shell(biz, site, "Enter your code",
                  sg.code_body(biz, site, email=email, shown=show_ident(email), texted=is_phone(email), error=error,
                               join=join),
                  script=sg.CODE_JS, door=True)


def render_join(biz: Dict[str, Any], site=None, *, error: str = "",
                vals: Optional[Dict[str, Any]] = None) -> str:
    """New here? Join (member_join)."""
    import member_app_signin as sg
    return _shell(biz, site, "Join", sg.join_body(biz, site, error=error, vals=vals), door=True)


def render_try_again(biz: Dict[str, Any], site=None) -> str:
    return _door_page(biz, site, "Try again", icon="refresh", heading="We couldn't open your page just now", body="""
<p>Nothing is wrong with your account. Please try again in a moment.</p>""",
                      actions='<a class="mp-go si-go" href="/my">Try again</a>')


def render_shared_address(biz: Dict[str, Any], site=None) -> str:
    return _door_page(biz, site, "Ask the church office", icon="users",
                      heading="This email is on more than one person's record", body=f"""
<p>To keep everyone's giving private, each person signs in with their own email, so this one can't be used.
Ask {_e(biz.get('name') or 'the church office')} to put your own email on your record, then sign in with that.</p>""",
                      actions='<a class="mp-go mp-go-2" href="/my">Back</a>')


def render_choose(biz: Dict[str, Any], site, people: List[Dict[str, Any]]) -> str:
    import member_app_signin as sg
    return _door_page(biz, site, "Who's signing in?", icon="users", heading="Who's signing in?", body=f"""
<p>This email is on more than one person's record at {_e(biz.get('name') or 'the church')}, so
anyone who reads it can see each of these people's giving. Choose yourself.</p>""", actions=sg.people_list(people))


def render_give_off(biz: Dict[str, Any], site, me: Dict[str, Any], *, preview: bool = False) -> str:
    """The Give tab before the church takes gifts in the app: the church's
    own giving page when its site has one (a hand-built site's give.html —
    Love City's still holds its Subsplash form), giving in person, and the
    member's own giving so far (gifts imported or recorded by the office).
    The owner's preview says where online giving is switched on."""
    import member_lumen
    if member_lumen.page():
        import member_lumen_give as mlg
        return mlg.give_off(biz, site, me, preview=preview)
    import member_app_ui as ui
    import member_app_photos as photos
    church = (biz.get("name") or "").strip() or "the church"
    pool = photos.photos(biz, site)
    pic, look = photos.choose(biz, "give", pool, words=("giv", "basket", "offering"))
    art = ui.picture(pic, look, "giving", eager=True, night=True)
    online = photos.has_site_page(site, "give")
    action = (f'<div class="mb-hero-row"><a class="mp-go" href="/give">{ui.icon("give", 18)}Give online</a></div>'
              if online else "")
    lead = ("Give online on our website, or in person at any service." if online
            else "Give in person at any service. Giving in the app is on its way.")
    hint = (ui.sample_hint("Online giving isn't on yet. Turn it on in Operate, Payments, and this tab takes gifts "
                           "right in the app, with the member's name and email filled in.") if preview else "")
    body = f"""<div class="mb-lt"><h1>Give</h1></div>
<p class="mb-sub" style="margin:0 0 16px">To {_e(church)}. Thank you for your generosity.</p>
{hint}
<section class="mb-hero" aria-labelledby="mb-give-h">{art}<div class="mb-hero-in">
<span class="mb-when">Ways to give</span><h2 id="mb-give-h">Every gift matters</h2><p>{_e(lead)}</p>{action}</div></section>
<a class="mb-row" href="/my/me#mp-giving"><span class="mb-row-ic">{ui.icon("doc", 20)}</span>
<span class="mb-row-t"><strong>Your giving</strong><span>This year, each gift and your statement</span></span>{ui.icon("chevron", 18)}</a>
<div class="mb-row" style="cursor:default"><span class="mb-row-ic">{ui.icon("heart", 20)}</span>
<span class="mb-row-t"><strong>In person</strong><span>During any service at {_e(church)}</span></span></div>"""
    return _shell(biz, site, "Give", body, tab="give", who=me)


def band(*cols: str, cls: str = "") -> str:
    """One row of a page on a computer: its blocks side by side, each in a
    column (member_app_ui: hm-band). On a phone the wrappers vanish and the
    blocks read one under another, in this same order, as they always have.
    Empty blocks are left out, and a row of one block is the full width."""
    kept = [c for c in cols if (c or "").strip()]
    if not kept:
        return ""
    inner = "".join(f'<div class="hm-col">{c}</div>' for c in kept)
    return f'<div class="hm-band{" " + cls if cls else ""}">{inner}</div>'


def prayer_card() -> str:
    import member_app_ui as ui
    return (f'<a class="mb-pray" href="/my/prayer"><span class="mb-pray-ic">{ui.icon("pray", 22)}</span>'
            f'<span><strong>How can we pray for you?</strong><span>It goes privately to the pastors.</span></span>'
            f'{ui.icon("chevron", 18)}</a>')


def render_home(biz: Dict[str, Any], site, *, me: Dict[str, Any], occasions, groups, library,
                give_url: str, flash: str = "", live: Optional[Dict[str, Any]] = None,
                reading: str = "", bible: str = "kjv", where: Optional[Tuple[str, int]] = None,
                checkin: str = "", serving: str = "", edit: bool = False, devotional: str = "", news: str = "",
                news_n: Optional[int] = None, celebrate: str = "", ask: str = "", inbox: str = "") -> str:
    """Home ("Member App, Top Tier", Kevin approved 2026-10-15; round three
    2026-10-19): the greeting, the next gathering on the church's own photo
    (a Live now card while the church is live; the church itself when
    nothing is on the calendar), shorter now, four quick ways in, each in its
    colour, Today (the verse of the day with today's reading, or where they
    left off, in one card), the latest message (its art, the title under it,
    as members know from Subsplash), the church's own tiles, this week, and
    prayer.

    Nothing here ever says "nothing yet": a block with nothing in it is
    left out, and the verse, the Bible and prayer always have something.
    The greeting and date are set by the phone's own clock (the server
    can't know the member's time of day); without script it reads
    "Hi, Ana.". `reading` is today's reading row (member_portal_reading
    .today_row), '' when no plan is running; `devotional` today's
    devotional row (member_portal_devotionals.today_row). `edit` (the owner in a
    preview, or someone the owner named, at /my?edit=pictures) puts a
    Change button on each picture (member_app_pictures)."""
    import events_rsvp_router as er
    import member_app_ui as ui
    import member_app_photos as photos
    import member_portal_bible as mpb
    import member_portal_church as mpc
    import member_portal_sermons as mps
    import member_app_install as mai
    import member_push
    import member_portal_news as mpn
    import member_portal_celebrations as mcl
    if news or celebrate:
        news = f"<style>{mpn.NEWS_CSS}{mcl.CEL_CSS if celebrate else ''}</style>{news}"
    pal = palette_for(biz, site)
    pool = photos.photos(biz, site)
    used: set = set()
    hero_pic, hero_look = photos.choose(biz, "home", pool, fallback=photos.hero(pool), look="church", used=used)
    hello = first_name(me.get("name") or "") or "there"
    church = (biz.get("name") or "").strip() or "Your church"
    hero = (mpc.live_hero(live, hero_pic, church, look=hero_look) if live else
            mpc.next_card(occasions, er.church_today(biz), pic=hero_pic, church=church, look=hero_look)
            or mpc.church_hero(hero_pic, church, look=hero_look))
    quick = "".join(f'<a class="h-{hue}" href="{href}"><i class="mb-qd">{ui.icon(ic, 20)}</i>{label}</a>'
                    for hue, href, ic, label in (("brand", "/my/prayer", "pray", "Prayer"),
                                                 ("coral", "/my/events", "calendar", "Events"),
                                                 ("teal", "/my/groups", "users", "Groups"),
                                                 ("violet", "/my/live", "live", "Live")))
    script = """<script>(function(){var d=new Date(),h=d.getHours();
var g=h<12?'Good morning':(h<17?'Good afternoon':'Good evening');
var t=document.querySelector('.mb-date');if(t){t.textContent=d.toLocaleDateString(undefined,{weekday:'long',month:'long',day:'numeric'});}
var e=document.querySelector('[data-first]');if(e){var em=document.createElement('em');em.textContent=e.getAttribute('data-first')+'.';
e.textContent='';e.append(g+', ',em);}
})();</script>"""
    first = str(((occasions or [{}])[0] or {}).get("entry_id") or "") if hero and not live and occasions else ""
    editbar = ""
    if edit:
        editbar = (f'<div class="mb-editbar" role="status"><span class="mb-editbar-ic">{ui.icon("camera", 18)}</span>'
                   f'<span class="mb-editbar-t"><strong>Changing pictures</strong><span>Only you see these buttons.</span></span>'
                   f'<a class="mb-editbar-a" href="/my/pictures">All</a><a class="mp-go mb-editbar-done" href="/my">Done</a></div>')
        if hero.startswith("<section"):
            hero = hero.replace('<div class="mb-hero-in">', ui.pin("/my/pictures/spot?key=home&amp;back=home")
                                + '<div class="mb-hero-in">', 1)
    today = (f'<section class="h-gold" aria-labelledby="mb-today-h">{ui.section("Today", "/my/bible/plans", "Plans", hid="mb-today-h")}'
             f'<div class="mb-today">{mpb.verse_card(bible)}{devotional}{reading or mpb.continue_row(where, bible)}</div></section>')
    # On a computer Home reads in rows (band): what's on and the four ways
    # in beside Today; the latest message beside the church's tiles; this
    # week; then the small cards. The order is the phone's, so a phone
    # reads it exactly as before. Pictures are chosen in this same order.
    latest = mps.latest_card(library, pal, pool=pool, used=used, site=site, more=2)
    tiles = mpc.home_tiles(biz, site, pool, used, edit=edit)
    week = mpc.week_cards(occasions, groups, pal=pal, pool=pool, used=used, skip=first, biz=biz, edit=edit)
    lower = [b for b in (latest, tiles, week) if (b or "").strip()]
    rows = (band(lower[0], lower[1], cls="hm-pair") + band(lower[2]) if len(lower) == 3 else band(*lower, cls="hm-pair"))
    return _shell(biz, site, "Home", f"""
{editbar}
<div class="mb-hello-wrap"><p class="mb-date" aria-hidden="true"></p>
<h1 class="mb-hello" data-first="{_e(hello)}">Hi, <em>{_e(hello)}.</em></h1></div>
{band(checkin, serving, f'<div style="display:flex;flex-direction:column;gap:12px;margin:6px 0 16px">{celebrate}</div>' if celebrate else '')}
{band(hero + f'<nav class="mb-quick" aria-label="Quick ways in">{quick}</nav>', flash + inbox + news + today, cls="hm-lead")}
{rows}
{band(mai.install_card(church), member_push.home_card(biz), prayer_card(), ask, cls="hm-cards")}""",
                  tab="home", who=me, script=script + (mpn.RX_JS if news else "") + (mcl.STRIP_JS if celebrate else ""),
                  news_n=news_n, wide=True)


def _month_bars(gifts: List[Dict[str, Any]], year: int, this_year: int) -> str:
    """Twelve bars, one per month of the year shown; the current month
    (or, for a past year, the biggest) is the bright one."""
    totals = [0.0] * 12
    for g in gifts:
        try:
            m = int(str(g.get("date") or "")[5:7]) - 1
        except ValueError:
            continue
        if 0 <= m < 12:
            totals[m] += max(0.0, float(g.get("amount") or 0))
    top = max(totals) or 1.0
    hi = date.today().month - 1 if year == this_year else totals.index(max(totals))
    bars = "".join(f'<i{" class=\"mb-on\"" if i == hi else ""} style="height:{max(6, round(v / top * 100))}%"></i>'
                   for i, v in enumerate(totals))
    months = "".join(f"<span>{m}</span>" for m in "JFMAMJJASOND")
    return f'<div class="mb-bars" aria-hidden="true">{bars}</div><div class="mb-months" aria-hidden="true">{months}</div>'


def render_me(biz: Dict[str, Any], site, *, me: Dict[str, Any], people: List[Dict[str, Any]],
              year: int, gifts: Optional[List[Dict[str, Any]]], give_url: str,
              this_year: int, flash: str = "", pictures: bool = False, serving: bool = False,
              asks: Optional[List[str]] = None, inbox: bool = False,
              documents: Optional[Dict[str, int]] = None) -> str:
    """Me: who's signed in, their giving (a year's total, month by month,
    each gift and the statement), then the ways to look after their own
    record, and sign out. `pictures` (the owner in a preview, or someone
    the owner named) adds the app's pictures; `asks` (member_asks.entry)
    adds Ask the church; `documents` (member_portal_documents.entry) adds
    Church documents."""
    import member_lumen
    if member_lumen.page():
        return _lumen_me(biz, site, me=me, people=people, year=year, gifts=gifts, give_url=give_url,
                         this_year=this_year, flash=flash, pictures=pictures, serving=serving, asks=asks, inbox=inbox,
                         documents=documents)
    import member_asks
    import member_portal_messaging as mpm
    import member_push
    msgs_on = mpm.turned_on(biz)
    notes_on = bool(member_push.church_kinds(biz.get("settings")) - set(member_push.OWN_PAGE_KINDS)) and member_push.ready()
    import church_follow_up as cfu
    celebrations = cfu.is_church(biz)
    import member_app_ui as ui
    years = "".join(
        f'<a href="/my/me?year={y}#mp-giving"{" aria-current=\"page\"" if y == year else ""}>{y}</a>'
        for y in range(this_year, this_year - 4, -1))
    statement = ""
    bars = ""
    if gifts is None:
        giving = ('<p class="mp-err" role="alert">Your giving couldn\'t load just now. Your gifts are safe — '
                  'please try again in a moment.</p>')
    elif not gifts:
        giving = f'<p class="mp-muted" style="margin:0">No gifts recorded for {year}.</p>'
    else:
        total = sum(g["amount"] for g in gifts)
        items = "".join(
            f'<li><span>{_e(_day(g["date"]))} · {_e(g["fund"])}{" (refunded)" if g["refunded"] else ""}</span>'
            f'<span>{money(g["amount"])}</span></li>' for g in gifts)
        bars = _month_bars(gifts, year, this_year)
        giving = (f'<details class="mb-each"><summary>See each gift ({len(gifts)})</summary><ul class="mp-gifts">{items}</ul></details>')
        statement = (f'<a class="mp-go mp-go-2" href="/my/statement?year={year}" aria-label="{year} statement">'
                     f'{ui.icon("doc", 16)}Statement</a>')
    total_html = (f'<p class="mp-total">{money(sum(g["amount"] for g in gifts))}</p>' if gifts else "")
    give = f'<a class="mp-go" href="{_e(give_url)}">{ui.icon("give", 17)}Give</a>' if give_url else ""
    buttons = (f'<div class="mb-give-row">{give}{statement}</div>' if give and statement else
               (f'<div style="margin-top:14px">{give or statement}</div>' if (give or statement) else ""))
    switch = ('<form method="post" action="/my/person"><input type="hidden" name="cid" value="">'
              '<button class="mp-link" type="submit">Not you? Choose someone else in your household</button></form>'
              if len(people) > 1 else "")
    link = lambda href, ic, title, sub: (
        f'<li><a href="{href}"><span class="mb-list-ic">{ui.icon(ic, 17)}</span><span class="mb-list-text"><strong>{title}</strong>'
        f'<span>{sub}</span></span>{ui.icon("chevron", 16)}</a></li>')
    recurring = link('/my/gifts', 'give', 'Recurring gifts', 'Change, pause or stop one') if give_url else ''
    import member_photos as ph
    import member_messaging_rules as rules
    has = bool(ph.of(me))
    age = rules.age(me.get("birthdate"))
    seen = ("Only your parents and the church staff see it." if age is not None and age < 18 else
            "Members you message and the church staff see it." if age is not None else
            "The church staff see it, so they know who you are.")
    remove = ('<form method="post" action="/my/photo/remove" class="mp-noprint"><button class="mp-link" type="submit" '
              'style="padding:0;min-height:32px">Remove photo</button></form>' if has else "")
    photo = f"""<form class="mb-photo" method="post" action="/my/photo" enctype="multipart/form-data">
  <label class="mb-photo-pick" for="mb-photo-in">{ph.avatar(me, show=True)}<span class="mb-photo-badge" aria-hidden="true">{ui.icon('camera', 15)}</span>
  <span class="mp-sr">{'Change your photo' if has else 'Add a photo of you'}</span></label>
  <input class="mp-sr" id="mb-photo-in" type="file" name="photo" accept="image/jpeg,image/png,image/webp,image/*">
  <noscript><button class="mp-link" type="submit">Save photo</button></noscript>
</form>"""
    script = """<script>(function(){var i=document.getElementById('mb-photo-in');if(!i)return;
i.addEventListener('change',function(){if(!i.files||!i.files.length)return;var n=document.getElementById('mb-photo-note');
if(n){n.textContent='Saving your photo\u2026';}i.form.submit();});})();</script>"""
    you = f"""
<div class="mb-profile">{photo}
  <h1>{_e(me.get('name') or 'Me')}</h1>
  <span class="mp-muted">{_e(me.get('email') or '')}{' · ' if me.get('email') else ''}{_e(biz.get('name') or 'the church')}</span>
  <p class="mb-photo-note" id="mb-photo-note" role="status">{'Tap your photo to change it. ' if has else 'Tap to add a photo of you. '}{seen}</p>
  {remove}</div>
{flash}
<section class="mb-give-card" aria-labelledby="mp-giving">
  <div class="mb-give-top"><div><span class="mb-kick" id="mp-giving">Your giving · {year}</span>{total_html}</div>{bars}</div>
  <nav class="mp-years" aria-label="Year" style="margin-top:14px">{years}</nav>
  {giving}
  {buttons}
</section>"""
    life = f"""{ui.section('Your church life')}
<ul class="mb-list mb-cards" style="--inset:60px">
  {link('/my/events', 'calendar', 'Coming up', 'Say you&#x27;re coming, or sign up to serve')}
  {link('/my/serving', 'clock', 'My serving', 'Your Sundays, away dates and swaps') if serving else ''}
  {link('/my/groups', 'users', 'My groups', 'Your groups, and ones you can join')}
  {link('/my/messages', 'chat', 'Messages', 'Your church, your groups and your chats' if inbox else 'Your chats and group chats') if msgs_on or inbox else ''}
  {link('/my/prayer', 'pray', 'Prayer', 'A private request to the pastors')}
  {link('/my/ask', 'send', 'Ask the church', _e(member_asks.me_sub(asks))) if asks else ''}
  {link('/my/documents', 'doc', 'Church documents', _documents_sub(documents)) if documents else ''}
  {recurring}
  {link('/my/notifications', 'bell', 'Notifications', 'What this app tells you about') if notes_on else ''}
  {link('/my/details', 'user', 'My details', 'Phone and mailing address')}
  {link('/my/me/celebrations', 'star', 'Celebrations', 'Your birthday, anniversary and milestones') if celebrations else ''}
  {link('/my/pictures', 'camera', 'Pictures in the app', 'Choose the photo for every spot') if pictures else ''}
</ul>
<div class="mp-noprint" style="margin-top:8px">{switch}
<form method="post" action="/my/signout"><button class="mb-signout" type="submit">Sign out</button></form></div>"""
    # On a computer: you and your giving beside your church life (band).
    return _shell(biz, site, "Me", band(you, life), tab="me", who=me, back=("/my", "Home"), script=script, wide=True)


def _documents_sub(documents: Optional[Dict[str, int]]) -> str:
    """Church documents' line on Me and Connect: what's waiting on them, else what it is."""
    w = int((documents or {}).get("waiting") or 0)
    if w:
        return f"{w} waiting on you"
    return "Bylaws, policies and what your teams follow"


def _lumen_me(biz: Dict[str, Any], site, *, me: Dict[str, Any], people: List[Dict[str, Any]],
              year: int, gifts: Optional[List[Dict[str, Any]]], give_url: str,
              this_year: int, flash: str = "", pictures: bool = False, serving: bool = False,
              asks: Optional[List[str]] = None, inbox: bool = False,
              documents: Optional[Dict[str, int]] = None) -> str:
    """Me in the new look (member_lumen_people): your circle (tap it for a
    photo: the same form and script), your name in the serif, your giving
    on the church's soft band (the year's total and Give; the months, the
    other years, each gift and the statement under it), your Look (Light,
    Dark, Same as my phone: member_lumen_look), then one plain list of the
    same doors render_me shows, and sign out. Opened from the picture at
    the top, it goes back to wherever it was opened."""
    import member_asks
    import member_messaging_rules as rules
    import member_photos as ph
    import member_portal_messaging as mpm
    import member_push
    import church_follow_up as cfu
    import member_app_ui as ui
    import member_lumen_people as lp
    msgs_on = mpm.turned_on(biz)
    notes_on = bool(member_push.church_kinds(biz.get("settings")) - set(member_push.OWN_PAGE_KINDS)) and member_push.ready()
    has = bool(ph.of(me))
    age = rules.age(me.get("birthdate"))
    seen = ("Only your parents and the church staff see it." if age is not None and age < 18 else
            "Members you message and the church staff see it." if age is not None else
            "The church staff see it, so they know who you are.")
    remove = ('<form method="post" action="/my/photo/remove" class="mp-noprint"><button class="lm-txtbtn" type="submit">'
              'Remove photo</button></form>' if has else "")
    photo = f"""<form class="mb-photo" method="post" action="/my/photo" enctype="multipart/form-data">
  <label class="mb-photo-pick" for="mb-photo-in">{ph.avatar(me, show=True)}<span class="mb-photo-badge" aria-hidden="true">{ui.icon('camera', 15)}</span>
  <span class="mp-sr">{'Change your photo' if has else 'Add a photo of you'}</span></label>
  <input class="mp-sr" id="mb-photo-in" type="file" name="photo" accept="image/jpeg,image/png,image/webp,image/*">
  <noscript><button class="mp-link" type="submit">Save photo</button></noscript>
</form>"""
    script = """<script>(function(){var i=document.getElementById('mb-photo-in');if(!i)return;
i.addEventListener('change',function(){if(!i.files||!i.files.length)return;var n=document.getElementById('mb-photo-note');
if(n){n.textContent='Saving your photo\u2026';}i.form.submit();});})();</script>"""
    church = biz.get("name") or "the church"
    note = ("Tap your photo to change it. " if has else "Tap your circle to add a photo. ") + seen
    you = (f'<div class="mb-profile lm-prof">{photo}<h1>{_e(me.get("name") or "Me")}</h1>'
           f'<p class="lm-pmeta">{_e(church)}{" · " + _e(me.get("email")) if me.get("email") else ""}</p>'
           f'<p class="mb-photo-note" id="mb-photo-note" role="status">{_e(note)}</p>{remove}</div>{flash}')
    years = "".join(
        f'<a href="/my/me?year={y}#mp-giving"{" aria-current=\"page\"" if y == year else ""}>{y}</a>'
        for y in range(this_year, this_year - 4, -1))
    give = f'<a class="lm-btn sm" href="{_e(give_url)}">Give</a>' if give_url else ""
    extra = ""
    if gifts is None:
        total = ""
        extra = lp.note("Your giving couldn't load just now. Your gifts are safe — please try again in a moment.", err=True)
    elif not gifts:
        total = f'<p class="lm-gnone">No gifts recorded for {year}.</p>'
    else:
        total = f'<p class="lm-total">{money(sum(g["amount"] for g in gifts))}</p>'
        items = "".join(
            f'<li><span>{_e(_day(g["date"]))} · {_e(g["fund"])}{" (refunded)" if g["refunded"] else ""}</span>'
            f'<span>{money(g["amount"])}</span></li>' for g in gifts)
        extra = (f'{_month_bars(gifts, year, this_year)}'
                 f'<details class="mb-each"><summary>See each gift ({len(gifts)})</summary><ul class="mp-gifts">{items}</ul></details>'
                 f'<a class="lm-more" href="/my/statement?year={year}" aria-label="{year} statement">{year} statement</a>')
    giving = (f'<section class="lm-megive" aria-labelledby="mp-giving"><div class="lm-gtop"><div>'
              f'<span class="lm-kicker" id="mp-giving">Your giving · {year}</span>{total}</div>{give}</div>'
              f'{extra}<nav class="mp-years lm-years" aria-label="Year">{years}</nav></section>')

    def door(href: str, title: str) -> str:
        return f'<a class="lm-li" href="{href}"><b>{title}</b>{lp.ic("chevron", 18)}</a>'
    doors = [door("/my/events", "Coming up")]
    if serving:
        doors.append(door("/my/serving", "My serving"))
    doors.append(door("/my/groups", "My groups"))
    if msgs_on or inbox:
        doors.append(door("/my/messages", "Messages"))
    doors.append(door("/my/prayer", "Prayer"))
    # Look 5.1: where the feed's Save goes (member_feed_more, /my/news/saved).
    if cfu.is_church(biz):
        doors.append(door("/my/news/saved", "Saved posts"))
    if asks:
        doors.append(door("/my/ask", "Ask the church"))
    if documents:
        doors.append(door("/my/documents", "Church documents"))
    if give_url:
        doors.append(door("/my/gifts", "Recurring gifts"))
    if notes_on:
        doors.append(door("/my/notifications", "Notifications"))
    doors.append(door("/my/details", "My details"))
    if cfu.is_church(biz):
        doors.append(door("/my/me/celebrations", "Celebrations"))
    if pictures:
        doors.append(door("/my/pictures", "Pictures in the app"))
    switch = ('<form method="post" action="/my/person"><input type="hidden" name="cid" value="">'
              '<button class="lm-txtbtn" type="submit">Not you? Choose someone else in your household</button></form>'
              if len(people) > 1 else "")
    life = (f'<div class="lm-lst">{"".join(doors)}</div>'
            f'<div class="lm-out mp-noprint">{switch}<form method="post" action="/my/signout">'
            f'<button class="lm-txtbtn" type="submit">Sign out</button></form></div>')
    import member_lumen_look as mll
    look = mll.control(mll.here(), palette_for(biz, site)["bg"])
    # Putting the app on the home screen and turning on phone alerts: the
    # cards that were at the foot of Home (Kevin's Home plan, 2026-11-21,
    # moved them here). Each shows itself only where it can help
    # (member_app_install, member_push).
    import member_app_install as mai
    install = (f'<div class="lm-cards">{mai.install_card((biz.get("name") or "").strip() or "Your church")}'
               f'{member_push.home_card(biz)}</div>')
    return _shell(biz, site, "Me", you + giving + look + install + life, tab="me", who=me,
                  script=script + mll.script())


def render_statement(biz: Dict[str, Any], site, stmt: Dict[str, Any],
                     who: Optional[Dict[str, Any]] = None) -> str:
    year = stmt.get("year")
    if stmt.get("empty"):
        body = (f'<h1>{_e(year)} statement</h1><p class="mp-muted">No gifts are recorded for you in {_e(year)}.</p>'
                '<p><a href="/my/me">Back to Me</a></p>')
        return _shell(biz, site, f"{year} statement", body, tab="me", who=who)
    rows = "".join(
        f'<tr><td>{_e(_day(g["date"]))}</td><td>{_e(g["fund"])}{" (refunded)" if g.get("refunded") else ""}</td>'
        f'<td class="n">{money(g["amount"])}</td></tr>' for g in stmt.get("gifts") or [])
    donor = stmt.get("donor") or {}
    body = f"""
<h1>Contribution statement, {_e(year)}</h1>
<p><strong>{_e(stmt.get('organisation') or biz.get('name') or '')}</strong><br>
For {_e(donor.get('name') or '')}{(' · ' + _e(donor.get('email'))) if donor.get('email') else ''}</p>
<table><thead><tr><th>Date</th><th>Fund</th><th class="n">Amount</th></tr></thead><tbody>{rows}</tbody>
<tfoot><tr><th colspan="2">Total</th><th class="n">{money(float(stmt.get('total') or 0))}</th></tr></tfoot></table>
<p style="margin-top:16px">{_e(stmt.get('declaration') or '')}</p>
<p class="mp-muted">{_e(stmt.get('disclaimer') or '')}</p>
<p class="mp-muted">Prepared {_e(_day(stmt.get('generated_on') or ''))}.</p>
<div class="mp-noprint mp-row">
  <button class="mp-go" type="button" id="mp-print">Print or save as PDF</button>
  <a class="mp-link" href="/my/me?year={_e(year)}">Back to Me</a>
</div>"""
    script = "<script>document.getElementById('mp-print').addEventListener('click',function(){window.print();});</script>"
    return _shell(biz, site, f"{year} statement", body, script=script, tab="me", who=who)


def _day(iso: str) -> str:
    try:
        d = date.fromisoformat(str(iso)[:10])
        return f"{d.strftime('%b')} {d.day}, {d.year}"
    except ValueError:
        return str(iso or "")


# ─── GET (called from public_site.subdomain_catch_all) ───────────────


def _page(content: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(content=content, status_code=status, headers=_SECURE_HEADERS)


def _year_arg(request: Request, this_year: int) -> int:
    try:
        y = int(request.query_params.get("year") or this_year)
    except ValueError:
        return this_year
    return y if 2000 <= y <= this_year else this_year


async def serve(request: Request, path: str) -> HTMLResponse:
    church = await asyncio.to_thread(_church_for_request, request)
    if not church:
        raise HTTPException(404, "Not found")
    biz, site = church["business"], church["site"]
    sub = path.rstrip("/") or "/my"
    if sub == "/my/preview":
        return await asyncio.to_thread(_open_preview, request, biz, site)
    # The owner's preview works before the page is switched on.
    if not portal_active(biz) and not _previewing(request, biz):
        return _page(render_unavailable(biz, site), 404)
    # Installing the page as an app (member_app_install.py): the manifest,
    # icons, service worker and offline page need no sign-in.
    import member_app_install as mai
    if mai.is_asset(sub):
        # Drawn off the event loop: an opening screen is a large picture.
        return await asyncio.to_thread(mai.serve_asset, biz, site, sub)
    if sub == "/my/offline":
        return _page(mai.render_offline(biz, site))
    sess = await asyncio.to_thread(_session_for, request, church)
    # The new look (member_lumen: MEMBER_LUMEN), decided once for this page.
    import member_lumen
    await member_lumen.decide(request, {"business": biz, "session": sess})
    if member_lumen.here():
        # ...and the member's look in it (member_lumen_look: no read).
        import member_lumen_look
        member_lumen_look.decide(request, sess, biz)
        # ...and Connect and Find a group, redesigned (member_connect_look:
        # CONNECT_LOOK; a read only for the platform owner under preview).
        import member_connect_look
        await member_connect_look.decide({"business": biz, "session": sess})
        # ...and Messages, redesigned (member_messages_look: MSG_LOOK; a
        # read only for the platform owner under preview, or under owner).
        import member_messages_look
        await member_messages_look.decide({"business": biz, "session": sess})
    # ...and whether a message plays on while they move around (member_mini:
    # MEMBER_MINI_PLAYER; only in the new look, no read).
    import member_mini
    await member_mini.decide(sess, biz)
    if sess and sess.get("me") and not sess.get("unavailable"):
        # Church, Youth or Kids (member_spaces): a teen is always in Youth;
        # anyone else in the space they switched to, if it's theirs.
        import member_spaces as msp
        # A member who holds a church role (or is asked to) gets the Lead
        # tab (member_portal_lead), in Church; one on a board, the Board tab
        # (member_portal_board). The owner's preview never does. Read
        # alongside the space, not after it: every tab waits on all three.
        import church_follow_up as cfu
        import member_portal_board as mpb
        may_lead = not sess.get("preview") and cfu.is_church(biz) and not msp.is_youth(sess["me"])
        # What's unread in Messages, for the header's one count (church
        # threads; never for a chat's or the live page's poll).
        import member_portal_threads as mpt
        counted = "/feed" not in sub and not sub.startswith("/my/photo/") and not (
            sub.startswith("/my/moment/") and sub.endswith("/photo"))
        # The new look's bell (member_lumen.bell_dot), read alongside the rest
        # and only for someone who sees the new look.
        lumen_bell = counted and member_lumen.here()
        ctx, lead, board, unread, bell = await asyncio.gather(
            msp.resolve_async(biz["id"], sess["me"], request.cookies.get(msp.COOKIE) or ""),
            _leads(biz["id"], str(sess["me"]["id"]), biz, sess["me"], kept=True) if may_lead else _nothing(),
            mpb.on_board(biz, sess["me"], kept=True) if may_lead else _nothing(),
            mpt.counts(biz, sess["me"]) if counted else _nothing(),
            asyncio.to_thread(member_lumen.bell_dot, biz, sess["me"]) if lumen_bell else _nothing())
        member_lumen.BELL.set(bool(bell))
        if may_lead and ctx.get("space", "church") == "church":
            ctx = dict(ctx, lead=lead, board=board)
        msp.CURRENT.set(ctx)
        mpt.BADGE.set(int(unread["total"]) if unread and mpt._in_church(ctx) else None)
        mpt.NOW.set(unread if unread and mpt._in_church(ctx) else None)
    resp = await _serve_page(request, church, sess, sub)
    if sess and sess.get("preview") and isinstance(resp, HTMLResponse):
        import member_portal_preview as pv
        resp = _page(pv.mark(resp.body.decode("utf-8"), (sess["me"] or {}).get("name") or ""), resp.status_code)
    # The mini player's frame (member_mini): its own site's frame may show the
    # page, for someone the switch shows it to; every other answer as it was.
    return member_mini.allow_frame(request, resp)


async def _nothing():
    return None


async def _leads(business_id: str, me_id: str, biz: Optional[Dict[str, Any]] = None,
                 me: Optional[Dict[str, Any]] = None, *, kept: bool = False) -> bool:
    """Whether this member gets the Lead tab (_read_leads). kept=True (every
    page's tab bar, serve()) keeps the answer a minute per member
    (member_cache.TAB_SECONDS): the longest chain of reads on every page, for
    an answer that only draws the tab bar (the Lead pages read who may see
    what on their own). A "no" is kept only when the role and group reads
    both answered: a failed read is asked again on the next page."""
    import member_cache
    key = (str(business_id), str(me_id), "lead")
    if kept:
        hit, got = member_cache.tabs.get(key)
        if hit:
            return got
    got, known = await _read_leads(business_id, me_id, biz, me)
    if kept and (got or known):
        member_cache.tabs.put(key, got, tag=str(business_id))
    return got


async def _read_leads(business_id: str, me_id: str, biz: Optional[Dict[str, Any]] = None,
                      me: Optional[Dict[str, Any]] = None) -> Tuple[bool, bool]:
    """(whether this member gets the Lead tab, whether the role and group
    reads both answered). The Lead tab: a church role, held or asked
    (church_follow_up), or a group they lead (group_lead: their group lives
    on the Lead tab). Both read at once. With Who sees what on, it's the
    Serve tab, for every part: a place on a Sunday team too, or a kids room.
    A task the office handed them (church_leader_tasks) gives it too, and so
    does a place on the leaders schedule (church_schedule.section: someone in
    the office who leads nothing else still reaches Dates). That one costs no
    read here: it answers from what church_schedule keeps a minute. So does
    leading or overseeing a department (church_week.entry: My department on
    Sundays), from who heads one, kept a minute a church."""
    import church_follow_up as cfu
    import group_lead
    roles, led = await asyncio.gather(asyncio.to_thread(cfu.roles_for, business_id, me_id),
                                      asyncio.to_thread(group_lead.led_groups, business_id, me_id))
    known = roles is not None and led is not None
    if roles or led:
        return True, known
    # The rest answer "nothing" for a failed read too (a task, a place on the
    # schedule, a serving part): each runs where sb_clients can count its
    # failed reads, so a "no" behind one of them is never kept.
    if biz is not None:
        import church_leader_tasks
        got, failed = await asyncio.to_thread(_counted, church_leader_tasks.section, biz, me_id)
        known = known and not failed
        if got is not None:
            return True, known
        import church_schedule
        got, failed = await asyncio.to_thread(_counted, church_schedule.section, biz, me_id)
        known = known and not failed
        if got is not None:
            return True, known
        # A department's leader or overseer on the leaders map (My department,
        # church_week.entry): one who holds no role and leads nothing else
        # still reaches their department's week. Kept a minute a church.
        import church_week
        got, failed = await asyncio.to_thread(_counted, church_week.entry, biz, me_id)
        known = known and not failed
        if got:
            return True, known
    import member_app_ui
    if biz is None or not member_app_ui.serve_mode():
        return False, known
    import member_portal_lead
    parts, failed = await asyncio.to_thread(_counted, member_portal_lead.parts, biz, me_id, (me or {}).get("email"))
    return bool(parts["serving"] or parts["kids"] or parts["team"]), known and not failed


def _counted(fn, *args):
    """(fn(*args), whether any database read inside it failed), in this one
    thread (sb_clients.failures)."""
    before = sb_clients.failures()
    got = fn(*args)
    return got, sb_clients.failures() != before


def _open_preview(request: Request, biz: Dict[str, Any], site) -> HTMLResponse:
    """The owner's one-time preview link: trade it for an hour-long
    preview cookie and land on Home. An expired or used link says so."""
    import member_portal_preview as pv
    claims = (pv.redeem_link_token(biz["id"], str(request.query_params.get("t") or ""))
              if portal_eligible(biz) else None)
    if not claims:
        return _page(_shell(biz, site, "Preview", """
<div class="mp-card"><h1>This preview link has expired</h1>
<p class="mp-muted">Preview links work once, for two minutes. Open a new one from Settings → Member page in the app.</p></div>"""), 410)
    # "Change pictures" in Settings → Member page opens the preview on the
    # app's pictures (member_app_pictures); any other link lands on Home.
    to = "/my/pictures" if request.query_params.get("next") == "pictures" else "/my"
    resp = RedirectResponse(to, status_code=303, headers=_SECURE_HEADERS)
    pv.set_cookie(resp, pv.mint_session(biz["id"], claims["cid"], claims.get("own") or ""))
    return resp


async def _serve_page(request: Request, church: Dict[str, Any], sess, sub: str):
    biz, site = church["business"], church["site"]
    if sess and sess.get("unavailable"):
        return _page(render_try_again(biz, site), 503)
    if not sess:
        if sub == "/my/join":
            # New here? Join (member_join): someone the church doesn't have yet.
            import member_join as mj
            if not sign_in_open(biz):
                return _page(render_signin_paused(biz, site))
            if mj.join_open(biz):
                return _page(render_join(biz, site))
        if sub != "/my":
            return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
        if not sign_in_open(biz):
            return _page(render_signin_paused(biz, site))
        return _page(render_signin(biz, site))
    if sub == "/my/join":
        return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
    if not sess["me"]:
        return _page(render_choose(biz, site, sess["people"]))
    me, this_year = sess["me"], date.today().year
    year = _year_arg(request, this_year)
    # The owner's preview fills what the church hasn't added yet with
    # tagged samples (member_app_samples); a member never sees one.
    import member_app_samples as samples
    preview = bool(sess.get("preview"))

    def fill(found, kind):
        return samples.fill(found, kind, preview)
    if sub == "/my/space":
        import member_spaces as msp
        ctx = msp.CURRENT.get() or {}
        to = str(request.query_params.get("to") or "")
        resp = RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
        if to in (ctx.get("options") or []):
            resp.set_cookie(msp.COOKIE, to, max_age=SESSION_TTL_SECONDS, path=COOKIE_PATH, httponly=True,
                            secure=True, samesite="lax")
        return resp
    if sub.startswith("/my/photo/"):
        import member_photos as ph
        from fastapi.responses import Response
        cid = sub[len("/my/photo/"):]
        if not UUID_RE.match(cid):
            return Response(status_code=404, headers=_SECURE_HEADERS)
        link = await asyncio.to_thread(ph.link_for, biz["id"], cid, str(me["id"]))
        if link is None:
            return Response(status_code=503, headers=_SECURE_HEADERS)
        if not link:
            return Response(status_code=404, headers=_SECURE_HEADERS)
        return RedirectResponse(link, status_code=302,
                                headers={**_SECURE_HEADERS, "Cache-Control": "private, max-age=600"})
    # A leader's moment's photo (member_moments): for whoever may see it.
    if sub.startswith("/my/moment/") and sub.endswith("/photo"):
        import member_moments as mmo
        return await mmo.photo(biz, me, sub[len("/my/moment/"):-len("/photo")])
    if sub == "/my/statement":
        import giving_statements
        gs = (biz.get("settings") or {}).get("giving") or {}
        try:
            stmt = await asyncio.to_thread(
                giving_statements.statement_for_contact, biz["id"], me["id"], year,
                org_name=biz.get("name"),
                goods_and_services=(gs.get("goods_and_services") if isinstance(gs, dict) else None) or "none")
        except Exception:
            logger.warning("member statement read failed", exc_info=True)
            return _page(_shell(biz, site, "Statement", '<p class="mp-err" role="alert">Your statement '
                                "couldn't load just now. Please try again in a moment.</p>"
                                '<p><a href="/my/me">Back to Me</a></p>', tab="me", who=me), 503)
        return _page(render_statement(biz, site, stmt, who=me))
    # Part 2 (member_portal_church.py): coming up, prayer, my details.
    import member_portal_church as mpc
    import member_portal_sermons as mps
    # The church's news (member_portal_news): the feed and one post with its
    # comments. The owner's preview reads it; nothing saves.
    if sub == "/my/news" or sub.startswith("/my/news/"):
        import member_portal_news as mpn
        out = await mpn.serve(request, biz, site, me, sub)
        if isinstance(out, tuple):
            return _page(out[0], out[1])
        return out
    if sub.startswith("/my/events/") and sub.endswith(".ics"):
        # One event for the phone's calendar (Coming up's Add to calendar,
        # member_connect_look): only one this person can see, only where the
        # redesign links to it; anything else goes back to Coming up.
        import member_connect_look as mcx
        if mcx.here():
            occ = fill(await asyncio.to_thread(mpc.upcoming_for, biz["id"], me), "occasions")
            out = mcx.ics_response(biz, occ, sub[len("/my/events/"):-len(".ics")], _SECURE_HEADERS)
            if out is not None:
                return out
        return RedirectResponse("/my/events", status_code=303, headers=_SECURE_HEADERS)
    if sub == "/my/events":
        occ = fill(await asyncio.to_thread(mpc.upcoming_for, biz["id"], me), "occasions")
        return _page(mpc.render_events(biz, site, request, occ, who=me))
    if sub == "/my/prayer":
        return _page(mpc.render_prayer(biz, site, request, who=me))
    # Ask the church (member_asks.py): only the asks the church turned on,
    # each landing in the office queue that already handles it.
    if sub == "/my/ask" or sub.startswith("/my/ask/"):
        import member_asks
        out = await member_asks.serve(request, biz, site, me, sub)
        if isinstance(out, tuple):
            return _page(out[0], out[1])
        return out
    # I'm new here (member_im_new.py): the redesign's Connect "Your next
    # step", behind MEMBER_LUMEN and MEMBER_IM_NEW.
    if sub == "/my/new":
        import member_im_new
        out = await member_im_new.serve(request, church, sess, me)
        if isinstance(out, tuple):
            return _page(out[0], out[1])
        return out
    # The church's conversation and a group's notes (member_portal_threads,
    # church_threads), inside Messages; /my/inbox itself goes to Messages.
    # Only while CHURCH_THREADS is open here.
    if sub == "/my/inbox" or sub.startswith("/my/inbox/"):
        import member_portal_threads as mpt
        out = await mpt.serve(request, biz, site, me, sub, preview=preview)
        if isinstance(out, tuple):
            return _page(out[0], out[1])
        return out
    # The church's documents (member_portal_documents, M-17): what the
    # office wrote for everyone and for the teams they serve on.
    if sub == "/my/documents" or sub.startswith("/my/documents/"):
        import member_portal_documents as mpd
        out = await mpd.serve(request, biz, site, me, sub, preview=preview)
        if isinstance(out, tuple):
            return _page(out[0], out[1])
        return out
    if (sub == "/my/lead" or sub.startswith("/my/lead/")) and not preview:
        import church_follow_up as cfu
        import member_portal_lead as mpl
        if not cfu.is_church(biz):
            return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
        html, status = await mpl.serve(request, biz, site, me, sub)
        return _page(html, status)
    if sub in ("/my/groups", "/my/classes", "/my/messages", "/my/directory") or sub.startswith("/my/messages/"):
        # Connect's Classes tab: when the church has a published class, when
        # this member is in a private one, or in the owner's preview
        # (member_portal_classes).
        import member_portal_classes as mcl
        mcl.TAB.set(preview or await asyncio.to_thread(mcl.tab_on, biz["id"], me))
    # The member directory (member_directory.py): served only while the
    # church has it on, and only in Church (never in Youth or Kids, even
    # for an adult leader who switched there).
    if sub == "/my/directory":
        import member_directory as mdir
        import member_messages_look as mml
        import member_spaces as msp
        if mml.here():
            # Messages, redesigned: the directory lives in New message now.
            return RedirectResponse("/my/messages/new", status_code=303, headers=_SECURE_HEADERS)
        if not mdir.church_on(biz) or (msp.CURRENT.get() or {}).get("space", "church") != "church":
            return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
        html, status = await mdir.serve(request, biz, site, me)
        return _page(html, status)
    if sub == "/my/classes":
        import member_portal_classes as mcl
        data = fill(await asyncio.to_thread(mcl.classes_for, biz["id"], me), "classes")
        return _page(mcl.render_classes(biz, site, request, data, who=me))
    if sub == "/my/messages" or sub.startswith("/my/messages/"):
        import member_portal_messaging as mpm
        out = await mpm.serve(request, biz, site, me, sub)
        if isinstance(out, tuple):
            return _page(out[0], out[1])
        return out
    if sub.startswith("/my/groups/live/"):
        import member_portal_group_live as mgl
        sid = sub[len("/my/groups/live/"):]
        if not UUID_RE.match(sid):
            return RedirectResponse("/my/groups", status_code=303, headers=_SECURE_HEADERS)
        s = await asyncio.to_thread(mgl.session, biz["id"], sid)
        g = m = False
        if s:
            g, m = await asyncio.gather(asyncio.to_thread(mgl.group, biz["id"], s["group_id"]),
                                        asyncio.to_thread(mgl.membership, biz["id"], s["group_id"], me["id"]))
        html, status = mgl.render_meeting(biz, site, me, s, g, m)
        return _page(html, status)
    if sub == "/my/groups":
        import member_portal_messaging as mpm
        # The All group leaders room's door, for the people in it, read
        # alongside the groups (render_groups shows it only when they loaded).
        import sunday_serving as ssv
        data, room, serving = await asyncio.gather(
            asyncio.to_thread(mpc.groups_for, biz["id"], me),
            asyncio.to_thread(mpm.in_leaders_room, biz["id"], str(me["id"])) if mpm.turned_on(biz) else _nothing(),
            asyncio.to_thread(ssv.serves, biz, str(me["id"])))
        data = fill(data, "groups")
        return _page(mpc.render_groups(biz, site, request, data, who=me, room=bool(room), serving=bool(serving)))
    # A group's own page (member_portal_groups): Home, Board, People. The
    # owner's preview reads it as the member they chose; nothing saves.
    if sub.startswith("/my/groups/"):
        import member_portal_groups as mpg
        html, status = await mpg.serve(request, biz, site, me, sub)
        return _page(html, status)
    # The app's pictures (member_app_pictures): the owner, from a preview,
    # and the people the owner named; nobody else sees these pages.
    import member_app_pictures as mapic
    can_picture = bool(mapic.may_edit(sess, biz))
    if sub in ("/my/pictures", "/my/pictures/spot"):
        if not can_picture:
            return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
        import devotionals as devs_mod
        occ_all, groups_all, devs_all = await asyncio.gather(asyncio.to_thread(mpc.upcoming_for, biz["id"], me),
                                                             asyncio.to_thread(mapic.church_groups, biz["id"]),
                                                             asyncio.to_thread(devs_mod.catalog, biz["id"]))
        if sub == "/my/pictures":
            return _page(mapic.render_list(biz, site, request, me, occ_all, groups_all, devs_all))
        spot = mapic.find_spot(biz, str(request.query_params.get("key") or ""), occ_all, groups_all, devs_all)
        if not spot:
            return RedirectResponse("/my/pictures", status_code=303, headers=_SECURE_HEADERS)
        if spot["key"] == "pastor":
            # Meet the pastor's spot: with nothing chosen, their own photo or their initials (member_pastor).
            import member_pastor
            p = await asyncio.to_thread(member_pastor.who, biz)
            if p:
                spot = {**spot, "own": member_pastor.spot_default(p)}
        return _page(mapic.render_spot(biz, site, request, me, spot))
    if sub == "/my/details":
        import member_directory as mdir
        full, directory, flags = await asyncio.gather(asyncio.to_thread(mpc.load_me, biz["id"], me["id"]),
                                                      asyncio.to_thread(mdir.details_block, biz, str(me["id"])),
                                                      asyncio.to_thread(mdir.flagged, biz["id"], [str(me["id"])]))
        if not full:
            return _page(render_try_again(biz, site), 503)
        # A child's or a teen's birthday is the office's to change (mpc.birthday_kept).
        return _page(mpc.render_details(biz, site, request, full, directory, kept=mpc.birthday_kept(full, flags)))
    if sub == "/my/notifications":
        import member_push
        import group_chat_notify as gcn
        # The redesign's "Your alerts" (member_alerts): the recent list on
        # top, read only here and only while the redesign shows it.
        import member_alerts
        show = member_alerts.shown()
        reads = [asyncio.to_thread(member_push.turned_off, biz["id"], me["id"]),
                 asyncio.to_thread(member_push.quiet_prefs, biz["id"], me["id"]),
                 asyncio.to_thread(gcn.my_chats, biz, str(me["id"]))]
        if show:
            reads += [asyncio.to_thread(member_alerts.recent_alerts, biz, me["id"]),
                      asyncio.to_thread(member_alerts.seen_at, biz, me["id"]),
                      asyncio.to_thread(member_alerts.zone_of, biz)]
        got = await asyncio.gather(*reads)
        off, quiet, chats = got[0], got[1], got[2]
        recent = None
        if show:
            rows, seen, zone = got[3], got[4], got[5]
            recent = member_alerts.render_recent(rows, zone=zone, seen=seen)
            # Opening the page marks everything seen; the owner's preview
            # never writes, and a list that couldn't load wasn't seen.
            if rows is not None and not preview:
                member_alerts.mark_seen_later(biz, me["id"])
                # ...so the bell on this very page has no dot either.
                import member_lumen
                member_lumen.BELL.set(False)
        return _page(member_push.render_page(biz, site, request, me, off, quiet, chats, recent=recent))
    from giving_router import giving_is_active
    # Giving opens inside the app (2026-10-14): /my/give is the give
    # page's own form in the app's look, the member's name and email filled.
    give_url = "/my/give" if giving_is_active(biz) else ""
    if sub == "/my/give":
        if not give_url:
            # Give is always a tab (Kevin, 2026-10-15): before online
            # giving is on, it says how to give instead.
            return _page(render_give_off(biz, site, me, preview=preview))
        full = await asyncio.to_thread(mpc.load_me, biz["id"], me["id"]) or me
        return _page(render_give(biz, site, full, preview=preview))
    # A giver's own recurring gifts (member_portal_gifts.py).
    if sub == "/my/gifts":
        import member_portal_gifts as mpg
        full = await asyncio.to_thread(mpc.load_me, biz["id"], me["id"]) or me
        mine = await mpg.recurring_gifts(biz, full.get("email") or "")
        return _page(mpg.render_gifts(biz, site, request, full, mine, give_url),
                     503 if mine is None else 200)
    # Live, inside the app (member_portal_live.py).
    if sub in ("/my/live", "/my/live/feed"):
        import live_router as lr
        import member_portal_live as mpl
        from fastapi.responses import JSONResponse
        if sub == "/my/live/feed":
            try:
                v = int(request.query_params.get("v") or -1)
            except ValueError:
                v = -1
            data = await asyncio.to_thread(mpl.feed, biz["id"], me, v, request.query_params.get("n") == "1")
            return JSONResponse(data, status_code=503 if data.get("error") else 200, headers=_SECURE_HEADERS)
        cur = await asyncio.to_thread(lr.current, biz["id"])
        if cur:
            # The live room (LIVE_ROOM) also shows how many are here and,
            # on a computer, what's coming up: read beside the rest.
            room = mpl.room_for(preview)
            msgs, here_me, muted_me, here_n, occ = await asyncio.gather(
                asyncio.to_thread(lr.messages, biz["id"], cur["id"], False, mpl.FEED_LIMIT),
                asyncio.to_thread(mpl.i_am_here, biz["id"], cur["id"], me["id"]),
                asyncio.to_thread(mpl.is_muted, biz["id"], cur["id"], me["id"]),
                asyncio.to_thread(mpl.here_count, biz["id"], cur["id"]) if room else asyncio.sleep(0),
                asyncio.to_thread(mpc.upcoming_for, biz["id"], me) if room else asyncio.sleep(0))
            if room:
                from giving_router import giving_is_active
                pinned = await asyncio.to_thread(mpl.pinned_row, biz["id"], cur,
                                                 mpl.feed_rows(msgs or [], me["id"]), me["id"])
                return _page(mpl.render_room(biz, site, request, me, cur, msgs=msgs, here_me=here_me,
                                             muted_me=muted_me, here_n=here_n, occasions=fill(occ, "occasions"),
                                             give=mpl.give_choices(biz) if giving_is_active(biz) else None,
                                             pinned=pinned))
            return _page(mpl.render_live(biz, site, request, me, cur, msgs=msgs, here_me=here_me, muted_me=muted_me))
        occ, lib = (None, None)
        if cur == {}:
            occ, lib = await asyncio.gather(asyncio.to_thread(mpc.upcoming_for, biz["id"], me),
                                            asyncio.to_thread(mps.load_library, biz["id"]))
            occ, lib = fill(occ, "occasions"), fill(lib, "library")
        return _page(mpl.render_live(biz, site, request, me, cur, occasions=occ, library=lib),
                     503 if cur is None else 200)
    # The Bible (member_portal_bible.py).
    if sub == "/my/bible" or sub.startswith("/my/bible/"):
        import member_portal_bible as mpb
        return await mpb.serve(request, biz, site, me, sub, preview=preview)
    # Sermons, inside the app (member_portal_sermons.py).
    if sub == "/my/sermons" or sub.startswith("/my/sermons/"):
        rest = sub[len("/my/sermons"):].strip("/")
        import member_portal_bible as mpb
        import member_lumen
        lumen = member_lumen.page()
        if not rest:
            series = str(request.query_params.get("series") or "")
            # Watch leads with live, or the next gathering: all three at once.
            # The new look also shows the church's weekly service time
            # (member_lumen_watch.service_slot: kept ten minutes).
            import live_router as lr
            import member_lumen_watch as mlw
            # The new look's search (?q=, member_lumen_watch.search_page) filters
            # this same library: no read of its own, and no service time.
            q = request.query_params.get("q") if lumen else None
            lib, live, occ, service = await asyncio.gather(
                asyncio.to_thread(mps.load_library, biz["id"]), asyncio.to_thread(lr.current, biz["id"]),
                asyncio.to_thread(mpc.upcoming_for, biz["id"], me),
                asyncio.to_thread(mlw.service_slot, biz)
                if lumen and not series and request.query_params.get("view") != "series" and q is None else _nothing())
            lib, occ = fill(lib, "library"), fill(occ, "occasions")
            extra = ({"view": str(request.query_params.get("view") or ""), "service": service,
                      "show_all": request.query_params.get("all") == "1", "q": q} if lumen else {})
            return _page(mps.render_library(biz, site, me, lib, series if UUID_RE.match(series) else "",
                                            bible=mpb.prefs(request)[0], live=live or None,
                                            next_occ=(occ or [None])[0], **extra),
                         200 if lib is not None else 503)
        lib = fill(await asyncio.to_thread(mps.load_library, biz["id"]), "library")
        extra = {}
        if lumen and lib is not None and UUID_RE.match(rest):
            # A message with questions shows "Talk about it in <group>" for a
            # group whose chat is open to the member (kept a minute).
            import member_lumen_watch as mlw
            s = next((x for x in lib["sermons"] if str(x["id"]) == rest), None)
            groups = (await asyncio.to_thread(mlw.talk_groups, biz, me)
                      if s and mlw.questions(s.get("questions")) else [])
            extra = {"listen": request.query_params.get("listen") == "1", "groups": groups}
        page = (mps.render_sermon(biz, site, me, lib, rest, give_url, bible=mpb.prefs(request)[0], **extra)
                if UUID_RE.match(rest) else None)
        if page is None:
            return RedirectResponse("/my/sermons", status_code=303, headers=_SECURE_HEADERS)
        return _page(page, 200 if lib is not None else 503)
    # Me → Celebrations (member_portal_celebrations): what the church celebrates.
    if sub == "/my/me/celebrations":
        import member_portal_celebrations as mcl
        html, status = await mcl.serve_me(request, biz, site, me)
        return _page(html, status)
    if sub == "/my/me":
        try:
            gifts: Optional[List[Dict[str, Any]]] = await asyncio.to_thread(gifts_for, biz["id"], me["id"], year)
        except Exception:
            logger.warning("member giving read failed", exc_info=True)
            gifts = None
        import sunday_serving as ssv
        serving = await asyncio.to_thread(ssv.serves, biz, str(me["id"]))
        import member_portal_documents as mpd
        return _page(render_me(biz, site, me=me, people=sess["people"], year=year, gifts=gifts,
                               give_url=give_url, this_year=this_year, flash=mpc._flash(request),
                               pictures=can_picture, serving=serving, asks=await _ask_entry(biz, me),
                               inbox=await _inbox_entry(biz),
                               documents=await asyncio.to_thread(mpd.entry, biz, me)))
    # The church's reading plan (reading_plans.py, member_portal_reading.py).
    import reading_plans as rp
    import member_portal_reading as mpr
    if sub == "/my/reading":
        plan = rp.current(biz)
        done = await asyncio.to_thread(rp.read_days, biz["id"], me["id"], plan) if plan else set()
        return _page(mpr.render_page(biz, site, request, me, done), 503 if done is None else 200)
    if sub.startswith("/my/kids/"):
        import member_spaces_kids as mk
        return await mk.serve(request, church, me, sub)
    # Sunday check-in (member_portal_checkin.py): the code on the welcome
    # slide opens the church's /here, which lands here.
    if sub == "/my/here":
        import church_checkin as cc
        import member_portal_checkin as mpk
        c = await asyncio.to_thread(cc.card, biz, me)
        return _page(mpk.render_page(biz, site, request, me, c), 503 if c.get("state") == "error" else 200)
    # My serving (ChurchSavvy Planning: sunday_serving.py, member_portal_serving.py).
    if sub == "/my/serving" or sub.startswith("/my/serving/"):
        import member_portal_serving as mpsv
        return await mpsv.serve(request, church, me, sub)
    # Get paid back, under Serve (church_checks.py, member_portal_checks.py).
    if sub == "/my/paid-back" or sub.startswith("/my/paid-back/"):
        import member_portal_checks as mpck
        return await mpck.serve(request, church, me, sub, preview=preview)
    # The Board tab, and the board's money yes (church_board.py,
    # church_money_levels.py, member_portal_board.py).
    if sub == "/my/board" or sub.startswith("/my/board/"):
        import member_portal_board as mpb
        return await mpb.serve(request, church, me, sub, preview=preview)
    # Meet the pastor (member_pastor), in the new look: whoever holds the
    # church's senior role. Today's look has no such page (to Home, as any
    # page it doesn't know).
    if sub == "/my/pastor":
        import member_lumen
        import member_pastor
        p = await asyncio.to_thread(member_pastor.who, biz) if member_lumen.page() else None
        if not p:
            return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
        write = await asyncio.to_thread(member_pastor.may_message, biz, me, p["id"])
        return _page(member_pastor.render_page(biz, site, request, me, p, can_edit=can_picture, write=write,
                                               edit=request.query_params.get("edit") == "pictures"))
    # Connect, the people hub, in the new look (member_portal_lumen); today's
    # look has Groups there instead.
    if sub == "/my/connect":
        import member_lumen
        if not member_lumen.page():
            return RedirectResponse("/my/groups", status_code=303, headers=_SECURE_HEADERS)
        import member_portal_lumen as mlp
        data, new_card = await asyncio.gather(mlp.connect_data(biz, me, preview=preview),
                                              asyncio.to_thread(member_lumen.new_here_card, biz, me))
        return _page(mlp.render_connect(biz, site, request, me, data, new_card=new_card or ""))
    # A member's post (member_posts): the new look's composer. The owner's
    # preview shows it (nothing saves) with the church's posting switch.
    # A pastor's or a leader's own moment (member_moments): the composer, in
    # the new look, for someone who may post, once its tables are there.
    if sub == "/my/moment/new":
        import member_lumen
        import member_moments as mmo
        if not member_lumen.page():
            return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
        html, status = await mmo.serve(request, biz, site, me)
        if status == 303:
            return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
        return _page(html, status)
    if sub == "/my/post":
        import member_lumen
        if not member_lumen.page():
            return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
        import member_posts
        html, status = await member_posts.serve(request, biz, site, me,
                                                owner=bool(str(mapic.may_edit(sess, biz) or "").startswith("owner:")))
        return _page(html, status)
    if sub != "/my":
        return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
    import live_router as lr
    import member_portal_devotionals as mpd
    import member_spaces as msp
    import church_follow_up as cfu
    ctx = msp.CURRENT.get() or {}
    space = ctx.get("space")
    today = rp.today_for(biz)

    async def checkin_card():
        # While Sunday check-in is open its card leads Home (church_checkin).
        # The new look also keeps what it was drawn from: its Up next card
        # carries check-in, and its greeting the service's day and time.
        import church_checkin as cc
        import member_portal_checkin as mpk
        try:
            import member_lumen
            if member_lumen.page():
                c = await asyncio.to_thread(cc.card, biz, me)
                return mpk.lumen_card(c, request), c
            return mpk.home_card(await asyncio.to_thread(cc.card, biz, me), request)
        except Exception:
            logger.warning("member home: check-in card skipped", exc_info=True)
            return ""
    # Everything Home shows, read at once (one after another, these were
    # most of the wait on every visit to Home).
    import church_news as cn
    import celebrations as cel
    import member_portal_celebrations as mcl
    church_home = space not in ("kids", "youth")
    import sunday_serving as ssv
    import member_lumen
    import member_messages_look as _mml
    lumen_home = member_lumen.page()
    # The new look's Home (member_portal_lumen) reads a little more of the
    # same: the groups with their next gathering and who's coming (kept
    # 30 s; fresh on the page that comes back from their own answer), all of
    # My serving (waiting() reads it anyway), the devotional itself, and
    # whether someone just told the church it's their first time (kept).
    import member_portal_lumen as mlp
    devo_info: Optional[Dict[str, Any]] = {} if lumen_home else None
    fresh = str(request.query_params.get("done") or request.query_params.get("err") or "").startswith("rsvp")
    feed_kw = _feed_previews()
    # Look 5.1's feed also carries the member's groups' posts and prayer
    # requests (member_feed_more: kept 30 s; fresh on the Home that answers
    # their own "I prayed").
    import member_feed_more as mfm
    feed_fresh = str(request.query_params.get("done") or "") in mfm.FRESH_DONE
    # Leaders' own moments (member_moments: the church's kept list, and this
    # member's marks while someone else's shows; read fresh on the Home that
    # follows their own post). Nothing before its tables are there.
    import member_moments as mmo
    moments_fresh = str(request.query_params.get("done") or "") in mmo.FRESH_DONE
    # The church's owner (their preview or their own member record) gets
    # the new look's desk strip on Home (member_portal_lumen.is_owner: no read).
    home_owner = lumen_home and mlp.is_owner(biz, me, str(mapic.may_edit(sess, biz) or "").startswith("owner:"))
    # A leader the office picked to approve good news (news_approvers, no
    # read) gets the strip's good news row too.
    import news_approvers
    home_approver = (lumen_home and not home_owner and not preview
                     and str(me.get("id") or "").lower() in news_approvers.picked(biz))
    (occ, groups, lib, live, done, extras, checkin, posts, news, open_, today_cel, asks, serve_asks, inbox,
     told_us, feed_more, leaders, klass, streams, desk, dir_note) = await asyncio.gather(
        asyncio.to_thread(mpc.upcoming_for, biz["id"], me),
        asyncio.to_thread(mlp.groups_and_next, biz, me, fresh=fresh) if lumen_home
        else asyncio.to_thread(mpc.groups_for, biz["id"], me),
        asyncio.to_thread(mps.load_library, biz["id"]),
        asyncio.to_thread(lr.current, biz["id"]),
        asyncio.to_thread(rp.read_days, biz["id"], me["id"], rp.current(biz)) if today and not lumen_home else _nothing(),
        # Today's devotional, and a reading plan of the member's own when
        # the church has none running (member_portal_devotionals).
        mpd.home_extras(biz, me, preview=preview, church_reading=bool(today), info=devo_info),
        checkin_card() if space not in ("kids", "youth") and cfu.is_church(biz) else _nothing(),
        asyncio.to_thread(msp.posts, biz["id"], "youth") if space == "youth" else _nothing(),
        # "From the church" and the bell (member_portal_news); the new look
        # also asks, after it, whether the member may write to the pastor who
        # posted the word its moments show (member_portal_lumen.news_and_reply:
        # kept ten minutes, only when a pastor posted in the last three days).
        (mlp.news_and_reply(biz, me, feed_kw, preview=preview) if lumen_home else
         asyncio.to_thread(cn.home_view, str(biz["id"]), str(me["id"]), **feed_kw)) if church_home else _nothing(),
        asyncio.to_thread(cn.comments_open, biz) if church_home else _nothing(),
        # "Celebrating today" and the church's once-only question (member_portal_celebrations).
        asyncio.to_thread(cel.today_posts, biz, str(me["id"])) if church_home else _nothing(),
        asyncio.to_thread(mcl.home_asks, biz, me) if church_home and not preview else _nothing(),
        # Asks to serve waiting on this member (member_portal_serving).
        asyncio.to_thread(ssv.home if lumen_home else ssv.waiting, biz, str(me["id"])) if church_home else _nothing(),
        # Messages, while something there is unread (member_portal_threads).
        _inbox_card(biz, me) if church_home else _nothing(),
        mlp.told_and_pastor(biz, me) if lumen_home and church_home else _nothing(),
        mfm.gather(biz, me, fresh=feed_fresh) if lumen_home and church_home else _nothing(),
        mmo.home_data(biz, me, preview=preview, fresh=moments_fresh) if lumen_home and church_home else _nothing(),
        # The class the member is in and hasn't finished, for the new look's
        # moments (member_portal_lumen.my_class: kept two minutes).
        asyncio.to_thread(mlp.my_class, biz, me) if lumen_home and church_home and not preview else _nothing(),
        # Whether the church streams, for Sunday's Watch live (member_portal_lumen
        # .streams: kept ten minutes per church).
        asyncio.to_thread(mlp.streams, biz) if lumen_home and church_home else _nothing(),
        # What waits for the church's owner, for their desk strip
        # (member_portal_lumen.desk_counts: kept a minute; the owner only).
        asyncio.to_thread(mlp.desk_counts, biz) if home_owner and church_home
        else asyncio.to_thread(news_approvers.leader_desk, biz, str(me["id"])) if home_approver and church_home
        else _nothing(),
        # Messages, redesigned: "You're in the church directory", once
        # (member_messages_look.home_note; never in the owner's preview).
        asyncio.to_thread(_mml.home_notes, biz, me) if lumen_home and church_home and not preview and _mml.here()
        else _nothing())
    gnext, serving_info, ck, pastor, week_g, write = None, None, None, None, [], {}
    if lumen_home:
        told_us, pastor = told_us if isinstance(told_us, tuple) else (told_us, None)
        groups, gnext, week_g = groups if isinstance(groups, tuple) else (groups, None, [])
        if church_home:
            news, write = news
        serving_info, serve_asks = serve_asks, (serve_asks or {}).get("asks") or []
        checkin, ck = checkin if isinstance(checkin, tuple) else (checkin, None)
    occ, groups, lib = fill(occ, "occasions"), fill(groups, "groups"), fill(lib, "library")
    devotional, own, own_done = extras
    dir_note = dir_note if isinstance(dir_note, str) else ""
    if own and not today:
        today, done = own, own_done
    if preview and not today:
        today, done = samples.plan_today(), set()
    import member_portal_bible as mpb
    bible, where = mpb.prefs(request)
    if space == "kids":
        import member_spaces_kids as mk
        return await mk.home(request, church, me, occ, mpc._flash(request, occ) or mpr._flash(request))
    if space == "youth":
        return _page(msp.render_youth_home(
            biz, site, me=me, occasions=occ, groups=groups, youth_posts=posts,
            reading=mpr.home_card(today, done), bible=bible, leader=(ctx.get("leader") or {}).get("youth"),
            flash=mpc._flash(request, occ) or mpr._flash(request)))
    checkin = checkin or ""
    import member_portal_news as mpn
    news_posts, news_n = news if news else (None, 0)
    # No news reaches me yet: if I post, Home shows where it will go.
    rights = await asyncio.to_thread(cn.can_post, str(biz["id"]), str(me["id"])) if news_posts == [] else None
    # The owner's way to post the first news moves into their desk strip
    # (the feed keeps it when the strip's counts couldn't be read).
    news_html = mpn.home_block(biz, news_posts, occ, bool(open_), None if home_owner and desk is not None else rights,
                               **({"title": "What's happening", "more": "News", "me": me, "site": site,
                                   "new_n": news_n, "total": (feed_kw.get("count") or {}).get("n"),
                                   "extras": feed_more, "library": lib, "newest": False}
                                  if lumen_home else {}))
    mine, waiting = asks if asks else (None, [])
    celebrate = mcl.ask_card(biz, me, mine, waiting) + mcl.home_strip(today_cel)
    import member_portal_serving as mpsv
    serving = mpsv.home_card(serve_asks or [])
    import member_asks
    if lumen_home:
        # Home in the new look (member_portal_lumen): the same reads, laid out
        # as approved; the news block is titled What's happening.
        import member_portal_lumen as mlp
        import member_app_ui as _ui
        edit = can_picture and request.query_params.get("edit") == "pictures"
        editbar = ""
        if edit:
            editbar = (f'<div class="mb-editbar" role="status"><span class="mb-editbar-ic">{_ui.icon("camera", 18)}</span>'
                       f'<span class="mb-editbar-t"><strong>Changing pictures</strong><span>Only you see these buttons.</span></span>'
                       f'<a class="mb-editbar-a" href="/my/pictures">All</a><a class="mp-go mb-editbar-done" href="/my">Done</a></div>')
        import member_home_post as mhp
        import member_portal_checkin as mpk
        return _page(mlp.render_home(
            biz, site, me=me, occasions=occ, groups=groups, library=lib, live=live, bible=bible, where=where,
            plan_today=today, plan_done=done, devotional=devotional, checkin=checkin, serving=serving,
            celebrate=celebrate, flash=mpc._flash(request, occ) or mpr._flash(request) or mmo.flash(request)
            or mhp.flash(request, (biz.get("name") or "").strip() or "your church"),
            news=news_html,
            news_n=mpn.home_bell(news), edit=edit, editbar=editbar,
            ck=ck, ck_err=bool(mpk.ERRS.get(str(request.query_params.get("ck") or ""))), serving_info=serving_info,
            devo=devo_info, gnext=gnext, told_us=told_us, pastor=pastor, posts=news_posts, gatherings=week_g,
            write=write, leaders=leaders,
            leaders_owner=bool(str(mapic.may_edit(sess, biz) or "").startswith("owner:")), klass=klass,
            streams=bool(streams) or bool(live), owner=home_owner, desk=desk, approver=home_approver,
            desk_post=bool((rights or {}).get("church")), dir_note=dir_note))
    return _page(render_home(biz, site, me=me, occasions=occ, groups=groups, library=lib,
                             give_url=give_url, flash=mpc._flash(request, occ) or mpr._flash(request),
                             live=live, reading=mpr.today_row(today, done), bible=bible, where=where,
                             checkin=checkin, serving=serving, devotional=devotional,
                             edit=can_picture and request.query_params.get("edit") == "pictures",
                             news=news_html, news_n=mpn.home_bell(news), celebrate=celebrate,
                             ask=member_asks.home_row(await _ask_entry(biz, me)), inbox=inbox or ""))


def _feed_previews() -> Dict[str, Any]:
    """Home's feed in the new look carries each post's newest comments and
    whether it was opened (church_news.home_view previews, in the reads Home
    already makes), and counts the posts for See all posts (`count`, filled
    from the same read); today's look asks nothing more."""
    import member_lumen
    return {"previews": True, "count": {}} if member_lumen.page() else {}


def _inbox_space() -> bool:
    """The church's conversation lives in Church: not in Kids, nor for an
    adult who switched into Youth (member_asks' rule)."""
    import member_spaces as msp
    ctx = msp.CURRENT.get() or {}
    return not (ctx.get("space", "church") == "kids" or (ctx.get("space") == "youth" and not ctx.get("youth")))


async def _inbox_entry(biz: Dict[str, Any]) -> bool:
    """Whether Me's Messages line takes in the church's conversation and the
    groups' notes (member_portal_threads)."""
    if not _inbox_space():
        return False
    try:
        import member_portal_threads as mpt
        return await asyncio.to_thread(mpt.entry_open, biz)
    except Exception:
        logger.warning("church threads: Me's way in was skipped", exc_info=True)
        return False


async def _inbox_card(biz: Dict[str, Any], me: Dict[str, Any]) -> str:
    """Home's "Messages" card while something there is unread (church
    threads: the church, the groups' notes and chats)."""
    if not _inbox_space():
        return ""
    import member_portal_threads as mpt
    return mpt.home_card(biz, await mpt.counts(biz, me))


async def _ask_entry(biz: Dict[str, Any], me: Dict[str, Any]) -> List[str]:
    """Ask the church's way in, for Home and Me (member_asks): nothing in
    Kids, or for an adult who switched into Youth (Ask lives in Church), and
    no read at all for a church with nothing turned on."""
    import member_asks
    import member_spaces as msp
    ctx = msp.CURRENT.get() or {}
    if ctx.get("space", "church") == "kids" or (ctx.get("space") == "youth" and not ctx.get("youth")):
        return []
    if not member_asks.turned_on(biz):
        return []
    try:
        return await asyncio.to_thread(member_asks.entry, biz, me)
    except Exception:
        logger.warning("member asks: the way in was skipped", exc_info=True)
        return []


# ─── POST ────────────────────────────────────────────────────────────


async def _church_or_404(request: Request) -> Dict[str, Any]:
    if not _same_origin(request):
        raise HTTPException(403, "Not allowed")
    church = await asyncio.to_thread(_church_for_request, request)
    if not church:
        raise HTTPException(404, "Not found")
    if not portal_active(church["business"]) and not _previewing(request, church["business"]):
        raise HTTPException(404, "Not found")
    return church


async def _send_code_email(biz: Dict[str, Any], email: str, name: str, code: str) -> None:
    from email_sender import send_via_resend
    church = (biz.get("name") or "Your church").strip()
    try:
        await send_via_resend(
            to_email=email, to_name=name or None,
            from_email=os.environ.get("RESEND_FROM_EMAIL") or "noreply@mysolutionist.app",
            from_name=church,
            subject=f"{code} is your {church} sign-in code",
            body=(f"<p>Here's your code to sign in to your page at <strong>{_e(church)}</strong>:</p>"
                  f"<p style=\"font-size:30px;font-weight:700;letter-spacing:6px\">{code}</p>"
                  "<p>It works for 10 minutes. If you didn't ask for it, you can ignore this email — "
                  "nobody can sign in without the code.</p>"),
            reply_to=None, business_id=str(biz["id"]),
            idempotency_key=f"member-code-{biz['id']}-{hashlib.sha256((email + code).encode()).hexdigest()[:24]}",
        )
    except Exception as e:
        # Quiet: the page already said "if you're on the list". The error
        # text can carry the address, so only its kind is logged.
        logger.warning("member code email failed (%s) for business %s", type(e).__name__, biz.get("id"))


async def _send_code_text(biz: Dict[str, Any], phone: str, code: str) -> None:
    """Text the code. Deliberately NOT through sms_service.send_sms_core:
    that stores every message in the church's text history, where anyone
    on the team could read a live sign-in code. This goes straight to the
    carrier from the church's own line (or the platform line), and never
    to a number that texted STOP."""
    church = (biz.get("name") or "Your church").strip()
    try:
        import httpx
        import sms_service
        import twilio_sms
        from starlette.concurrency import run_in_threadpool
        if not sms_service._twilio_configured():
            logger.warning("member code text skipped: texting is not configured")
            return
        async with httpx.AsyncClient() as client:
            if await sms_service.is_opted_out(client, phone, str(biz["id"])):
                logger.info("member code text skipped: number opted out (business %s)", biz.get("id"))
                return
            sender = await sms_service.sender_for(client, str(biz["id"]))
        body = (f"{church}: {code} is your sign-in code for your member page. "
                f"It works for 10 minutes. Didn't ask for it? Ignore this. Reply STOP to opt out.")
        await run_in_threadpool(twilio_sms.send_sms, phone, body, from_number=sender,
                                business_id=str(biz["id"]), kind="signin_code")
    except Exception as e:
        logger.warning("member code text failed (%s) for business %s", type(e).__name__, biz.get("id"))


async def _issue_and_send(biz: Dict[str, Any], email: str,
                          join: Optional[Dict[str, str]] = None) -> None:
    """Runs AFTER the response is sent, so a known address and an unknown
    one answer in the same time: the lookup, the stored code and the mail
    are all out of the reply's path. `join` (member_join's checked pass):
    someone joining, so an address the church doesn't have gets a code too
    (their record is made only once that code comes back right)."""
    try:
        people = await asyncio.to_thread(contacts_for_ident, biz["id"], email)
        if people is None:
            return
        if not people:
            if not join:
                return
            import rate_limit
            if not rate_limit.allow_strict("member_join_sent_day", str(biz["id"])):
                logger.warning("member join: the day's codes to new addresses are spent (business %s)",
                               str(biz.get("id"))[:8])
                return
            name = f"{join.get('first') or ''} {join.get('last') or ''}".strip()
        elif len(people) > MAX_HOUSEHOLD:
            logger.warning("member sign-in refused: an email or number is on more than %s record "
                           "at business %s", MAX_HOUSEHOLD, biz.get("id"))
            return
        else:
            name = people[0].get("name") or ""
        failed = await asyncio.to_thread(failures_today, biz["id"], email)
        if failed is None or failed >= MAX_FAILED_PER_DAY:
            return
        code = await asyncio.to_thread(issue_code, biz["id"], email)
    except Exception:
        logger.warning("member code could not be issued", exc_info=True)
        return
    if is_phone(email):
        await _send_code_text(biz, email, code)
    else:
        await _send_code_email(biz, email, name, code)


def _join_pass(biz: Dict[str, Any], form: Any, email: str) -> Tuple[str, Optional[Dict[str, str]]]:
    """(the raw pass, what it says) when the form carries member_join's pass
    for this church and address and joining is open; ("", None) otherwise."""
    raw = str(form.get("join") or "")
    if not raw:
        return "", None
    import member_join as mj
    if not mj.join_open(biz):
        return "", None
    who = mj.read_pass(raw, biz["id"], email)
    return (raw, who) if who else ("", None)


@router.post("/my/join", include_in_schema=False)
async def join(request: Request):
    """New here? Join (member_join): the code goes out to an address the
    church may not have; the record waits for the code to come back."""
    church = await _church_or_404(request)
    biz, site = church["business"], church["site"]
    if not sign_in_open(biz):
        return _page(render_signin_paused(biz, site))
    import member_join as mj
    if not mj.join_open(biz):
        return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
    import rate_limit
    form = await request.form()
    vals, error = mj.clean(form)
    if error:
        return _page(render_join(biz, site, error=error, vals=vals), 400)
    email = vals["ident"]
    token = mj.mint_pass(biz["id"], vals)
    if str(form.get(mj.HONEYPOT) or "").strip():
        # A bot filled the field a person never sees: the same page, nothing sent.
        return _page(render_code(biz, site, email=email, join=token))
    if not rate_limit.allow_strict("member_join_ip", rate_limit.trusted_client_ip(request)):
        return _page(render_join(biz, site, vals=vals,
                                 error="Lots of people are joining from this network just now. "
                                       "Wait a few minutes, then try again."), 429)
    key = f"{biz['id']}|{email}"
    if not rate_limit.allow_strict("member_code_email_minute", key) or \
            not rate_limit.allow_strict("member_code_email_day", key):
        return _page(render_code(biz, site, email=email, join=token,
                                 error=("A code was just texted to this number. Give it a minute."
                                        if is_phone(email) else
                                        "A code was just sent to this address. Give it a minute, and check spam.")), 429)
    from starlette.background import BackgroundTask
    who = {"first": vals["first"], "last": vals["last"], "visit": vals["visit"]}
    return HTMLResponse(content=render_code(biz, site, email=email, join=token), headers=_SECURE_HEADERS,
                        background=BackgroundTask(_issue_and_send, biz, email, who))


@router.post("/my/code", include_in_schema=False)
async def request_code(request: Request):
    church = await _church_or_404(request)
    biz, site = church["business"], church["site"]
    if not sign_in_open(biz):
        return _page(render_signin_paused(biz, site))
    import rate_limit
    form = await request.form()
    email = norm_ident(form.get("email"))
    if not valid_ident(email):
        return _page(render_signin(biz, site, error="Enter the email or mobile number the church has for you.",
                                   email=str(form.get("email") or "").strip()[:120]), 400)
    # Flood control per network, and per address a short cooldown plus a
    # daily ceiling — not an hourly cap a stranger could spend to keep a
    # member from ever getting a code. None of these depend on whether the
    # address is known, so none of them reveal it.
    ip = rate_limit.trusted_client_ip(request)
    key = f"{biz['id']}|{email}"
    # "Send a new code" on a joiner's page carries their pass (member_join).
    token, who = _join_pass(biz, form, email)
    if not rate_limit.allow_strict("member_code_ip", ip):
        return _page(render_code(biz, site, email=email, join=token,
                                 error="Lots of sign-ins from this network just now. Wait a few minutes, then send a new code."), 429)
    if not rate_limit.allow_strict("member_code_email_minute", key) or \
            not rate_limit.allow_strict("member_code_email_day", key):
        return _page(render_code(biz, site, email=email, join=token,
                                 error=("A code was just texted to this number. Give it a minute."
                                        if is_phone(email) else
                                        "A code was just sent to this address. Give it a minute, and check spam.")), 429)
    from starlette.background import BackgroundTask
    return HTMLResponse(content=render_code(biz, site, email=email, join=token), headers=_SECURE_HEADERS,
                        background=BackgroundTask(_issue_and_send, biz, email, who))


@router.post("/my/verify", include_in_schema=False)
async def verify_code(request: Request):
    church = await _church_or_404(request)
    biz, site = church["business"], church["site"]
    if not sign_in_open(biz):
        # a code sent before the pause is not spent, and does not sign in
        return _page(render_signin_paused(biz, site))
    import rate_limit
    form = await request.form()
    email = norm_ident(form.get("email"))
    if not rate_limit.allow_strict("member_verify", rate_limit.trusted_client_ip(request)):
        return _page(render_code(biz, site, email=email,
                                 error="Too many tries from this network. Wait a few minutes, then try again."), 429)
    if not valid_ident(email):
        return RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
    # Read the people BEFORE spending the code: a failed read must not
    # burn a correct code.
    people = await asyncio.to_thread(contacts_for_ident, biz["id"], email)
    if people is None:
        return _page(render_try_again(biz, site), 503)
    # Someone joining (member_join) whose address the church doesn't have:
    # the right code makes their record, then signs them in.
    token, who = _join_pass(biz, form, email) if not people else ("", None)
    result = await asyncio.to_thread(check_code, biz["id"], email, str(form.get("code") or ""))
    if result != "ok" or not (people or who):
        return _page(render_code(biz, site, email=email, error=GENERIC_CODE_ERROR, join=token), 400)
    if not people:
        import member_join as mj
        person = await asyncio.to_thread(mj.make_person, biz["id"], email, who)
        if not person:
            return _page(render_try_again(biz, site), 503)
        from starlette.background import BackgroundTask
        resp = RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS,
                                background=BackgroundTask(mj.welcome, biz, person, who["visit"]))
        _set_session(resp, mint_session(biz["id"], email, person["id"]))
        return resp
    if len(people) > MAX_HOUSEHOLD:
        return _page(render_shared_address(biz, site), 403)
    cid = people[0]["id"] if len(people) == 1 else ""
    resp = RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
    _set_session(resp, mint_session(biz["id"], email, cid))
    return resp


@router.post("/my/person", include_in_schema=False)
async def choose_person(request: Request):
    church = await _church_or_404(request)
    sess = await asyncio.to_thread(_session_for, request, church)
    resp = RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
    if not sess or sess.get("unavailable"):
        return resp
    form = await request.form()
    cid = str(form.get("cid") or "")
    # Only someone who shares the signed-in email; "" goes back to the chooser.
    if cid and not any(str(p["id"]) == cid for p in sess["people"]):
        return resp
    _set_session(resp, mint_session(church["business"]["id"], sess["claims"]["em"], cid))
    return resp


@router.get("/my/{file}.css", include_in_schema=False)
async def member_app_sheet(file: str):
    """The member app's shared stylesheets (member_app_install.serve_sheet,
    member_app_ui.head): the same file for every church, so it answers on
    any church's address without looking the church up."""
    import member_app_install as mai
    resp = mai.serve_sheet(f"/my/{file}.css")
    if resp is None:
        raise HTTPException(404, "Not found")
    return resp


@router.get("/my/fonts/{file}", include_in_schema=False)
async def member_app_font(file: str):
    """The new look's fonts (member_lumen_fonts): the same file for every
    church, kept a year, so it answers on any church's address without
    looking the church up."""
    import member_lumen_fonts
    resp = member_lumen_fonts.serve(f"/my/fonts/{file}")
    if resp is None:
        raise HTTPException(404, "Not found")
    return resp


@router.post("/my/signout", include_in_schema=False)
async def sign_out(request: Request):
    import member_portal_preview as pv
    await _church_or_404(request)
    resp = RedirectResponse("/my", status_code=303, headers=_SECURE_HEADERS)
    resp.delete_cookie(SESSION_COOKIE, path=COOKIE_PATH, secure=True, httponly=True, samesite="lax")
    pv.clear_cookie(resp)
    return resp


@router.post("/my/preview/end", include_in_schema=False)
async def end_preview(request: Request):
    """Leave the owner's preview. Lands on /my when the page is on, else
    the church's home page (a switched-off /my would be a 404)."""
    import member_portal_preview as pv
    if not _same_origin(request):
        raise HTTPException(403, "Not allowed")
    church = await asyncio.to_thread(_church_for_request, request)
    if not church:
        raise HTTPException(404, "Not found")
    resp = RedirectResponse("/my" if portal_active(church["business"]) else "/", status_code=303,
                            headers=_SECURE_HEADERS)
    pv.clear_cookie(resp)
    return resp


# ─── Owner config ────────────────────────────────────────────────────


def _require_owner(business_id: str, user: AuthedUser) -> Dict[str, Any]:
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{quote(str(business_id), safe='')}"
        f"&select=id,name,type,owner_id,settings,stripe_account_id&limit=1") or []
    if not rows:
        raise HTTPException(404, "business not found")
    if str(rows[0].get("owner_id")) != str(user.id):
        raise HTTPException(403, "not authorized")
    return rows[0]


def _config_payload(biz: Dict[str, Any], site: Dict[str, Any], user: Optional[AuthedUser] = None) -> Dict[str, Any]:
    import vertical_family
    import vertical_scope
    from business_sites_helpers import PUBLIC_DOMAIN
    domain = ((site or {}).get("site_config") or {}).get("custom_domain")
    host = domain or f"{(site or {}).get('slug') or 'business'}.{PUBLIC_DOMAIN}"
    return {
        "ok": True,
        "business_id": biz.get("id"),
        "eligible": vertical_family.is_nonprofit_like(biz.get("type"))
                    and vertical_scope.client_surface_allowed(biz.get("type")),
        "enabled": bool(portal_settings(biz.get("settings")).get("enabled")),
        "active": portal_active(biz),
        "sign_in": sign_in_open(biz),
        "codes_ready": codes_can_go_out(),
        "url": f"https://{host}/my",
        # Notifications to members' phones (member_push.py): each kind
        # the church can switch on, whether it is, and whether this
        # server can send at all.
        "notifications": _notifications_payload(biz, user),
        # The app's base (black, dark gray, light gray, white; the
        # church's colour is the accent) and its own Home tiles.
        "base": _ui_base(biz),
        "bases": [{"key": k, "label": v} for k, v in _ui_labels().items()],
        "tiles": _tiles_of(biz),
        # Youth's colour (member_spaces): volt green unless the church picks one.
        "youth_color": _youth_colour(biz),
        # Round three (2026-10-19): the colour family beside the church's
        # colour, or the church's colour alone; and who besides the owner
        # can change the app's pictures (member_app_pictures).
        "colours": "church" if portal_settings(biz.get("settings")).get("colours") == "church" else "family",
        "photo_editors": _editors_of(biz),
        # The app's own colour (Settings → Member page → App colour,
        # 2026-11-22): the church's pick for the member app alone, or None
        # (it wears the brand's); the brand's colour it would wear, and every
        # colour the brand kit has to pick from.
        **_colour_payload(biz, site),
        # The app's icon and opening screen (member_app_icon, 2026-11-22):
        # the church's choice or None (its initials), the name under the
        # icon, and what the office's previews are drawn from.
        **_icon_payload(biz, site),
        "pictures": len(portal_settings(biz.get("settings")).get("pictures") or {}),
        # Tabs your members see (member_app_ui.church_tabs, 2026-10-27): the
        # church's bar in order, every tab it can pick, and how many fit.
        **_tabs_payload(biz),
        # The new look's type (member_lumen_fonts, 2026-11-19): the church's
        # pairing, the three to pick from, and whether the pick shows yet.
        **_fonts_payload(biz, user),
    }


def _colour_payload(biz: Dict[str, Any], site: Dict[str, Any]) -> Dict[str, Any]:
    import member_app_ui as ui
    from public_form_theme import resolve_theme
    theme = resolve_theme(biz, site) or {}
    return {"app_colour": ui.app_colour(biz), "brand_colour": ui.brand_colour(biz, theme, app=False),
            "brand_colours": ui.brand_colours(biz, theme),
            # The new look's highlight: the church's pick, or None (the app's gold).
            "app_highlight": ui.app_highlight(biz), "highlight_default": ui.FAMILY["gold"]["fill"]}


def _icon_payload(biz: Dict[str, Any], site: Dict[str, Any]) -> Dict[str, Any]:
    import member_app_icon as mic
    import member_app_pictures as mapic
    return mic.office_payload(biz, mapic.library(biz, site))


def _fonts_payload(biz: Dict[str, Any], user: Optional[AuthedUser]) -> Dict[str, Any]:
    import member_lumen_fonts as lmf
    return {"fonts": lmf.pick(biz), "font_choices": lmf.choices(), "fonts_default": lmf.DEFAULT,
            "font_faces": lmf.faces(), "fonts_open": user is not None and lmf.picker_open(biz, user)}


def _tabs_payload(biz: Dict[str, Any]) -> Dict[str, Any]:
    import member_app_ui as ui
    choices = ui.tab_choices(biz)
    offered = {c["key"] for c in choices}
    # A tab that isn't offered now (the directory while it's off) isn't
    # shown as on the bar either.
    return {"tabs": [k for k in ui.church_tab_keys(biz) if k in offered], "tab_choices": choices,
            "tab_limit": ui.CHURCH_TAB_LIMIT, "tabs_default": list(ui.DEFAULT_TAB_KEYS)}


def _editors_of(biz: Dict[str, Any]) -> List[Dict[str, str]]:
    """The people the owner named to change pictures, with their names
    (anyone no longer in the records is left out)."""
    import member_app_pictures as mapic
    ids = mapic.editors(biz)
    if not ids:
        return []
    rows = sb_clients.sb_get_as_service(
        f"/contacts?business_id=eq.{quote(str(biz.get('id')), safe='')}&id=in.({','.join(ids)})&select=id,name,email")
    if not isinstance(rows, list):
        return [{"id": i, "name": ""} for i in ids]
    names = {str(r["id"]): (r.get("name") or r.get("email") or "") for r in rows}
    return [{"id": i, "name": names[i]} for i in ids if i in names]


def _youth_colour(biz: Dict[str, Any]) -> str:
    import member_spaces as msp
    return msp.youth_colour(biz)


def _ui_base(biz: Dict[str, Any]) -> str:
    import member_app_ui as ui
    return ui.base_of(biz)


def _ui_labels() -> Dict[str, str]:
    import member_app_ui as ui
    return dict(ui.BASE_LABELS)


def _tiles_of(biz: Dict[str, Any]) -> List[Dict[str, str]]:
    import member_portal_church as mpc
    return mpc.clean_tiles(portal_settings(biz.get("settings")).get("tiles")) or []


def _notifications_payload(biz: Dict[str, Any], user: Optional[AuthedUser] = None) -> Dict[str, Any]:
    import member_push
    import sunday_planning
    on = member_push.church_kinds(biz.get("settings"))
    # Serving waits for ChurchSavvy Planning: no switch where nobody can
    # schedule (one already on still shows, so it can be turned off).
    planning = user is not None and sunday_planning.open_to(user)
    return {
        "ready": member_push.ready(),
        "kinds": [{"key": k, "label": label, "hint": hint, "on": k in on}
                  for k, label, hint in member_push.KINDS if k != "serving" or planning or k in on],
    }


@router.get("/member-portal/{business_id}")
def get_member_portal_config(business_id: str, user: AuthedUser = Depends(require_user)):
    from business_sites_helpers import ensure_business_site
    biz = _require_owner(business_id, user)
    site, _ = ensure_business_site(biz)
    return _config_payload(biz, site, user)


@router.post("/member-portal/{business_id}/app-icon")
async def upload_app_icon(business_id: str, request: Request, user: AuthedUser = Depends(require_user)):
    """Owner only. multipart {photo}: the church's own square icon for the
    member app (member_app_icon.prepare_icon: a JPG, PNG or WebP under
    12 MB, square, at least 1024 on a side), checked by the same small model
    as the app's pictures, kept in the public business-assets bucket, and
    saved as settings.member_portal.app_icon_upload. Choosing it (app_icon
    source "upload") is the PATCH's. Answers the page's payload."""
    import member_app_icon as mic
    import member_app_pictures as mapic
    import member_cache
    import member_photos as ph
    from business_sites_helpers import ensure_business_site
    import rate_limit
    biz = await asyncio.to_thread(_require_owner, business_id, user)
    # The model check costs money: the same per-caller limit as the app's pictures.
    if not rate_limit.allow_strict("member_action", f"{biz['id']}|app-icon|{user.id}"):
        raise HTTPException(429, mapic.ERRORS["slow"])
    try:
        form = await request.form()
    except Exception:
        raise HTTPException(400, "That file didn't arrive. Please try again.")
    upload = form.get("photo")
    raw = await upload.read(mapic.MAX_BYTES + 1) if hasattr(upload, "read") else b""
    try:
        png = await asyncio.to_thread(mic.prepare_icon, raw)
    except ph.PhotoError:
        raise HTTPException(400, "Choose a square PNG, JPG or WebP, at least 1024 × 1024 and under 12 MB.")
    try:
        verdict = await ph.screen(biz["id"], png, policy=mapic.POLICY, question="Is this picture ok for the church's app?",
                                  task="member_app_picture_screen")
    except ph.ScreenUnavailable:
        raise HTTPException(503, mapic.ERRORS["busy"])
    if verdict != "ok":
        raise HTTPException(400, mapic.ERRORS["no"])
    url = await asyncio.to_thread(mic.store_icon, biz["id"], png)
    if not url:
        raise HTTPException(503, "That didn't save. Please try again.")
    fresh = await asyncio.to_thread(sb_clients.sb_get_as_service,
                                    f"/businesses?id=eq.{quote(str(business_id), safe='')}&select=settings&limit=1")
    if not isinstance(fresh, list) or not fresh:
        raise HTTPException(503, "That didn't save. Please try again.")
    settings = dict(fresh[0].get("settings") or {})
    cfg = dict(portal_settings(settings))
    cfg["app_icon_upload"] = url
    settings["member_portal"] = cfg
    saved = await asyncio.to_thread(sb_clients.sb_patch_as_service,
                                    f"/businesses?id=eq.{quote(str(business_id), safe='')}", {"settings": settings})
    if not saved:
        raise HTTPException(503, "That didn't save. Please try again.")
    member_cache.forget_church(business_id)
    biz = {**biz, "settings": settings}
    site, _ = await asyncio.to_thread(ensure_business_site, biz)
    return await asyncio.to_thread(_config_payload, biz, site, user)


@router.post("/member-portal/{business_id}/preview")
def create_member_preview(business_id: str, body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    """Owner only. Body: { contact_id, next?: "pictures" }. A one-time,
    two-minute link that opens the member app as that member, in a
    read-only preview (member_portal_preview.py) — no email or text
    involved. next = "pictures" lands on the app's pictures, the one thing
    the owner can change from a preview (member_app_pictures)."""
    import member_portal_preview as pv
    from business_sites_helpers import ensure_business_site
    biz = _require_owner(business_id, user)
    if not portal_eligible(biz):
        raise HTTPException(400, "Member pages are for churches and nonprofits.")
    contact_id = str((body or {}).get("contact_id") or "")
    if not UUID_RE.match(contact_id):
        raise HTTPException(400, "Choose who to preview as.")
    who = pv.load_contact(business_id, contact_id)
    if who is None:
        raise HTTPException(503, "Couldn't open a preview just now. Please try again.")
    if not who:
        raise HTTPException(404, "That person isn't in this church's records.")
    token = pv.issue_link_token(business_id, contact_id, str(user.id))
    if not token:
        raise HTTPException(503, "Couldn't open a preview just now. Please try again.")
    site, _ = ensure_business_site(biz)
    base = _config_payload(biz, site)["url"]
    nxt = "&next=pictures" if (body or {}).get("next") == "pictures" else ""
    return {"ok": True, "url": f"{base}/preview?t={quote(token, safe='')}{nxt}", "expires_in": pv.LINK_TTL_SECONDS}


@router.patch("/member-portal/{business_id}")
def patch_member_portal_config(business_id: str, body: Dict[str, Any],
                               user: AuthedUser = Depends(require_user)):
    """Owner-gated. Body: { enabled?: bool, sign_in?: bool, sign_out_all?: true,
    notifications?: {kind: bool}, base?: "black"|"charcoal"|"gray"|"white",
    tiles?: [{title, sub, href, photo}], youth_color?: "#rrggbb" | "",
    colours?: "family"|"church", photo_editors?: [contact id],
    app_colour?: "#rrggbb" | "" | null (the app's own colour; ""/null: the brand's),
    app_highlight?: "#rrggbb" | "" | null (the new look's highlight; ""/null: the app's gold),
    app_icon?: {source: "logo"|"upload", background: "colour"|"black"|"white"|"photo", photo?} | null
               (member_app_icon; null: the initials icon again),
    app_short_name?: str (the name under the icon, <= 12; "": the church's name, shortened),
    tabs?: [tab key] | null, fonts?: "a"|"b"|"c" }
    (the kinds are member_push.KINDS;
    tiles are checked by member_portal_church.clean_tiles; tabs by
    member_app_ui.clean_tab_keys: unknown keys are dropped, Home stays
    first, Give stays in, five at most; null is today's bar again).

    Turning the page ON, or "sign everyone out", moves the epoch to now:
    every session issued before it ends (a page switched off and on again
    must not revive six-month-old sessions). `sign_in` pauses or resumes
    new sign-ins (sign_in_open) and leaves the epoch alone."""
    from business_sites_helpers import ensure_business_site
    body = body or {}
    want = body.get("enabled")
    if "enabled" in body and not isinstance(want, bool):
        raise HTTPException(400, "enabled must be true or false")
    if "sign_in" in body and not isinstance(body.get("sign_in"), bool):
        raise HTTPException(400, "sign_in must be true or false")
    sign_out_all = body.get("sign_out_all") is True
    import member_app_ui as ui
    import member_portal_church as mpc
    if "base" in body and body.get("base") not in ui.BASES:
        raise HTTPException(400, "base must be black, charcoal, gray or white")
    if "youth_color" in body and not (body.get("youth_color") in ("", None)
                                      or re.fullmatch(r"#[0-9a-fA-F]{6}", str(body.get("youth_color")))):
        raise HTTPException(400, "youth_color must be a colour like #d4ff3a")
    tiles = None
    if "tiles" in body:
        tiles = mpc.clean_tiles(body.get("tiles"))
        if tiles is None:
            raise HTTPException(400, "tiles must be a list")
    if "colours" in body and body.get("colours") not in ("family", "church"):
        raise HTTPException(400, "colours must be family or church")
    for field in ("app_colour", "app_highlight"):
        if body.get(field) not in ("", None):
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(body.get(field))):
                raise HTTPException(400, f"{field} must be a colour like #d6336c")
            if not ui.wears(body[field]):
                raise HTTPException(400, "That colour is too close to black, white or grey for the app to wear. "
                                         "Choose one with more colour in it.")
    editors_list = None
    if "photo_editors" in body:
        import member_app_pictures as mapic
        editors_list = mapic.clean_editors(body.get("photo_editors"))
        if editors_list is None:
            raise HTTPException(400, "photo_editors must be a list of people")
    switches = None
    if "notifications" in body:
        import member_push
        switches = member_push.clean_switches(body.get("notifications"))
    if "app_short_name" in body and not isinstance(body.get("app_short_name"), (str, type(None))):
        raise HTTPException(400, "app_short_name must be text")
    if "app_icon" in body and not (body.get("app_icon") is None or isinstance(body.get("app_icon"), dict)):
        raise HTTPException(400, "app_icon must be a choice or null")
    fonts_key = None
    if "fonts" in body:
        import member_lumen_fonts
        fonts_key = member_lumen_fonts.clean(body.get("fonts"))
        if fonts_key is None:
            raise HTTPException(400, "fonts must be a, b or c")
    tab_keys = None
    if "tabs" in body and body.get("tabs") is not None:
        tab_keys = ui.clean_tab_keys(body.get("tabs"))
        if tab_keys is None:
            raise HTTPException(400, "tabs must be a list of tabs")
    biz = _require_owner(business_id, user)
    site, _ = ensure_business_site(biz)
    icon_choice = None
    if isinstance(body.get("app_icon"), dict):
        import member_app_icon as mic
        import member_app_pictures as mapic
        icon_choice = mic.clean_choice(body["app_icon"], biz, mapic.library(biz, site))
        if icon_choice is None:
            raise HTTPException(400, "That icon can't be used. Add a logo in Brand Studio or upload a square icon, "
                                     "and choose a background.")
        icon_choice["ground"] = ""
        if icon_choice["background"] == "photo":
            raw = mic._bytes(icon_choice["photo"], str(biz["id"]), "save")
            if not raw:
                raise HTTPException(503, "That photo couldn't be read just now. Please try again, or choose another.")
            icon_choice["ground"] = mic.photo_ground(raw)
        icon_choice["at"] = datetime.now(timezone.utc).isoformat()
    if ("enabled" in body or "sign_in" in body or sign_out_all or switches is not None or "base" in body
            or tiles is not None or "youth_color" in body or "colours" in body or editors_list is not None
            or "tabs" in body or fonts_key is not None or "app_colour" in body
            or "app_highlight" in body or "app_icon" in body or "app_short_name" in body):
        import vertical_family
        import vertical_scope
        if want and not (vertical_family.is_nonprofit_like(biz.get("type"))
                         and vertical_scope.client_surface_allowed(biz.get("type"))):
            raise HTTPException(400, "Member sign-in is for churches and nonprofits.")
        # Settings are read again right before the write: the copy above
        # predates ensure_business_site, and a whole-object write from it
        # would undo a giving or brand change made meanwhile.
        fresh = sb_clients.sb_get_as_service(
            f"/businesses?id=eq.{quote(str(business_id), safe='')}&select=settings&limit=1")
        if not isinstance(fresh, list) or not fresh:
            raise HTTPException(503, "That change didn't save. Please try again.")
        settings = dict(fresh[0].get("settings") or {})
        cfg = dict(portal_settings(settings))
        was_on = bool(cfg.get("enabled"))
        if "enabled" in body:
            cfg["enabled"] = want
        if "sign_in" in body:
            cfg["sign_in"] = body["sign_in"]
        if sign_out_all or (want is True and not was_on):
            cfg["epoch"] = int(time.time())
        if switches is not None:
            cfg["notifications"] = {**(cfg.get("notifications") or {}), **switches}
        if "base" in body:
            cfg["base"] = body["base"]
        if "youth_color" in body:
            if body.get("youth_color"):
                cfg["youth_color"] = str(body["youth_color"]).lower()
            else:
                cfg.pop("youth_color", None)
        if tiles is not None:
            cfg["tiles"] = tiles
        if "colours" in body:
            cfg["colours"] = body["colours"]
        if editors_list is not None:
            cfg["photo_editors"] = editors_list
        for field in ("app_colour", "app_highlight"):
            if field in body:
                if body.get(field):
                    cfg[field] = str(body[field]).lower()
                else:
                    cfg.pop(field, None)
        if fonts_key is not None:
            cfg["fonts"] = fonts_key
        if "app_icon" in body:
            if icon_choice is not None:
                cfg["app_icon"] = icon_choice
            else:
                cfg.pop("app_icon", None)
        if "app_short_name" in body:
            import member_app_icon as mic
            name = mic.clean_short(body.get("app_short_name"))
            if name:
                cfg["app_short_name"] = name
            else:
                cfg.pop("app_short_name", None)
        if "tabs" in body:
            # The directory is a tab only while the church has it on.
            if tab_keys is not None and "directory" in tab_keys:
                import member_directory
                if not member_directory.church_on({"settings": {"member_portal": cfg}}):
                    tab_keys = [k for k in tab_keys if k != "directory"]
            # Today's bar is kept as no bar at all, so it follows ours.
            if tab_keys is None or tuple(tab_keys) == ui.DEFAULT_TAB_KEYS:
                cfg.pop("tabs", None)
            else:
                cfg["tabs"] = tab_keys
        settings["member_portal"] = cfg
        saved = sb_clients.sb_patch_as_service(
            f"/businesses?id=eq.{quote(str(business_id), safe='')}", {"settings": settings})
        if not saved:
            raise HTTPException(503, "That change didn't save. Please try again.")
        # The member app reads its church from member_cache for a minute:
        # this copy forgets it now (the others within the minute).
        import member_cache
        member_cache.forget_church(business_id)
        biz = {**biz, "settings": settings}
    return _config_payload(biz, site, user)
