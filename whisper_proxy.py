"""
whisper_proxy.py — Solutionist System Whisper STT proxy

Cross-platform voice transcription. The Tauri client captures audio via
MediaRecorder, uploads the blob to this endpoint, and gets back the
transcription. The OpenAI API key never leaves Railway.

═══════════════════════════════════════════════════════════════════════
DEPLOYMENT
═══════════════════════════════════════════════════════════════════════

1. Drop into Railway alongside the other agent files.
2. In main.py:
       from whisper_proxy import router as whisper_router
       app.include_router(whisper_router)
3. Set the env var:
       OPENAI_API_KEY=sk-...
4. requirements.txt already has httpx; FastAPI's UploadFile requires
   python-multipart which is a standard transitive dep.

═══════════════════════════════════════════════════════════════════════
ENDPOINT
═══════════════════════════════════════════════════════════════════════

POST /ai/whisper/transcribe
  Content-Type: multipart/form-data
  Fields:
    audio:     <file>  (webm/mp4/ogg/wav/mp3 — Whisper accepts all)
    language:  <str>   (optional ISO-639-1 code)

Response:
    { "text": "...", "language": "en", ... }
"""

import asyncio
import base64
import json
import logging
import os
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import AsyncIterator, Optional

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from api_usage_logger import log_api_usage
from auth_supabase import AuthedUser, optional_user, require_user
import chief_tone
import pricing_config
import rate_limit
import sb_clients
from speech_text import normalize_for_speech


def _voice_rate_guard(request: Request) -> None:
    """Per-IP throttle on the voice endpoints (beta-readiness audit).
    Fail-open inside rate_limit.allow."""
    if not rate_limit.allow("voice", rate_limit.client_ip(request)):
        raise HTTPException(status_code=429,
            detail="Too many voice requests — give it a moment.",
            headers={"Retry-After": str(rate_limit.retry_after("voice"))})

# ═══════════════════════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════════════════════

OPENAI_API_URL = "https://api.openai.com/v1/audio/transcriptions"
OPENAI_TTS_URL = "https://api.openai.com/v1/audio/speech"
# Latency arc 2026-07-15: gpt-4o-mini-transcribe is faster AND more
# accurate than whisper-1 on the same /audio/transcriptions endpoint
# (default json response = same {"text": ...} shape the client reads).
WHISPER_MODEL = "gpt-4o-mini-transcribe"


def transcribe_language(asked: Optional[str]) -> Optional[str]:
    """The language the transcriber is told to hear. A caller that names one keeps it. One that names none
    gets the churches' language, English, never a guess: on Kevin's eleventh test call (2026-12-03) the chat's
    microphone sent none, and a plain "No" came back as "Não", "Yes" as "es" and a short answer as Korean, and
    Chief answered one turn in Portuguese. The call itself already sends "en" (voice_stream). No church has a
    language of its own yet. TRANSCRIBE_LANGUAGE sets another default; "auto" lets the transcriber guess."""
    if isinstance(asked, str) and 2 <= len(asked.strip()) <= 5:
        return asked.strip().lower()
    default = (os.environ.get("TRANSCRIBE_LANGUAGE") or "en").strip().lower()
    return None if default in ("auto", "", "none", "off") else default
# Voice latency arc 2026-09-08: gpt-4o-mini-tts replaces tts-1 as the
# standard voice — cheaper per character, more natural prosody, and the
# same /audio/speech endpoint. Clients that saved "tts-1" in their
# settings keep working: the name is an alias for the default, so nobody
# has to touch a preference to get the upgrade.
TTS_MODEL_DEFAULT = "gpt-4o-mini-tts"  # fast, natural — the standard voice
TTS_MODEL_HD = "tts-1-hd"              # slower, richest sample quality
TTS_MODEL_ALIASES = {"tts-1": TTS_MODEL_DEFAULT}
TTS_VOICES = {"nova", "alloy", "echo", "fable", "onyx", "shimmer"}
TTS_MAX_CHARS = 4096                  # OpenAI's hard limit
# Wire formats. "mp3" is the historical contract (KAI, mobile, the voice
# preview) and stays the default. "pcm" is raw signed 16-bit little-endian
# mono at 24 kHz — the web app asks for it so it can schedule audio on the
# Web Audio clock as the bytes land, instead of waiting for a whole mp3 to
# download and decode before the first word. Same bytes OpenAI emits;
# nothing is transcoded here.
TTS_FORMATS = {"mp3", "pcm"}
TTS_PCM_SAMPLE_RATE = 24000
TTS_MEDIA_TYPES = {"mp3": "audio/mpeg", "pcm": "audio/pcm"}


def resolve_tts_model(requested: Optional[str]) -> str:
    """Map a client's model name onto what we actually send OpenAI.
    Unknown names (and the legacy "tts-1") become the default; only the
    HD tier is honoured as a distinct choice."""
    name = (requested or "").strip()
    name = TTS_MODEL_ALIASES.get(name, name)
    if name not in (TTS_MODEL_DEFAULT, TTS_MODEL_HD):
        return TTS_MODEL_DEFAULT
    return name


def resolve_tts_format(requested: Optional[str]) -> str:
    fmt = (requested or "mp3").strip().lower()
    return fmt if fmt in TTS_FORMATS else "mp3"


def tts_response_headers(fmt: str) -> dict:
    """Cache-Control plus, for PCM, the parameters a decoder needs. The
    Content-Type alone is what the web client branches on; the X- headers
    document the stream for anyone else reading it."""
    headers = {"Cache-Control": "no-store"}
    if fmt == "pcm":
        headers.update({
            "X-Audio-Sample-Rate": str(TTS_PCM_SAMPLE_RATE),
            "X-Audio-Channels": "1",
            "X-Audio-Encoding": "s16le",
        })
    return headers

# ── ElevenLabs (optional second TTS provider) ────────────────────────
# Voice ids arrive from the client prefixed "el:<voice_id>" — the speak
# endpoint routes on the prefix; everything else stays OpenAI. Enabled
# by setting ELEVENLABS_API_KEY on Railway; without it the voices list
# is empty and el: requests fall back to OpenAI nova (never a dead end).
ELEVENLABS_TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech"
ELEVENLABS_VOICES_URL = "https://api.elevenlabs.io/v1/voices"
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_TTS_MODEL", "eleven_flash_v2_5")
ELEVENLABS_MAX_CHARS = 4096              # match the OpenAI clamp
# One short wait before giving up on ElevenLabs for a reply: the
# concurrent-request cap is usually the previous sentence still playing out.
ELEVENLABS_BUSY_RETRY_S = 0.6

# Per-business monthly ElevenLabs character allowance. Premium voice is
# metered per business (rows land in api_usage with endpoint /ai/tts-el,
# which also bills 1 unit/chunk on the plan-allowance rails); this cap is
# the hard per-tenant backstop so one chatty business can't drain the
# shared ElevenLabs account pool. Over the cap → graceful fallback to
# OpenAI voices (never silence). 0 disables the cap.
ELEVENLABS_MONTHLY_CHARS_PER_BIZ = int(os.environ.get("ELEVENLABS_MONTHLY_CHARS_PER_BIZ", "200000") or 0)

# ── Inworld (featured voices, included with every plan) ──────────────
# Kevin's pick 2026-10-17, after a blind listening test against
# ElevenLabs, Cartesia and Rime: four Inworld voices any practitioner
# can choose. On the Flash model they cost about what the built-in
# OpenAI voice does (~$15 / 1M characters), so they ride /ai/tts, which
# carries UNIT weight 0 — included, no allowance, no monthly cap.
#
# Picker ids are our own slugs ("iw:grace"), never Inworld's voice ids.
# A practitioner's saved choice is the slug, so the voice behind it can
# be re-made or swapped without breaking anyone's setting. Grace and
# Elijah were made with Inworld's voice design and live in the workspace
# INWORLD_API_KEY belongs to; they speak at 1.1x because that is how
# Kevin picked them. A voice that is gone, a missing key or any Inworld
# failure falls back to Nova — never silence.
INWORLD_TTS_URL = "https://api.inworld.ai/tts/v1/voice:stream"
INWORLD_VOICES_URL = "https://api.inworld.ai/tts/v1/voices"
INWORLD_MODEL = os.getenv("INWORLD_TTS_MODEL", "inworld-tts-2-flash")
INWORLD_MAX_CHARS = 4000                 # per request; longer speaks in Nova, uncut


@dataclass(frozen=True)
class FeaturedVoice:
    voice_id: str      # Inworld's id — stays on the server
    label: str
    desc: str
    rate: float        # Inworld speakingRate, 0.5–1.5


INWORLD_VOICES = {
    "grace": FeaturedVoice("misty-lemon-6417__design-voice-b82f90e7", "Grace",
                           "warm, steady woman — reassuring, unhurried", 1.1),
    # Kevin, 2026-10-17: "want to see it in real time to see if it was
    # better" — the same Grace at 1.0x, side by side in the picker, until
    # he keeps one speed and the other row goes.
    "grace-normal": FeaturedVoice("misty-lemon-6417__design-voice-b82f90e7", "Grace (normal speed)",
                                  "the same Grace, a little slower", 1.0),
    "elijah": FeaturedVoice("misty-lemon-6417__design-voice-b40ecacd", "Elijah",
                            "warm, steady man — a rich, low voice", 1.1),
    "jessica": FeaturedVoice("Jessica", "Jessica",
                             "encouraging, articulate woman — warm and clear", 1.0),
    "reed": FeaturedVoice("Reed", "Reed",
                          "clear, professional man — calm and direct", 1.0),
}
# Inworld's name for each wire format. "PCM" is headerless s16le at the
# rate asked for; LINEAR16 would put a WAV header on every chunk, which a
# client playing the bytes as they land hears as a click.
_IW_ENCODINGS = {"mp3": "MP3", "pcm": "PCM"}

# ── Tone notes (chief_tone, 2026-10-18) ──────────────────────────────
# Chief marks a reply that carries news with a note — [pleased] [proud]
# [gentle] [steady] [breathe] — and the app sends it along with the words.
# A featured voice speaks a piece with a tone note on Inworld's bigger
# model, which follows "steering" directions; a piece without one stays on
# Flash, which ignores them (a breath works on both). The directions are
# the ones Kevin picked by ear on the tone test (artifact
# TnbYNV74wuE7HytcFmEUkZ): "upbeat and pleased", "upbeat and proud", and a
# breath with "steady" where good news turns. Every other voice gets the
# words alone.
#
# The bigger model costs ~$25 / 1M characters against Flash's $15, so it
# has a platform-wide monthly cap: past INWORLD_TONE_MONTHLY_CHARS
# characters, notes are dropped and every piece speaks on Flash until the
# month turns. 0 = no cap.
INWORLD_TONE_MODEL = os.getenv("INWORLD_TONE_MODEL", "inworld-tts-2")
INWORLD_TONE_MONTHLY_CHARS = int(os.environ.get("INWORLD_TONE_MONTHLY_CHARS", "200000") or 0)
_IW_STEERING = {
    "pleased": "[say upbeat and pleased]",
    "proud": "[say upbeat and proud]",
    "gentle": "[sound gentle and sympathetic]",
    "steady": "[steady]",
    "breathe": "[breathe]",
}
MAX_BYTES = 25 * 1024 * 1024          # Whisper server-side limit
HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=60.0, pool=10.0)
TTS_TIMEOUT = httpx.Timeout(connect=10.0, read=30.0, write=30.0, pool=10.0)

logger = logging.getLogger("whisper_proxy")
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] whisper: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)


def _openai_key() -> str:
    return os.environ.get("OPENAI_API_KEY", "")


def _elevenlabs_key() -> str:
    return os.environ.get("ELEVENLABS_API_KEY", "")


def _inworld_key() -> str:
    """Inworld's Basic credential, as the dashboard copies it (with or
    without the "Basic " prefix)."""
    k = (os.environ.get("INWORLD_API_KEY") or "").strip()
    return k[6:].strip() if k.lower().startswith("basic ") else k


# ── A warm connection to the speech providers (2026-09-25) ───────────
# Every spoken sentence group used to open its own AsyncClient: a fresh
# TCP + TLS handshake to OpenAI or ElevenLabs per group, paid before the
# first byte of audio (Dev Desk, the voice output brief: "a warm persistent
# connection ... so no handshake cost is paid per turn"). One keep-alive
# pool per event loop now serves every request, and while a call is going
# (speech in the last ten minutes) a free request every 45s keeps the
# connection from idling shut between turns. Neither provider offers a
# plain streaming-TTS socket both can share, and a pooled HTTP/1.1
# connection removes exactly the cost the brief names — the handshake.
_TTS_HTTP: Optional[httpx.AsyncClient] = None
_TTS_HTTP_LOOP = None
_TTS_LAST_USE = {"openai": 0.0, "elevenlabs": 0.0, "inworld": 0.0}
_TTS_WARM_TASK = None
TTS_WARM_EVERY_S = 45
TTS_WARM_FOR_S = 600


def _tts_http(provider: str = "openai") -> httpx.AsyncClient:
    """The shared keep-alive client. Callers close their RESPONSE, never
    this client."""
    global _TTS_HTTP, _TTS_HTTP_LOOP, _TTS_WARM_TASK
    loop = asyncio.get_running_loop()
    if (_TTS_HTTP is None or getattr(_TTS_HTTP, "is_closed", False)
            or _TTS_HTTP_LOOP is not loop):
        _TTS_HTTP = httpx.AsyncClient(
            timeout=TTS_TIMEOUT,
            limits=httpx.Limits(max_keepalive_connections=16, max_connections=48,
                                keepalive_expiry=120.0))
        _TTS_HTTP_LOOP = loop
    _TTS_LAST_USE[provider] = time.monotonic()
    if (os.environ.get("TTS_KEEP_WARM") or "on").lower() != "off" and (
            _TTS_WARM_TASK is None or _TTS_WARM_TASK.done()):
        try:
            _TTS_WARM_TASK = loop.create_task(_keep_tts_warm())
        except Exception:  # pragma: no cover
            _TTS_WARM_TASK = None
    return _TTS_HTTP


async def _keep_tts_warm() -> None:
    while True:
        await asyncio.sleep(TTS_WARM_EVERY_S)
        now = time.monotonic()
        live = {p for p, t in _TTS_LAST_USE.items() if now - t < TTS_WARM_FOR_S}
        c = _TTS_HTTP
        if not live or c is None or getattr(c, "is_closed", False):
            return
        try:
            if "openai" in live and _openai_key():
                await c.get("https://api.openai.com/v1/models",
                            headers={"Authorization": f"Bearer {_openai_key()}"}, timeout=5.0)
            if "elevenlabs" in live and _elevenlabs_key():
                await c.get("https://api.elevenlabs.io/v1/models",
                            headers={"xi-api-key": _elevenlabs_key()}, timeout=5.0)
            if "inworld" in live and _inworld_key():
                # The French list is four voices (~750 bytes): the
                # cheapest request that keeps the connection open.
                await c.get(f"{INWORLD_VOICES_URL}?filter=language=fr",
                            headers={"Authorization": f"Basic {_inworld_key()}"}, timeout=5.0)
        except Exception:
            pass


# ── Short phrases, already spoken (2026-09-25) ───────────────────────
# The words that start a call turn are a small fixed set: the call's own
# openers ("Let me take a look."), the leads the reply's first track sends
# ("One second.", "On it.") and a few pleasantries. Their audio is the
# same every time for the same voice, so it is kept once rendered and
# served from memory — no provider call, no provider wait, no provider
# charge. Only short texts are kept (a reply sentence is not a phrase),
# bounded by count and bytes.
PHRASE_AUDIO_MAX_CHARS = 60
PHRASE_AUDIO_MAX_ENTRIES = 400
PHRASE_AUDIO_MAX_BYTES = 32 * 1024 * 1024
_PHRASE_AUDIO: "OrderedDict[tuple, bytes]" = OrderedDict()
_PHRASE_AUDIO_BYTES = {"n": 0}


def _phrase_key(provider: str, voice: str, model: str, fmt: str, spoken: str):
    if (os.environ.get("TTS_PHRASE_CACHE") or "on").lower() == "off":
        return None
    if not spoken or len(spoken) > PHRASE_AUDIO_MAX_CHARS:
        return None
    return (provider, voice, model, fmt, " ".join(spoken.split()).lower())


def _phrase_get(key) -> Optional[bytes]:
    if key is None:
        return None
    audio = _PHRASE_AUDIO.get(key)
    if audio is not None:
        _PHRASE_AUDIO.move_to_end(key)
    return audio


def _phrase_put(key, audio: bytes) -> None:
    if key is None or not audio or len(audio) > 2 * 1024 * 1024:
        return
    old = _PHRASE_AUDIO.pop(key, None)
    if old is not None:
        _PHRASE_AUDIO_BYTES["n"] -= len(old)
    _PHRASE_AUDIO[key] = audio
    _PHRASE_AUDIO_BYTES["n"] += len(audio)
    while _PHRASE_AUDIO and (len(_PHRASE_AUDIO) > PHRASE_AUDIO_MAX_ENTRIES
                             or _PHRASE_AUDIO_BYTES["n"] > PHRASE_AUDIO_MAX_BYTES):
        _, gone = _PHRASE_AUDIO.popitem(last=False)
        _PHRASE_AUDIO_BYTES["n"] -= len(gone)


def _phrase_response(audio: bytes, fmt: str) -> Response:
    headers = tts_response_headers(fmt)
    headers["X-TTS-Cache"] = "hit"
    return Response(content=audio, media_type=TTS_MEDIA_TYPES[fmt], headers=headers)


def _relay(upstream: httpx.Response, key) -> "AsyncIterator[bytes]":
    """Forward the provider's audio as it arrives; keep a copy of a short
    phrase's bytes once the stream has ended cleanly."""
    async def _stream():
        kept: Optional[list] = [] if key is not None else None
        complete = False
        try:
            async for chunk in upstream.aiter_bytes(chunk_size=4096):
                if kept is not None:
                    kept.append(chunk)
                yield chunk
            complete = True
        finally:
            await upstream.aclose()
            if complete and kept:
                _phrase_put(key, b"".join(kept))
    return _stream()


# ── Per-business voice metering helpers ──────────────────────────────
# Small in-process caches: TTS fires once per spoken sentence-group, so
# these checks must not add a DB round-trip to every chunk. Fail-open —
# a metering hiccup must never silence the Chief.

_OWNER_CACHE: dict = {}          # business_id -> (checked_at, owner_id)
_OWNER_CACHE_TTL_S = 300
_EL_CHARS_CACHE: dict = {}       # business_id -> (checked_at, month_key, chars)
_EL_CHARS_TTL_S = 120


def _month_bounds() -> tuple:
    now = time.gmtime()
    month_key = f"{now.tm_year:04d}-{now.tm_mon:02d}"
    month_start = f"{now.tm_year:04d}-{now.tm_mon:02d}-01T00:00:00+00:00"
    return month_key, month_start


def _owns_business(user_id: str, business_id: str) -> bool:
    """True when the business exists and belongs to user_id. Cached."""
    try:
        now = time.time()
        hit = _OWNER_CACHE.get(business_id)
        if hit and now - hit[0] < _OWNER_CACHE_TTL_S:
            return hit[1] == user_id
        rows = sb_clients.sb_get_as_service(
            f"/businesses?id=eq.{business_id}&select=owner_id&limit=1") or []
        owner_id = rows[0].get("owner_id") if rows else None
        _OWNER_CACHE[business_id] = (now, owner_id)
        return owner_id == user_id
    except Exception as e:
        logger.warning(f"voice metering owner check failed: {e}")
        return False


def _el_chars_this_month(business_id: str) -> int:
    """ElevenLabs characters this business has spoken this month, from
    the /ai/tts-el rows in api_usage. Cached; incremented locally by
    _note_el_chars so the cap doesn't lag behind by a cache window."""
    month_key, month_start = _month_bounds()
    now = time.time()
    hit = _EL_CHARS_CACHE.get(business_id)
    if hit and now - hit[0] < _EL_CHARS_TTL_S and hit[1] == month_key:
        return hit[2]
    try:
        rows = sb_clients.sb_get_as_service(
            f"/api_usage?business_id=eq.{business_id}&endpoint=eq./ai/tts-el"
            f"&created_at=gte.{month_start}&select=input_tokens&limit=10000") or []
        chars = sum(int(r.get("input_tokens") or 0) for r in rows)
    except Exception as e:
        logger.warning(f"voice metering usage read failed (fail-open): {e}")
        chars = hit[2] if hit and hit[1] == month_key else 0
    _EL_CHARS_CACHE[business_id] = (now, month_key, chars)
    return chars


def _note_el_chars(business_id: str, chars: int) -> None:
    """Bump the local cache after a successful ElevenLabs call so the
    cap tracks in real time between refreshes."""
    month_key, _ = _month_bounds()
    hit = _EL_CHARS_CACHE.get(business_id)
    if hit and hit[1] == month_key:
        _EL_CHARS_CACHE[business_id] = (hit[0], month_key, hit[2] + chars)


def _el_allowance_ok(business_id: str) -> bool:
    if ELEVENLABS_MONTHLY_CHARS_PER_BIZ <= 0:
        return True
    return _el_chars_this_month(business_id) < ELEVENLABS_MONTHLY_CHARS_PER_BIZ


_TONE_CHARS_CACHE: dict = {"at": 0.0, "month": "", "chars": 0}


def _tone_chars_this_month() -> int:
    """Characters every business spoke on the tone model this month, from
    the api_usage rows its pieces write. Cached like the ElevenLabs count,
    bumped locally between reads; a failed read keeps the last count.

    The month starts at "...T00:00:00Z", never "+00:00": a raw "+" in a
    query string reads as a space, PostgREST answers 400, and a failed read
    taken as no rows would let the cap never trip (measured 2026-10-18).
    One row per spoken piece: the cap trips around a thousand rows, far
    inside the row limit."""
    month_key, _ = _month_bounds()
    now = time.time()
    c = _TONE_CHARS_CACHE
    if c["month"] == month_key and now - c["at"] < _EL_CHARS_TTL_S:
        return c["chars"]
    try:
        rows = sb_clients.sb_get_as_service(
            f"/api_usage?endpoint=eq./ai/tts&model=eq.{INWORLD_TONE_MODEL}"
            f"&created_at=gte.{month_key}-01T00:00:00Z&select=input_tokens&limit=10000")
        if rows is None:
            raise RuntimeError("api_usage read failed")
        chars = sum(int(r.get("input_tokens") or 0) for r in rows)
    except Exception as e:
        logger.warning(f"tone-note usage read failed (fail-open): {e}")
        chars = c["chars"] if c["month"] == month_key else 0
    c.update(at=now, month=month_key, chars=chars)
    return chars


def _note_tone_chars(chars: int) -> None:
    month_key, _ = _month_bounds()
    if _TONE_CHARS_CACHE["month"] == month_key:
        _TONE_CHARS_CACHE["chars"] += chars


def _tone_allowed() -> bool:
    if INWORLD_TONE_MONTHLY_CHARS <= 0:
        return True
    return _tone_chars_this_month() < INWORLD_TONE_MONTHLY_CHARS


def _inworld_text(text: str, steer: bool) -> str:
    """What Inworld reads: each run of words made speakable on its own,
    each note in Inworld's own words — or, off the tone model, only the
    breaths, which Flash performs too."""
    out = []
    for kind, value in chief_tone.pieces(text):
        if kind == "words":
            out.append(normalize_for_speech(value))
        elif steer or value in chief_tone.NONVERBALS:
            out.append(_IW_STEERING[value])
    return " ".join(p for p in out if p)


# ═══════════════════════════════════════════════════════════════════════
# ROUTER
# ═══════════════════════════════════════════════════════════════════════

router = APIRouter(tags=["whisper_proxy"])


@router.post("/ai/whisper/transcribe")
async def transcribe(
    request: Request,
    audio: UploadFile = File(...),
    language: Optional[str] = Form(None),
    business_id: Optional[str] = Form(None),
    user: AuthedUser = Depends(require_user),
):
    """Transcribe an uploaded audio blob via OpenAI Whisper.

    `business_id` is OPTIONAL and only ever used to attribute the usage
    row — same ownership rail as /ai/tts (never trust a bare body field).
    A caller that omits it still transcribes; the row just lands with a
    user_id and no tenant, which is what every row looked like before."""
    _voice_rate_guard(request)
    # A paused church has no transcription until it resumes (plan_pause.py).
    # business_id is a form field here, which the write wall never reads.
    if business_id:
        import plan_pause
        await plan_pause.refuse_async(business_id, "ai")
    key = _openai_key()
    if not key:
        logger.error("OPENAI_API_KEY not configured")
        raise HTTPException(500, "OPENAI_API_KEY not configured on server")

    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(400, "no audio received")
    if len(audio_bytes) > MAX_BYTES:
        raise HTTPException(413, f"audio too large ({len(audio_bytes)} bytes, max {MAX_BYTES})")

    filename = audio.filename or "recording.webm"
    content_type = audio.content_type or "audio/webm"

    files = {"file": (filename, audio_bytes, content_type)}
    data: dict = {"model": WHISPER_MODEL}
    hear = transcribe_language(language)
    if hear:
        data["language"] = hear

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            resp = await client.post(
                OPENAI_API_URL,
                headers={"Authorization": f"Bearer {key}"},
                files=files,
                data=data,
            )
    except httpx.TimeoutException:
        logger.warning("Whisper request timed out")
        raise HTTPException(504, "Whisper API timed out")
    except httpx.HTTPError as e:
        logger.error(f"Whisper request failed: {e}")
        raise HTTPException(502, f"Whisper request failed: {e}")

    if resp.status_code >= 400:
        body = resp.text[:300]
        logger.warning(f"Whisper {resp.status_code}: {body}")
        raise HTTPException(resp.status_code, f"Whisper error: {body}")

    try:
        result = resp.json()
    except ValueError:
        raise HTTPException(502, "Whisper returned non-JSON response")

    logger.info(
        f"Whisper ok: bytes={len(audio_bytes)} "
        f"text_len={len(result.get('text', ''))} content_type={content_type}"
    )
    # Metering (beta-readiness audit): voice input was completely dark.
    # Whisper is $0.006/min; estimate minutes from the byte size of the
    # (opus/webm voice) blob — ~2.5 KB/sec is a reasonable voice rate.
    #
    # ATTRIBUTION (2026-08-24). The row was written with neither a
    # business_id nor a user_id, so every one of them was unattributable.
    # That is not a rounding error: measured over 2026-08-10..24, /ai/whisper
    # was 370 calls and $9.12 — 19.8% of the platform's entire AI bill, and
    # the single largest line no per-tenant control could see. spend_guard's
    # per-business ceiling cannot count what carries no business, and the
    # Costs view cannot show whose voice it was.
    #
    # Roughly 94% of Chief turns now arrive by voice (370 whisper calls
    # against 394 /chief/backend turns in the same window), so this is the
    # normal path, not an edge one.
    try:
        est_minutes = max(len(audio_bytes) / 2500.0 / 60.0, 1 / 60.0)
        biz = (business_id or "").strip() or None
        metered_biz = biz if (biz and _owns_business(user.id, biz)) else None
        await log_api_usage(
            endpoint="/ai/whisper", model=WHISPER_MODEL,
            input_tokens=0, output_tokens=0,
            business_id=metered_biz, user_id=user.id,
            units=pricing_config.voice_input_price(),
            cost_cents_override=round(est_minutes * 0.6, 4))  # $0.006/min = 0.6c/min
    except Exception:
        pass
    return result


# ═══════════════════════════════════════════════════════════════════════
# TTS (Text-to-Speech) proxy
# ═══════════════════════════════════════════════════════════════════════

class TTSRequest(BaseModel):
    text: str
    voice: Optional[str] = "nova"
    model: Optional[str] = TTS_MODEL_DEFAULT
    # Active business — attributes the spoken characters to a tenant for
    # metering. Optional: anonymous/unattributed requests still speak
    # (OpenAI voices only).
    business_id: Optional[str] = None
    # Wire format — "mp3" (default, the historical contract) or "pcm"
    # (raw s16le mono 24 kHz, for clients that play as the bytes land).
    format: Optional[str] = "mp3"


@router.post("/ai/tts/speak")
async def text_to_speech(req: TTSRequest, request: Request,
                         user: Optional[AuthedUser] = Depends(optional_user)):
    """Proxy TTS (OpenAI; Inworld for 'iw:' voice ids; ElevenLabs for
    'el:'). Streams raw mp3 audio back to the client for faster
    time-to-first-byte playback.

    Auth is OPTIONAL: OpenAI and Inworld voices work for any caller
    (rate-guarded, included with every plan). ElevenLabs voices are premium — they
    require a signed-in owner of business_id, bill 1 unit per chunk on
    the plan-allowance rails, and are capped per business per month
    (ELEVENLABS_MONTHLY_CHARS_PER_BIZ). Every deny falls back to OpenAI
    — voice never goes silent."""
    _voice_rate_guard(request)
    key = _openai_key()
    if not key:
        raise HTTPException(500, "OPENAI_API_KEY not configured on server")

    text = (req.text or "").strip()
    if not text:
        raise HTTPException(400, "text is required")
    if len(text) > TTS_MAX_CHARS:
        text = text[:TTS_MAX_CHARS]
    # Tone notes (chief_tone) are for the featured voices alone; every
    # other voice reads the words without them.
    plain = chief_tone.strip(text).strip()
    if not plain:
        raise HTTPException(400, "text is required")

    # Metering identity — attribute characters to the business only when
    # the signed-in caller actually owns it (these rows feed the billing
    # rails; never trust a bare body field).
    biz_id = (req.business_id or "").strip() or None
    metered_biz = biz_id if (user and biz_id and await asyncio.to_thread(_owns_business, user.id, biz_id)) else None

    # ElevenLabs routing — "el:<voice_id>" ids go to the ElevenLabs
    # streamer when the caller qualifies. EVERY deny falls back to the
    # OpenAI path below so a stale saved voice choice, a signed-out
    # session, or an exhausted allowance never silences the Chief.
    raw_voice = (req.voice or "nova").strip()
    fmt = resolve_tts_format(req.format)
    if raw_voice.startswith("el:"):
        el_key = _elevenlabs_key()
        el_voice_id = raw_voice[3:].strip()
        if not el_key or not el_voice_id:
            logger.warning("ElevenLabs voice requested but key or voice id missing — falling back to OpenAI nova")
        elif not metered_biz:
            logger.warning("ElevenLabs voice requires a signed-in owner + business_id — falling back to OpenAI nova")
        elif not await asyncio.to_thread(_el_allowance_ok, metered_biz):
            logger.info(f"ElevenLabs monthly char cap reached for business {metered_biz} — falling back to OpenAI nova")
        else:
            spoken = await _elevenlabs_speak(plain, el_voice_id, el_key,
                                             business_id=metered_biz,
                                             user_id=user.id if user else None,
                                             fmt=fmt)
            if spoken is None:
                # The concurrent-request cap is a moment, not an outage:
                # the previous sentence of the SAME reply is usually the
                # request still in flight. One short wait and a second
                # try keeps Chief's voice the same across a call instead
                # of switching to Nova mid-sentence (2026-09-19 log:
                # "concurrent_limit_exceeded" → "falling back to OpenAI nova").
                await asyncio.sleep(ELEVENLABS_BUSY_RETRY_S)
                spoken = await _elevenlabs_speak(plain, el_voice_id, el_key,
                                                 business_id=metered_biz,
                                                 user_id=user.id if user else None,
                                                 fmt=fmt)
            if spoken is not None:
                return spoken
            # ElevenLabs was busy (429, concurrent-request cap on the
            # shared account) or down (5xx). Seen live 2026-09-14: a
            # voice turn that took 37s and then said nothing, because
            # the reply was withheld by the provider, not by Chief.
            logger.warning("ElevenLabs unavailable for this reply — falling back to OpenAI nova")

    # Inworld routing — "iw:<slug>" picks one of the featured voices.
    # Included like Nova, so no owner check and no allowance; any miss
    # (unknown slug, no key, Inworld down) speaks with Nova instead.
    if raw_voice.startswith("iw:"):
        featured = INWORLD_VOICES.get(raw_voice[3:].strip().lower())
        iw_key = _inworld_key()
        if not featured or not iw_key:
            logger.warning(f"Inworld voice {raw_voice!r} unknown or key missing — falling back to OpenAI nova")
        else:
            spoken_iw = await _inworld_speak(text, featured, iw_key,
                                             business_id=metered_biz,
                                             user_id=user.id if user else None,
                                             fmt=fmt)
            if spoken_iw is None and plain != text:
                # The tone model missed: the same voice on Flash, words
                # only, before Nova.
                spoken_iw = await _inworld_speak(plain, featured, iw_key,
                                                 business_id=metered_biz,
                                                 user_id=user.id if user else None,
                                                 fmt=fmt)
            if spoken_iw is not None:
                return spoken_iw
            logger.warning("Inworld unavailable for this reply — falling back to OpenAI nova")

    voice = raw_voice.lower()
    if voice not in TTS_VOICES:
        voice = "nova"

    model = resolve_tts_model(req.model)

    # Symbols become words at the wire, so "$1,234.56" is spoken the same
    # way no matter which client called us — the web app normalizes for
    # its own local browser-speech path, but the KAI agent and the mobile
    # app do not, and they reach this endpoint too.
    spoken = normalize_for_speech(plain)[:TTS_MAX_CHARS]

    # A short phrase already rendered in this voice: no provider call.
    phrase_key = _phrase_key("openai", voice, model, fmt, spoken)
    cached = _phrase_get(phrase_key)
    if cached is not None:
        logger.info(f"TTS phrase cache hit: chars={len(spoken)} voice={voice} format={fmt}")
        return _phrase_response(cached, fmt)

    # Use httpx streaming so we forward chunks as OpenAI produces them,
    # instead of buffering the entire mp3 in memory first — over the shared
    # keep-alive connection (no handshake per sentence).
    client = _tts_http("openai")

    try:
        upstream = await client.send(
            client.build_request(
                "POST",
                OPENAI_TTS_URL,
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "input": spoken,
                    "voice": voice,
                    "response_format": fmt,
                },
            ),
            stream=True,
        )
    except httpx.TimeoutException:
        logger.warning("TTS request timed out")
        raise HTTPException(504, "TTS API timed out")
    except httpx.HTTPError as e:
        logger.error(f"TTS request failed: {e}")
        raise HTTPException(502, f"TTS request failed: {e}")

    if upstream.status_code >= 400:
        body = (await upstream.aread()).decode("utf-8", errors="replace")[:300]
        await upstream.aclose()
        logger.warning(f"TTS {upstream.status_code}: {body}")
        raise HTTPException(upstream.status_code, f"TTS error: {body}")

    logger.info(
        f"TTS streaming: chars={len(text)} spoken={len(spoken)} "
        f"voice={voice} model={model} format={fmt}")
    # Metering (beta-readiness audit): every spoken reply was dark. TTS is
    # priced per character — pass the char count as input_tokens; the
    # tts-1 / tts-1-hd table entries are per-1M-char so the cost is exact.
    # business_id/user_id attribute the row for analytics; /ai/tts carries
    # UNIT weight 0 (included with every plan — see usage_metering).
    #
    # Counts the SPOKEN length, not the raw: OpenAI bills what we send, and
    # this row feeds the spend guard, so anything shorter would understate
    # real money. (The ElevenLabs row is the other way round — it also
    # drives a per-business quota. See _elevenlabs_speak.)
    try:
        await log_api_usage(
            endpoint="/ai/tts", model=model,
            input_tokens=len(spoken), output_tokens=0,
            business_id=metered_biz, user_id=user.id if user else None)
    except Exception:
        pass

    return StreamingResponse(
        _relay(upstream, phrase_key),
        media_type=TTS_MEDIA_TYPES[fmt],
        headers=tts_response_headers(fmt),
    )


# ElevenLabs' name for each wire format. pcm_24000 is on every tier
# (only pcm_44100 is gated), and matches OpenAI's PCM rate so the client
# decodes both providers the same way.
_EL_OUTPUT_FORMATS = {"mp3": "mp3_44100_128", "pcm": "pcm_24000"}


async def _elevenlabs_speak(text: str, voice_id: str, key: str,
                            business_id: Optional[str] = None,
                            user_id: Optional[str] = None,
                            fmt: str = "mp3") -> Optional[Response]:
    """Stream ElevenLabs TTS back to the client — same audio-over-HTTP
    contract as the OpenAI path (mp3 or raw PCM, chosen by `fmt`), so
    the frontend audio pipeline doesn't know or care which provider
    spoke."""
    if len(text) > ELEVENLABS_MAX_CHARS:
        text = text[:ELEVENLABS_MAX_CHARS]
    fmt = fmt if fmt in _EL_OUTPUT_FORMATS else "mp3"

    # Symbols become words at the wire. turbo_v2_5 does NOT normalize on
    # its own — apply_text_normalization is Enterprise-only on the v2.5
    # models — so without this a premium voice reads money worse than the
    # free one. `text` stays the raw form on purpose; see the metering
    # note below.
    spoken = normalize_for_speech(text)[:ELEVENLABS_MAX_CHARS]

    # A short phrase already rendered in this voice: served from memory. No
    # ElevenLabs characters are spent, so none count against the cap.
    phrase_key = _phrase_key("elevenlabs", voice_id, ELEVENLABS_MODEL, fmt, spoken)
    cached = _phrase_get(phrase_key)
    if cached is not None:
        logger.info(f"ElevenLabs phrase cache hit: chars={len(spoken)} voice={voice_id}")
        return _phrase_response(cached, fmt)

    client = _tts_http("elevenlabs")
    try:
        upstream = await client.send(
            client.build_request(
                "POST",
                f"{ELEVENLABS_TTS_URL}/{voice_id}/stream?output_format={_EL_OUTPUT_FORMATS[fmt]}",
                headers={"xi-api-key": key, "Content-Type": "application/json"},
                json={"text": spoken, "model_id": ELEVENLABS_MODEL},
            ),
            stream=True,
        )
    except httpx.TimeoutException:
        logger.warning("ElevenLabs TTS timed out")
        raise HTTPException(504, "TTS API timed out")
    except httpx.HTTPError as e:
        logger.error(f"ElevenLabs TTS failed: {e}")
        raise HTTPException(502, f"TTS request failed: {e}")

    if upstream.status_code >= 400:
        body = (await upstream.aread()).decode("utf-8", errors="replace")[:300]
        await upstream.aclose()
        logger.warning(f"ElevenLabs TTS {upstream.status_code}: {body}")
        # Busy or broken upstream: None tells the caller to speak with the
        # included voice instead. A 4xx that is about THIS request (a bad
        # voice id, an unauthorized key) still surfaces as an error.
        if upstream.status_code == 429 or upstream.status_code >= 500:
            return None
        raise HTTPException(upstream.status_code, f"TTS error: {body}")

    logger.info(
        f"ElevenLabs TTS streaming: chars={len(text)} spoken={len(spoken)} "
        f"voice={voice_id} biz={business_id} format={fmt}")
    # Metering — per character (input_tokens), attributed to the business.
    # Endpoint /ai/tts-el is DISTINCT from /ai/tts on purpose: it bills
    # 1 unit per chunk on the plan-allowance rails (usage_metering
    # UNIT_WEIGHTS) and is what the monthly char cap sums.
    #
    # Counts the RAW length, not the spoken one. This row drives
    # ELEVENLABS_MONTHLY_CHARS_PER_BIZ, and spelling "$" out is OUR
    # formatting decision — a practitioner should not lose voice
    # allowance because we made the number pronounceable. The tradeoff is
    # deliberate and small: the cost side of this row now understates the
    # true billed characters by the width of the expansion (money-bearing
    # text only, single digits of percent). If that ever needs to be
    # exact, the fix is a second field, not a bigger number here.
    if business_id:
        _note_el_chars(business_id, len(text))

    async def metered_audio():
        try:
            async for chunk in _relay(upstream, phrase_key):
                yield chunk
        finally:
            # Do not hold ready audio behind a database round trip.
            try:
                await log_api_usage(endpoint="/ai/tts-el", model=ELEVENLABS_MODEL,
                    input_tokens=len(text), output_tokens=0,
                    business_id=business_id, user_id=user_id)
            except Exception:
                pass

    return StreamingResponse(metered_audio(), media_type=TTS_MEDIA_TYPES[fmt],
        headers=tts_response_headers(fmt))


async def _inworld_chunks(upstream: httpx.Response) -> "AsyncIterator[bytes]":
    """Inworld's stream is one JSON object per line, each carrying a
    base64 slice of audio. An error line ends the stream with an
    exception, so a failure before the first audio can still fall back.
    PCM slices are kept sample-aligned: an odd trailing byte waits for
    the next slice instead of shifting every sample after it."""
    carry = b""
    async for line in upstream.aiter_lines():
        if not line.strip():
            continue
        msg = json.loads(line)
        if msg.get("error"):
            raise RuntimeError(f"Inworld stream error: {str(msg['error'])[:200]}")
        b64 = (msg.get("result") or {}).get("audioContent")
        if not b64:
            continue
        audio = carry + base64.b64decode(b64)
        cut = len(audio) - (len(audio) % 2)
        carry = audio[cut:]
        if audio[:cut]:
            yield audio[:cut]
    if carry:
        yield carry


async def _inworld_speak(text: str, voice: FeaturedVoice, key: str,
                         business_id: Optional[str] = None,
                         user_id: Optional[str] = None,
                         fmt: str = "mp3") -> Optional[Response]:
    """Stream an Inworld voice back to the client — same audio-over-HTTP
    contract as the OpenAI path. Returns None (the caller speaks with
    Nova) on anything that stops audio before it starts: a request
    Inworld refuses, a timeout, an error before the first slice."""
    fmt = fmt if fmt in _IW_ENCODINGS else "mp3"
    # A tone note (chief_tone) puts this piece on the tone model, while
    # the month's cap allows; everything else speaks on Flash.
    toned = chief_tone.steers(text) and await asyncio.to_thread(_tone_allowed)
    model = INWORLD_TONE_MODEL if toned else INWORLD_MODEL
    spoken = _inworld_text(text, steer=toned)
    if not spoken or len(spoken) > INWORLD_MAX_CHARS:
        return None

    phrase_key = _phrase_key("inworld", voice.voice_id, f"{model}@{voice.rate}", fmt, spoken)
    cached = _phrase_get(phrase_key)
    if cached is not None:
        logger.info(f"Inworld phrase cache hit: chars={len(spoken)} voice={voice.label}")
        return _phrase_response(cached, fmt)

    client = _tts_http("inworld")
    try:
        upstream = await client.send(
            client.build_request(
                "POST", INWORLD_TTS_URL,
                headers={"Authorization": f"Basic {key}", "Content-Type": "application/json"},
                json={
                    "text": spoken,
                    "voiceId": voice.voice_id,
                    "modelId": model,
                    "audioConfig": {
                        "audioEncoding": _IW_ENCODINGS[fmt],
                        "sampleRateHertz": TTS_PCM_SAMPLE_RATE,
                        "speakingRate": voice.rate,
                    },
                },
            ),
            stream=True,
        )
    except httpx.HTTPError as e:
        logger.warning(f"Inworld TTS failed to connect: {e}")
        return None

    if upstream.status_code >= 400:
        body = (await upstream.aread()).decode("utf-8", errors="replace")[:300]
        await upstream.aclose()
        logger.warning(f"Inworld TTS {upstream.status_code}: {body}")
        return None

    # Hold the response until the first slice of audio exists: an error
    # after we have answered 200 could no longer fall back to Nova.
    chunks = _inworld_chunks(upstream)
    try:
        first = await chunks.__anext__()
    except Exception as e:  # noqa: BLE001 — StopAsyncIteration included
        await upstream.aclose()
        logger.warning(f"Inworld TTS gave no audio: {e!r}")
        return None

    logger.info(f"Inworld TTS streaming: chars={len(spoken)} voice={voice.label} "
                f"rate={voice.rate} format={fmt} model={model}")
    if toned:
        _note_tone_chars(len(spoken))

    async def audio():
        kept: Optional[list] = [first] if phrase_key is not None else None
        complete = False
        try:
            yield first
            async for chunk in chunks:
                if kept is not None:
                    kept.append(chunk)
                yield chunk
            complete = True
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Inworld stream ended early: {e!r}")
        finally:
            await upstream.aclose()
            if complete and kept:
                _phrase_put(phrase_key, b"".join(kept))
            # Metering after the audio, never in front of it. /ai/tts is
            # included (UNIT weight 0); the row prices the characters
            # Inworld was sent, which is what it bills — notes included —
            # and the tone model's rows are what its monthly cap sums.
            try:
                await log_api_usage(endpoint="/ai/tts", model=model,
                                    input_tokens=len(spoken), output_tokens=0,
                                    business_id=business_id, user_id=user_id)
            except Exception:
                pass

    return StreamingResponse(audio(), media_type=TTS_MEDIA_TYPES[fmt],
                             headers=tts_response_headers(fmt))


def _featured_voices() -> list:
    """The Inworld voices for the picker — slugs and words only; the
    Inworld ids stay here. Empty without a key, so the picker never
    offers a voice that would only ever speak as Nova."""
    if not _inworld_key():
        return []
    return [{"id": f"iw:{slug}", "label": v.label, "desc": v.desc}
            for slug, v in INWORLD_VOICES.items()]


# In-process cache — the voice list changes rarely; don't hit the
# ElevenLabs API on every picker open.
_EL_VOICES_CACHE: dict = {"at": 0.0, "voices": []}
_EL_VOICES_TTL_S = 300


@router.get("/ai/tts/voices")
async def list_tts_voices(request: Request):
    """Voices beyond the built-in OpenAI ones, shaped for the frontend
    voice picker: the featured Inworld voices first ([{id: "iw:<slug>",
    label, desc}]), then the ElevenLabs voices connected to this
    deployment's account ("el:<voice_id>"). Each part is empty when its
    key isn't configured — the picker simply doesn't render that section
    (no dead-end)."""
    _voice_rate_guard(request)
    featured = _featured_voices()
    key = _elevenlabs_key()
    if not key:
        return {"voices": featured}

    now = time.time()
    if _EL_VOICES_CACHE["voices"] and now - _EL_VOICES_CACHE["at"] < _EL_VOICES_TTL_S:
        return {"voices": featured + _EL_VOICES_CACHE["voices"]}

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            resp = await client.get(ELEVENLABS_VOICES_URL, headers={"xi-api-key": key})
        if resp.status_code >= 400:
            logger.warning(f"ElevenLabs voices list {resp.status_code}")
            return {"voices": featured + _EL_VOICES_CACHE["voices"]}
        data = resp.json()
        voices = []
        for v in (data.get("voices") or []):
            vid = v.get("voice_id")
            if not vid:
                continue
            labels = v.get("labels") or {}
            desc_bits = [labels.get(k) for k in ("gender", "accent", "description") if labels.get(k)]
            voices.append({
                "id": f"el:{vid}",
                "label": v.get("name") or "Voice",
                "desc": ", ".join(desc_bits) or "ElevenLabs voice",
            })
        _EL_VOICES_CACHE.update(at=now, voices=voices)
        return {"voices": featured + voices}
    except Exception as e:
        logger.warning(f"ElevenLabs voices list failed: {e}")
        return {"voices": featured + _EL_VOICES_CACHE["voices"]}


# ═══════════════════════════════════════════════════════════════════════
# HEALTH
# ═══════════════════════════════════════════════════════════════════════

@router.get("/ai/whisper/health")
async def health():
    """Liveness probe — confirms the router is mounted and the key is set."""
    return {
        "status": "ok",
        "key_present": bool(_openai_key()),
        "elevenlabs_key_present": bool(_elevenlabs_key()),
        "elevenlabs_monthly_chars_per_biz": ELEVENLABS_MONTHLY_CHARS_PER_BIZ,
        "inworld_key_present": bool(_inworld_key()),
        "inworld_model": INWORLD_MODEL,
        "inworld_tone_model": INWORLD_TONE_MODEL,
        "inworld_tone_monthly_chars": INWORLD_TONE_MONTHLY_CHARS,
        "inworld_voices": sorted(INWORLD_VOICES),
        "whisper_model": WHISPER_MODEL,
        "tts_model": TTS_MODEL_DEFAULT,
        "tts_voices": sorted(TTS_VOICES),
        "max_bytes": MAX_BYTES,
        "tts_max_chars": TTS_MAX_CHARS,
    }
