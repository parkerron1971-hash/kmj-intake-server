"""
test_voice_stream.py — the streaming speech-to-text relay (voice latency arc 9/08).

The relay is thin on purpose; what can go wrong is the vocabulary at each
end. So: the hello is parsed strictly (a token is required — the batch
path requires a signed-in user and so does this one), the upstream session
config carries a CLAMPED silence tail, upstream events map onto the six
words the browser knows (and the one harmless error is swallowed), the
meter prices audio by the minute, and the whole thing relays end to end
against a fake OpenAI socket through Starlette's WebSocket test client.
"""
from __future__ import annotations

import asyncio
import base64
import json
import pathlib
import sys

_here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_here.parent))

import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

import voice_stream as vs  # noqa: E402


# ── hello ────────────────────────────────────────────────────────────

def test_hello_requires_type_and_token():
    with pytest.raises(ValueError):
        vs.parse_hello("not json")
    with pytest.raises(ValueError):
        vs.parse_hello(json.dumps({"type": "commit"}))
    with pytest.raises(ValueError):
        vs.parse_hello(json.dumps({"type": "hello"}))
    with pytest.raises(ValueError):
        vs.parse_hello(json.dumps({"type": "hello", "token": "   "}))


def test_hello_fields_are_normalised():
    h = vs.parse_hello(json.dumps({
        "type": "hello", "token": " jwt ", "silence_ms": "750",
        "language": "en", "business_id": "biz-1"}))
    assert h == {"token": "jwt", "silence_ms": 750, "language": "en", "business_id": "biz-1"}
    h = vs.parse_hello(json.dumps({"type": "hello", "token": "jwt", "silence_ms": "x",
                                   "language": 7, "business_id": ""}))
    assert h["silence_ms"] == vs.DEFAULT_SILENCE_MS
    assert h["language"] is None and h["business_id"] is None


# ── session config ───────────────────────────────────────────────────

@pytest.mark.parametrize("asked,expected", [
    (None, vs.DEFAULT_SILENCE_MS), (0, vs.DEFAULT_SILENCE_MS),
    (100, 300), (900, 900), (5000, 2000),
])
def test_session_config_clamps_the_silence_tail(asked, expected):
    cfg = vs.session_config(asked)
    inp = cfg["session"]["audio"]["input"]
    assert cfg["type"] == "session.update"
    assert cfg["session"]["type"] == "transcription"
    assert inp["format"] == {"type": "audio/pcm", "rate": 24000}
    assert inp["turn_detection"]["type"] == "server_vad"
    assert inp["turn_detection"]["silence_duration_ms"] == expected
    assert inp["transcription"]["model"] == vs.RT_MODEL
    assert "language" not in inp["transcription"]
    assert vs.session_config(900, "en")["session"]["audio"]["input"]["transcription"]["language"] == "en"


# ── event mapping ────────────────────────────────────────────────────

@pytest.mark.parametrize("ev,expected", [
    ({"type": "session.updated"}, {"type": "ready"}),
    ({"type": "session.created"}, None),
    ({"type": "input_audio_buffer.speech_started", "audio_start_ms": 10}, {"type": "speech_started"}),
    ({"type": "input_audio_buffer.speech_stopped"}, {"type": "speech_stopped"}),
    ({"type": "input_audio_buffer.committed"}, None),
    ({"type": "conversation.item.input_audio_transcription.delta", "delta": " word"},
     {"type": "delta", "text": " word"}),
    ({"type": "conversation.item.input_audio_transcription.completed", "transcript": " Hey Chief. "},
     {"type": "final", "text": "Hey Chief."}),
    ({"type": "conversation.item.input_audio_transcription.failed", "error": {"message": "boom"}},
     {"type": "error", "message": "boom"}),
    # a hand-stop after the VAD already closed the turn — harmless
    ({"type": "error", "error": {"code": "input_audio_buffer_commit_empty", "message": "x"}}, None),
    ({"type": "error", "error": {"code": "rate_limit", "message": "slow down"}},
     {"type": "error", "message": "slow down", "code": "rate_limit"}),
    ({"type": "something.new"}, None),
    ({}, None),
])
def test_map_event(ev, expected):
    assert vs.map_event(ev) == expected


def test_cost_is_per_minute_of_audio():
    one_minute = vs.PCM_BYTES_PER_SEC * 60
    assert vs.cost_cents_for(one_minute) == pytest.approx(vs.RT_CENTS_PER_MIN)
    assert vs.cost_cents_for(0) == 0


# ── end to end against a fake OpenAI socket ──────────────────────────

class _FakeUpstream:
    """Speaks just enough Realtime: acknowledges the session, counts the
    audio it is sent, and on commit returns speech_stopped + a completed
    transcript that names how many bytes it heard."""
    instances: list = []
    hears: str = ""

    def __init__(self, url, **kw):
        self.url = url
        self.kw = kw
        self.sent: list = []
        self.audio_bytes = 0
        self.q: asyncio.Queue = asyncio.Queue()
        _FakeUpstream.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def send(self, raw: str):
        ev = json.loads(raw)
        self.sent.append(ev)
        t = ev.get("type")
        if t == "session.update":
            await self.q.put(json.dumps({"type": "session.created"}))
            await self.q.put(json.dumps({"type": "session.updated"}))
        elif t == "input_audio_buffer.append":
            self.audio_bytes += len(base64.b64decode(ev["audio"]))
            if self.audio_bytes == 4800:
                await self.q.put(json.dumps({"type": "input_audio_buffer.speech_started"}))
        elif t == "input_audio_buffer.commit":
            await self.q.put(json.dumps({"type": "input_audio_buffer.speech_stopped"}))
            await self.q.put(json.dumps({
                "type": "conversation.item.input_audio_transcription.delta", "delta": "heard"}))
            await self.q.put(json.dumps({
                "type": "conversation.item.input_audio_transcription.completed",
                "transcript": _FakeUpstream.hears or f"heard {self.audio_bytes} bytes"}))

    def __aiter__(self):
        return self

    async def __anext__(self):
        item = await self.q.get()
        if item is None:
            raise StopAsyncIteration
        return item


class _User:
    id = "user-1"
    email = "u@example.com"
    role = "authenticated"


@pytest.fixture
def relay(monkeypatch):
    _FakeUpstream.instances = []
    _FakeUpstream.hears = ""
    monkeypatch.delenv("TRANSCRIBE_LANGUAGE", raising=False)
    monkeypatch.delenv("VOICE_TRANSCRIBE_PROMPT", raising=False)
    monkeypatch.delenv("VOICE_RT_MODEL", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(vs.websockets, "connect", _FakeUpstream)
    monkeypatch.setattr(vs.rate_limit, "allow", lambda *a, **k: True)
    monkeypatch.setattr(vs, "_verify_token", lambda tok: _User() if tok == "good" else (_ for _ in ()).throw(ValueError("bad")))
    monkeypatch.setattr(vs, "_owns_business", lambda uid, biz: biz == "biz-1")
    logged: list = []

    async def _log(**k):
        logged.append(k)
    monkeypatch.setattr(vs, "log_api_usage", _log)
    app = FastAPI()
    app.include_router(vs.router)
    return TestClient(app), logged


def test_relay_end_to_end(relay):
    client, logged = relay
    with client.websocket_connect("/ai/voice/stream") as ws:
        ws.send_text(json.dumps({"type": "hello", "token": "good", "silence_ms": 900, "business_id": "biz-1"}))
        assert json.loads(ws.receive_text()) == {"type": "ready"}
        ws.send_bytes(b"\x00\x01" * 2400)        # 100 ms
        assert json.loads(ws.receive_text()) == {"type": "speech_started"}
        ws.send_bytes(b"\x00\x01" * 2400)
        ws.send_text(json.dumps({"type": "commit"}))
        assert json.loads(ws.receive_text()) == {"type": "speech_stopped"}
        assert json.loads(ws.receive_text()) == {"type": "delta", "text": "heard"}
        assert json.loads(ws.receive_text()) == {"type": "final", "text": "heard 9600 bytes"}
    up = _FakeUpstream.instances[0]
    assert up.url == vs.OPENAI_RT_URL
    assert up.kw["additional_headers"]["Authorization"] == "Bearer sk-test"
    assert "OpenAI-Beta" not in up.kw["additional_headers"]
    assert up.sent[0]["session"]["audio"]["input"]["turn_detection"]["silence_duration_ms"] == 900
    # metered: 9600 bytes = 0.2 s of audio, attributed to the owned business
    assert len(logged) == 1
    row = logged[0]
    assert row["endpoint"] == "/ai/voice/stream" and row["model"] == vs.RT_MODEL
    assert row["user_id"] == "user-1" and row["business_id"] == "biz-1"
    assert row["cost_cents_override"] == pytest.approx(vs.cost_cents_for(9600))


def test_relay_rejects_a_bad_token(relay):
    client, logged = relay
    with client.websocket_connect("/ai/voice/stream") as ws:
        ws.send_text(json.dumps({"type": "hello", "token": "bad"}))
        assert json.loads(ws.receive_text()) == {"type": "closed", "reason": "sign in to use voice"}
    assert not _FakeUpstream.instances
    assert logged == []


def test_relay_rejects_a_missing_hello(relay):
    client, _ = relay
    with client.websocket_connect("/ai/voice/stream") as ws:
        ws.send_text(json.dumps({"type": "commit"}))
        msg = json.loads(ws.receive_text())
        assert msg["type"] == "closed" and msg["reason"].startswith("expected hello")
    assert not _FakeUpstream.instances


@pytest.mark.parametrize("kind,extra,expected", [
    ("input_audio_buffer.speech_started", {}, {"type": "speech_started"}),
    ("input_audio_buffer.speech_stopped", {}, {"type": "speech_stopped"}),
    ("input_audio_buffer.committed", {"previous_item_id": "prior"}, {"type": "committed", "previous_item_id": "prior"}),
    ("conversation.item.input_audio_transcription.delta", {"delta": "yes"}, {"type": "delta", "text": "yes"}),
    ("conversation.item.input_audio_transcription.completed", {"transcript": "yes"}, {"type": "final", "text": "yes"}),
])
def test_transcript_identity_survives_relay(kind, extra, expected):
    assert vs.map_event({"type": kind, "item_id": "utterance-2", **extra}) == {**expected, "item_id": "utterance-2"}


def test_first_manual_commit_has_identity_without_a_vad_start():
    assert vs.map_event({"type": "input_audio_buffer.committed", "item_id": "manual", "previous_item_id": None}) == {
        "type": "committed", "item_id": "manual", "previous_item_id": None}


def test_invalid_identity_is_not_forwarded():
    assert vs.map_event({"type": "input_audio_buffer.committed", "item_id": {"unexpected": "object"}}) is None
    assert vs.map_event({"type": "conversation.item.input_audio_transcription.completed", "item_id": [], "transcript": "yes"}) == {"type": "final", "text": "yes"}


# ── one-word answers stay in English (Kevin's twelfth test call, 2026-12-04) ──

def test_the_call_is_always_heard_in_a_language_and_told_what_its_answers_sound_like(monkeypatch):
    monkeypatch.delenv("TRANSCRIBE_LANGUAGE", raising=False)
    monkeypatch.delenv("VOICE_TRANSCRIBE_PROMPT", raising=False)
    monkeypatch.delenv("VOICE_RT_MODEL", raising=False)
    assert vs.session_language(None) == "en" and vs.session_language("es") == "es"
    tr = vs.session_config(900, "en", vs.prompt_for("en"))["session"]["audio"]["input"]["transcription"]
    assert tr["language"] == "en" and tr["prompt"] == vs.PROMPTS["en"]
    assert "yes" in tr["prompt"] and "no" in tr["prompt"]
    assert "okay" not in tr["prompt"].lower(), "a word in the prompt is heard where it wasn't said"
    assert vs.prompt_for("es") is None                       # no prompt for a language it wasn't written for
    monkeypatch.setenv("VOICE_TRANSCRIBE_PROMPT", "off")
    assert vs.prompt_for("en") is None
    monkeypatch.setenv("TRANSCRIBE_LANGUAGE", "auto")
    assert vs.session_language(None) is None                 # the old guess, by choice only


@pytest.mark.parametrize("heard,said", [
    ("Não.", "No."), ("Ah não.", "Ah, no."), ("Ah, não.", "Ah, no."),          # call 12, as transcribed
    ("Áno.", "Ah, no."), ("Anav", "Ah, no."), ("沒有", "No."), ("停止", "Stop."),  # the probe
    ("啊。", "Ah."), ("아.", "Ah."),
])
def test_a_one_word_no_or_stop_heard_in_another_language_is_put_back(heard, said):
    final = {"type": "final", "text": heard, "item_id": "u-3", "confidence": 0.9}
    out, put_back = vs.english_answer(final, "en")
    assert put_back and out == {**final, "text": said}


@pytest.mark.parametrize("heard,sure", [("PS", 0.591), ("Ja.", 0.97), ("야.", None), ("Sim.", 0.8), ("Ies.", 0.4)])
def test_a_yes_put_back_is_a_guess_and_never_approves_a_read_back_on_its_own(heard, sure):
    import chief_spoken_yes
    final = {"type": "final", "text": heard, **({"confidence": sure} if sure is not None else {})}
    out, put_back = vs.english_answer(final, "en")
    assert put_back and out["text"] == "Yes."
    assert out["confidence"] <= vs.GUESSED_YES_CONFIDENCE < chief_spoken_yes.MIN_CONFIDENCE
    assert chief_spoken_yes.plain_yes(out["text"]) and not chief_spoken_yes._clear(out["confidence"])


@pytest.mark.parametrize("heard,language", [
    ("No, thank you.", "en"), ("Yes.", "en"), ("PS I love you", "en"), ("Ja, I'll be there.", "en"),
    ("I know.", "en"), ("Hey Chief.", "en"),
    ("Não.", "pt"), ("Não.", None),                           # a call heard in another language is left alone
])
def test_anything_else_is_left_as_heard(heard, language):
    final = {"type": "final", "text": heard, "confidence": 0.9}
    assert vs.english_answer(final, language) == (final, False)


def test_the_relay_sends_the_language_and_prompt_and_puts_a_no_back(relay):
    client, _ = relay
    _FakeUpstream.hears = "Não."
    with client.websocket_connect("/ai/voice/stream") as ws:
        ws.send_text(json.dumps({"type": "hello", "token": "good", "business_id": "biz-1"}))   # no language named
        assert json.loads(ws.receive_text()) == {"type": "ready"}
        ws.send_bytes(b"\x00\x01" * 2400)
        assert json.loads(ws.receive_text()) == {"type": "speech_started"}
        ws.send_text(json.dumps({"type": "commit"}))
        assert json.loads(ws.receive_text()) == {"type": "speech_stopped"}
        assert json.loads(ws.receive_text()) == {"type": "delta", "text": "heard"}
        assert json.loads(ws.receive_text()) == {"type": "final", "text": "No."}
    tr = _FakeUpstream.instances[0].sent[0]["session"]["audio"]["input"]["transcription"]
    assert tr["language"] == "en" and tr["prompt"] == vs.PROMPTS["en"]


def test_the_call_uses_the_larger_transcriber_and_the_cheaper_one_is_the_rollback(monkeypatch):
    monkeypatch.delenv("VOICE_RT_MODEL", raising=False)
    one_minute = vs.PCM_BYTES_PER_SEC * 60
    assert vs.rt_model() == vs.RT_MODEL == "gpt-4o-transcribe"
    assert vs.session_config(None)["session"]["audio"]["input"]["transcription"]["model"] == "gpt-4o-transcribe"
    assert vs.cost_cents_for(one_minute) == pytest.approx(0.6)
    monkeypatch.setenv("VOICE_RT_MODEL", " GPT-4o-mini-transcribe ")
    assert vs.session_config(None)["session"]["audio"]["input"]["transcription"]["model"] == "gpt-4o-mini-transcribe"
    assert vs.cost_cents_for(one_minute) == pytest.approx(0.3)
    monkeypatch.setenv("VOICE_RT_MODEL", "whisper-9")
    assert vs.rt_model() == "gpt-4o-transcribe", "a name with no price is never sent"


def test_every_transcriber_is_priced_for_the_costs_view():
    import api_usage_logger
    table = next(v for k, v in vars(api_usage_logger).items() if isinstance(v, dict) and "gpt-4o-mini-transcribe" in v)
    assert set(vs.RT_CENTS) <= set(table)
