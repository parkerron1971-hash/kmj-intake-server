"""
stream_health.py — what a church's stream looks like right now.

Mission M-14 (Kevin, 2026-11-30, on the Live room design
https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC: "go with the
suggestions"). The Live room's pre-flight check and its health view need
facts nobody passed on: the relay measures how fast a stream arrives every
second and supervises each copy it sends, but it only ever told the backend
how many seconds it had recorded, once a minute.

The relay now reports what it sees (stream_relay/agent/relay_agent.py,
`health`), on its heartbeat and every ten seconds in between
(POST /stream-relay/relay/pulse):

    mbps         how fast the stream is arriving, megabits a second
    up, up_s     is the switcher connected, and for how long
    reconnects   times it dropped and came back in this recording
    tracks       what the stream carries, e.g. ["H264", "MPEG-4 Audio"]
                 (None when the relay couldn't tell)
    recording    {up, restarts, stopped}
    copies       {"youtube": {up, restarts}, "facebook": {...}}

This module cleans a report, saves it on the session
(stream_sessions.health, health_at; supabase/APPLY-2026-11-30-stream-health.sql)
and hands it to the team's screens with two things worked out: whether the
stream carries a picture and sound, and how old the report is.

It is saved in the database, never in memory: the web tier runs several
replicas, and the report and the screen that reads it land on different
ones.

A report is facts for a screen. Nothing here decides anything about a
stream: a missing, stale or malformed report never stops, holds or opens
one. The relay's own word is cleaned on the way in (bounded numbers, known
names, short strings), so a wrong report can only show a wrong number.

Behind LIVE_FLOW = off | owner | on (default owner), M-14's one switch, read
here on its own, for what the team's screens are shown. The relay's reports
are saved whenever the columns exist.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import sb_clients

# A report older than this is not "now": the screen says the relay has gone quiet.
STALE_S = 45
READY_RETRY_S = 300
COPY_NAMES = ("youtube", "facebook")
STOPPED = ("", "disk", "length", "backlog")
_VIDEO = ("h264", "h265", "hevc", "av1", "vp8", "vp9", "mpeg-4 video", "mpeg-1/2 video", "m-jpeg")
_AUDIO = ("audio", "aac", "opus", "mp3", "g711", "g722", "lpcm", "ac-3", "vorbis")


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _ts(v: Any) -> Optional[datetime]:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def mode() -> str:
    m = (os.environ.get("LIVE_FLOW") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(business_id: Any) -> bool:
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        try:
            import member_asks
            return bool(member_asks.platform_church(business_id))
        except Exception:  # noqa: BLE001 — a read that fails is a no
            return False
    return False


_ready_lock = threading.Lock()
_ready: Dict[str, Any] = {"yes": False, "asked": 0.0}


def ready() -> bool:
    """Are the columns there? A yes is kept for the life of the process; a
    no is asked again after READY_RETRY_S."""
    with _ready_lock:
        if _ready["yes"]:
            return True
        if time.time() - _ready["asked"] < READY_RETRY_S:
            return False
        _ready["asked"] = time.time()
    rows = sb_clients.sb_get_as_service("/stream_sessions?select=id,health,health_at&limit=1")
    yes = isinstance(rows, list)
    with _ready_lock:
        _ready["yes"] = yes
    return yes


def forget_ready() -> None:
    """For tests."""
    with _ready_lock:
        _ready.update(yes=False, asked=0.0)


# ── a report, cleaned ────────────────────────────────────────────────


def _num(v: Any, lo: float, hi: float) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return lo
    if n != n:                      # NaN
        return lo
    return min(max(n, lo), hi)


def _copy(v: Any) -> Dict[str, Any]:
    v = v if isinstance(v, dict) else {}
    return {"up": v.get("up") is True, "restarts": int(_num(v.get("restarts"), 0, 100000))}


def clean(raw: Any) -> Optional[Dict[str, Any]]:
    """The relay's report with every value bounded and every name known.
    None when it isn't a report at all. Pure."""
    if not isinstance(raw, dict):
        return None
    tracks = raw.get("tracks")
    names: Optional[List[str]] = None
    if isinstance(tracks, list):
        names = [" ".join(str(t).split())[:40] for t in tracks[:8] if isinstance(t, (str, int, float))]
    rec = raw.get("recording") if isinstance(raw.get("recording"), dict) else {}
    stopped = str(rec.get("stopped") or "")
    copies = raw.get("copies") if isinstance(raw.get("copies"), dict) else {}
    return {
        "mbps": round(_num(raw.get("mbps"), 0, 1000), 2),
        "up": raw.get("up") is True,
        "up_s": int(_num(raw.get("up_s"), 0, 7 * 24 * 3600)),
        "reconnects": int(_num(raw.get("reconnects"), 0, 100000)),
        "tracks": names,
        "recording": {**_copy(rec), "stopped": stopped if stopped in STOPPED else "other"},
        "copies": {name: _copy(copies[name]) for name in COPY_NAMES if name in copies},
    }


def carries(tracks: Optional[List[str]]) -> Dict[str, Optional[bool]]:
    """Does the stream carry a picture and sound? None for each when the
    relay couldn't tell what it carries. Pure."""
    if tracks is None:
        return {"picture": None, "sound": None}
    low = [str(t).lower() for t in tracks]
    return {"picture": any(any(v in t for v in _VIDEO) for t in low),
            "sound": any(any(a in t for a in _AUDIO) for t in low)}


# ── save and show ────────────────────────────────────────────────────


def save(session_id: str, raw: Any, now: Optional[datetime] = None) -> bool:
    """Save a report on its live session. Best effort and quiet: False when
    there was nothing to save, the columns aren't there, or it didn't save.
    Never raises: a report must never fail the relay's call."""
    try:
        report = clean(raw)
        if report is None or not ready():
            return False
        out = sb_clients.sb_patch_as_service(
            f"/stream_sessions?id=eq.{_q(session_id)}&status=eq.live",
            {"health": report, "health_at": (now or now_utc()).isoformat()})
        return isinstance(out, list) and bool(out)
    except Exception as e:  # noqa: BLE001
        print(f"[stream_health] a report didn't save: {type(e).__name__}", flush=True)
        return False


def view(business_id: str, session_id: str, now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """The last report for the team's screens: the report, whether the
    stream carries a picture and sound, how old the report is and whether
    that is too old to call "now". None when this church doesn't have it,
    no report has come yet, or it couldn't be read."""
    if not church_open(business_id) or not ready():
        return None
    rows = sb_clients.sb_get_as_service(
        f"/stream_sessions?id=eq.{_q(session_id)}&business_id=eq.{_q(business_id)}&select=health,health_at&limit=1")
    if not isinstance(rows, list) or not rows:
        return None
    report, at = clean(rows[0].get("health")), _ts(rows[0].get("health_at"))
    if report is None or at is None:
        return None
    age = max(int(((now or now_utc()) - at).total_seconds()), 0)
    return {**report, **carries(report["tracks"]), "at": at.isoformat(), "age_s": age, "stale": age > STALE_S}
