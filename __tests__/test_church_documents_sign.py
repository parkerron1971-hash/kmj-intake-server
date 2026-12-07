"""A church document signed by e-signature (church_documents_sign.py, M-17 PR 2).

Pins:
  * the office sends the version in effect to the people a document asks, one DocuSeal request each, emailed;
    someone who has already said yes (an "I agree to this" tick counts as signing, K4) or was sent it and hasn't
    signed yet is skipped, and someone with no email is named; Everyone at church has no list to send to; a
    Member-level login can't send; e-signature not set up says so
  * DocuSeal says it's signed: the person has signed that version (how esign, over a tick), and their signed copy
    is kept beside the document; only the office opens it
  * a renter (an outside group renting a room) is sent an agreement in effect from their rental booking, to the
    booking's email; never twice while it's waiting or signed; their signature is the request's own row, and the
    office opens the signed copy from the booking; another church's or a non-rental booking is refused
  * the webhook files a church document's signature, and the signed copy goes to the signer only
"""
from __future__ import annotations

import asyncio
import inspect
import os
import sys

import pytest
from fastapi import HTTPException

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import church_documents as cd  # noqa: E402
import church_documents_sign as cds  # noqa: E402
import docuseal_router as dr  # noqa: E402
from test_church_documents import (ANA, BEN, BIZ, CARA, ID, KIDS, OTHER, PEOPLE, _detail, _live,  # noqa: E402,F401
                                   client, db, ok)

RENTAL = "eeeeeeee-0000-4000-8000-000000000001"
USE = "eeeeeeee-0000-4000-8000-000000000002"
THEIR_RENTAL = "eeeeeeee-0000-4000-8000-000000000003"


class FakeResp:
    def __init__(self, data, code=200):
        self.status_code, self._d, self.text = code, data, str(data)

    def json(self):
        return self._d


class FakeDocuSeal:
    """httpx.AsyncClient at DocuSeal: each submission gets the next id."""
    sent: list = []
    fail = False

    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None):
        if FakeDocuSeal.fail:
            return FakeResp({"error": "no"}, 422)
        FakeDocuSeal.sent.append((url, json))
        return FakeResp({"id": 5000 + len(FakeDocuSeal.sent), "submitters": []})


@pytest.fixture
def sign(db, monkeypatch):
    FakeDocuSeal.sent, FakeDocuSeal.fail = [], False
    monkeypatch.setattr(cds.httpx, "AsyncClient", FakeDocuSeal)
    monkeypatch.setattr(dr, "_api_key", lambda: "test-key")
    monkeypatch.setattr(dr, "_auth_headers", lambda: {"X-Auth-Token": "test-key"})

    async def owner_email(uid):
        return "owner@lovecity.org"
    monkeypatch.setattr(dr, "_owner_email", owner_email)
    emails = {ANA: "ana@example.org", BEN: "ben@example.org", CARA: None}
    for c in db.t["contacts"]:
        if c["id"] in emails:
            c["email"] = emails[c["id"]]
    db.t["esign_documents"] = []
    db.t["church_space_bookings"] = [
        {"id": RENTAL, "business_id": BIZ, "kind": "rental", "title": "Riverside Youth Basketball",
         "renter_name": "Riverside Youth Basketball", "renter_email": "coach@riverside.example", "status": "approved",
         "start_at": "2026-12-12T14:00:00+00:00"},
        {"id": USE, "business_id": BIZ, "kind": "use", "title": "Choir practice", "renter_name": None,
         "renter_email": None, "status": "approved", "start_at": "2026-12-12T14:00:00+00:00"},
        {"id": THEIR_RENTAL, "business_id": OTHER, "kind": "rental", "title": "Theirs", "renter_name": "Theirs",
         "renter_email": "them@example.org", "status": "approved", "start_at": "2026-12-12T14:00:00+00:00"}]
    return db


def _me(name="owner"):
    return cd._access(BIZ, PEOPLE[name])


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _agreement(**kw):
    return _live(title="Volunteer Agreement", kind="agreement", audience="teams", audience_teams=[KIDS], ask="sign",
                 words="# What you agree to\nTwo adults, always.\n- Rides too.", **kw)


# ─── the office sends ─────────────────────────────────────────────────

def test_the_office_sends_each_person_their_own_request(sign):
    doc = _agreement()
    out = _run(cds.send(_me("office"), doc))
    assert sorted(out["sent"]) == ["Ana Rivera", "Ben Okafor"]
    assert out["skipped"] == [{"name": "Cara Diaz", "why": "no email on their record"}]
    refs = sorted(r["source_ref"] for r in sign.t["esign_documents"])
    assert refs == sorted(f"church_doc:{doc}:1:c:{c}" for c in (ANA, BEN))
    url, body = FakeDocuSeal.sent[0]
    assert url.endswith("/submissions/html") and body["send_email"] is True
    assert body["message"]["subject"] == "Love City Church asks you to sign the Volunteer Agreement"
    html = body["documents"][0]["html"]
    assert "I have read the Volunteer Agreement, version 1, and I agree to it." in html and "<li>Rides too.</li>" in html
    # Sent and not signed yet: not sent again.
    again = _run(cds.send(_me("office"), doc))
    assert again["sent"] == [] and {s["name"] for s in again["skipped"]} >= {"Ana Rivera", "Ben Okafor"}
    assert len(FakeDocuSeal.sent) == 2


def test_a_long_list_goes_to_docuseal_five_at_a_time(sign, monkeypatch):
    for i in range(12):
        cid = f"dddddddd-0000-4000-8000-{i:012d}"
        sign.t["contacts"].append({"id": cid, "business_id": BIZ, "name": f"Helper {i:02d}", "email": f"h{i}@example.org"})
        sign.t["group_members"].append({"business_id": BIZ, "group_id": KIDS, "contact_id": cid, "role": "member"})
    at = {"now": 0, "most": 0}

    class Counting(FakeDocuSeal):
        async def post(self, url, headers=None, json=None):
            at["now"] += 1
            at["most"] = max(at["most"], at["now"])
            await asyncio.sleep(0.001)
            try:
                return await super().post(url, headers=headers, json=json)
            finally:
                at["now"] -= 1
    monkeypatch.setattr(cds.httpx, "AsyncClient", Counting)
    out = _run(cds.send(_me("office"), _agreement()))
    assert len(out["sent"]) == 14 and at["most"] == cds.SEND_AT_ONCE == 5


def test_someone_who_agreed_with_the_tick_isnt_sent_it(sign):
    doc = _agreement()
    cd.record_read(BIZ, doc, 1, name="Ben Okafor", how="tick", contact_id=BEN)     # "I agree to this" (K4)
    out = _run(cds.send(_me(), doc))
    assert out["sent"] == ["Ana Rivera"]


def test_who_may_send_and_to_whom(sign, monkeypatch):
    doc = _agreement()
    with pytest.raises(HTTPException) as e:
        _run(cds.send(_me("deacon"), doc))                 # a Member-level login reads, never sends (K7)
    assert e.value.status_code == 403
    everyone = _live(title="Covenant", kind="agreement", audience="everyone", ask="sign")
    with pytest.raises(HTTPException) as e:
        _run(cds.send(_me(), everyone))
    assert e.value.status_code == 400 and "a list of people" in e.value.detail
    monkeypatch.setattr(dr, "_api_key", lambda: (_ for _ in ()).throw(HTTPException(503, "no key")))
    with pytest.raises(HTTPException) as e:
        _run(cds.send(_me(), doc))
    assert e.value.status_code == 503 and e.value.detail == cds.NOT_SET_UP
    assert not FakeDocuSeal.sent


def test_the_route_sends_and_answers_with_the_document(sign):
    doc = _agreement()
    out = ok(client("office").post(f"/church/documents/{doc}/send-for-signature", json={"business_id": BIZ,
                                                                                      "people": [ANA]}))
    assert out["sent"] == ["Ana Rivera"] and out["detail"]["document"]["id"] == doc
    waiting = {p["name"]: p.get("sent") for p in out["detail"]["reads"]["waiting"]}
    assert waiting["Ana Rivera"]["status"] == "sent" and waiting["Ben Okafor"] is None
    assert client("office").post(f"/church/documents/{doc}/sign", json={"business_id": BIZ}).status_code in (404, 405)


# ─── DocuSeal says it's signed ────────────────────────────────────────

def test_signed_counts_over_a_tick_and_keeps_the_copy(sign):
    doc = _agreement()
    cd.record_read(BIZ, doc, 1, name="Ana Rivera", how="tick", contact_id=ANA)
    row = {"business_id": BIZ, "source_ref": f"church_doc:{doc}:1:c:{ANA}", "signer_name": "Ana Rivera"}
    assert cds.on_signed(row, {"id": BIZ}, b"%PDF-signed") is True
    reads = [r for r in sign.t["church_document_reads"] if r["document_id"] == doc]
    assert len(reads) == 1 and reads[0]["how"] == "esign"
    path = cds.signed_path(BIZ, doc, 1, ANA)
    assert sign.files[path] == (b"%PDF-signed", "application/pdf")
    assert path.startswith(f"{BIZ}/{doc}/1-signed-") and cd.file_key(BIZ, doc, path)
    got = _run(cds.signed_copy(_me("office"), doc, ANA))
    assert path in got["url"] and "signed by Ana Rivera" in got["url"]
    with pytest.raises(HTTPException) as e:
        _run(cds.signed_copy(_me("deacon"), doc, ANA))
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        _run(cds.signed_copy(_me(), doc, BEN))            # Ben hasn't signed
    assert e.value.status_code == 404


def test_a_signed_copy_that_wasnt_kept_is_fetched_from_docuseal_and_kept(sign, monkeypatch):
    import base64
    import storage_links
    monkeypatch.setattr(storage_links, "signed_url_sync",           # as Storage: no file, no link
                        lambda bucket, path, ttl=0, download_as=None: f"https://signed/{path}" if path in sign.files else None)
    asked = []

    async def from_docuseal(submission):
        asked.append(submission)
        return base64.b64encode(b"%PDF-from-docuseal").decode() if submission else None
    monkeypatch.setattr(dr, "_signed_pdf_b64", from_docuseal)
    doc = _agreement()
    _run(cds.send(_me("office"), doc, [ANA]))
    ana = sign.t["esign_documents"][0]
    ana.update(status="completed", completed_at="2026-12-05T15:00:00+00:00")
    assert cds.on_signed(ana, {"id": BIZ}, None) is True            # the PDF didn't come in time: nothing kept
    path = cds.signed_path(BIZ, doc, 1, ANA)
    assert path not in sign.files
    got = ok(client("office").get(f"/church/documents/{doc}/signed-copy", params={"business_id": BIZ, "person": ANA}))
    assert asked == [ana["document_id"]] and got["url"] == f"https://signed/{path}"
    assert sign.files[path] == (b"%PDF-from-docuseal", "application/pdf")          # kept now (the review's N6)
    _run(cds.signed_copy(_me("office"), doc, ANA))
    assert len(asked) == 1                                                           # never fetched twice
    monkeypatch.setattr(dr, "_signed_pdf_b64", lambda s: from_docuseal(""))
    sign.files.pop(path)
    with pytest.raises(HTTPException) as e:
        _run(cds.signed_copy(_me("office"), doc, ANA))
    assert e.value.status_code == 503 and "isn't kept here yet" in e.value.detail


def test_someone_docuseal_says_signed_is_never_sent_it_again_and_counts_as_signed(sign, monkeypatch):
    doc = _agreement()
    _run(cds.send(_me("office"), doc))
    ben = next(r for r in sign.t["esign_documents"] if r["source_ref"].endswith(f":c:{BEN}"))
    ben.update(status="completed", completed_at="2026-12-05T15:00:00+00:00")   # signed; its read never filed
    assert not [r for r in sign.t["church_document_reads"] if r["document_id"] == doc]
    real = cd.record_read
    monkeypatch.setattr(cd, "record_read", lambda *a, **k: (_ for _ in ()).throw(HTTPException(503, "no")))
    detail = ok(_detail(doc, "office"))                     # filing fails again: still signed, not "still to sign"
    assert [p["name"] for p in detail["reads"]["done"]] == ["Ben Okafor"] and detail["reads"]["read"] == 1
    assert "Ben Okafor" not in [p["name"] for p in detail["reads"]["waiting"]]
    again = _run(cds.send(_me("office"), doc, [BEN]))
    assert again == {"sent": [], "skipped": []} and len(FakeDocuSeal.sent) == 2
    monkeypatch.setattr(cd, "record_read", real)
    ok(_detail(doc, "office"))                              # the page files it, with when he signed
    filed = [r for r in sign.t["church_document_reads"] if r["document_id"] == doc]
    assert [(r["contact_id"], r["how"], r["at"]) for r in filed] == [(BEN, "esign", "2026-12-05T15:00:00+00:00")]


def test_the_owners_own_esign_send_cant_make_a_church_documents_request(sign):
    doc = _agreement()
    body = dr.SendBody(business_id=BIZ, pdf_url="https://example.org/x.pdf", title="Anything",
                       signer_name="Owner", signer_email="owner@lovecity.org",
                       source_ref=f"church_doc:{doc}:1:c:{BEN}")
    with pytest.raises(HTTPException) as e:
        _run(dr.esign_send(body, user=PEOPLE["owner"]))
    assert e.value.status_code == 400 and "its own page" in e.value.detail
    assert not FakeDocuSeal.sent and not sign.t["esign_documents"]


def test_church_requests_stay_out_of_other_files_out_for_signature(sign):
    doc = _agreement()
    _run(cds.send(_me("office"), doc))
    sign.t["esign_documents"] += [
        {"id": "contract-1", "business_id": BIZ, "title": "Engagement letter", "status": "sent", "source_ref": None,
         "sent_at": "2026-12-05T12:00:00+00:00"},
        {"id": "contract-2", "business_id": BIZ, "title": "Proposal", "status": "sent", "source_ref": "aq_123",
         "sent_at": "2026-12-05T12:00:00+00:00"}]
    got = dr.esign_list(BIZ, user=PEOPLE["owner"])
    assert sorted(d["id"] for d in got["documents"]) == ["contract-1", "contract-2"]     # Kevin, K3


def test_a_church_signature_files_the_read_and_wakes_no_agent(sign, monkeypatch):
    import audit_log
    import event_spine
    emitted = []
    monkeypatch.setattr(event_spine, "emit", lambda kind, biz, payload, **k: emitted.append(kind))
    monkeypatch.setattr(audit_log, "record", lambda *a, **k: None)

    async def copy(document_id):
        return None

    async def mails(*a, **k):
        return None
    monkeypatch.setattr(dr, "_signed_copy_bounded", copy)
    monkeypatch.setattr(dr, "_send_completion_emails", mails)
    doc = _agreement()
    _run(cds.send(_me("office"), doc, [ANA]))
    ana = dict(sign.t["esign_documents"][0])
    assert _run(dr._apply_status(ana, {"id": BIZ}, "completed"))["changed"] is True
    assert emitted == []                                                             # Kevin, K4
    assert [r["how"] for r in sign.t["church_document_reads"] if r["document_id"] == doc] == ["esign"]
    sign.t["esign_documents"].append({"id": "contract-1", "business_id": BIZ, "document_id": "9001",
                                      "title": "Engagement letter", "status": "sent", "source_ref": None})
    _run(dr._apply_status(dict(sign.t["esign_documents"][-1]), {"id": BIZ}, "completed"))
    assert emitted == ["contract_signed"]                                            # a business's contract still does


def test_a_signature_for_something_else_or_a_gone_document_files_nothing(sign):
    assert cds.on_signed({"source_ref": "covenant:abc"}, {"id": BIZ}, None) is False
    gone = "ffffffff-0000-4000-8000-000000000001"
    assert cds.on_signed({"source_ref": f"church_doc:{gone}:1:c:{ANA}"}, {"id": BIZ}, None) is False
    assert not sign.t["church_document_reads"]


# ─── a renter ─────────────────────────────────────────────────────────

def test_a_double_tap_sends_the_renter_one_request(sign, monkeypatch):
    rental = _live(title="Facility Rental Agreement", kind="agreement", audience="staff", ask="have",
                   places=["rentals"], words="# The room\nLeave it as you found it.")

    class Slow(FakeDocuSeal):
        async def post(self, url, headers=None, json=None):
            await asyncio.sleep(0.01)                         # the first tap is still at DocuSeal
            return await super().post(url, headers=headers, json=json)
    monkeypatch.setattr(cds.httpx, "AsyncClient", Slow)

    async def both():
        return await asyncio.gather(cds.send_to_renter(_me("office"), rental, RENTAL),
                                    cds.send_to_renter(_me("office"), rental, RENTAL), return_exceptions=True)
    got = _run(both())
    refused = [g for g in got if isinstance(g, HTTPException)]             # either tap can be the one that wins
    assert len(refused) == 1 and refused[0].status_code == 409 and len([g for g in got if isinstance(g, dict)]) == 1
    assert len(FakeDocuSeal.sent) == 1 and len(sign.t["esign_documents"]) == 1     # the review's N7
    assert not cds._SENDING                                                           # the claim is let go


def test_a_renter_is_sent_the_agreement_from_their_rental(sign):
    rental = _live(title="Facility Rental Agreement", kind="agreement", audience="staff", ask="have",
                   places=["rentals"], words="# The room\nLeave it as you found it.")
    _live(title="Child Safety Policy", kind="policy", audience="everyone", ask="read")
    _live(title="Property Insurance", kind="agreement", audience="staff", ask="sign")   # not for renters
    shelf = cds.rental_agreements(_me("office"), RENTAL)
    assert shelf["renter"] == "Riverside Youth Basketball"
    assert shelf["can_send"] is True and [d["title"] for d in shelf["documents"]] == ["Facility Rental Agreement"]
    out = ok(client("office").post(f"/church/documents/{rental}/send-to-renter",
                                   json={"business_id": BIZ, "booking_id": RENTAL}))
    url, body = FakeDocuSeal.sent[-1]
    assert body["submitters"][0]["email"] == "coach@riverside.example"
    assert body["submitters"][0]["name"] == "Riverside Youth Basketball"
    assert [(s["title"], s["status"]) for s in out["sent"]] == [("Facility Rental Agreement", "sent")]
    assert sign.t["esign_documents"][-1]["source_ref"] == f"church_doc:{rental}:1:b:{RENTAL}"
    again = client("office").post(f"/church/documents/{rental}/send-to-renter",
                                  json={"business_id": BIZ, "booking_id": RENTAL})
    assert again.status_code == 400 and "not signed yet" in again.json()["detail"]
    # Signed: no read (a renter isn't one of the church's people); the copy is kept and opens from the booking.
    sign.t["esign_documents"][-1].update(status="completed", completed_at="2026-12-06T10:00:00+00:00")
    assert cds.on_signed({**sign.t["esign_documents"][-1]}, {"id": BIZ}, b"%PDF-renter") is True
    assert not [r for r in sign.t["church_document_reads"] if r["document_id"] == rental]
    assert sign.files[cds.signed_path(BIZ, rental, 1, RENTAL)][0] == b"%PDF-renter"
    shelf = ok(client("office").get("/church/documents/for-rental", params={"business_id": BIZ, "booking_id": RENTAL}))
    assert shelf["sent"][0]["status"] == "completed"
    got = ok(client("office").get(f"/church/documents/{rental}/signed-copy",
                                  params={"business_id": BIZ, "person": RENTAL}))
    assert cds.signed_path(BIZ, rental, 1, RENTAL) in got["url"] and "signed by Riverside" in got["url"]
    signed = client("office").post(f"/church/documents/{rental}/send-to-renter",
                                   json={"business_id": BIZ, "booking_id": RENTAL})
    assert signed.status_code == 400 and "signed it already" in signed.json()["detail"]


def test_only_a_rental_of_this_church_with_an_email_gets_an_agreement(sign):
    rental = _live(title="Facility Rental Agreement", kind="agreement", audience="staff", ask="have",
                   places=["rentals"])
    policy = _live(title="Building Use Policy", kind="policy", audience="everyone", ask="read")
    insurance = _live(title="Property Insurance", kind="agreement", audience="staff", ask="sign")
    c = client("office")
    r = c.post(f"/church/documents/{insurance}/send-to-renter", json={"business_id": BIZ, "booking_id": RENTAL})
    assert r.status_code == 400 and "sent to renters" in r.json()["detail"]
    # Only an agreement goes to renters.
    r = c.patch(f"/church/documents/{policy}", json={"business_id": BIZ, "kind": "policy", "places": ["rentals"]})
    assert r.status_code == 400 and "Only an agreement" in r.json()["detail"]
    for place in ("rentals", "the_moon"):
        assert c.get("/church/documents/for-place",
                     params={"business_id": BIZ, "place": place}).status_code == 400
    for booking in (USE, THEIR_RENTAL, "nope"):
        r = c.post(f"/church/documents/{rental}/send-to-renter", json={"business_id": BIZ, "booking_id": booking})
        assert r.status_code == 404, booking
    r = c.post(f"/church/documents/{policy}/send-to-renter", json={"business_id": BIZ, "booking_id": RENTAL})
    assert r.status_code == 400 and "agreement" in r.json()["detail"]
    sign.t["church_space_bookings"][0]["renter_email"] = ""
    r = c.post(f"/church/documents/{rental}/send-to-renter", json={"business_id": BIZ, "booking_id": RENTAL})
    assert r.status_code == 400 and "no email" in r.json()["detail"]
    assert not FakeDocuSeal.sent
    # Rented by someone on the roll: their record's email.
    sign.t["church_space_bookings"][0].update(contact_id=ANA, renter_name=None)
    shelf = ok(c.post(f"/church/documents/{rental}/send-to-renter", json={"business_id": BIZ, "booking_id": RENTAL}))
    assert FakeDocuSeal.sent[-1][1]["submitters"][0]["email"] == "ana@example.org"
    assert shelf["renter"] == "Ana Rivera"
    FakeDocuSeal.sent.clear()
    assert client("deacon").get("/church/documents/for-rental",
                                params={"business_id": BIZ, "booking_id": RENTAL}).status_code == 403
    assert not FakeDocuSeal.sent


# ─── the webhook ──────────────────────────────────────────────────────

def test_the_webhook_files_it_and_the_copy_goes_to_the_signer_only():
    assert "church_documents_sign.on_signed(doc, biz, pdf_bytes)" in inspect.getsource(dr._apply_status)
    src = inspect.getsource(dr._send_completion_emails)
    assert 'startswith("church_doc:")' in src and "owner_email and not church_doc" in src
    assert cds.parse_ref(f"church_doc:{BIZ}:2:b:{RENTAL}")["booking_id"] == RENTAL
    assert cds.parse_ref("church_doc:x:1:c:y") is None
