"""texting_isv.py — Twilio's side of texting under each business's own name.

docs/plans/ISV_TEXTING_PLAN_2026-10-11.md, step 3 (Kevin, 2026-10-11:
"building everything now so it's setup for people to get updates and
everything through our system"; sub-account per business; the EIN comes
from where the business already keeps it). texting_registration.py owns the
row, the owner's routes and the updates; this module only talks to Twilio,
following Twilio's ISV API guide (onboarding-isv-api, Standard and
Low-Volume Standard brands) step by step:

  0. A SUB-ACCOUNT for the business (Kevin's decision D3), named with the
     business id so it can always be found again. Every call below is made
     AS that sub-account ("use the Account SID and Auth Token for the Account
     your customer will use"); its token is read from Twilio with ours and
     kept in memory only.
  1. The SECONDARY CUSTOMER PROFILE: the business information (legal name,
     type, industry, EIN, website), the authorized representative, the
     address, assigned to our primary profile, checked by Twilio's own
     evaluation, then submitted for review.
  2. The A2P TRUST PRODUCT (company type), with the profile attached,
     checked and submitted.
  3. The BRAND (Low-Volume Standard: secondary vetting skipped). This is the
     call that costs money (about $4.50 now, $15 when the campaign is vetted).
  4. The MESSAGING SERVICE the business's texts will go through, pointed at
     our inbound and delivery webhooks.
  5. The CAMPAIGN (Low Volume Mixed), only once Twilio approves the brand,
     with the exact words the owner saw when they sent it.
  6. Once approved (plan step 4), the business's NUMBER in its sub-account:
     the one it already has with us moves there, or one is bought there,
     and joins its messaging service (ensure_number).

Every step is safe to run again. A step that already happened is found (its
id saved on the registration, or found in the business's own sub-account,
which holds nothing else) and skipped, so a crash, a deploy or a retry can
never register a business twice or pay twice.

Plain HTTP, the requests Twilio's guide shows, so what is sent is exactly
what the guide documents. Blocking: call through asyncio.to_thread.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

_PHONE = re.compile(r"(?<![\w+])\+?1?[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")


def masked(text: Any) -> str:
    """Phone numbers down to their last four, for anything written to the log."""
    return _PHONE.sub(lambda m: "…" + re.sub(r"\D", "", m.group())[-4:], str(text))


class _Masked(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return masked(super().format(record))


def visible_logger(name: str) -> logging.Logger:
    """A logger whose lines reach Railway's log.

    platform_watchdog hangs its error ring on the ROOT logger, so Python's
    last-resort printer never runs: a module logger with no handler of its
    own reaches that in-memory ring and nothing else. On 2026-12-01 a
    church's brand was approved and its campaign never sent, and the sweep
    said why only to the worker's memory. Its own handler prints the line
    (phone numbers masked); it still propagates to the ring."""
    log = logging.getLogger(name)
    if not log.handlers:
        h = logging.StreamHandler()
        h.setFormatter(_Masked(f"%(asctime)s [%(levelname)s] {name}: %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    return log


logger = visible_logger("texting_isv")

API = "https://api.twilio.com/2010-04-01"
TRUSTHUB = "https://trusthub.twilio.com/v1"
MESSAGING = "https://messaging.twilio.com/v1"

PROFILE_POLICY = "RNdfbf3fae0e1107f8aded0e7cead80bf5"   # Secondary Customer Profile
A2P_POLICY = "RNb0d4771c2c98518d916a3d4cd70a8f8b"       # A2P messaging trust product
# Sole proprietors (no EIN; Twilio's "New Sole Proprietor A2P 10DLC
# Registration for ISVs" walkthrough): a Starter profile, a Sole Proprietor
# trust bundle, a SOLE_PROPRIETOR brand that the owner confirms by replying
# YES to a text on their own mobile, and a SOLE_PROPRIETOR campaign with one
# number.
STARTER_POLICY = "RN806dd6cd175f314e1f96a9727ee271f4"
SOLE_PROP_POLICY = "RN670d5d2e282a6130ae063b234b6019c8"
SOLE_PROP_USE_CASE = "SOLE_PROPRIETOR"
OTP_FROM = "+1 (915) 278-2000"   # Twilio's guide: the code text comes from this number


def sole_prop(t: Dict[str, Any]) -> bool:
    return t.get("path") == "sole_prop"
# Our approved primary customer profile (The Solutionist System LLC). Not a
# secret; the env var lets a test account point elsewhere.
PRIMARY_PROFILE_SID = "BUf7450203af9b02e67766ef6403943c37"

USE_CASE = "LOW_VOLUME"   # Twilio's "Low Volume Mixed"

# Our answers' business types → Twilio's allowed values (sole proprietors
# register on Twilio's separate Sole Proprietor path).
TWILIO_BUSINESS_TYPES = {"llc": "Limited Liability Corporation", "corporation": "Corporation",
                         "partnership": "Partnership", "nonprofit": "Non-profit Corporation"}

# Twilio's industries, in the owner's words. A nonprofit is always
# NOT_FOR_PROFIT (Twilio's rule), so it is never asked.
INDUSTRIES = {
    "PROFESSIONAL_SERVICES": "Professional services (coaching, consulting, creative work)",
    "CONSUMER": "Personal and consumer services (salons, barbers, fitness)",
    "HEALTHCARE": "Health and wellness",
    "RELIGION": "Faith and ministry",
    "EDUCATION": "Education and training",
    "FOOD_AND_BEVERAGE": "Food and drink",
    "RETAIL": "Retail and products",
    "HOSPITALITY": "Hospitality and events",
    "REAL_ESTATE": "Real estate",
    "LEGAL": "Legal",
    "FINANCIAL": "Finance and accounting",
    "MEDIA": "Media and entertainment",
    "TECHNOLOGY": "Technology",
    "CONSTRUCTION": "Construction and home services",
    "AUTOMOTIVE": "Automotive",
    "TRANSPORTATION": "Transportation and delivery",
}

TIMEOUT = 20.0


class TwilioDown(Exception):
    """Twilio couldn't be reached or answered 5xx: try again later, nothing is
    wrong with the business's details."""


class TwilioRefused(Exception):
    """Twilio answered 4xx. `code` and `message` are Twilio's."""

    def __init__(self, status: int, code: Any, message: str):
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message = status, code, message


class NeedsFix(Exception):
    """Twilio's own check found something in the business's details. `reasons`
    are Twilio's words, one per problem, to show the owner."""

    def __init__(self, reasons: List[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


# ── talking to Twilio ─────────────────────────────────────────────────

class Api:
    """One Twilio account's credentials. Requests are form posts and JSON
    reads, exactly as in Twilio's guide."""

    def __init__(self, sid: str, token: str):
        self.sid, self._token = sid, token

    def _send(self, method: str, url: str, *, data: Any = None, params: Any = None,
              headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        try:
            r = _http(method, url, auth=(self.sid, self._token), data=data, params=params, headers=headers)
        except httpx.HTTPError as e:
            raise TwilioDown(f"{method} {_short(url)}: {e}") from None
        if r.status_code >= 500:
            raise TwilioDown(f"{method} {_short(url)}: {r.status_code}")
        try:
            body = r.json() if r.content else {}
        except ValueError:
            body = {}
        if r.status_code >= 400:
            raise TwilioRefused(r.status_code, body.get("code"), str(body.get("message") or r.text[:300]))
        return body

    def get(self, url: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return self._send("GET", url, params=params)

    def post(self, url: str, data: Any, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        return self._send("POST", url, data=data, headers=headers)


def _http(method: str, url: str, **kw: Any) -> httpx.Response:
    """The one network call (tests replace it)."""
    kw["data"] = _form(kw.get("data"))
    with httpx.Client(timeout=TIMEOUT) as c:
        return c.request(method, url, **kw)


def _form(data: Any) -> Any:
    """A form with repeated keys (the campaign's MessageSamples), as httpx
    sends one: a dict of lists. httpx takes a list of pairs for raw body
    bytes and fails before anything is sent ("expected a bytes-like object,
    tuple found"). That kept a church's campaign from going in on every
    sweep from 2026-12-01 19:11 UTC, the brand approved and nothing charged."""
    if not isinstance(data, (list, tuple)):
        return data
    out: Dict[str, List[str]] = {}
    for key, value in data:
        out.setdefault(str(key), []).append(value)
    return out


def _short(url: str) -> str:
    return re.sub(r"^https://[^/]+", "", url).split("?")[0]


def _env(name: str) -> str:
    val = (os.environ.get(name) or "").strip()
    if not val:
        raise RuntimeError(f"Texting registration isn't configured: {name} is missing")
    return val


def parent() -> Api:
    """Our main account. The ACCOUNT auth token (not the send-only API key):
    creating sub-accounts and reading their tokens needs it."""
    return Api(_env("TWILIO_ACCOUNT_SID"), _env("TWILIO_AUTH_TOKEN"))


def primary_profile_sid() -> str:
    return (os.environ.get("TWILIO_PRIMARY_PROFILE_SID") or PRIMARY_PROFILE_SID).strip()


def isv_email() -> str:
    """Where Twilio emails status changes. Twilio: an address the ISV owns,
    never the business's."""
    return (os.environ.get("TWILIO_ISV_EMAIL") or os.environ.get("PLATFORM_OWNER_EMAIL") or "").strip() \
        or _env("TWILIO_ISV_EMAIL")


def webhook_base() -> str:
    return (os.environ.get("SMS_WEBHOOK_BASE") or "https://kmj-intake-server-production.up.railway.app").rstrip("/")


_SUB_TOKENS: Dict[str, str] = {}


def sub_api(account_sid: str) -> Api:
    """The business's sub-account. Its token is read from Twilio with ours
    and kept in memory only, never stored."""
    token = _SUB_TOKENS.get(account_sid)
    if not token:
        acct = parent().get(f"{API}/Accounts/{account_sid}.json")
        token = str(acct.get("auth_token") or "")
        if not token:
            raise TwilioDown("the sub-account's token couldn't be read")
        _SUB_TOKENS[account_sid] = token
    return Api(account_sid, token)


def account_name(business_id: str) -> str:
    """The sub-account's name: the business id, so it is always found again."""
    return f"Solutionist business {business_id}"


# ── what Twilio is told ───────────────────────────────────────────────

def ein_dashed(ein: str) -> str:
    digits = re.sub(r"\D", "", ein or "")
    if len(digits) != 9:
        raise NeedsFix(["The EIN should be nine digits, like 12-3456789."])
    return f"{digits[:2]}-{digits[2:]}"


def job_position(title: str) -> str:
    """Twilio's fixed list, from the title the owner typed."""
    t = (title or "").lower()
    if re.search(r"\b(ceo|owner|founder|co-founder|president|principal|proprietor|pastor)\b", t):
        return "CEO"
    if re.search(r"\b(cfo|treasurer)\b", t):
        return "CFO"
    if re.search(r"\b(vp|vice president)\b", t):
        return "VP"
    if re.search(r"\bdirector\b", t):
        return "Director"
    if re.search(r"\b(gm|general manager|manager)\b", t):
        return "GM"
    if re.search(r"\bcounsel\b", t):
        return "General Counsel"
    return "Other"


def industry_for(answers: Dict[str, Any]) -> str:
    if answers.get("business_type") == "nonprofit":
        return "NOT_FOR_PROFIT"
    ind = answers.get("industry")
    if ind not in INDUSTRIES:
        raise NeedsFix(["Choose the industry closest to the business."])
    return str(ind)


def business_information(answers: Dict[str, Any], *, ein: str, website: str) -> Dict[str, Any]:
    btype = TWILIO_BUSINESS_TYPES.get(str(answers.get("business_type")))
    if not btype:
        raise NeedsFix(["Registration with an EIN is for LLCs, corporations, partnerships and nonprofits."])
    return {
        "business_name": answers["legal_name"],
        "business_identity": "direct_customer",   # the business itself; we are the ISV
        "business_type": btype,
        "business_industry": industry_for(answers),
        "business_registration_identifier": "EIN",
        "business_registration_number": ein_dashed(ein),
        "business_regions_of_operation": "USA_AND_CANADA",
        "website_url": website,
    }


def representative(answers: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "first_name": answers["rep_first_name"], "last_name": answers["rep_last_name"],
        "email": answers["rep_email"], "phone_number": answers["rep_phone"],
        "business_title": answers["rep_title"], "job_position": job_position(answers.get("rep_title") or ""),
    }


def starter_information(answers: Dict[str, Any]) -> Dict[str, Any]:
    """A sole proprietor's Starter profile: who they are and how to reach them."""
    return {"first_name": answers["rep_first_name"], "last_name": answers["rep_last_name"],
            "email": answers["rep_email"], "phone_number": answers["rep_phone"]}


def sole_proprietor_information(answers: Dict[str, Any]) -> Dict[str, Any]:
    """The brand name (the owner's name or the name they trade under) and the
    owner's OWN mobile, where Twilio texts the YES confirmation. Twilio: a
    real US mobile, never a number bought from a provider like Twilio, and
    usable for at most three registrations."""
    mobile = answers.get("mobile_phone") or answers.get("rep_phone")
    if not mobile:
        raise NeedsFix(["Add your own cell phone number: the verification text goes to it."])
    return {"brand_name": answers["legal_name"], "mobile_phone_number": mobile}


def address(answers: Dict[str, Any]) -> Dict[str, Any]:
    return {"CustomerName": answers["legal_name"], "Street": answers["street"], "City": answers["city"],
            "Region": answers["state"], "PostalCode": answers["postal_code"], "IsoCountry": "US"}


def company_type(answers: Dict[str, Any]) -> str:
    return "non-profit" if answers.get("business_type") == "nonprofit" else "private"


def campaign_form(words: Dict[str, Any], brand_sid: str) -> List[Tuple[str, str]]:
    """The campaign request: Twilio's guide, 5.2 and 5.3. Samples are
    repeated keys. Keyword handling is Twilio's default (STOP, START, HELP),
    so no keyword fields."""
    form: List[Tuple[str, str]] = [
        ("BrandRegistrationSid", brand_sid),
        ("UsAppToPersonUsecase", words.get("use_case") or USE_CASE),
        ("Description", words["description"]),
        ("MessageFlow", words["message_flow"]),
        ("HasEmbeddedLinks", "true" if words.get("has_embedded_links") else "false"),
        ("HasEmbeddedPhone", "true" if words.get("has_embedded_phone") else "false"),
        ("PrivacyPolicyUrl", words["privacy_url"]),
        ("TermsAndConditionsUrl", words["terms_url"]),
    ]
    for s in list(words.get("samples") or [])[:5]:
        form.append(("MessageSamples", s))
    return form


def _reasons(evaluation: Dict[str, Any]) -> List[str]:
    """Twilio's evaluation, as a list of its own sentences."""
    out: List[str] = []
    for res in evaluation.get("results") or []:
        if res.get("passed"):
            continue
        for bad in res.get("invalid") or []:
            if bad.get("failure_reason"):
                out.append(str(bad["failure_reason"]))
        if not res.get("invalid") and res.get("failure_reason"):
            out.append(str(res["failure_reason"]))
    return list(dict.fromkeys(out))[:6] or ["The check didn't pass, and it didn't say why."]


def _errors(obj: Dict[str, Any]) -> List[str]:
    """A rejection's reasons from a brand, campaign or profile."""
    out: List[str] = []
    for e in obj.get("errors") or []:
        if isinstance(e, dict):
            text = e.get("description") or e.get("message") or e.get("error_message")
            if text:
                out.append(str(text))
        elif e:
            out.append(str(e))
    if obj.get("failure_reason"):
        out.append(str(obj["failure_reason"]))
    return list(dict.fromkeys(out))[:6]


# ── sending it (idempotent, step by step) ─────────────────────────────

Save = Callable[[Dict[str, Any]], None]


def _find(api: Api, url: str, key: str, match: Callable[[Dict[str, Any]], bool],
          params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The first listed resource that matches, or None."""
    page = api.get(url, params={"PageSize": 50, **(params or {})})
    for row in page.get(key) or []:
        if match(row):
            return row
    return None


def _attach(api: Api, url: str, object_sid: str) -> None:
    """Attach, treating "already attached" as done (a retry after a crash)."""
    try:
        api.post(url, {"ObjectSid": object_sid})
    except TwilioRefused as e:
        if "already" in e.message.lower() or "duplicate" in e.message.lower():
            return
        raise


def _end_user(api: Api, t: Dict[str, Any], key: str, kind: str, name: str,
              attributes: Dict[str, Any], save: Save) -> str:
    """Create the EndUser, or bring a saved one up to date (the owner fixed
    something after Twilio's check)."""
    sid = t.get(key)
    if sid:
        api.post(f"{TRUSTHUB}/EndUsers/{sid}", {"Attributes": json.dumps(attributes)})
        return str(sid)
    made = api.post(f"{TRUSTHUB}/EndUsers", {"Type": kind, "FriendlyName": name[:64],
                                             "Attributes": json.dumps(attributes)})
    t[key] = made["sid"]
    save(t)
    return str(made["sid"])


def ensure_account(t: Dict[str, Any], business_id: str, save: Save) -> Api:
    """Step 0: the business's sub-account."""
    if not t.get("account_sid"):
        p = parent()
        name = account_name(business_id)
        found = _find(p, f"{API}/Accounts.json", "accounts", lambda a: a.get("friendly_name") == name
                      and a.get("status") != "closed", params={"FriendlyName": name})
        acct = found or p.post(f"{API}/Accounts.json", {"FriendlyName": name})
        t["account_sid"] = acct["sid"]
        save(t)
    return sub_api(str(t["account_sid"]))


def ensure_profile(api: Api, t: Dict[str, Any], answers: Dict[str, Any], *, ein: str, website: str,
                   callback: str, save: Save) -> None:
    """Step 1: the Secondary Customer Profile (a Starter profile for a sole
    proprietor), checked and submitted."""
    legal = answers["legal_name"]
    policy = STARTER_POLICY if sole_prop(t) else PROFILE_POLICY
    if not t.get("profile_sid"):
        found = _find(api, f"{TRUSTHUB}/CustomerProfiles", "results", lambda p: p.get("policy_sid") == policy)
        made = found or api.post(f"{TRUSTHUB}/CustomerProfiles", {
            "PolicySid": policy, "FriendlyName": f"{legal} {'starter' if sole_prop(t) else 'secondary'} profile"[:64],
            "Email": isv_email(), "StatusCallback": callback})
        t["profile_sid"] = made["sid"]
        save(t)
    bu = str(t["profile_sid"])
    if t.get("profile_submitted"):
        return
    assign = f"{TRUSTHUB}/CustomerProfiles/{bu}/EntityAssignments"
    if sole_prop(t):
        people = [_end_user(api, t, "starter_end_user", "starter_customer_profile_information",
                            f"{legal} starter information", starter_information(answers), save)]
    else:
        people = [_end_user(api, t, "business_end_user", "customer_profile_business_information",
                            f"{legal} business information", business_information(answers, ein=ein, website=website),
                            save),
                  _end_user(api, t, "rep_end_user", "authorized_representative_1", f"{legal} authorized rep",
                            representative(answers), save)]
    if t.get("address_sid"):
        api.post(f"{API}/Accounts/{api.sid}/Addresses/{t['address_sid']}.json",
                 {k: v for k, v in address(answers).items() if k != "IsoCountry"})
    else:
        made = api.post(f"{API}/Accounts/{api.sid}/Addresses.json", {"FriendlyName": f"{legal} address"[:64],
                                                                      **address(answers)})
        t["address_sid"] = made["sid"]
        save(t)
    if not t.get("address_document"):
        doc = api.post(f"{TRUSTHUB}/SupportingDocuments", {
            "Type": "customer_profile_address", "FriendlyName": f"{legal} address document"[:64],
            "Attributes": json.dumps({"address_sids": t["address_sid"]})})
        t["address_document"] = doc["sid"]
        save(t)
    if not t.get("profile_assigned"):
        for sid in (*people, str(t["address_document"]), primary_profile_sid()):
            _attach(api, assign, sid)
        t["profile_assigned"] = True
        save(t)
    ev = api.post(f"{TRUSTHUB}/CustomerProfiles/{bu}/Evaluations", {"PolicySid": policy})
    if ev.get("status") != "compliant":
        raise NeedsFix(_reasons(ev))
    api.post(f"{TRUSTHUB}/CustomerProfiles/{bu}", {"Status": "pending-review"})
    t["profile_submitted"] = True
    save(t)


def ensure_trust_product(api: Api, t: Dict[str, Any], answers: Dict[str, Any], *, callback: str,
                         save: Save) -> None:
    """Step 2: the A2P trust product (the Sole Proprietor bundle for a sole
    proprietor, which carries the owner's mobile for the YES text), checked
    and submitted."""
    legal = answers["legal_name"]
    policy = SOLE_PROP_POLICY if sole_prop(t) else A2P_POLICY
    if not t.get("trust_sid"):
        found = _find(api, f"{TRUSTHUB}/TrustProducts", "results", lambda p: p.get("policy_sid") == policy)
        made = found or api.post(f"{TRUSTHUB}/TrustProducts", {
            "PolicySid": policy, "FriendlyName": f"{legal} A2P trust product"[:64],
            "Email": isv_email(), "StatusCallback": callback})
        t["trust_sid"] = made["sid"]
        save(t)
    bu = str(t["trust_sid"])
    if t.get("trust_submitted"):
        return
    if sole_prop(t):
        info = _end_user(api, t, "messaging_end_user", "sole_proprietor_information",
                         f"{legal} sole proprietor information", sole_proprietor_information(answers), save)
    else:
        info = _end_user(api, t, "messaging_end_user", "us_a2p_messaging_profile_information",
                         f"{legal} messaging profile", {"company_type": company_type(answers)}, save)
    if not t.get("trust_assigned"):
        for sid in (info, str(t["profile_sid"])):
            _attach(api, f"{TRUSTHUB}/TrustProducts/{bu}/EntityAssignments", sid)
        t["trust_assigned"] = True
        save(t)
    ev = api.post(f"{TRUSTHUB}/TrustProducts/{bu}/Evaluations", {"PolicySid": policy})
    if ev.get("status") != "compliant":
        raise NeedsFix(_reasons(ev))
    api.post(f"{TRUSTHUB}/TrustProducts/{bu}", {"Status": "pending-review"})
    t["trust_submitted"] = True
    save(t)


def ensure_brand(api: Api, t: Dict[str, Any], save: Save) -> None:
    """Step 3: the brand. COSTS MONEY, so an existing brand in the business's
    sub-account is always reused, never doubled."""
    if t.get("brand_sid"):
        return
    found = _find(api, f"{MESSAGING}/a2p/BrandRegistrations", "data", lambda b: b.get("status") != "DELETED")
    if not found:
        time.sleep(1)   # Twilio: one brand/campaign request a second
    kind = {"BrandType": "SOLE_PROPRIETOR"} if sole_prop(t) else {"SkipAutomaticSecVet": "true"}
    made = found or api.post(f"{MESSAGING}/a2p/BrandRegistrations", {
        "CustomerProfileBundleSid": t["profile_sid"], "A2PProfileBundleSid": t["trust_sid"], **kind})
    t["brand_sid"] = made["sid"]
    save(t)


def ensure_service(api: Api, t: Dict[str, Any], name: str, save: Save) -> None:
    """Step 4: the Messaging Service the business's texts go through."""
    if t.get("service_sid"):
        return
    friendly = f"{name} texting"[:64]
    found = _find(api, f"{MESSAGING}/Services", "services", lambda s: s.get("friendly_name") == friendly)
    base = webhook_base()
    made = found or api.post(f"{MESSAGING}/Services", {
        "FriendlyName": friendly, "InboundRequestUrl": f"{base}/webhooks/twilio/sms",
        "StatusCallback": f"{base}/webhooks/twilio/status"})
    t["service_sid"] = made["sid"]
    save(t)


def send(t: Dict[str, Any], *, business_id: str, name: str, answers: Dict[str, Any], ein: Optional[str],
         website: str, callback: str, save: Save) -> Dict[str, Any]:
    """Steps 0 to 4. Returns the registration's Twilio ids. Raises NeedsFix
    (the owner fixes their details), TwilioRefused or TwilioDown. A
    business without an EIN goes Twilio's sole proprietor way (t['path'])."""
    t.setdefault("path", "standard" if answers.get("has_ein") else "sole_prop")
    if not sole_prop(t) and not ein:
        raise NeedsFix(["Add your EIN: it's needed to register the business."])
    api = ensure_account(t, business_id, save)
    ensure_profile(api, t, answers, ein=ein or "", website=website, callback=callback, save=save)
    ensure_trust_product(api, t, answers, callback=callback, save=save)
    ensure_brand(api, t, save)
    ensure_service(api, t, name, save)
    return t


# ── the business's number, once approved (plan step 4) ───────────────

def sub_token(account_sid: str) -> str:
    """The sub-account's auth token (memory only): Twilio signs webhooks for
    a sub-account's numbers with it."""
    return sub_api(account_sid)._token


def _attach_number(api: Api, service_sid: str, pn_sid: str) -> None:
    try:
        api.post(f"{MESSAGING}/Services/{service_sid}/PhoneNumbers", {"PhoneNumberSid": pn_sid})
    except TwilioRefused as e:
        if "already" in e.message.lower() or e.code == 21710:
            return
        raise


def ensure_number(t: Dict[str, Any], *, platform_sid: Optional[str], area_code: Optional[str],
                  save: Save) -> Dict[str, Any]:
    """Step 4: the business's number in its own sub-account, on its own
    messaging service. The number it already has with us (platform_sid)
    MOVES, so its clients keep it; otherwise one is bought in the business's
    area code. Returns {sid, phone_number, moved}. Idempotent: a number
    already in the sub-account is found, never bought twice."""
    api = sub_api(str(t["account_sid"]))
    mg = str(t["service_sid"])
    base = webhook_base()
    if not t.get("number_sid"):
        if platform_sid:
            try:
                api.get(f"{API}/Accounts/{api.sid}/IncomingPhoneNumbers/{platform_sid}.json")
                moved = True                              # moved already (a retry)
            except TwilioRefused:
                moved = False
            if not moved:
                p = parent()
                p.post(f"{API}/Accounts/{p.sid}/IncomingPhoneNumbers/{platform_sid}.json",
                       {"AccountSid": api.sid})
            num = api.get(f"{API}/Accounts/{api.sid}/IncomingPhoneNumbers/{platform_sid}.json")
            t.update(number_sid=num["sid"], number=num.get("phone_number"), number_moved=True)
        else:
            have = api.get(f"{API}/Accounts/{api.sid}/IncomingPhoneNumbers.json").get("incoming_phone_numbers") or []
            if have:
                num = have[0]
            else:
                params: Dict[str, Any] = {"SmsEnabled": "true", "PageSize": 5}
                if area_code:
                    params["AreaCode"] = area_code
                found = api.get(f"{API}/Accounts/{api.sid}/AvailablePhoneNumbers/US/Local.json", params) \
                    .get("available_phone_numbers") or []
                if not found and area_code:
                    found = api.get(f"{API}/Accounts/{api.sid}/AvailablePhoneNumbers/US/Local.json",
                                    {"SmsEnabled": "true", "PageSize": 5}).get("available_phone_numbers") or []
                if not found:
                    raise TwilioDown("no local numbers available right now")
                num = api.post(f"{API}/Accounts/{api.sid}/IncomingPhoneNumbers.json", {
                    "PhoneNumber": found[0]["phone_number"], "FriendlyName": "Solutionist business line",
                    "SmsUrl": f"{base}/webhooks/twilio/sms", "SmsMethod": "POST",
                    "StatusCallback": f"{base}/webhooks/twilio/status", "StatusCallbackMethod": "POST"})
            t.update(number_sid=num["sid"], number=num.get("phone_number"), number_moved=False)
        save(t)
    if not t.get("number_attached"):
        _attach_number(api, mg, str(t["number_sid"]))
        t["number_attached"] = True
        save(t)
    return {"sid": t["number_sid"], "phone_number": t["number"], "moved": bool(t.get("number_moved"))}


# ── where it stands (the sweep and Twilio's status pings) ─────────────

def check(t: Dict[str, Any], save: Save) -> Dict[str, Any]:
    """Where the registration stands, from Twilio itself, moving it along when
    it can (the campaign goes in once the brand is approved, and for a sole
    proprietor once the owner has replied YES to Twilio's text). Returns
    {stage: 'brand'|'confirm'|'campaign'|'approved'|'failed', reasons: [...]}."""
    api = sub_api(str(t["account_sid"]))
    for key, url in (("profile_sid", f"{TRUSTHUB}/CustomerProfiles"), ("trust_sid", f"{TRUSTHUB}/TrustProducts")):
        if t.get(key):
            bundle = api.get(f"{url}/{t[key]}")
            if bundle.get("status") == "twilio-rejected":
                return {"stage": "failed", "reasons": _errors(bundle) or ["The business details weren't approved."]}
    brand = api.get(f"{MESSAGING}/a2p/BrandRegistrations/{t['brand_sid']}")
    b = str(brand.get("status") or "").upper()
    if b in ("FAILED", "SUSPENDED", "DELETED"):
        return {"stage": "failed", "reasons": _errors(brand) or ["The business couldn't be verified."]}
    if b != "APPROVED":
        return {"stage": "brand", "reasons": []}
    if sole_prop(t) and str(brand.get("identity_status") or "").upper() != "VERIFIED":
        return {"stage": "confirm", "reasons": []}           # waiting on the owner's YES
    if not t.get("campaign_sid"):
        mg = str(t["service_sid"])
        found = _find(api, f"{MESSAGING}/Services/{mg}/Compliance/Usa2p", "compliance", lambda c: True)
        if not found:
            time.sleep(1)
        words = dict(t["campaign_words"])
        if sole_prop(t):
            words["use_case"] = SOLE_PROP_USE_CASE
        made = found or api.post(f"{MESSAGING}/Services/{mg}/Compliance/Usa2p",
                                 campaign_form(words, str(t["brand_sid"])),
                                 headers={"X-Twilio-Api-Version": "v1.2"})
        t["campaign_sid"] = made["sid"]
        save(t)
        return {"stage": "campaign", "reasons": []}
    camp = api.get(f"{MESSAGING}/Services/{t['service_sid']}/Compliance/Usa2p/{t['campaign_sid']}")
    c = str(camp.get("campaign_status") or "").upper()
    if c == "VERIFIED":
        return {"stage": "approved", "reasons": []}
    if c in ("FAILED", "SUSPENDED"):
        return {"stage": "failed", "reasons": _errors(camp) or ["The phone companies didn't approve how the business texts."]}
    return {"stage": "campaign", "reasons": []}


def resend_code(t: Dict[str, Any]) -> None:
    """A fresh YES text to a sole proprietor's mobile (the first is sent when
    the brand is approved and lasts 24 hours)."""
    sub_api(str(t["account_sid"])).post(f"{MESSAGING}/a2p/BrandRegistrations/{t['brand_sid']}/SmsOtp", {})
