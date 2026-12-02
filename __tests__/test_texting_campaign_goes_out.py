"""The campaign request really leaves (2026-12-02).

A church's brand was approved 2026-12-01 at 19:11 UTC, and every sweep after
that failed before sending its campaign: campaign_form() is a list of pairs
(MessageSamples repeats), and httpx takes a list of pairs for raw body bytes,
"expected a bytes-like object, tuple found". Every other
test replaces texting_isv._http, so the real encoder never ran. Here it does,
against httpx's mock transport: nothing leaves the machine.
  1. The campaign goes out as Twilio's form: every field once, each sample
     its own MessageSamples, in order, with the v1.2 header.
  2. A plain dict form (every other request) goes out as before.
  3. A GET still sends no body.
"""
from __future__ import annotations

import pathlib
import sys
from urllib.parse import parse_qsl

import httpx
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import texting_isv as ti  # noqa: E402

WORDS = {"use_case": "LOW_VOLUME", "description": "A church texts its own people who asked for its texts.",
         "message_flow": "People text JOIN or check an unchecked box on the church's /texts page.",
         "samples": ["Grace Hill Church: Service starts at 10 AM Sunday. Reply STOP to opt out.",
                     "Grace Hill Church: Prayer night moved to Thursday 7 PM. Reply STOP to opt out.",
                     "Grace Hill Church: Youth trip forms are due Friday. Reply STOP to opt out."],
         "has_embedded_links": True, "has_embedded_phone": False,
         "terms_url": "https://gracehill.mysolutionist.app/texting-terms",
         "privacy_url": "https://gracehill.mysolutionist.app/texting-privacy"}
BRAND = "BN" + "5678" * 8


@pytest.fixture
def wire(monkeypatch):
    """The real _http, with every request caught by a mock transport."""
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json={"sid": "QE" + "1" * 32})

    real_client = httpx.Client

    def client(*a, **kw):
        return real_client(*a, transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(ti.httpx, "Client", client)
    return seen


def test_the_campaign_request_is_encoded_and_sent(wire):
    form = ti.campaign_form(WORDS, BRAND)
    api = ti.Api("AC" + "2" * 32, "subtoken")
    made = api.post(f"{ti.MESSAGING}/Services/MG1/Compliance/Usa2p", form,
                    headers={"X-Twilio-Api-Version": "v1.2"})
    assert made["sid"].startswith("QE")
    [req] = wire
    assert req.method == "POST" and req.headers["X-Twilio-Api-Version"] == "v1.2"
    assert req.headers["Content-Type"] == "application/x-www-form-urlencoded"
    sent = parse_qsl(req.content.decode(), keep_blank_values=True)
    assert sent == form, "every field once, each sample its own MessageSamples, in order"
    assert [v for k, v in sent if k == "MessageSamples"] == WORDS["samples"]


def test_a_dict_form_goes_out_as_before(wire):
    ti.Api("AC" + "2" * 32, "t").post(f"{ti.TRUSTHUB}/CustomerProfiles/BU1", {"Status": "pending-review"})
    [req] = wire
    assert parse_qsl(req.content.decode()) == [("Status", "pending-review")]


def test_a_get_sends_no_body(wire):
    ti.Api("AC" + "2" * 32, "t").get(f"{ti.MESSAGING}/a2p/BrandRegistrations/{BRAND}")
    [req] = wire
    assert req.method == "GET" and req.content == b""


@pytest.mark.parametrize("data,out", [
    (None, None),
    ({"A": "1"}, {"A": "1"}),
    ([("A", "1"), ("B", "2"), ("B", "3")], {"A": ["1"], "B": ["2", "3"]}),
    ((("A", "1"),), {"A": ["1"]}),
])
def test_form_shapes(data, out):
    assert ti._form(data) == out
