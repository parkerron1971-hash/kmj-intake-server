"""
stream_relay_router.py — our own stream relay, the system's side (2026-10-16).

The church's streaming software (OBS, ProPresenter...) sends ONE stream to
our relay server instead of to YouTube. The relay (stream_relay/ in this
repo, on a DigitalOcean droplet) passes copies on to YouTube and Facebook
unchanged and writes the service to a PRIVATE Cloudflare R2 bucket as it
streams. So:

  * members watch live in the member app through our player page here,
    which hands out short-lived signed links to the bucket (no cost per
    viewer, nothing in the bucket is public);
  * the recording becomes an unpublished sermon draft when the service
    ends, playable only by the church's managers until they publish it;
  * YouTube and Facebook still get the stream, exactly as today.

The team's side (a manager or the owner — the live_router check):

  GET   /stream-relay?business_id=      the address, the key's last 4, where copies go, live now, recent
  POST  /stream-relay/key               {business_id}  — make (or replace) the stream key; shown ONCE
  PATCH /stream-relay/settings          {business_id, youtube_key?, youtube_on?, facebook_key?,
                                         facebook_on?, sermon_drafts?}

Anyone, checked per request (the player and its playlist):

  GET   /stream-relay/watch/<session>           our player page
  GET   /stream-relay/media/<session>/index.m3u8
        Plays while the stream is live, or once a PUBLISHED sermon carries
        it, or with a manager's signed link (?t=, minted in the overview,
        hours long). Anything else is a 404. Every segment line is a
        presigned R2 link that expires; the bucket itself is never public.

The relay's side (the shared secret in X-Relay-Secret; fails closed, and
answers 403 while streaming is switched off):

  POST  /stream-relay/relay/verify      {stream_id, key}  — may this key stream? where copies go
  POST  /stream-relay/relay/confirm     {grants: [{stream_id, key_hash}, ...]}  (200 at most)
        Which of the keys the relay remembers are still good. The relay
        keeps a key the backend confirmed so a backend outage doesn't stop
        a service, for 24 hours at most, and asks this once an hour (Kevin,
        2026-10-29: a revoked key stops within an hour while the backend is
        up). 200 {confirmed: [stream_id, ...]}: a stream id is in it only
        when its church's CURRENT key has that hash and verify would admit
        it now. One left out is cut by the relay, so a failed read is a 503
        (the relay changes nothing), never a short list. 422 for more than
        200 or a malformed entry.
  POST  /stream-relay/relay/started     {stream_id, key, run_id, recorded_s?, bytes?, ending?}
        The stream is up, AND the relay's heartbeat (every minute while it
        is): opens or repairs the session and its live service, records
        that the relay still holds it, and returns where copies go now (so
        a removed key or a rotated stream key takes effect within a minute).
        The session id is derived from the relay's run id, so a retry after
        a half-finished start repairs the same session. Answers:
          200  the session (live, or for `ending`, already over).
          409  {detail: {session_id, playlist_path}}: this run's session is
               over (ended, or being finished). Nothing else was touched.
          503  try again: a failed read or write, or ANOTHER run of this
               stream is live and still beating (HANDOVER_QUIET_S; detail
               {error: "another run is live", key_ok: true,
               retry_after_s}). A run the backend never saw takes over
               only from one that has gone quiet; an `ending` request
               never takes over at all.
  POST  /stream-relay/relay/ended       {session_id, duration_s, bytes}
        Close it: end the live service, save the draft, then mark it ended.
        200 only when all three are saved; a retry, or two at once, makes
        one draft (its id is derived from the session's). Works while
        switched off, so turning streaming off never strands a service.

A session goes live -> ending -> ended. Every change of state is one
database function under one lock per church
(APPLY-2026-10-29-stream-relay-transitions.sql): a start, an end and the
sweep can't interleave inside one, and an old run's late request can't
retire a newer run (Codex B2-R/B3-R, 2026-10-16). 'ending' means the live
service is closed and the draft isn't saved yet; it frees the church's one
live slot. A session's totals only go up, and an end's totals are saved
(by the close) before anything can fail; the draft is made from the saved
length, inserted, linked and the session marked ended in ONE step (the
finish), so no retry, competing end or sweep can end a session before its
draft is accounted for (Codex B3-F, 2026-10-29).

A live session the relay stops reporting (a lost droplet, an end that never
got through) is closed by sweep_stale(), run every 10 minutes and before an
overview, so it is never reused next Sunday; an ending one whose draft
never got saved is finished by it too.

The church's stream key is `<stream_id>?key=<secret>`: the relay's path is
the stream id (not secret; logs show it), the secret rides in the query
(never logged). Only sha256(secret) is stored; the church sees it once.
YouTube / Facebook keys are Fernet ciphertext (STREAM_DEST_ENCRYPTION_KEY)
and are decrypted only for the relay. The tables and functions are
server-only (APPLY-2026-10-16-stream-relay.sql, then
APPLY-2026-10-29-stream-relay-transitions.sql, which also carries the
heartbeat column).

Env (all of them make the feature "ready"; without them it stays quiet):
  STREAM_RELAY_SECRET          shared with the relay server
  STREAM_DEST_ENCRYPTION_KEY   Fernet key for the YouTube/Facebook keys (also signs managers' links)
  STREAM_INGEST_URL            what the church types as the server, rtmps://stream.<domain>:443/live
  STREAM_R2_ENDPOINT           https://<account>.r2.cloudflarestorage.com
  STREAM_R2_BUCKET             the private media bucket
  STREAM_R2_ACCESS_KEY_ID      an R2 token with READ on that bucket only
  STREAM_R2_SECRET_ACCESS_KEY

Optional, and not part of "ready": STREAM_R2_WRITE_ACCESS_KEY_ID and
STREAM_R2_WRITE_SECRET_ACCESS_KEY, a token with Object Read & Write on the
same bucket. church_storage uses it to delete a recording a church removes
(or one kept past its 14 days while the church was full); recording_copy
uses it to sign the upload of a recording's smaller copy and to delete the
full-quality segments 14 days after the service. Without it nothing is ever
deleted or copied and the storage warnings stay quiet.

The smaller copy (recording_copy.py): once a recording's copy.mp4 is the
one that stays (14 days after the service, or once its full-quality
segments are gone), the watch page plays that file through a signed link
instead of the playlist, under the same rules of who may watch.
"""
from __future__ import annotations

import hashlib
import hmac
import html as _html
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field

import sb_clients
from auth_supabase import AuthedUser, require_user
from kids_router import _uuid, require

router = APIRouter(tags=["stream-relay"])

# A sermon draft is made only from a recording at least this long: a
# sound check or a dropped test stream is not a service.
DRAFT_MIN_SECONDS = 5 * 60
# A live session the relay hasn't reported for this long is over. The
# relay reports every minute, and waits 10 minutes for a dropped stream,
# so this only fires for a lost relay or a finish that never got through.
STALE_S = 45 * 60
# A run the backend has never seen takes over a church's live session only
# once that session has missed this many seconds of beats (one a minute):
# a different run id alone is not proof of a newer run.
HANDOVER_QUIET_S = 3 * 60
# An ending session (live service closed, draft not saved) its relay hasn't
# finished for this long is finished by the sweep.
ENDING_GRACE_S = 15 * 60
# Members hear "live now" at most once in this window per church: a
# sound check and the service an hour later are one alert, not two.
LIVE_ALERT_COOLDOWN_S = 3 * 3600
# A manager's link to a recording works this long.
STAFF_LINK_S = 6 * 3600
# Each segment link in a playlist works this long, and is re-signed
# after RESIGN_S so a link handed out is always good for hours.
SEGMENT_LINK_S = 4 * 3600
SEGMENT_RESIGN_S = 3600
# While a service is live our player gets only its newest segments, the
# last two minutes. Every viewer reloads the playlist every few seconds,
# and the whole service's list (one signed link per 4 s segment) passes
# 800 KB in the second hour: at 300 viewers that was most of what a
# church's streaming cost us (Kevin 2026-10-30, "make fix"). The whole
# list plays once the service is over.
LIVE_WINDOW_SEGMENTS = 30

DEST_KEY_MAX = 300
_DEST_KEY_RE = re.compile(r"^[A-Za-z0-9_\-.?=&]+$")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
STREAM_ID_RE = re.compile(r"^[0-9a-f]{20}$")
SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
SEGMENT_RE = re.compile(r"^seg_\d{6}\.ts$")
# Ids derived from other ids (a session from the relay's run, a draft and a
# live service from their session), so a retry lands on the same row.
_NS = uuid.UUID("5b0e3c1e-8f4a-4d7b-9a35-4e0f2c6d1a77")

# Where each platform takes a stream, over TLS. The church pastes only its
# stream key; the address is ours to know.
DESTINATIONS = {
    "youtube": ("YouTube", "rtmps://a.rtmps.youtube.com/live2/"),
    "facebook": ("Facebook", "rtmps://live-api-s.facebook.com:443/rtmp/"),
}
# A pasted full address is cut back to its key.
_PASTED_PREFIXES = (
    "rtmps://a.rtmps.youtube.com/live2/", "rtmp://a.rtmp.youtube.com/live2/",
    "rtmps://b.rtmps.youtube.com/live2/", "rtmp://b.rtmp.youtube.com/live2/",
    "rtmps://live-api-s.facebook.com:443/rtmp/", "rtmps://live-api-s.facebook.com/rtmp/",
)


# ─── config ──────────────────────────────────────────────────────────


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def ingest_url() -> str:
    return _env("STREAM_INGEST_URL").rstrip("/")


def r2_config() -> Dict[str, str]:
    return {"endpoint": _env("STREAM_R2_ENDPOINT").rstrip("/"), "bucket": _env("STREAM_R2_BUCKET"),
            "key_id": _env("STREAM_R2_ACCESS_KEY_ID"), "secret": _env("STREAM_R2_SECRET_ACCESS_KEY")}


def _fernet_ok(k: str) -> bool:
    try:
        from cryptography.fernet import Fernet
        Fernet(k.encode("ascii"))
        return True
    except Exception:
        return False


def is_ready() -> bool:
    """Every setting present AND sane: ingest is encrypted (rtmps), the
    bucket is reached over https, the encryption key is a real key."""
    r2 = r2_config()
    return (bool(_env("STREAM_RELAY_SECRET")) and _fernet_ok(_env("STREAM_DEST_ENCRYPTION_KEY"))
            and ingest_url().startswith("rtmps://") and r2["endpoint"].startswith("https://")
            and all(r2.values()))


def player_base() -> str:
    from chief_host import FALLBACK_BASE
    return FALLBACK_BASE.rstrip("/")


def _not_ready() -> HTTPException:
    return HTTPException(503, "Streaming from your church isn't switched on yet.")


def _unavailable() -> HTTPException:
    return HTTPException(503, "Streaming settings couldn't load just now. Please try again.")


# ─── pure helpers ────────────────────────────────────────────────────


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def key_hash(secret: str) -> str:
    return hashlib.sha256((secret or "").encode("utf-8")).hexdigest()


def stream_id_for(business_id: str) -> str:
    """The church's path on the relay (live/<stream_id>). Not a secret —
    the relay's logs show it — and it never changes, so a new key needs
    only the key pasted again."""
    return hashlib.sha256(f"stream-id:v1:{business_id}".encode("utf-8")).hexdigest()[:20]


def new_secret() -> str:
    """32 URL-safe characters: the part of the key that is the password."""
    return secrets.token_urlsafe(24)


def full_key(business_id: str, secret: str) -> str:
    """What the church pastes as its stream key: the path, then the secret
    as a query (`?key=`), which the relay reads and never logs."""
    return f"{stream_id_for(business_id)}?key={secret}"


def derived_id(kind: str, of: str) -> str:
    return str(uuid.uuid5(_NS, f"{kind}:{of}"))


def session_id_for(business_id: str, run_id: str) -> str:
    return derived_id("session", f"{business_id}:{run_id}")


def clean_dest_key(raw: Any) -> str:
    """The platform's stream key from what the church pasted: a bare key or
    the whole address. '' clears it. Raises 400 on anything that could
    not be a stream key."""
    k = "".join(str(raw or "").split())
    for prefix in _PASTED_PREFIXES:
        if k.lower().startswith(prefix):
            k = k[len(prefix):]
            break
    if not k:
        return ""
    if len(k) > DEST_KEY_MAX or not _DEST_KEY_RE.match(k):
        raise HTTPException(400, "That doesn't look like a stream key. Copy it again from YouTube or Facebook.")
    return k


def playlist_path(business_id: str, session_id: str) -> str:
    return f"live/{business_id}/{session_id}/index.m3u8"


def watch_prefix() -> str:
    """Every watch link starts with this; the database functions use it to
    tell our live services from a link the team went live with."""
    return f"{player_base()}/stream-relay/watch/"


def watch_url(session_id: str) -> str:
    """The recording's one link (a live service's stream_url, a draft's
    video_url). It is a page that checks, not a file anyone can fetch."""
    return f"{watch_prefix()}{session_id}"


def watch_session(url: str) -> Optional[str]:
    """The session id when `url` is one of our own watch links, else None.
    Used by sermons_public.video_embed_src."""
    try:
        p, b = urlparse((url or "").strip()), urlparse(player_base())
    except ValueError:
        return None
    if p.scheme != "https" or not p.hostname or p.hostname.lower() != (b.hostname or "").lower():
        return None
    m = re.match(r"^/stream-relay/watch/([0-9a-f-]{36})$", p.path or "")
    return m.group(1) if m and UUID_RE.match(m.group(1)) else None


# A manager's link: <expiry>.<hmac>, bound to one session.

def _token_key() -> bytes:
    return hmac.new(_env("STREAM_DEST_ENCRYPTION_KEY").encode("utf-8"), b"stream-media-token-v1",
                    hashlib.sha256).digest()


def staff_token(session_id: str, now: Optional[float] = None) -> str:
    exp = int(now if now is not None else time.time()) + STAFF_LINK_S
    sig = hmac.new(_token_key(), f"{session_id}.{exp}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def token_ok(session_id: str, token: str, now: Optional[float] = None) -> bool:
    exp, _, sig = (token or "").partition(".")
    if not exp.isdigit() or not sig or not _env("STREAM_DEST_ENCRYPTION_KEY"):
        return False
    if int(exp) < int(now if now is not None else time.time()):
        return False
    want = hmac.new(_token_key(), f"{session_id}.{exp}".encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, sig)


def staff_watch_url(session_id: str) -> str:
    return f"{watch_url(session_id)}?t={staff_token(session_id)}"


# R2 is S3: a link signed with AWS Signature V4 in the query string.
# Hand-rolled (no boto3 on this server); checked against AWS's published
# example in the tests. A GET with no other query is a link to one object
# (the player's segments); church_storage also signs a LIST of a folder
# (GET /<bucket>?list-type=2&prefix=...) and a DELETE of one object, with
# the separate write key below.

def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def sigv4_presign(scheme: str, host: str, path: str, *, key_id: str, secret: str, expires: int,
                  when: datetime, region: str = "auto", method: str = "GET",
                  query: Optional[Dict[str, str]] = None) -> str:
    """`method` and `query` (the request's own parameters, signed with the
    rest) default to what the player's links always were, so a GET link
    comes out byte for byte the same."""
    amz_date = when.strftime("%Y%m%dT%H%M%SZ")
    day = when.strftime("%Y%m%d")
    scope = f"{day}/{region}/s3/aws4_request"
    params = {"X-Amz-Algorithm": "AWS4-HMAC-SHA256", "X-Amz-Credential": f"{key_id}/{scope}",
              "X-Amz-Date": amz_date, "X-Amz-Expires": str(int(expires)), "X-Amz-SignedHeaders": "host"}
    for name, value in (query or {}).items():
        if name in params:
            raise ValueError(f"sigv4_presign: {name} is the signature's own parameter")
        params[name] = str(value)
    qs = "&".join(f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted(params.items()))
    canonical = "\n".join([method.upper(), path, qs, f"host:{host}\n", "host", "UNSIGNED-PAYLOAD"])
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope,
                         hashlib.sha256(canonical.encode("utf-8")).hexdigest()])
    k = _hmac(_hmac(_hmac(_hmac(f"AWS4{secret}".encode("utf-8"), day), region), "s3"), "aws4_request")
    sig = hmac.new(k, to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{scheme}://{host}{path}?{qs}&X-Amz-Signature={sig}"


def r2_link(object_key: str, expires: int = SEGMENT_LINK_S, *, method: str = "GET",
            query: Optional[Dict[str, str]] = None, when: Optional[datetime] = None) -> str:
    """A link to one private object, good for `expires` seconds, signed with
    the read key. By default a GET, as the player's segments always were;
    recording_copy also signs a HEAD (a copy's size) and a GET with
    response-content-disposition (the download)."""
    r2 = r2_config()
    ep = urlparse(r2["endpoint"])
    path = "/" + quote(r2["bucket"], safe="") + "/" + quote(object_key, safe="/-_.~")
    return sigv4_presign(ep.scheme, ep.netloc, path, key_id=r2["key_id"], secret=r2["secret"],
                         expires=expires, when=when or datetime.now(timezone.utc), method=method, query=query)


def r2_write_config() -> Optional[Dict[str, str]]:
    """The bucket with the key that may also delete (STREAM_R2_WRITE_*), or
    None when it isn't set. The player's key (STREAM_R2_ACCESS_KEY_ID) only
    reads; this one is used for nothing but a church removing a recording
    (church_storage.py) and a recording's smaller copy: its upload and the
    full-quality segments' removal at day 14 (recording_copy.py)."""
    r2 = r2_config()
    key_id, secret = _env("STREAM_R2_WRITE_ACCESS_KEY_ID"), _env("STREAM_R2_WRITE_SECRET_ACCESS_KEY")
    if not (r2["endpoint"].startswith("https://") and r2["bucket"] and key_id and secret):
        return None
    return {"endpoint": r2["endpoint"], "bucket": r2["bucket"], "key_id": key_id, "secret": secret}


def r2_write_link(method: str, object_key: Optional[str] = None, query: Optional[Dict[str, str]] = None,
                  expires: int = 300, when: Optional[datetime] = None) -> Optional[str]:
    """A short-lived signed request with the write key: a LIST of the bucket
    (no object_key, query list-type=2&prefix=...), a DELETE of one object,
    or a PUT of one (the clip service uploads a smaller copy with it). None
    when the write key isn't set."""
    cfg = r2_write_config()
    if cfg is None:
        return None
    ep = urlparse(cfg["endpoint"])
    path = "/" + quote(cfg["bucket"], safe="")
    if object_key is not None:
        path += "/" + quote(object_key, safe="/-_.~")
    return sigv4_presign(ep.scheme, ep.netloc, path, key_id=cfg["key_id"], secret=cfg["secret"],
                         expires=expires, when=when or datetime.now(timezone.utc), method=method,
                         query=query)


def r2_origin() -> str:
    ep = urlparse(r2_config()["endpoint"])
    return f"{ep.scheme}://{ep.netloc}" if ep.netloc else ""


def sign_playlist(text: str, prefix: str, link: Callable[[str], str]) -> str:
    """Our playlist with every segment line swapped for a signed link.
    Only our own segment names survive; anything else (and its #EXTINF)
    is dropped, so the bucket is never named or listed."""
    out: List[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            out.append(line)
        elif SEGMENT_RE.match(line):
            out.append(link(f"{prefix}/{line}"))
        elif out and out[-1].startswith("#EXTINF"):
            out.pop()
    return "\n".join(out) + "\n"


# Tags that describe the whole playlist; every other tag belongs to the
# segment after it (#EXTINF, #EXT-X-PROGRAM-DATE-TIME, #EXT-X-DISCONTINUITY)
# or ends the list (#EXT-X-ENDLIST).
_PLAYLIST_TAGS = frozenset({
    "#EXTM3U", "#EXT-X-VERSION", "#EXT-X-TARGETDURATION", "#EXT-X-MEDIA-SEQUENCE",
    "#EXT-X-DISCONTINUITY-SEQUENCE", "#EXT-X-PLAYLIST-TYPE", "#EXT-X-INDEPENDENT-SEGMENTS",
    "#EXT-X-ALLOW-CACHE", "#EXT-X-START"})
_WINDOW_DROPS = ("#EXT-X-PLAYLIST-TYPE", "#EXT-X-MEDIA-SEQUENCE", "#EXT-X-DISCONTINUITY-SEQUENCE")


def _tag_int(lines: List[str], tag: str) -> int:
    for line in lines:
        name, _, value = line.partition(":")
        if name == tag:
            try:
                return max(int(value), 0)
            except ValueError:
                return 0
    return 0


def live_window(text: str, keep: int = LIVE_WINDOW_SEGMENTS) -> str:
    """The relay's EVENT playlist as a live sliding window of its newest
    `keep` segments. Always a window while live, however short, so the
    list never changes type between two reloads. A player keeps its place
    because every segment keeps its numbers. The media sequence moves on
    by the segments left out. The discontinuity sequence moves on by the
    resumes left out with them; a resume at the window's first segment is
    counted, not tagged. An EVENT list may never lose a segment, so the
    type goes."""
    head: List[str] = []
    segs: List[List[str]] = []
    pending: List[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if not line.startswith("#"):
            segs.append(pending + [line])
            pending = []
        elif line.split(":", 1)[0] in _PLAYLIST_TAGS:
            head.append(line)
        else:
            pending.append(line)
    dropped, kept = segs[:-keep], segs[-keep:]
    seq = _tag_int(head, "#EXT-X-MEDIA-SEQUENCE") + len(dropped)
    disc = _tag_int(head, "#EXT-X-DISCONTINUITY-SEQUENCE") + sum(
        tag == "#EXT-X-DISCONTINUITY" for seg in dropped for tag in seg)
    if dropped and "#EXT-X-DISCONTINUITY" in kept[0]:
        # Counted one by one, as players count them: ffmpeg's append_list
        # can leave two on one segment.
        disc += kept[0].count("#EXT-X-DISCONTINUITY")
        kept[0] = [tag for tag in kept[0] if tag != "#EXT-X-DISCONTINUITY"]
    out = [line for line in head if line.split(":", 1)[0] not in _WINDOW_DROPS]
    out.append(f"#EXT-X-MEDIA-SEQUENCE:{seq}")
    if disc:
        out.append(f"#EXT-X-DISCONTINUITY-SEQUENCE:{disc}")
    for seg in kept:
        out.extend(seg)
    out.extend(pending)
    return "\n".join(out) + "\n"


def _fernet():
    from cryptography.fernet import Fernet
    k = _env("STREAM_DEST_ENCRYPTION_KEY")
    if not k:
        raise _not_ready()
    return Fernet(k.encode("ascii"))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii") if value else ""


def decrypt(value: str) -> str:
    if not value:
        return ""
    from cryptography.fernet import InvalidToken
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def destinations_for(row: Dict[str, Any]) -> List[Dict[str, str]]:
    """Where the relay sends copies, keys decrypted. Only the relay sees this."""
    out = []
    for name, (label, prefix) in DESTINATIONS.items():
        if row.get(f"{name}_on"):
            k = decrypt(row.get(f"{name}_key_enc") or "")
            if k:
                out.append({"name": name, "label": label, "url": prefix + k})
    return out


def service_title(when: datetime) -> str:
    return f"Service, {when.strftime('%B')} {when.day}, {when.year}"


def _parse_ts(v: Any) -> Optional[datetime]:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


# ─── reads ───────────────────────────────────────────────────────────


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def stream_row(business_id: str) -> Optional[Dict[str, Any]]:
    """The church's row, {} when it has none, None when the read failed."""
    rows = sb_clients.sb_get_as_service(
        f"/church_streams?business_id=eq.{_q(business_id)}&select=*&limit=1")
    if not isinstance(rows, list):
        return None
    return rows[0] if rows else {}


_SESSION_COLS = "id,business_id,status,live_session_id,sermon_id,playlist_path,duration_s,bytes,started_at,ended_at"


def _sessions(business_id: str, *, live: bool, limit: int,
              hide_removed: bool = False) -> Optional[List[Dict[str, Any]]]:
    """`hide_removed` leaves out recordings the church deleted
    (church_storage; the column exists once its migration is applied, and
    it is only asked for where CHURCH_STORAGE is on)."""
    status = "live" if live else "ended"
    gone = "&removed_at=is.null" if hide_removed else ""
    rows = sb_clients.sb_get_as_service(
        f"/stream_sessions?business_id=eq.{_q(business_id)}&status=eq.{status}{gone}"
        f"&select={_SESSION_COLS}&order=started_at.desc&limit={int(limit)}")
    return rows if isinstance(rows, list) else None


def _storage_on(business_id: str) -> bool:
    try:
        import church_storage
        return church_storage.switched_on(business_id)
    except Exception:  # noqa: BLE001
        return False


def _session(sid: str) -> Optional[Dict[str, Any]]:
    """One session, {} when there is none, None when the read failed."""
    rows = sb_clients.sb_get_as_service(f"/stream_sessions?id=eq.{_q(sid)}&select={_SESSION_COLS}&limit=1")
    if not isinstance(rows, list):
        return None
    return rows[0] if rows else {}


def _public(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "has_key": bool(row.get("key_hash")),
        "key_last4": row.get("key_last4") or "",
        "youtube": {"on": bool(row.get("youtube_on")), "saved": bool(row.get("youtube_key_enc"))},
        "facebook": {"on": bool(row.get("facebook_on")), "saved": bool(row.get("facebook_key_enc"))},
        "sermon_drafts": bool(row.get("sermon_drafts", True)),
    }


def _view(s: Dict[str, Any]) -> Dict[str, Any]:
    """A session as a manager sees it, with a link only they can play."""
    return {k: s.get(k) for k in ("id", "status", "sermon_id", "duration_s", "started_at", "ended_at")} | {
        "watch_url": staff_watch_url(str(s["id"]))}


def _live_view(biz: str, s: Dict[str, Any]) -> Dict[str, Any]:
    """The live session as a manager sees it, with the relay's last report
    of what it looks like (stream_health, M-14; None where the church doesn't
    have that, or no report has come)."""
    import stream_health
    return {**_view(s), "health": stream_health.view(biz, str(s["id"]))}


# ─── team routes ─────────────────────────────────────────────────────


def _may_stream(biz: str, user: AuthedUser) -> None:
    """A manager seat or the owner, as always. With the one Sunday hub on
    (sunday_hub, M-7), also media & tech: a login whose ChurchSavvy team part
    runs the livestream (worship_team.team_can "live": the Media, Booth and
    Admin parts), so the person on the stream sets it up. Off, a manager only."""
    try:
        require(biz, user, "manager")
    except HTTPException as e:
        if e.status_code != 403:
            raise
        import sunday_hub
        import worship_team
        if sunday_hub.open_to(user) and worship_team.team_can(biz, user, "live"):
            return
        raise



class BizIn(BaseModel):
    business_id: str


class SettingsIn(BaseModel):
    business_id: str
    youtube_key: Optional[str] = Field(default=None, max_length=1000)
    youtube_on: Optional[bool] = None
    facebook_key: Optional[str] = Field(default=None, max_length=1000)
    facebook_on: Optional[bool] = None
    sermon_drafts: Optional[bool] = None
    # Hold the stream for a check before it goes out (stream_hold, M-14).
    hold_for_check: Optional[bool] = None


_OFF = {"ready": False, "server": "", "has_key": False, "key_last4": "",
        "youtube": {"on": False, "saved": False}, "facebook": {"on": False, "saved": False},
        "sermon_drafts": True, "live": None, "recent": [],
        "end": {"available": False, "closed": False, "until": None, "closed_at": None},
        "hold": {"available": False, "on": False, "checked_at": None, "service": None, "alert_on": None}}


def _end_view(biz: str, row: Dict[str, Any]) -> Dict[str, Any]:
    """End stream as the team's screens need it (stream_end, M-14): whether
    this church has it, and whether its stream is closed right now."""
    import stream_end
    if not stream_end.available(biz):
        return {"available": False, "closed": False, "until": None, "closed_at": None}
    return {"available": True, **stream_end.view(row)}

def _hold_view(biz: str, row: Dict[str, Any], live: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The quiet check as the team's screens need it (stream_hold, M-14):
    whether this church may hold its stream, whether it does, when a held
    stream last arrived, and today's service (when a held stream goes on air
    by itself). The live session's view gains `held`. Where the hold isn't
    available this is all "off" and nothing else is read."""
    import stream_hold
    out: Dict[str, Any] = {"available": False, "on": False, "checked_at": None, "service": None, "alert_on": None}
    if not stream_hold.available(biz, row):
        return out
    out["available"] = True
    out["on"] = bool(row.get("hold_for_check"))
    out["checked_at"] = row.get("checked_at")
    # Will members be told when it goes on air (None: couldn't be read).
    out["alert_on"] = stream_hold.alert_on(biz)
    if live is not None:
        held = stream_hold.session_held(str(live["id"]))
        if held is None:
            raise _unavailable()
        live["held"] = held
    if out["on"]:
        try:
            svc = stream_hold.today(biz, _church_tz(biz))
        except HTTPException:
            svc = None
        if svc:
            out["service"] = {"title": svc["title"], "starts_at": svc["starts"].isoformat(),
                              "ends_at": svc["ends"].isoformat(), "due": svc["due"]}
    return out


@router.get("/stream-relay")
def stream_overview(business_id: str = Query(...), user: AuthedUser = Depends(require_user)):
    biz = _uuid(business_id, "business_id")
    _may_stream(biz, user)
    if not is_ready():
        return dict(_OFF)
    row = stream_row(biz)
    if row is None:
        raise _unavailable()
    sweep_stale(biz)
    live = _sessions(biz, live=True, limit=1)
    hide = _storage_on(biz)
    recent = _sessions(biz, live=False, limit=10, hide_removed=hide)
    if recent is None and hide:
        # Switched on before its migration: the Stream panel still loads.
        recent = _sessions(biz, live=False, limit=10)
    if live is None or recent is None:
        raise _unavailable()
    now_live = {**_live_view(biz, live[0]), "held": False} if live else None
    return {
        "ready": True,
        "server": ingest_url(),
        **_public(row),
        "end": _end_view(biz, row),
        "hold": _hold_view(biz, row, now_live),
        "live": now_live,
        "recent": [_view(r) for r in recent],
    }


@router.post("/stream-relay/key")
def stream_new_key(body: BizIn, user: AuthedUser = Depends(require_user)):
    """Make the church's stream key, or replace it (the old one stops
    working at once, and a stream on it is cut within a minute). The full
    key is in this response and nowhere else."""
    biz = _uuid(body.business_id, "business_id")
    _may_stream(biz, user)
    if not is_ready():
        raise _not_ready()
    row = stream_row(biz)
    if row is None:
        raise _unavailable()
    secret = new_secret()
    fields = {"key_hash": key_hash(secret), "key_last4": secret[-4:], "updated_at": now_iso()}
    if row:
        saved = sb_clients.sb_patch_as_service(f"/church_streams?business_id=eq.{_q(biz)}", fields)
    else:
        saved = sb_clients.sb_post_as_service("/church_streams", {"business_id": biz, **fields})
    if not isinstance(saved, list) or not saved:
        raise HTTPException(503, "The stream key didn't save. Please try again.")
    return {"ok": True, "key": full_key(biz, secret), "server": ingest_url(), **_public(saved[0])}


@router.patch("/stream-relay/settings")
def stream_settings(body: SettingsIn, user: AuthedUser = Depends(require_user)):
    biz = _uuid(body.business_id, "business_id")
    _may_stream(biz, user)
    if not is_ready():
        raise _not_ready()
    row = stream_row(biz)
    if row is None:
        raise _unavailable()
    if not row:
        raise HTTPException(409, "Make your stream key first.")
    patch: Dict[str, Any] = {"updated_at": now_iso()}
    for name in DESTINATIONS:
        raw = getattr(body, f"{name}_key")
        if raw is not None:
            k = clean_dest_key(raw)
            patch[f"{name}_key_enc"] = encrypt(k)
            if not k:
                patch[f"{name}_on"] = False
        on = getattr(body, f"{name}_on")
        if on is not None:
            has_key = bool(patch.get(f"{name}_key_enc", row.get(f"{name}_key_enc")))
            if on and not has_key:
                raise HTTPException(400, f"Paste your {DESTINATIONS[name][0]} stream key first.")
            patch[f"{name}_on"] = on
    if body.sermon_drafts is not None:
        patch["sermon_drafts"] = body.sermon_drafts
    if body.hold_for_check is not None:
        import stream_hold
        if not stream_hold.available(biz, row):
            raise HTTPException(409, "Holding your stream for a check isn't available for your church yet.")
        patch["hold_for_check"] = body.hold_for_check
    saved = sb_clients.sb_patch_as_service(f"/church_streams?business_id=eq.{_q(biz)}", patch)
    if not isinstance(saved, list) or not saved:
        raise HTTPException(503, "That didn't save. Please try again.")
    return {"ok": True, **_public(saved[0]), "hold_for_check": bool(saved[0].get("hold_for_check"))}


@router.post("/stream-relay/go-live")
def stream_go_live(body: BizIn, user: AuthedUser = Depends(require_user)):
    """Put the church's held stream on air (stream_hold, M-14): the live
    service opens in the members' app now, members may be told, and the
    relay starts its copies at its next heartbeat (within a minute). Safe to
    press twice. With nothing arriving there is nothing to put on air."""
    biz = _uuid(body.business_id, "business_id")
    _may_stream(biz, user)
    if not is_ready():
        raise _not_ready()
    import stream_hold
    rows = sb_clients.sb_get_as_service(
        f"/stream_sessions?business_id=eq.{_q(biz)}&status=eq.live&select=*&order=started_at.desc&limit=1")
    if not isinstance(rows, list):
        raise _unavailable()
    if not rows:
        raise HTTPException(409, "Nothing is arriving yet. Press On Air on your switcher first.")
    s = rows[0]
    if stream_hold.is_held(s):
        if stream_hold.air(str(s["id"]), str(user.id)) is None:
            raise HTTPException(503, "That didn't go through. Please press Go live again.")
        with _cache.lock:
            _cache.access.pop(str(s["id"]), None)       # public from now, not in ten seconds
    _ensure_live_service(biz, s)
    return {"ok": True, "on_air": True, "session_id": str(s["id"])}


@router.post("/stream-relay/end")
def stream_end_now(body: BizIn, user: AuthedUser = Depends(require_user)):
    """End the church's stream everywhere (stream_end, M-14). The stream is
    closed first, so the relay stops its recording and its copies to YouTube
    and Facebook at its next call (within a minute) and turns the switcher
    away; then the session that was live is finished as the relay's own end
    would: the members' room closes now and the sermon draft is made. Safe
    to press twice: a second press finishes what a failed first left."""
    biz = _uuid(body.business_id, "business_id")
    _may_stream(biz, user)
    if not is_ready():
        raise _not_ready()
    import stream_end
    if not stream_end.available(biz):
        raise HTTPException(404, "Not found")
    row = stream_row(biz)
    if row is None:
        raise _unavailable()
    if not row:
        raise HTTPException(409, "Make your stream key first.")
    saved = stream_end.close(biz, str(user.id))
    if saved is None:
        raise HTTPException(503, "The stream didn't end. Please press End stream again.")
    rows = sb_clients.sb_get_as_service(
        f"/stream_sessions?business_id=eq.{_q(biz)}&status=eq.live&select=*&order=started_at.desc&limit=1")
    if not isinstance(rows, list):
        raise HTTPException(503, "The stream is closed, but it didn't finish saving. Please press End stream again.")
    sermon_id = None
    if rows:
        try:
            sermon_id = finalize(rows[0], int(rows[0].get("duration_s") or 0), int(rows[0].get("bytes") or 0))
        except HTTPException:
            raise HTTPException(503, "The stream is closed, but it didn't finish saving. "
                                     "Please press End stream again.")
    return {"ok": True, "ended": bool(rows), "sermon_id": sermon_id, **stream_end.view(saved)}


@router.post("/stream-relay/reopen")
def stream_reopen(body: BizIn, user: AuthedUser = Depends(require_user)):
    """Lift the close now (stream_end, M-14), for a church that ended its
    stream and wants the same switcher back on without waiting."""
    biz = _uuid(body.business_id, "business_id")
    _may_stream(biz, user)
    if not is_ready():
        raise _not_ready()
    import stream_end
    if not stream_end.available(biz):
        raise HTTPException(404, "Not found")
    saved = stream_end.reopen(biz)
    if saved is None:
        raise HTTPException(503, "That didn't save. Please try again.")
    return {"ok": True, **stream_end.view(saved)}


# ─── the player: who may watch what ─────────────────────────────────


class _Cache:
    """Small, per-process, thread-safe: the player polls its playlist every
    few seconds while live, and one database read and one bucket read per
    poll per viewer would be wasteful."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.access: Dict[str, Tuple[float, Optional[Dict[str, Any]], bool]] = {}
        self.lists: Dict[str, Tuple[float, str]] = {}
        self.links: Dict[str, Tuple[float, Dict[str, Tuple[str, float]]]] = {}

    def clear(self) -> None:
        with self.lock:
            self.access.clear()
            self.lists.clear()
            self.links.clear()


_cache = _Cache()
ACCESS_TTL_S = 10


def _published(biz: str, sid: str) -> Optional[bool]:
    """Does a PUBLISHED sermon of this church carry this recording?"""
    rows = sb_clients.sb_get_as_service(
        f"/sermons?business_id=eq.{_q(biz)}&published=eq.true"
        f"&video_url=like.{_q('*/stream-relay/watch/' + sid)}&select=id&limit=1")
    return bool(rows) if isinstance(rows, list) else None


def _access(sid: str) -> Tuple[Optional[Dict[str, Any]], bool]:
    """(session, public?) — cached a few seconds. Raises 503 on a failed read."""
    now = time.time()
    with _cache.lock:
        hit = _cache.access.get(sid)
    if hit and now - hit[0] < ACCESS_TTL_S:
        return hit[1], hit[2]
    s = _session(sid)
    if s is None:
        raise HTTPException(503, "Couldn't load just now.")
    public = False
    if s:
        if s.get("status") == "live":
            # Live is public, unless it is being held for a check
            # (stream_hold, M-14): then only the team's signed link plays it.
            import stream_hold
            held = stream_hold.session_held(sid)
            if held is None:
                raise HTTPException(503, "Couldn't load just now.")
            public = not held
        else:
            pub = _published(str(s["business_id"]), sid)
            if pub is None:
                raise HTTPException(503, "Couldn't load just now.")
            public = pub
    with _cache.lock:
        _cache.access[sid] = (now, s or None, public)
    return s or None, public


def media_access(sid: str, token: str) -> Dict[str, Any]:
    """The session when this request may play it; 404 otherwise. Live is
    public (it is on YouTube at the same moment); afterwards only a
    published sermon makes it public, and a manager's signed link plays a
    draft."""
    sid = (sid or "").lower()
    if not UUID_RE.match(sid) or not is_ready():
        raise HTTPException(404, "Not found")
    s, public = _access(sid)
    if not s:
        raise HTTPException(404, "Not found")
    if public or token_ok(sid, token):
        return s
    raise HTTPException(404, "Not found")


def _playlist_text(s: Dict[str, Any]) -> Optional[str]:
    """The playlist as the relay last wrote it. None when it isn't there yet."""
    sid = str(s["id"])
    ttl = 2 if s.get("status") == "live" else 60
    now = time.time()
    with _cache.lock:
        hit = _cache.lists.get(sid)
    if hit and now - hit[0] < ttl:
        return hit[1]
    import httpx
    try:
        r = httpx.get(r2_link(str(s.get("playlist_path") or playlist_path(str(s["business_id"]), sid)), 60),
                      timeout=5)
    except httpx.HTTPError:
        raise HTTPException(503, "Couldn't load just now.")
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        raise HTTPException(503, "Couldn't load just now.")
    with _cache.lock:
        _cache.lists[sid] = (now, r.text)
    return r.text


def _segment_link(sid: str, object_key: str) -> str:
    now = time.time()
    with _cache.lock:
        seen, links = _cache.links.get(sid, (now, {}))
        hit = links.get(object_key)
        if hit and now - hit[1] < SEGMENT_RESIGN_S:
            _cache.links[sid] = (now, links)
            return hit[0]
    url = r2_link(object_key)
    with _cache.lock:
        seen, links = _cache.links.get(sid, (now, {}))
        links[object_key] = (url, now)
        _cache.links[sid] = (now, links)
        for other in [k for k, (t, _) in _cache.links.items() if now - t > 2 * 3600]:
            _cache.links.pop(other, None)
    return url


_HLS = ('<script nonce="{n}" src="https://cdn.jsdelivr.net/npm/hls.js@1.5.17/dist/hls.min.js" '
        'integrity="sha384-9v3HcdYrO3D+OPDTjZ40RXocgE4GtXVCd3/mCS62JsM93JXgI1afJVuwjFvsu6ni" '
        'crossorigin="anonymous"></script>')
_PLAYER_JS = r"""(function () {
  var video = document.getElementById('v');
  var note = document.getElementById('note');
  var badge = document.getElementById('live');
  var sound = document.getElementById('sound');
  function say(text) {
    note.textContent = text; note.hidden = false; video.hidden = true;
    if (badge) badge.hidden = true;
    if (sound) sound.hidden = true;
  }
  var src = video.getAttribute('data-src');
  if (video.getAttribute('data-kind') === 'file') {
    // The recording's smaller copy: one MP4 every browser plays itself.
    video.addEventListener('error', function () { say("The video stopped. Please refresh to try again."); });
    video.src = src;
    return;
  }
  // A live service always plays at the live moment (Kevin, 2026-12-06: the
  // play button "kept staying up but i can see the minutes go up"). The
  // page used to load the newest part and wait paused; a press minutes
  // later resumed from that old spot, which had already left the live
  // window, so nothing played while the clock kept climbing. Now a live
  // video starts on its own (muted if the browser insists, with a "Tap
  // for sound" button), and any press of play that would be behind jumps
  // to the live moment.
  var live = video.getAttribute('data-live') === '1';
  var hls = null;
  function liveEdge() {
    if (hls && typeof hls.liveSyncPosition === 'number' && isFinite(hls.liveSyncPosition)) return hls.liveSyncPosition;
    var r = video.seekable;
    if (r && r.length) return Math.max(r.start(0), r.end(r.length - 1) - 12);
    return null;
  }
  function toLive() {
    var edge = liveEdge();
    if (edge !== null && video.currentTime < edge - 10) video.currentTime = edge;
  }
  function start() {
    if (!live) return;
    toLive();
    var p = video.play();
    if (!p || !p.catch) return;
    p.catch(function () {
      // Browsers only start a video by themselves without sound.
      video.muted = true;
      var q = video.play();
      if (q && q.then) q.then(function () { if (sound) sound.hidden = false; }).catch(function () {});
    });
  }
  if (live) {
    if (badge) badge.hidden = false;
    video.addEventListener('play', toLive);
    video.addEventListener('volumechange', function () { if (sound && !video.muted) sound.hidden = true; });
    if (sound) sound.addEventListener('click', function () {
      video.muted = false; sound.hidden = true; toLive(); video.play();
    });
  }
  if (window.Hls && Hls.isSupported()) {
    hls = new Hls({ liveSyncDurationCount: 3, liveMaxLatencyDurationCount: 10, maxBufferLength: 30 });
    var tries = 0;
    hls.on(Hls.Events.ERROR, function (_e, data) {
      if (!data.fatal) return;
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR && tries < 3) { tries++; hls.recoverMediaError(); return; }
      if (data.type === Hls.ErrorTypes.NETWORK_ERROR && tries < 20) {
        tries++;   // a live service that dropped for a moment comes back
        setTimeout(function () { hls.loadSource(src); }, 3000);
        return;
      }
      say("The video stopped. Please refresh to try again.");
    });
    hls.on(Hls.Events.MANIFEST_PARSED, function () { tries = 0; start(); });
    hls.loadSource(src);
    hls.attachMedia(video);
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = src;   // Safari and iPhones play this natively
    video.addEventListener('loadedmetadata', start, { once: true });
  } else {
    say("This browser can't play the video. Try another browser.");
  }
})();"""


def _page(body: str, nonce: str, status: int) -> Response:
    css = ("html,body{margin:0;height:100%;background:#000;color:#f0efec;"
           "font:15px/1.4 system-ui,-apple-system,'Segoe UI',sans-serif}"
           "video{display:block;width:100%;height:100%;background:#000}"
           "#note{position:absolute;inset:0;display:grid;place-items:center;padding:16px;text-align:center}"
           "#note[hidden]{display:none}"
           "#live{position:absolute;top:10px;left:10px;padding:3px 8px;border-radius:4px;"
           "background:#d1242f;color:#fff;font-weight:700;font-size:12px;letter-spacing:.06em}"
           "#sound{position:absolute;top:10px;right:10px;padding:8px 12px;border:0;border-radius:6px;"
           "background:rgba(0,0,0,.72);color:#fff;font:600 14px system-ui,sans-serif;cursor:pointer}"
           "#live[hidden],#sound[hidden]{display:none}")
    doc = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width,initial-scale=1">'
           '<meta name="referrer" content="no-referrer"><title>Service video</title>'
           f'<style nonce="{nonce}">{css}</style></head><body>{body}</body></html>')
    r2 = r2_origin()
    csp = (f"default-src 'none'; script-src 'nonce-{nonce}' https://cdn.jsdelivr.net; "
           f"style-src 'nonce-{nonce}'; media-src 'self' blob: {r2}; connect-src 'self' {r2}; "
           "worker-src blob:; img-src data:; base-uri 'none'; form-action 'none'")
    return Response(doc, status_code=status, media_type="text/html; charset=utf-8", headers={
        "Content-Security-Policy": csp, "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.get("/stream-relay/watch/{session_id}")
def watch_page(session_id: str, t: str = Query(default="", max_length=200)):
    """Our player. Embedded by the member app and church sites (iframe)."""
    nonce = secrets.token_urlsafe(12)
    sid = (session_id or "").lower()
    try:
        s = media_access(sid, t)
    except HTTPException as e:
        text = "This video isn't available." if e.status_code == 404 else "This video couldn't load. Please try again."
        return _page(f'<p id="note">{text}</p>', nonce, e.status_code)
    copy = _small_copy_link(s)
    if copy:
        # The same rules let this request watch; the file is signed for it.
        body = (f'<video id="v" controls playsinline preload="metadata" data-kind="file" '
                f'data-src="{_html.escape(copy)}"></video>'
                f'<p id="note" hidden></p><script nonce="{nonce}">{_PLAYER_JS}</script>')
        return _page(body, nonce, 200)
    src = f"/stream-relay/media/{sid}/index.m3u8" + (f"?t={quote(t, safe='.')}" if t else "")
    # Live: the player starts at the live moment and stays there (_PLAYER_JS).
    live = ' data-live="1"' if s.get("status") == "live" else ""
    body = (f'<video id="v" controls playsinline preload="metadata"{live} data-src="{_html.escape(src)}"></video>'
            '<span id="live" hidden>LIVE</span><button id="sound" type="button" hidden>Tap for sound</button>'
            f'<p id="note" hidden></p>{_HLS.format(n=nonce)}<script nonce="{nonce}">{_PLAYER_JS}</script>')
    return _page(body, nonce, 200)


def _small_copy_link(s: Dict[str, Any]) -> Optional[str]:
    """A signed link to the recording's smaller copy once that is the one
    the watch page plays (recording_copy.play_link: 14 days after the
    service, or once the full-quality segments are gone), else None and the
    full recording plays. Read whatever the switch says, so a recording
    whose segments were removed still plays after the switch is turned off.
    Never raises."""
    if s.get("status") != "ended":
        return None
    try:
        import recording_copy
        return recording_copy.play_link(str(s["business_id"]), s)
    except Exception as e:  # noqa: BLE001
        print(f"[stream_relay] smaller copy not read: {type(e).__name__}", flush=True)
        return None


@router.get("/stream-relay/media/{session_id}/index.m3u8")
def media_playlist(session_id: str, t: str = Query(default="", max_length=200)):
    s = media_access(session_id, t)
    sid = str(s["id"])
    text = _playlist_text(s)
    if text is None:
        raise HTTPException(404, "Not found")
    prefix = str(s.get("playlist_path") or playlist_path(str(s["business_id"]), sid)).rsplit("/", 1)[0]
    live = s.get("status") == "live"
    body = sign_playlist(live_window(text) if live else text, prefix, lambda k: _segment_link(sid, k))
    return Response(body, media_type="application/vnd.apple.mpegurl", headers={
        "Cache-Control": "no-store" if live else "private, max-age=30",
        "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"})


# ─── the relay's routes ──────────────────────────────────────────────


def require_relay(secret: Optional[str]) -> None:
    """Fails closed: no secret configured means no relay can talk to us."""
    expected = _env("STREAM_RELAY_SECRET")
    if not expected:
        raise HTTPException(503, "relay not configured")
    if not secret or not hmac.compare_digest(secret.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(401, "bad relay secret")


def require_switched_on() -> None:
    """Switched off (or half set up) means no church streams: 403, which
    the relay takes as a refusal (cut the stream, forget the key), never as
    "the backend is down" (keep going on what it remembers)."""
    if not is_ready():
        raise HTTPException(403, "streaming is switched off")


class VerifyIn(BaseModel):
    stream_id: str = Field(min_length=20, max_length=20)
    key: str = Field(min_length=16, max_length=200)


class StartIn(VerifyIn):
    run_id: str = Field(min_length=36, max_length=36)
    recorded_s: int = Field(default=0, ge=0, le=7 * 24 * 3600)
    bytes: int = Field(default=0, ge=0)
    # The relay is finishing a recording it made while we were down, and
    # only needs its session: no live service, no "live now" after the fact.
    ending: bool = False
    # What the stream looks like right now (stream_health, M-14). Optional:
    # an older relay sends none.
    health: Optional[Dict[str, Any]] = None


class PulseIn(VerifyIn):
    run_id: str = Field(min_length=36, max_length=36)
    health: Optional[Dict[str, Any]] = None


class EndedIn(BaseModel):
    session_id: str
    duration_s: int = Field(default=0, ge=0, le=7 * 24 * 3600)
    bytes: int = Field(default=0, ge=0)


# The relay asks about this many remembered keys at most, and they are read
# this many at a time: 200 hashes in one in.() list is a ~13 KB URL, past
# the 8 KB request line common proxies allow.
CONFIRM_MAX = 200
CONFIRM_READ_CHUNK = 50


class GrantIn(BaseModel):
    stream_id: str = Field(pattern=r"^[0-9a-f]{20}$")
    key_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class ConfirmIn(BaseModel):
    grants: List[GrantIn] = Field(max_length=CONFIRM_MAX)


def _admits(row: Dict[str, Any], stream_id: str) -> bool:
    """Verify's test of the row a key was found by, shared with confirm:
    the key is that church's current one (it was found by its hash) AND it
    is presented on that church's own path."""
    return bool(row) and hmac.compare_digest(stream_id_for(str(row["business_id"])), stream_id)


def church_from_stream_key(stream_id: str, key: str) -> Dict[str, Any]:
    """The church a stream key belongs to. The relay never names a
    business: it comes from the key's own row, and an unknown or replaced
    key, or a key presented on another church's path, is refused
    (ownership_sweep counts this as the check)."""
    if not STREAM_ID_RE.match(stream_id or "") or not SECRET_RE.match(key or ""):
        raise HTTPException(403, "unknown stream key")
    rows = sb_clients.sb_get_as_service(
        f"/church_streams?key_hash=eq.{key_hash(key)}&select=*&limit=1")
    if not isinstance(rows, list):
        raise HTTPException(503, "read failed")
    if not rows or not _admits(rows[0], stream_id):
        raise HTTPException(403, "unknown stream key")
    # A paused church doesn't stream until it resumes (plan_pause.py).
    import plan_pause
    if plan_pause.skip(rows[0].get("business_id")):
        raise HTTPException(403, "this church's plan is paused")
    # The team ended this stream (stream_end, M-14): the relay stops and the
    # switcher is turned away until it has gone quiet, or the team reopens.
    import stream_end
    if stream_end.refused(rows[0]):
        raise HTTPException(403, "the team ended this stream")
    return rows[0]


@router.post("/stream-relay/relay/verify")
def relay_verify(body: VerifyIn, x_relay_secret: Optional[str] = Header(default=None)):
    require_relay(x_relay_secret)
    require_switched_on()
    row = church_from_stream_key(body.stream_id, body.key)
    return {"ok": True, "destinations": relay_destinations(row)}


def relay_destinations(row: Dict[str, Any], held: Optional[bool] = None) -> List[Dict[str, str]]:
    """Where the relay sends copies right now: nowhere while the church's
    stream is held for a check (stream_hold, M-14), so YouTube and Facebook
    start only once it is on air. `held` when the caller already knows.

    When it can't be told, the answer is NOWHERE, as a 200 (the cross-review's
    M2). Only a church that holds can get here unread, and it loses nothing
    by starting with no copies: the next heartbeat hands them over. A 503
    would be worse than no answer: on a 503 the relay falls back to the
    destinations it remembers, which are last Sunday's YouTube and Facebook,
    and a standing YouTube stream is public on its first frame."""
    if held is None:
        import stream_hold
        held = stream_hold.church_holding(row)
        if held is None:
            print("[stream_relay] hold unread: answering held, no copies", flush=True)
            held = True
    return [] if held else destinations_for(row)


@router.post("/stream-relay/relay/confirm")
def relay_confirm(body: ConfirmIn, x_relay_secret: Optional[str] = Header(default=None)):
    """Which remembered keys are still good (the relay asks once an hour).
    The relay names no business: each comes from its key's own row."""
    require_relay(x_relay_secret)
    return {"confirmed": confirmed_streams(body.grants)}


def confirmed_streams(grants: List[GrantIn]) -> List[str]:
    """The stream ids verify would admit right now with these keys, in the
    order asked, each once. Switched off, that is none. Raises 503 when any
    read fails: a key left out is cut, so a failed read must never look
    like a revoked key."""
    try:
        require_switched_on()                 # verify's own door
    except HTTPException:
        return []
    hashes = sorted({g.key_hash for g in grants})
    found: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(hashes), CONFIRM_READ_CHUNK):
        part = hashes[i:i + CONFIRM_READ_CHUNK]
        rows = sb_clients.sb_get_as_service(
            f"/church_streams?key_hash=in.({','.join(_q(h) for h in part)})"
            f"&select=business_id,key_hash&limit={len(part)}")
        if not isinstance(rows, list):
            raise HTTPException(503, "read failed")
        found.update({str(r.get("key_hash") or ""): r for r in rows})
    out: List[str] = []
    for g in grants:
        row = found.get(g.key_hash)
        if (row and hmac.compare_digest(str(row.get("key_hash") or ""), g.key_hash)
                and _admits(row, g.stream_id) and g.stream_id not in out):
            out.append(g.stream_id)
    return out


@router.post("/stream-relay/relay/started")
def relay_started(body: StartIn, x_relay_secret: Optional[str] = Header(default=None)):
    """The stream is up — the first time, and every minute after (the
    relay's heartbeat). Every step is repeatable: a retry after a step
    failed finishes what is missing."""
    require_relay(x_relay_secret)
    require_switched_on()
    row = church_from_stream_key(body.stream_id, body.key)
    biz = str(row["business_id"])
    run = (body.run_id or "").lower()
    if not UUID_RE.match(run):
        raise HTTPException(400, "bad run id")
    sid = session_id_for(biz, run)
    s = _claim(biz, sid, body)
    held = False
    if s.get("status") == "live" and not body.ending:
        # Held for a check (stream_hold, M-14): no live service, no alert and
        # no copies until someone presses Go live or today's service starts.
        import stream_hold
        was_held = stream_hold.is_held(s)
        now_held = stream_hold.held_now(biz, row, s)
        if now_held is None:
            # It should be held and that couldn't be saved or read. Answered
            # as held, with no copies and nothing opened (M2): never a 503,
            # which the relay reads as "the backend is down, use what you
            # remember". The next heartbeat marks it.
            print("[stream_relay] hold unsaved: answering held", flush=True)
            now_held = True
        held = now_held
        if not held:
            if was_held:
                with _cache.lock:
                    _cache.access.pop(sid, None)        # on air by itself: public now, not in ten seconds
            _ensure_live_service(biz, s)
    _beat(sid, body.recorded_s, body.bytes)
    if body.health is not None and s.get("status") == "live":
        import stream_health
        stream_health.save(sid, body.health)
    return {
        "ok": True,
        "session_id": sid,
        "business_id": biz,
        "playlist_path": s.get("playlist_path") or playlist_path(biz, sid),
        "destinations": relay_destinations(row, held),
        "held": held,
    }


@router.post("/stream-relay/relay/pulse")
def relay_pulse(body: PulseIn, x_relay_secret: Optional[str] = Header(default=None)):
    """What the stream looks like, between heartbeats (stream_health, M-14):
    the relay sends this every few seconds. It only saves a report. It opens
    nothing, closes nothing and hands the relay no destinations; the
    heartbeat still does all of that. The key is checked exactly as on a
    heartbeat, so a 403 here is the same refusal and the relay acts on it
    without waiting for its next heartbeat."""
    require_relay(x_relay_secret)
    require_switched_on()
    row = church_from_stream_key(body.stream_id, body.key)
    run = (body.run_id or "").lower()
    if not UUID_RE.match(run):
        raise HTTPException(400, "bad run id")
    import stream_health
    saved = stream_health.save(session_id_for(str(row["business_id"]), run), body.health)
    return {"ok": True, "saved": saved}


def _rpc(name: str, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One change of state, done by the database under the church's lock.
    None when it failed or its answer was lost: the caller answers 503 and
    the relay (or the sweep) asks again. Every function is safe to repeat."""
    out = sb_clients.sb_post_as_service(f"/rpc/{name}", args)
    return out if isinstance(out, dict) and out.get("outcome") else None


def _closed(biz: str, s: Dict[str, Any]) -> HTTPException:
    """This run's session is over. The relay finishes that recording under
    the session named here and, if the stream is still up, starts a new
    run."""
    sid = str(s.get("id") or "")
    return HTTPException(409, {"error": "session ended", "session_id": sid,
                               "playlist_path": s.get("playlist_path") or playlist_path(biz, sid)})


def _claim(biz: str, sid: str, body: StartIn) -> Dict[str, Any]:
    """This run's session, found or opened. The run's OWN session is looked
    at first: one already over is a 409 and nothing else is touched, so an
    old run's delayed heartbeat or finishing retry can never retire the run
    that is live now (Codex B2-R). A run never seen takes the live slot
    only from a run that has stopped beating; one asked for only as it
    finishes never takes it at all."""
    out = _rpc("stream_relay_claim", {
        "p_business": biz, "p_session": sid, "p_playlist": playlist_path(biz, sid),
        "p_ending": bool(body.ending), "p_recorded_s": int(body.recorded_s), "p_bytes": int(body.bytes),
        "p_quiet_s": HANDOVER_QUIET_S, "p_watch_prefix": watch_prefix()})
    if out is None:
        raise HTTPException(503, "session didn't save")
    s = out.get("session") if isinstance(out.get("session"), dict) else {}
    if out["outcome"] == "closed":
        raise _closed(biz, s)
    if out["outcome"] == "busy":
        # The key was checked (church_from_stream_key) before this: the
        # relay may count this answer as "still allowed", not as an outage.
        raise HTTPException(503, {"error": "another run is live", "key_ok": True,
                                  "retry_after_s": HANDOVER_QUIET_S})
    if out["outcome"] not in ("live", "opened") or not s:
        raise HTTPException(503, "session didn't save")
    retired = out.get("retired")
    if isinstance(retired, dict) and retired.get("id"):
        # The run this one took over from: its live service is already
        # closed. Its draft is saved now if it can be; if not, its own
        # relay's end or the sweep saves it.
        try:
            finalize(retired, int(retired.get("duration_s") or 0), int(retired.get("bytes") or 0))
        except HTTPException:
            pass
    return s


def _ensure_live_service(biz: str, s: Dict[str, Any]) -> None:
    """Go live in the member app with our own player, unless the team went
    live with another link (theirs is left alone). The database opens it
    AND links it in one step, and only while this session is still live:
    a retry that lost a race with the sweep or an end opens nothing and is
    told the session is over (Codex B3-R). A failure is a 503, never "the
    team went live"; the relay asks again."""
    if s.get("live_session_id"):
        return
    sid = str(s["id"])
    out = _rpc("stream_relay_open_live", {
        "p_session": sid, "p_live": derived_id("live", sid), "p_stream_url": watch_url(sid),
        "p_title": "Live now", "p_watch_prefix": watch_prefix()})
    if out is None or out["outcome"] == "missing":
        raise HTTPException(503, "live service didn't save")
    if out["outcome"] == "closed":
        raise _closed(biz, out.get("session") if isinstance(out.get("session"), dict) else s)
    if out["outcome"] == "opened":
        live_row = out.get("live") if isinstance(out.get("live"), dict) else {}
        s["live_session_id"] = live_row.get("id")
        live_row = _dress_live(biz, live_row, s)
        _alert_members(biz, live_row)
    elif out["outcome"] in ("linked", "adopted"):
        s["live_session_id"] = out.get("live_id") or (out.get("live") or {}).get("id")


def _dress_live(biz: str, live_row: Dict[str, Any], s: Dict[str, Any]) -> Dict[str, Any]:
    """The live service the relay just opened, tied to today's service and
    named for the message (stream_attendance, M-14), so "I'm here" counts as
    online attendance and the members' alert says what is on. Never raises;
    on any failure it stays "Live now", tied to nothing, as before."""
    try:
        import stream_attendance
        if not live_row.get("id") or not stream_attendance.church_open(biz):
            return live_row
        when = (_parse_ts(s.get("started_at")) or datetime.now(timezone.utc)).astimezone(_church_tz(biz))
        return stream_attendance.dress(biz, live_row, when, _plan_names(biz, when).get("title") or "")
    except Exception as e:  # noqa: BLE001
        print(f"[stream_relay] the live service kept its plain name: {type(e).__name__}", flush=True)
        return live_row


def _alert_members(biz: str, live_row: Dict[str, Any]) -> None:
    """"Live now" for members — at most once per LIVE_ALERT_COOLDOWN_S per
    church (a sound check and the service are one alert). The push itself
    is deduplicated per live service (member_push's ref)."""
    since = (datetime.now(timezone.utc) - timedelta(seconds=LIVE_ALERT_COOLDOWN_S)).isoformat()
    others = sb_clients.sb_get_as_service(
        f"/live_sessions?business_id=eq.{_q(biz)}&started_at=gte.{_q(since)}"
        f"&id=neq.{_q(live_row['id'])}&select=id&limit=1")
    if not isinstance(others, list) or others:
        return
    import live_router
    live_router._tell_members_live(biz, live_row)


def _beat(sid: str, recorded_s: int, size: int) -> None:
    """The relay still holds this stream, and has recorded this much (the
    totals only ever go up). Best effort: a missed beat only matters after
    STALE_S of them."""
    _rpc("stream_relay_beat", {"p_session": sid, "p_recorded_s": max(int(recorded_s or 0), 0),
                               "p_bytes": max(int(size or 0), 0)})


@router.post("/stream-relay/relay/ended")
def relay_ended(body: EndedIn, x_relay_secret: Optional[str] = Header(default=None)):
    """The stream stopped and did not come back. 200 only once the live
    service is closed, the draft saved and the session marked ended."""
    require_relay(x_relay_secret)
    sid = (body.session_id or "").lower()
    if not UUID_RE.match(sid):
        raise HTTPException(400, "bad session id")
    s = _session(sid)
    if s is None:
        raise HTTPException(503, "read failed")
    if not s:
        raise HTTPException(404, "no such session")
    sermon_id = finalize(s, body.duration_s, body.bytes)
    return {"ok": True, "sermon_id": sermon_id}


def finalize(s: Dict[str, Any], duration_s: int, size: int) -> Optional[str]:
    """Close one session in two locked database steps (Codex B3-R, B3-F):

      close   saves the totals this caller knows (raised, never lowered),
              then live -> ending with its live service closed;
      finish  makes the sermon draft (when the church wants drafts and the
              SAVED length is a service), links it and marks the session
              ended, all in one step.

    Between them this works out the draft's title and date on the church's
    clock. Any failure is a 503, and the next try (the relay's end, or the
    sweep) carries on from what is saved; nothing is decided from what
    only one request knew. A caller that finds the session already ended
    returns that answer, unless the session still owes its draft: a late
    end whose totals took the saved length past DRAFT_MIN_SECONDS after a
    shorter count (the sweep, on a heartbeat's) had finished it with none.
    Close marks that owed in the same step that saves the length, so this
    try, its retry or the sweep makes the draft, whatever fails in between
    (Codex B3-F2). The draft's id is the session's own, so any number of
    finalizers make one."""
    sid, biz = str(s["id"]), str(s["business_id"])
    # A stream that stayed held to its end was a check, not a service
    # (stream_hold, M-14): however long it ran, it leaves no draft.
    import stream_hold
    check = stream_hold.was_check(sid)
    if check is None:
        raise HTTPException(503, "read failed")
    min_s = stream_hold.NEVER if check else DRAFT_MIN_SECONDS
    out = _rpc("stream_relay_close", {"p_session": sid, "p_watch_prefix": watch_prefix(),
                                      "p_duration_s": max(int(duration_s or 0), 0),
                                      "p_bytes": max(int(size or 0), 0), "p_min_s": min_s})
    if out is None or out["outcome"] not in ("ending", "ended"):
        raise HTTPException(503, "live service didn't close")
    with _cache.lock:
        _cache.access.pop(sid, None)          # over: no longer public as "live"
    cur = out.get("session") if isinstance(out.get("session"), dict) else {}
    if out["outcome"] == "ended" and not cur.get("draft_owed"):
        return cur.get("sermon_id")
    length = int(cur.get("duration_s") or 0)
    fin = _finish(sid, _sermon_draft(biz, cur) if length >= min_s else None, min_s)
    if fin["outcome"] == "needs_draft":
        # Another end raised the saved length past the line after this one
        # looked: once more, with the draft's title and date.
        now = fin.get("session") if isinstance(fin.get("session"), dict) else {}
        fin = _finish(sid, _sermon_draft(biz, {**cur, **now}), min_s)
    if fin["outcome"] != "ended":
        raise HTTPException(503, "session didn't close")
    done = fin.get("session") if isinstance(fin.get("session"), dict) else {}
    _after_recording(biz, sid)
    _name_draft(biz, done.get("sermon_id"), {**cur, **done})
    return done.get("sermon_id")


def _after_recording(biz: str, sid: str) -> None:
    """The church's storage, once the recording is fully saved: over its
    allowance, the recording is kept 14 days and the office is told
    (church_storage.recording_ended; nothing while CHURCH_STORAGE is off).
    Never raises: a recording is never held up by storage."""
    try:
        import church_storage
        church_storage.recording_ended(biz, sid)
    except Exception as e:  # noqa: BLE001
        print(f"[stream_relay] storage check skipped: {type(e).__name__}", flush=True)


def _finish(sid: str, draft: Optional[Dict[str, str]], min_s: int = DRAFT_MIN_SECONDS) -> Dict[str, Any]:
    out = _rpc("stream_relay_finish", {
        "p_session": sid, "p_sermon": derived_id("sermon", sid),
        "p_title": (draft or {}).get("title"), "p_preached_on": (draft or {}).get("preached_on"),
        "p_video_url": (draft or {}).get("video_url"), "p_min_s": min_s})
    if out is None:
        raise HTTPException(503, "draft didn't save")
    return out


def _church_tz(biz: str):
    """The church's own clock (the marketing desk's one chain; UTC when
    the church has none). A failed read is a 503, never UTC: near midnight
    the wrong clock files the service under the wrong day for good."""
    import business_marketing
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{_q(biz)}&select=id,owner_id,settings&limit=1")
    if not isinstance(rows, list):
        raise HTTPException(503, "read failed")
    return business_marketing.business_tz(rows[0]) if rows else timezone.utc


def _sermon_draft(biz: str, s: Dict[str, Any]) -> Dict[str, str]:
    """The unpublished sermon a recording becomes: the whole recording,
    titled and dated by when the service STARTED on the church's clock (a
    503 when that clock can't be read). The team names it and publishes it
    from Sermons. stream_relay_finish saves it, under the church's lock,
    in the same step that marks the session ended."""
    when = (_parse_ts(s.get("started_at")) or datetime.now(timezone.utc)).astimezone(_church_tz(biz))
    return {"title": _plan_names(biz, when).get("title") or service_title(when),
            "preached_on": when.date().isoformat(), "video_url": watch_url(str(s["id"]))}


def _plan_names(biz: str, when: datetime) -> Dict[str, str]:
    """What Sunday's plan says was preached (sermon_draft_names, mission
    M-13): the message's title, who preached and the passage, so the draft
    arrives named. {} with that switched off, with no plan that day, or on
    any failure: a recording is never held up by a plan, and the draft is
    then named for the day as it always was."""
    try:
        import sermon_draft_names
        return sermon_draft_names.from_plan(biz, when) or {}
    except Exception as e:  # noqa: BLE001
        print(f"[stream_relay] plan names skipped: {type(e).__name__}", flush=True)
        return {}


def _name_draft(biz: str, sermon_id: Any, s: Dict[str, Any]) -> None:
    """Once the draft is made: the speaker and the passage from Sunday's
    plan, and the church's current series, each only where the draft is
    still blank (sermon_draft_names.fill). Never raises."""
    try:
        import sermon_draft_names
        if not sermon_id or not sermon_draft_names.church_open(biz):
            return
        when = (_parse_ts(s.get("started_at")) or datetime.now(timezone.utc)).astimezone(_church_tz(biz))
        sermon_draft_names.fill(biz, sermon_id, sermon_draft_names.from_plan(biz, when))
    except Exception as e:  # noqa: BLE001
        print(f"[stream_relay] draft names skipped: {type(e).__name__}", flush=True)


def sweep_stale(business_id: Optional[str] = None) -> int:
    """Finish what nobody else will: a live session the relay stopped
    reporting for STALE_S, an ending one whose draft its relay hasn't
    saved after ENDING_GRACE_S, and an ended one whose late end left its
    draft owed (Codex B3-F2; at once, its relay may be gone). Quiet on any
    failure; the next sweep tries again. Before
    APPLY-2026-10-29-stream-relay-transitions.sql (the heartbeat and
    draft_owed columns) it does nothing."""
    if not is_ready():
        return 0
    only = f"&business_id=eq.{_q(business_id)}" if business_id else ""
    rows = sb_clients.sb_get_as_service(
        f"/stream_sessions?status=in.(live,ending){only}&select=*&order=started_at.asc&limit=200")
    owed = sb_clients.sb_get_as_service(
        f"/stream_sessions?status=eq.ended&draft_owed=eq.true{only}&select=*&order=started_at.asc&limit=200")
    if not isinstance(rows, list) or not isinstance(owed, list):
        return 0
    now = datetime.now(timezone.utc)
    closed = 0
    import sample_church
    rows, owed = sample_church.drop_samples(rows), sample_church.drop_samples(owed)   # BE-3
    for s in rows + owed:
        if "last_seen_at" not in s:
            return 0
        if s.get("status") == "live":
            seen, wait = _parse_ts(s.get("last_seen_at") or s.get("started_at")), STALE_S
        else:
            seen, wait = _parse_ts(s.get("ended_at") or s.get("started_at")), ENDING_GRACE_S
        if s.get("status") == "ended" or (seen and seen < now - timedelta(seconds=wait)):
            try:
                finalize(s, int(s.get("duration_s") or 0), int(s.get("bytes") or 0))
                closed += 1
            except HTTPException:
                continue
    return closed
