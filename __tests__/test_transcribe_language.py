"""The microphone is heard in English unless the app names another language (whisper_proxy).

Kevin's eleventh test call (2026-12-03): the call ended after six turns and he went on through the chat's
microphone, which named no language. The transcriber guessed: "No" came back as "Não", "Yes" as "es" and a
short answer as Korean, and Chief answered one turn in Portuguese.
"""
import asyncio
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import whisper_proxy  # noqa: E402


def test_no_language_named_is_heard_as_english(monkeypatch):
    monkeypatch.delenv("TRANSCRIBE_LANGUAGE", raising=False)
    assert whisper_proxy.transcribe_language(None) == "en"
    assert whisper_proxy.transcribe_language("") == "en"


def test_a_language_the_app_names_is_kept(monkeypatch):
    monkeypatch.delenv("TRANSCRIBE_LANGUAGE", raising=False)
    assert whisper_proxy.transcribe_language("es") == "es"
    assert whisper_proxy.transcribe_language(" FR ") == "fr"
    assert whisper_proxy.transcribe_language("not-a-code") == "en"       # nonsense is not a language


def test_the_default_can_be_moved_or_left_to_guess(monkeypatch):
    monkeypatch.setenv("TRANSCRIBE_LANGUAGE", "es")
    assert whisper_proxy.transcribe_language(None) == "es"
    monkeypatch.setenv("TRANSCRIBE_LANGUAGE", "auto")
    assert whisper_proxy.transcribe_language(None) is None
    assert whisper_proxy.transcribe_language("en") == "en"


def test_the_route_sends_english_to_the_transcriber_when_the_chat_names_none(monkeypatch):
    monkeypatch.delenv("TRANSCRIBE_LANGUAGE", raising=False)
    sent = {}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, files=None, data=None):
            sent.update(data or {})
            return SimpleNamespace(status_code=200, json=lambda: {"text": "No."}, text='{"text": "No."}')

    class FakeAudio:
        filename, content_type = "recording.webm", "audio/webm"

        async def read(self):
            return b"\x00" * 64

    async def no_log(**kw):
        return None

    monkeypatch.setattr(whisper_proxy, "_voice_rate_guard", lambda request: None)
    monkeypatch.setattr(whisper_proxy, "_openai_key", lambda: "k")
    monkeypatch.setattr(whisper_proxy, "log_api_usage", no_log)
    monkeypatch.setattr(whisper_proxy.httpx, "AsyncClient", FakeClient)
    out = asyncio.run(whisper_proxy.transcribe(SimpleNamespace(), FakeAudio(), None, None,
                                               SimpleNamespace(id="u1", email="a@b.c")))
    assert sent.get("language") == "en" and sent.get("model") == whisper_proxy.WHISPER_MODEL
    assert "No." in str(out)
