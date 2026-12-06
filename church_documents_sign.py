"""church_documents_sign.py — a church document signed by e-signature, person by person (M-17 PR 2).

Kevin's answers to the Church documents review (2026-12-05): a tick for policies and volunteer agreements;
DocuSeal for papers that need a signature (outside contracts, employment); office logins with the Office area
send for signature, not only the owner. And K4: for staff and volunteer agreements, "I agree to this" in the app
is the signature (their name, the version and the time are kept), so nobody is sent off to sign what they have
already agreed to. E-signature is what the office sends:

    TO A LIST ....... the people a document asks (its team's people, its board, the office's logins) who haven't
                      signed the version in effect, from the document's page (Send for signature). Everyone at
                      church has no list to send to
    TO A RENTER ..... an agreement in effect, sent from a rental booking to the renter's email (an outside group
                      has no sign-in): the rental agreement Kevin's K4 left as a template until renters could sign
    ONE PER PERSON .. one DocuSeal submission per person per version (as the covenant does), so one signature
                      never waits on another's. Its esign_documents row carries source_ref
                      "church_doc:<document>:<version>:<c|u|b>:<contact, login or booking id>"
    WHAT IS SIGNED .. a PDF version: the file itself, with the signature on its last page. Typed words, a
                      sample or a Word file: the version's words, laid out as a page, ending "I have read the
                      <title>, version N, and I agree to it." A scan with no PDF can't be signed here
    SIGNING ......... DocuSeal emails each person their link
    DONE ............ the webhook (docuseal_router._apply_status) calls on_signed: a person or login has signed
                      that version (church_document_reads, how "esign", which counts over a tick), and the signed
                      copy is kept beside the document's files at "<church>/<document>/<n>-signed-<id>.pdf"
                      (deleted with the church's account, like every file in the bucket). A renter's signature is
                      the request's own row (a renter isn't one of the church's people); the office opens the
                      signed copy from the document's page or the booking

The office's routes live in church_documents.py's router (they share its walls).
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
from html import escape
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException

import church_documents as cd
import sb_clients

logger = logging.getLogger(__name__)

SOURCE = "church_doc"
ROLE = "Signer"
NOT_SET_UP = "E-signature isn't set up for the church yet, so nothing was sent."
SEND_MAX = 200
# Requests at DocuSeal at once. Each carries the whole version (its PDF too): 200 at once could hold gigabytes of
# request bodies and meet DocuSeal's rate limit halfway down the list (the M-17 review's S4).
SEND_AT_ONCE = 5
# A renter's request being made right now, by its reference: checked and claimed with no await between, so a double
# tap reaching this server can't make two (the review's N7). Per server: the app also holds the button while sending.
_SENDING: set = set()
_REF = re.compile(r"^church_doc:([0-9a-f-]{36}):(\d{1,3}):([cub]):([0-9a-f-]{36})$")


# ─── Who a signature belongs to ───────────────────────────────────────

def key_of(person: Dict[str, Any]) -> str:
    """"c:<contact>" for one of the church's people, "u:<login>" for a login, "b:<booking>" for a renter."""
    if person.get("booking_id"):
        return f"b:{person['booking_id']}"
    if person.get("contact_id"):
        return f"c:{person['contact_id']}"
    return f"u:{person.get('user_id') or ''}"


def source_ref(doc_id: Any, n: int, person: Dict[str, Any]) -> str:
    return f"{SOURCE}:{doc_id}:{int(n)}:{key_of(person)}"


def parse_ref(ref: Any) -> Optional[Dict[str, Any]]:
    m = _REF.match(str(ref or "").lower())
    if not m:
        return None
    who = m.group(4)
    return {"doc_id": m.group(1), "n": int(m.group(2)), "key": f"{m.group(3)}:{who}",
            "contact_id": who if m.group(3) == "c" else None, "user_id": who if m.group(3) == "u" else None,
            "booking_id": who if m.group(3) == "b" else None}


def signed_path(biz_id: str, doc_id: str, n: int, person_id: str) -> str:
    """Where a person's signed copy is kept: one folder down, so the church's account deletion takes it too."""
    import storage_links
    biz = storage_links.canonical_business_id(biz_id) or str(biz_id).lower()
    return f"{biz}/{str(doc_id).lower()}/{int(n)}-signed-{str(person_id).replace('-', '').lower()}.pdf"


# ─── The rows ─────────────────────────────────────────────────────────

def asked_rows(biz_id: str, doc_id: str, n: Optional[int] = None) -> List[Dict[str, Any]]:
    """The document's signature requests (one version's, or every version's), newest first."""
    like = f"{SOURCE}:{doc_id}:{int(n)}:*" if n else f"{SOURCE}:{doc_id}:*"
    rows = sb_clients.sb_get_as_service(
        f"/esign_documents?business_id=eq.{cd._q(biz_id)}&source_ref=like.{like}"
        "&select=id,document_id,status,source_ref,signer_name,sent_at,completed_at&order=sent_at.desc&limit=1000")
    if not isinstance(rows, list):
        raise HTTPException(503, "The signatures couldn't be read just now. Try again.")
    return rows


def statuses(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Each person's latest request: key → {status (sent|completed|declined|expired), at}."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        ref = parse_ref(r.get("source_ref"))
        if ref and ref["key"] not in out:
            out[ref["key"]] = {"status": r.get("status") or "sent", "at": r.get("completed_at") or r.get("sent_at")}
    return out


def signed_unfiled(biz_id: str, doc_id: str, n: int, rows: List[Dict[str, Any]],
                   reads: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Someone DocuSeal says has signed version n whose read was never filed (on_signed files it best-effort, and a
    webhook said again changes nothing: the review's S2). Each is filed now, with when they signed, and the read
    rows they stand for are returned, so they count as signed even when filing fails again. A renter's request
    is its own record: never here."""
    out: List[Dict[str, Any]] = []
    for r in rows:
        ref = parse_ref(r.get("source_ref"))
        if r.get("status") != "completed" or not ref or ref["booking_id"] or ref["n"] != int(n):
            continue
        p = {"contact_id": ref["contact_id"], "user_id": ref["user_id"]}
        if cd._read_by(reads + out, p):
            continue
        at = r.get("completed_at") or r.get("sent_at")
        name = cd._plain(r.get("signer_name")) or "Someone"
        try:
            cd.record_read(biz_id, doc_id, n, name=name, how="esign", at=at, **p)
        except HTTPException:
            logger.warning("[church_doc_sign] a signature still isn't filed")
        out.append({"business_id": biz_id, "document_id": str(doc_id), "version_n": int(n), "name": name,
                    "how": "esign", "at": at, **p})
    return out


def emails_of(biz: Dict[str, Any], people: List[Dict[str, Any]]) -> Dict[str, str]:
    """Each person's email, by key: a person's from their record, a login's from its seat."""
    biz_id = str(biz["id"])
    out: Dict[str, str] = {}
    cids = [p["contact_id"] for p in people if p.get("contact_id")]
    for chunk in cd._chunks(cids):
        for c in cd._need(f"/contacts?business_id=eq.{cd._q(biz_id)}&id=in.({','.join(chunk)})&select=id,email&limit=200"):
            em = str(c.get("email") or "").strip().lower()
            if "@" in em:
                out[f"c:{c['id']}"] = em
    uids = [p["user_id"] for p in people if p.get("user_id") and not p.get("contact_id")]
    for chunk in cd._chunks(uids):
        for s in cd._need(f"/business_users?business_id=eq.{cd._q(biz_id)}&user_id=in.({','.join(chunk)})"
                          "&select=user_id,invited_email&limit=200"):
            em = str(s.get("invited_email") or "").strip().lower()
            if "@" in em:
                out[f"u:{s['user_id']}"] = em
    return out


def young_of(biz_id: str, people: List[Dict[str, Any]]) -> set:
    """The keys of the church's people under 18 by the birthday on their record: Kevin (M-17 K2), nothing they do
    counts as signing, so they're never sent a request to sign. A login has no birthday here."""
    import member_spaces as msp
    out = set()
    cids = [p["contact_id"] for p in people if p.get("contact_id")]
    for chunk in cd._chunks(cids):
        for c in cd._need(f"/contacts?business_id=eq.{cd._q(biz_id)}&id=in.({','.join(chunk)})&select=id,birthdate&limit=200"):
            a = msp.age(c)
            if a is not None and a < msp.ADULT_AGE:
                out.add(f"c:{c['id']}")
    return out


# ─── What is signed ───────────────────────────────────────────────────

def material(biz_id: str, doc_id: str, current: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    """(the version's words, its PDF as base64 when the version is a PDF file)."""
    got = cd._need(f"/church_document_versions?business_id=eq.{cd._q(biz_id)}&document_id=eq.{cd._q(doc_id)}"
                   f"&n=eq.{int(current['n'])}&select=body&limit=1")
    body = str((got[0].get("body") if got else "") or "")
    pdf: Optional[str] = None
    path = current.get("file_path")
    if path and current.get("mime") == "application/pdf" and cd.file_key(biz_id, doc_id, path):
        import storage_links
        try:
            r = httpx.get(cd._storage_url(str(path)), headers=storage_links.service_headers(), timeout=60)
            if r.is_success and r.content:
                pdf = base64.b64encode(r.content).decode()
        except httpx.HTTPError:
            pdf = None
        if pdf is None and not body.strip():
            raise HTTPException(503, "The document's file couldn't be read just now. Try again.")
    if pdf is None and not body.strip():
        raise HTTPException(400, "This version has no words to sign. Upload it as a PDF.")
    return body, pdf


_SIZES = {"sig": "width: 200px; height: 44px;", "day": "width: 120px; height: 22px;"}


def _field(tag: str, name: str, size: str) -> str:
    """A DocuSeal field: it reads the box from the tag's own style."""
    return (f'<{tag} name="{escape(name)}" role="{ROLE}" required="true" '
            f'style="{_SIZES[size]} display: inline-block;"></{tag}>')


def page_html(church: str, title: str, n: int, since: str, body: str) -> str:
    """The version's words as one page to sign: its headings, paragraphs and lists, then the signature."""
    parts: List[str] = [f"<h1>{escape(title)}</h1>",
                        f"<p><i>{escape(church)} · version {int(n)}{(' · in effect ' + escape(since)) if since else ''}"
                        "</i></p>"]
    items: List[str] = []

    def close() -> None:
        if items:
            parts.append("<ul>" + "".join(items) + "</ul>")
            items.clear()

    for raw in body.replace("\f", "\n").split("\n"):
        s = raw.strip()
        if not s:
            close()
            continue
        if s.startswith("#") or cd._is_heading(s):
            close()
            parts.append(f"<h2>{escape(cd._plain(s.lstrip('#')))}</h2>")
        elif cd._BULLET.match(s):
            items.append(f"<li>{escape(cd._plain(cd._BULLET.sub('', s)))}</li>")
        else:
            close()
            parts.append(f"<p>{escape(cd._plain(s))}</p>")
    close()
    parts.append(f"<h2>Signed</h2><p>I have read the {escape(title)}, version {int(n)}, and I agree to it.</p>"
                 f"<table><tr><td>{_field('signature-field', 'Signature', 'sig')}</td>"
                 f"<td>{_field('date-field', 'Date', 'day')}</td></tr></table>")
    return ('<div style="font-family: Georgia, serif; font-size: 13px; line-height: 1.5;">'
            + "".join(parts) + "</div>")


def payload(church: str, doc: Dict[str, Any], current: Dict[str, Any], body: str, pdf: Optional[str],
            person: Dict[str, Any], email: str, *, emailed: bool, redirect: Optional[str]) -> Tuple[str, Dict[str, Any]]:
    """("pdf" | "html", the DocuSeal submission for one person)."""
    import docuseal_router as dr
    n = int(current["n"])
    title = str(doc.get("title") or "Agreement")
    name = f"{title}, version {n}"[:120]
    signer: Dict[str, Any] = {"role": ROLE, "name": (cd._plain(person.get("name")) or email.split("@")[0])[:100],
                              "email": email, "send_email": emailed}
    if redirect:
        signer["completed_redirect_url"] = redirect
    out: Dict[str, Any] = {"name": name, "send_email": emailed, "submitters": [signer]}
    if emailed:
        out["message"] = {"subject": f"{church or 'Your church'} asks you to sign the {title}"[:200],
                          "body": (f"{church or 'Your church'} asks you to read and sign the {title} (version {n}). "
                                   "It takes a couple of minutes.")[:500]}
    if pdf:
        area = dict(dr.SIGNATURE_AREA, page=max(1, int(current.get("pages") or 1)))
        out["documents"] = [{"name": f"{name[:60]}.pdf", "file": pdf,
                             "fields": [{"name": "Signature", "type": "signature", "role": ROLE, "required": True,
                                         "areas": [area]}]}]
        return "pdf", out
    since = cd.day_words(cd._day(current.get("effective_on")))
    out["documents"] = [{"name": name[:100], "html": page_html(church, title, n, since, body)}]
    return "html", out


async def _create(biz: Dict[str, Any], doc: Dict[str, Any], current: Dict[str, Any], body: str, pdf: Optional[str],
                  person: Dict[str, Any], email: str, *, emailed: bool, redirect: Optional[str]) -> Dict[str, Any]:
    """One person's submission at DocuSeal, and its row here."""
    import docuseal_router as dr
    name = cd._plain(person.get("name")) or "Someone"
    kind, data = payload(biz.get("name") or "", doc, current, body, pdf, person, email, emailed=emailed,
                         redirect=redirect)
    try:
        async with httpx.AsyncClient(timeout=dr.HTTP_TIMEOUT) as c:
            r = await c.post(f"{dr.DOCUSEAL_BASE}/submissions/{kind}", headers=dr._auth_headers(), json=data)
    except httpx.HTTPError as e:
        logger.warning(f"[church_doc_sign] send failed: {type(e).__name__}")
        return {"name": name, "ok": False}
    if r.status_code >= 400:
        logger.error(f"[church_doc_sign] send failed {r.status_code}: {r.text[:300]}")
        return {"name": name, "ok": False}
    got = r.json()
    sid = dr.submission_id_from_send(got)
    if not sid:
        return {"name": name, "ok": False}
    saved = await asyncio.to_thread(sb_clients.sb_post_as_service, "/esign_documents", {
        "business_id": str(biz["id"]), "provider": dr.PROVIDER, "document_id": sid, "title": data["name"][:120],
        "signer_name": name[:100], "signer_email": email, "status": "sent",
        "source_ref": source_ref(doc["id"], int(current["n"]), person)})
    if not saved:
        logger.error(f"[church_doc_sign] submission {sid} made but its row didn't save")
        return {"name": name, "ok": False}
    return {"name": name, "ok": True, "document_id": sid, "data": got}


def _setup() -> None:
    import docuseal_router as dr
    try:
        dr._api_key()
    except HTTPException:
        raise HTTPException(503, NOT_SET_UP)


# ─── The office sends ─────────────────────────────────────────────────

def _for_signing(me: Dict[str, Any], doc_id: Any) -> Dict[str, Any]:
    """The document, its version in effect, who it asks, who has signed and who has been sent it."""
    doc = cd._document(me, doc_id)
    if doc.get("ask") != "sign":
        raise HTTPException(400, "This document asks people to read it, not sign it. Change that in its settings first.")
    if doc.get("status") != "in_effect":
        raise HTTPException(400, "Put it in effect first: nobody is asked anything before then.")
    biz_id, did = str(me["biz"]["id"]), str(doc["id"])
    current, _ = cd.in_effect(cd.versions_of(biz_id, [did]), cd._today(biz_id))
    if not current:
        raise HTTPException(400, "There's no version in effect to sign yet.")
    n = int(current["n"])
    expected = cd.expected_readers(me["biz"], [doc]).get(did, [])
    reads = cd.reads_of(biz_id, {did: n})
    rows = asked_rows(biz_id, did, n)
    reads = reads + signed_unfiled(biz_id, did, n, rows, reads)
    return {"doc": doc, "current": current, "expected": expected, "reads": reads, "asked": statuses(rows)}


async def send(me: Dict[str, Any], doc_id: Any, only: Optional[List[Any]] = None) -> Dict[str, Any]:
    """Send the version in effect to everyone it asks who hasn't signed it (or the ones named in `only`, by
    contact or login id). Someone already sent it and not yet signed is skipped; a declined or expired
    request is sent again. {sent: [names], skipped: [{name, why}]}."""
    cd._manages(me)
    _setup()
    got = await asyncio.to_thread(_for_signing, me, doc_id)
    doc, current, expected = got["doc"], got["current"], got["expected"]
    if doc.get("audience") == "everyone" or not expected:
        raise HTTPException(400, "Send for signature goes to a list of people: a team, a board or the office. "
                                 "Everyone at church signs it from the members app.")
    want = {str(x).lower() for x in (only or []) if x}
    todo, skipped = [], []
    for p in expected:
        if want and str(p.get("contact_id") or p.get("user_id") or "").lower() not in want:
            continue
        if cd._read_by(got["reads"], p) or (got["asked"].get(key_of(p)) or {}).get("status") == "completed":
            continue                                   # signed this version already
        if (got["asked"].get(key_of(p)) or {}).get("status") == "sent":
            skipped.append({"name": p["name"], "why": "already sent, not signed yet"})
            continue
        todo.append(p)
    young = await asyncio.to_thread(young_of, str(me["biz"]["id"]), todo) if todo else set()
    skipped += [{"name": p["name"], "why": "under 18: they don't sign"} for p in todo if key_of(p) in young]
    todo = [p for p in todo if key_of(p) not in young][:SEND_MAX]
    if not todo:
        return {"sent": [], "skipped": skipped}
    emails = await asyncio.to_thread(emails_of, me["biz"], todo)
    owner = str(me["biz"].get("owner_id") or "")
    if any(p.get("user_id") == owner and key_of(p) not in emails for p in todo):
        import docuseal_router as dr
        em = await dr._owner_email(owner)
        if em:
            emails[f"u:{owner}"] = em.strip().lower()
    body, pdf = await asyncio.to_thread(material, str(me["biz"]["id"]), str(doc["id"]), current)
    ready = [p for p in todo if key_of(p) in emails]
    skipped += [{"name": p["name"], "why": "no email on their record"} for p in todo if key_of(p) not in emails]
    gate = asyncio.Semaphore(SEND_AT_ONCE)

    async def one(p: Dict[str, Any]) -> Dict[str, Any]:
        async with gate:
            return await _create(me["biz"], doc, current, body, pdf, p, emails[key_of(p)], emailed=True, redirect=None)
    results = await asyncio.gather(*[one(p) for p in ready])
    sent = [r["name"] for r in results if r.get("ok")]
    skipped += [{"name": r["name"], "why": "DocuSeal didn't take it; try again"} for r in results if not r.get("ok")]
    return {"sent": sent, "skipped": skipped}


# ─── A renter signs ───────────────────────────────────────────────────

def rental_of(biz_id: str, booking_id: Any) -> Dict[str, Any]:
    """A rental booking with a renter to send to (church_spaces' own row), or a 404."""
    bid = str(booking_id or "").lower()
    if not re.fullmatch(r"[0-9a-f-]{36}", bid):
        raise HTTPException(404, "That rental isn't here.")
    rows = cd._need(f"/church_space_bookings?business_id=eq.{cd._q(biz_id)}&id=eq.{cd._q(bid)}"
                    "&select=id,kind,title,contact_id,renter_name,renter_email,status,start_at&limit=1")
    if not rows or rows[0].get("kind") != "rental":
        raise HTTPException(404, "That rental isn't here.")
    b = dict(rows[0])
    if b.get("contact_id") and "@" not in str(b.get("renter_email") or ""):
        # Rented by someone on the roll: their record's name and email (the booking keeps none of its own).
        who = cd._need(f"/contacts?business_id=eq.{cd._q(biz_id)}&id=eq.{cd._q(b['contact_id'])}"
                       "&select=id,name,email&limit=1")
        if who:
            b["renter_name"] = b.get("renter_name") or who[0].get("name")
            b["renter_email"] = who[0].get("email")
    return b


def rental_agreements(me: Dict[str, Any], booking_id: Any) -> Dict[str, Any]:
    """What the office may send a renter: the church's agreements in effect, and what was sent for this
    rental already. {can_send, documents: [{id, title, n}], sent: [{doc_id, title, n, status, at}]}."""
    cd._manages(me)
    biz_id = str(me["biz"]["id"])
    b = rental_of(biz_id, booking_id)
    docs = [d for d in cd.documents_of(biz_id) if d.get("kind") == "agreement" and d.get("status") == "in_effect"
            and "rentals" in (d.get("places") or [])]
    now_n = cd.currents(cd.versions_of(biz_id, [str(d["id"]) for d in docs]), cd._today(biz_id)) if docs else {}
    titles = {str(d["id"]): d.get("title") or "Agreement" for d in cd.documents_of(biz_id)}
    rows = sb_clients.sb_get_as_service(
        f"/esign_documents?business_id=eq.{cd._q(biz_id)}&source_ref=like.{SOURCE}:*:*:b:{b['id']}"
        "&select=status,source_ref,sent_at,completed_at&order=sent_at.desc&limit=50")
    if not isinstance(rows, list):
        raise HTTPException(503, "The signatures couldn't be read just now. Try again.")
    sent, seen = [], set()
    for r in rows:
        ref = parse_ref(r.get("source_ref"))
        if not ref or (ref["doc_id"], ref["n"]) in seen:
            continue
        seen.add((ref["doc_id"], ref["n"]))
        sent.append({"doc_id": ref["doc_id"], "title": titles.get(ref["doc_id"], "Agreement"), "n": ref["n"],
                     "status": r.get("status") or "sent", "at": r.get("completed_at") or r.get("sent_at")})
    return {"can_send": "@" in str(b.get("renter_email") or ""), "renter": cd._plain(b.get("renter_name")) or "",
            "documents": [{"id": str(d["id"]), "title": d.get("title") or "Agreement", "n": now_n[str(d["id"])]}
                          for d in docs if str(d["id"]) in now_n],
            "sent": sent}


async def send_to_renter(me: Dict[str, Any], doc_id: Any, booking_id: Any) -> Dict[str, Any]:
    """Send an agreement's version in effect to a rental's renter, by email. Sent already and not signed, or
    signed: said, not sent twice; declined or expired: sent again."""
    cd._manages(me)
    _setup()
    biz_id = str(me["biz"]["id"])
    b = await asyncio.to_thread(rental_of, biz_id, booking_id)
    email = str(b.get("renter_email") or "").strip().lower()
    if "@" not in email:
        raise HTTPException(400, "This rental has no email for the renter. Add it to the booking first.")
    doc = await asyncio.to_thread(cd._document, me, doc_id)
    if doc.get("kind") != "agreement" or doc.get("status") != "in_effect":
        raise HTTPException(400, "Only an agreement in effect goes to a renter to sign.")
    if "rentals" not in (doc.get("places") or []):
        raise HTTPException(400, "Mark the agreement as sent to renters (its settings, Where it shows up) first.")
    current, _ = cd.in_effect(await asyncio.to_thread(cd.versions_of, biz_id, [str(doc["id"])]), cd._today(biz_id))
    if not current:
        raise HTTPException(400, "There's no version in effect to sign yet.")
    renter = {"booking_id": str(b["id"]), "name": cd._plain(b.get("renter_name")) or "The renter"}
    claim = source_ref(doc["id"], int(current["n"]), renter)
    if claim in _SENDING:                          # a second tap while the first is still at DocuSeal (N7)
        raise HTTPException(409, "It's being sent right now.")
    _SENDING.add(claim)
    try:
        mine = statuses(await asyncio.to_thread(asked_rows, biz_id, str(doc["id"]), int(current["n"]))).get(key_of(renter))
        if mine and mine.get("status") in ("sent", "completed"):
            raise HTTPException(400, "They've signed it already." if mine["status"] == "completed"
                                else "It's sent and not signed yet. DocuSeal reminds them.")
        body, pdf = await asyncio.to_thread(material, biz_id, str(doc["id"]), current)
        made = await _create(me["biz"], doc, current, body, pdf, renter, email, emailed=True, redirect=None)
    finally:
        _SENDING.discard(claim)
    if not made.get("ok"):
        raise HTTPException(503, "DocuSeal didn't take it. Try again in a moment.")
    return await asyncio.to_thread(rental_agreements, me, b["id"])


# ─── DocuSeal says it's signed ────────────────────────────────────────

def on_signed(row: Dict[str, Any], biz: Dict[str, Any], pdf: Optional[bytes]) -> bool:
    """From docuseal_router._apply_status, once, when a church document's request is completed: the person has
    signed that version, and their signed copy is kept. False when the row isn't one of ours or the document
    is gone."""
    ref = parse_ref(row.get("source_ref"))
    if not ref:
        return False
    biz_id = str(biz.get("id") or row.get("business_id") or "")
    alive = sb_clients.sb_get_as_service(
        f"/church_documents?id=eq.{cd._q(ref['doc_id'])}&business_id=eq.{cd._q(biz_id)}&select=id&limit=1")
    if not alive:
        return False
    if not ref["booking_id"]:            # a renter isn't one of the church's people: their row is the record
        cd.record_read(biz_id, ref["doc_id"], ref["n"], name=str(row.get("signer_name") or ""), how="esign",
                       contact_id=ref["contact_id"], user_id=ref["user_id"])
    if pdf:
        who = ref["contact_id"] or ref["user_id"] or ref["booking_id"]
        ok, status, _ = cd.storage_put(signed_path(biz_id, ref["doc_id"], ref["n"], who), pdf, "application/pdf")
        if not ok and status != 409:
            logger.warning(f"[church_doc_sign] signed copy not kept ({status})")
    return True


async def signed_copy(me: Dict[str, Any], doc_id: Any, person: Any) -> Dict[str, Any]:
    """The office opens one signed copy (a person's, a login's, or a rental's by its booking id): {url}, good for
    minutes. A copy that wasn't kept when it was signed (DocuSeal's PDF didn't come in time: the review's N6) is
    fetched from DocuSeal now, and kept."""
    w = await asyncio.to_thread(_copy_of, me, doc_id, person)
    url = await asyncio.to_thread(_link, w)
    if not url and w["submission"]:
        import docuseal_router as dr
        b64 = await dr._signed_pdf_b64(w["submission"])
        if b64:
            kept, status, _ = await asyncio.to_thread(cd.storage_put, w["path"], base64.b64decode(b64),
                                                      "application/pdf")
            if kept or status == 409:
                url = await asyncio.to_thread(_link, w)
    if not url:
        raise HTTPException(503, "The signed copy isn't kept here yet, and DocuSeal didn't send it just now. "
                                 "Try again in a minute.")
    return {"url": url}


def _link(w: Dict[str, Any]) -> Optional[str]:
    import storage_links
    return storage_links.signed_url_sync(cd.BUCKET, w["path"], ttl=cd.LINK_TTL, download_as=w["name"])


def _copy_of(me: Dict[str, Any], doc_id: Any, person: Any) -> Dict[str, Any]:
    """Where one signed copy is kept, its file name, and DocuSeal's submission it came from."""
    cd._manages(me)
    doc = cd._document(me, doc_id)
    biz_id, did = str(me["biz"]["id"]), str(doc["id"])
    pid = str(person or "").lower()
    if not re.fullmatch(r"[0-9a-f-]{36}", pid):
        raise HTTPException(404, "That signed copy isn't here.")
    reads = cd._need(f"/church_document_reads?business_id=eq.{cd._q(biz_id)}&document_id=eq.{cd._q(did)}&how=eq.esign"
                     f"&or=(contact_id.eq.{pid},user_id.eq.{pid})&select={cd.READ_FIELDS}&order=at.desc&limit=1")
    if reads:
        n, who = int(reads[0]["version_n"]), cd._plain(reads[0].get("name")) or "them"
        try:
            sub = next((r.get("document_id") for r in asked_rows(biz_id, did, n) if r.get("status") == "completed"
                        and (parse_ref(r.get("source_ref")) or {}).get("key") in (f"c:{pid}", f"u:{pid}")), None)
        except HTTPException:
            sub = None                     # only for fetching it again; the kept copy doesn't need it
    else:
        done = [r for r in asked_rows(biz_id, did) if r.get("status") == "completed"
                and (parse_ref(r.get("source_ref")) or {}).get("booking_id") == pid]
        if not done:
            raise HTTPException(404, "That signed copy isn't here.")
        n, who = parse_ref(done[0]["source_ref"])["n"], cd._plain(done[0].get("signer_name")) or "the renter"
        sub = done[0].get("document_id")
    name = f"{doc.get('title') or 'Agreement'} v{n}, signed by {who}.pdf"
    return {"path": signed_path(biz_id, did, n, pid), "name": name[:150], "submission": str(sub or "")}
