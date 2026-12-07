"""
sermon_draft_names.py — a stream's sermon draft arrives named from Sunday's plan.

Mission M-13 (Kevin, 2026-11-30, on the mock
https://claude.ai/artifact/UXrcSaTLLbduKbfSC8hVaL: "This mock is good.
Let's build it."). When a service streamed through us ends, its recording
becomes an unpublished sermon (stream_relay_router._sermon_draft) titled
"Service, November 29, 2026". The church had already written what was
preached: Sunday's plan holds the message's title, who preached and the
passage (the This Sunday hub shows the same three, sunday_summary._plan).
So the draft takes them, and the media team opens a draft that says "No
Condemnation · Pastor Dana Reyes · Romans 8:1–11" with nothing to retype.

    from_plan(biz, when)   {"title", "speaker", "scripture"} from the plan
                           of the service that day, each '' when the plan
                           doesn't say; {} when there is no plan, or the
                           read failed
    fill(biz, sermon_id, names)   the speaker and the passage onto the
                           draft, and the church's current series, each
                           only where the draft is still blank

Never in the way of a recording. A failed read decides nothing: the draft
keeps the day's title, exactly as before. The title rides in the same
locked step that makes the draft (stream_relay_finish); the speaker, the
passage and the series follow in one guarded write that touches only a
draft nobody has edited (still unpublished, the field still empty), so a
late finalizer or the sweep never overwrites what a person typed.

Which plan: the church's own service that day on its own clock (never a
template, an archived one or an event date), the one starting nearest the
stream when there are several. The message is the plan's longest words
item and the passage its first Scripture item, as the hub reads them. A
placeholder left from a template ("Sermon", "Message") is not a title.

Behind SERMON_PICTURES = off | owner | on (default on since 2026-12-01;
owner: the platform owner's own churches), M-13's one switch. Off, the draft is named for the
day as it always was.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import quote

import sb_clients

TITLE_MAX, SPEAKER_MAX, SCRIPTURE_MAX = 160, 100, 160
# What a template's message item is called before anyone names the sermon.
PLACEHOLDERS = {"sermon", "the sermon", "message", "the message", "preaching", "the word", "word", "teaching",
                "sermon notes", "sermon title", "message title", "untitled"}


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def mode() -> str:
    m = (os.environ.get("SERMON_PICTURES") or "on").strip().lower()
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


def _clean(v: Any, limit: int) -> str:
    return " ".join(str(v or "").split())[:limit]


def _ts(v: Any) -> Optional[datetime]:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def names_in(items: Any) -> Dict[str, str]:
    """A plan's items → the message's title, who preached and the passage,
    the way the This Sunday hub reads them (sunday_summary._plan): the
    longest words item is the message, the first Scripture item with a
    reference is the passage. Pure."""
    items = [i for i in (items if isinstance(items, list) else []) if isinstance(i, dict)]
    texts = [i for i in items if i.get("kind") == "text"]

    def minutes(i: Dict[str, Any]) -> float:
        try:
            return float(i.get("minutes") or 0)
        except (TypeError, ValueError):
            return 0.0
    sermon = max(texts, key=minutes) if texts else None
    passage = next((i for i in items if i.get("kind") == "scripture" and i.get("ref")), None)
    title = _clean((sermon or {}).get("title"), TITLE_MAX)
    if title.lower().strip(" .:") in PLACEHOLDERS:
        title = ""
    return {"title": title, "speaker": _clean((sermon or {}).get("who"), SPEAKER_MAX),
            "scripture": _clean((passage or {}).get("ref"), SCRIPTURE_MAX)}


def from_plan(business_id: str, when: datetime) -> Dict[str, str]:
    """The names for the service that started at `when` (aware, on the
    church's own clock: its date is the day asked for). {} with the switch
    off, with no plan that day, or when the plan couldn't be read."""
    if not church_open(business_id) or when.tzinfo is None:
        return {}
    start = when.replace(hour=0, minute=0, second=0, microsecond=0)
    lo, hi = start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)
    try:
        import serve_dates
        plans_only = serve_dates.plans_only()
    except Exception:  # noqa: BLE001
        plans_only = ""
    rows = sb_clients.sb_get_as_service(
        f"/worship_services?business_id=eq.{_q(business_id)}&archived_at=is.null&is_template=eq.false{plans_only}"
        f"&starts_at=gte.{_q(lo.isoformat())}&starts_at=lt.{_q(hi.isoformat())}"
        "&select=id,starts_at,items&order=starts_at.asc&limit=10")
    if not isinstance(rows, list) or not rows:
        return {}

    def away(r: Dict[str, Any]) -> float:
        t = _ts(r.get("starts_at"))
        return abs((t - when).total_seconds()) if t else float("inf")
    return names_in(min(rows, key=away).get("items"))


def fill(business_id: str, sermon_id: Any, names: Dict[str, str]) -> None:
    """The speaker and the passage onto the draft, and the church's current
    series, each only while the draft is unpublished and that field is
    still empty. Quiet on any failure: the draft is already made."""
    if not sermon_id or not church_open(business_id):
        return
    where = f"/sermons?id=eq.{_q(sermon_id)}&business_id=eq.{_q(business_id)}&published=eq.false"
    try:
        for field in ("speaker", "scripture"):
            if (names or {}).get(field):
                sb_clients.sb_patch_as_service(f"{where}&{field}=eq.", {field: names[field]})
        # "This is our current series" (sermon_pictures): a new message joins it. Before
        # that column exists the read answers None and nothing is written.
        current = sb_clients.sb_get_as_service(
            f"/sermon_series?business_id=eq.{_q(business_id)}&is_current=eq.true&select=id&limit=1")
        if isinstance(current, list) and current:
            sb_clients.sb_patch_as_service(f"{where}&series_id=is.null", {"series_id": current[0]["id"]})
    except Exception:  # noqa: BLE001
        print(f"[sermon_draft_names] the draft's names didn't save for {str(business_id)[:8]}", flush=True)
