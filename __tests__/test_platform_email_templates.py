"""Mission Control's email templates (platform_email_templates.py) and what
compose does with them: blanks refused, attachments only by key, kevin@
sending as "Kevin McCloud" (2026-12-10)."""
import base64
from unittest import mock

import pytest

import platform_email_templates as tpl

DOMAIN_ENV = {"INBOUND_EMAIL_DOMAIN": "mysolutionist.app", "PLATFORM_INBOX_ADDRESSES": ""}
OPEN = {"spots": 10, "left": 8, "ends": "2027-01-31"}


@pytest.fixture
def founding(monkeypatch):
    """Set what church_founding.public_state answers."""
    import church_founding

    def set_state(state):
        monkeypatch.setattr(church_founding, "public_state", lambda: state)
        monkeypatch.setenv("FOUNDING_CHURCHES_UNTIL", "2027-01-31")
    set_state(OPEN)
    return set_state


def _by_key(**_):
    return {t["key"]: t for t in tpl.templates()}


def test_the_two_templates_start_with_a_blank_and_end_with_kevins_name(founding):
    ts = _by_key()
    assert set(ts) == {"church_sample_steps", "church_closer_look"}
    for t in ts.values():
        assert t["body"].startswith("Hi [[Pastor's name]],")
        assert t["body"].endswith("Kevin McCloud\nSolutionist")
        assert tpl.blanks(t["body"]) == ["[[Pastor's name]]"]
        assert t["subject"] and not tpl.blanks(t["subject"])
        assert tpl.SAMPLE_URL in t["body"]


def test_the_closer_look_carries_the_pdf_and_the_file_is_here(founding):
    t = _by_key()["church_closer_look"]
    assert len(t["attachments"]) == 1
    a = t["attachments"][0]
    assert a["key"] == "closer_look_pdf"
    assert a["filename"] == "Solutionist for Churches - A Closer Look.pdf"
    assert not a.get("missing")
    assert a["size_bytes"] > 1_000_000
    assert _by_key()["church_sample_steps"]["attachments"] == []


def test_the_founding_sentence_follows_the_offer(founding):
    line = ("The first ten churches keep the founding price for as long as they stay, "
            "and that offer ends January 31.")
    assert line in _by_key()["church_sample_steps"]["body"]

    for gone in (None, {**OPEN, "left": 0}):
        founding(gone)
        body = _by_key()["church_sample_steps"]["body"]
        assert "founding" not in body
        assert "getting set up.\n\nI'm happy" in body


def test_an_unreadable_offer_promises_nothing(monkeypatch):
    import church_founding

    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(church_founding, "public_state", boom)
    assert "founding" not in _by_key()["church_sample_steps"]["body"]


def test_blanks_finds_each_double_bracket_once():
    assert tpl.blanks("Hi [[Name]], about [[Church]] and [[Name]].") == ["[[Name]]", "[[Church]]"]
    assert tpl.blanks("Hi Pastor Dockery, see [this] and a[1].") == []
    assert tpl.blanks("") == []


def test_attachment_payload_is_the_file_in_base64():
    p = tpl.attachment_payload("closer_look_pdf")
    assert p["filename"] == "Solutionist for Churches - A Closer Look.pdf"
    assert p["content_type"] == "application/pdf"
    assert base64.b64decode(p["content"])[:5] == b"%PDF-"
    with pytest.raises(KeyError):
        tpl.attachment_payload("../../.env")


def test_a_missing_file_is_listed_as_missing(monkeypatch, founding):
    monkeypatch.setitem(tpl.ATTACHMENTS, "closer_look_pdf",
                        {**tpl.ATTACHMENTS["closer_look_pdf"], "path": "outreach/not-here.pdf"})
    a = _by_key()["church_closer_look"]["attachments"][0]
    assert a["missing"] is True and a["size_bytes"] is None


# ─── The routes ─────────────────────────────────────────────────────────


def test_templates_route_is_owner_gated_and_sits_before_the_id_route():
    from lead_admin import require_owner
    from platform_console import router

    order = [r.path for r in router.routes]
    assert order.index("/platform/inbox/templates") < order.index("/platform/inbox/{email_id}")
    route = next(r for r in router.routes if r.path == "/platform/inbox/templates")
    assert "GET" in route.methods
    assert require_owner in [d.call for d in route.dependant.dependencies]


class _FakeResp:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code, self._payload, self.text = status_code, payload, text

    def json(self):
        return self._payload


class _FakeAsyncClient:
    calls = []

    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None, **kw):
        type(self).calls.append(json)
        return _FakeResp(201, [{"id": "11111111-1111-1111-1111-111111111111",
                                "received_at": "2026-12-10T15:00:00+00:00", **json}])


@pytest.fixture
def compose(monkeypatch):
    """A test app with the owner gate replaced; returns (client, sent)."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import email_sender
    import platform_console
    from lead_admin import require_owner

    sent = []

    async def fake_send(**kw):
        sent.append(kw)
        return {"id": "re_123"}

    _FakeAsyncClient.calls = []
    monkeypatch.setattr(email_sender, "send_via_resend", fake_send)
    monkeypatch.setattr(platform_console.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(platform_console, "_service_headers", lambda: {"apikey": "test"})
    app = FastAPI()
    app.include_router(platform_console.router)
    app.dependency_overrides[require_owner] = lambda: {"email": "owner@example.com"}
    return TestClient(app), sent


def _post(client, **over):
    body = {"to_email": "pastor@example.org", "from_address": "kevin@mysolutionist.app",
            "subject": "A closer look", "body": "Hi Pastor Lee,\n\nHere it is.\n\nKevin McCloud", **over}
    with mock.patch.dict("os.environ", DOMAIN_ENV):
        return client.post("/platform/inbox/compose", json=body)


def test_templates_route_lists_them(compose, founding):
    client, _ = compose
    with mock.patch.dict("os.environ", DOMAIN_ENV):
        r = client.get("/platform/inbox/templates")
    assert r.status_code == 200
    assert [t["key"] for t in r.json()["templates"]] == ["church_sample_steps", "church_closer_look"]


def test_compose_refuses_a_template_with_a_blank_left(compose):
    client, sent = compose
    r = _post(client, body="Hi [[Pastor's name]],\n\nHere it is.")
    assert r.status_code == 400
    assert "[[Pastor's name]]" in r.json()["detail"]
    r = _post(client, subject="For [[Church]]")
    assert r.status_code == 400
    assert sent == []


def test_compose_attaches_only_known_files(compose):
    client, sent = compose
    for bad in (["../../.env"], ["closer_look_pdf", "x", "y", "z"]):
        assert _post(client, attachments=bad).status_code == 400
    assert sent == []

    r = _post(client, attachments=["closer_look_pdf", "closer_look_pdf"])
    assert r.status_code == 200, r.text
    assert r.json()["attachments"] == ["Solutionist for Churches - A Closer Look.pdf"]
    files = sent[0]["attachments"]
    assert len(files) == 1
    assert files[0]["filename"] == "Solutionist for Churches - A Closer Look.pdf"
    assert base64.b64decode(files[0]["content"])[:5] == b"%PDF-"


def test_compose_without_attachments_sends_none(compose):
    client, sent = compose
    r = _post(client)
    assert r.status_code == 200
    assert sent[0]["attachments"] is None
    assert r.json()["attachments"] == []


def test_kevin_sends_as_kevin_mccloud(compose, monkeypatch):
    client, sent = compose
    monkeypatch.delenv("PLATFORM_SENDER_NAMES", raising=False)
    _post(client)
    _post(client, from_address="support@mysolutionist.app")
    assert [s["from_name"] for s in sent] == ["Kevin McCloud", "Support"]
    assert _FakeAsyncClient.calls[0]["from_name"] == "Kevin McCloud"


def test_sender_names_env_replaces_the_list(monkeypatch):
    import platform_console as pc
    monkeypatch.setenv("PLATFORM_SENDER_NAMES", "support=Solutionist Support, bad")
    assert pc._sender_name("support@mysolutionist.app") == "Solutionist Support"
    assert pc._sender_name("kevin@mysolutionist.app") == "Kevin"
    monkeypatch.setenv("PLATFORM_SENDER_NAMES", "")
    assert pc._sender_name("kevin@mysolutionist.app") == "Kevin"
