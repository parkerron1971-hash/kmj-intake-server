"""
chief_whats_new.py: Chief knows what changed in the app lately (M-9, step 3).

Kevin, 2026-11-28: "Any changes we do in the system, Chief needs to be aware
of, at all times. Find the best approach."

Every app change writes a What's New entry, and every 15 minutes the entries
land in platform_updates (platform_updates.py, whats_new_ledger.py). Chief
was never told: on 2026-11-28 a pastor could ask about the Sunday hub's roles
(M-7) or a group's leader (M-8) and Chief answered from how the app used to
work. Now each turn carries WHAT CHANGED IN THE APP LATELY: the published
updates of the last DAYS days that this login would see on its own Updates
list (platform_updates.for_viewer: this kind of business, this login's role
and church areas, one row a group), best first (platform_updates.rank: made
for this kind of business, for this login's area or role, big over small,
then newest; the M-9 review's S3: newest first kept only the last two days
under the cap), a title and one line each, in a church's own words at a
church, cut at about TOKENS tokens.

ONLY WHAT IS ON HERE (the M-9 review, 2026-11-29). An update that waits on a
switch (platform_updates.SWITCHES, the row's `needs`) is listed only where
that switch is on: a feature still at `owner` is news at Love City and
nowhere else, so another church's Chief never hears that it "already works
the new way". Each business's switches are read once a clock hour, beside
the rows, so its block still holds still for the hour.

WHERE IT SITS. At the end of the state snapshot, below [[CHIEF_CACHE_SPLIT]]
and above [[CHIEF_TURN_SPLIT]] (chief_prompt). Nothing per turn is in it, and
it changes at most once a clock hour, so it caches with the snapshot rather
than costing full price on every turn in the uncached tail. Every replica
writes the same block in the same hour: the rows are read once per clock
hour per replica, and only updates published before the hour began are
listed. Two replicas that read at 10:05 and 10:40 both list what was
published before 10:00; at 11:00 both pick up the rest. A block that changed
between replicas would rewrite the snapshot's cache on every turn.

NOT the join-day rule. The Updates card leaves out anything dated before a
login joined; this list keeps it. A church that joined yesterday still
needs Chief to know that groups got leaders last week.

A read that fails is no block (Chief as before), never a guess. The answer
check sees the block as context (chief_truth 'context:whats_new'), so a
"new this week" sentence is checked against it.

SWITCH: CHIEF_WHATS_NEW = on (the default since 2026-11-30, Kevin's yes:
everyone) | owner (the platform owner's own businesses, Love City and KMJ) |
off. An update for a feature still switched off at a business is left out
there (`needs`, #2159), so on-for-everyone never tells a church about what
it doesn't have.
CHIEF_WHATS_NEW_TOKENS moves the size cap (default TOKENS).
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote

import sb_clients

logger = logging.getLogger(__name__)

DAYS = 30                 # how far back "lately" reaches (platform_updates.NEW_DAYS)
TOKENS = 1000             # the block's size cap, in tokens (about 4 letters a token)
LINE_CHARS = 200          # one update's line, at most
FAIL_SECONDS = 300        # a failed read is asked again after this long, not every turn
ROW_LIMIT = 500           # 30 days of updates is about 150 rows today
MEMO_MAX = 256

# Every column: `needs` joins once APPLY-2026-11-29-whats-new-needs.sql is in,
# and a named list would fail before it (no block at all) rather than read on.
COLUMNS = "*"

_LOCK = threading.Lock()
_ROWS: Dict[str, Any] = {"hour": None, "rows": None, "failed_at": 0.0}
_MEMO: Dict[Tuple[Any, ...], str] = {}
_ON: Dict[Tuple[Any, ...], Tuple[str, ...]] = {}      # (hour, business id) → the needs keys on there


def mode() -> str:
    # Unset: on. A value that is none of the three is a typo, and a typo is never "everyone".
    m = (os.environ.get("CHIEF_WHATS_NEW") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "owner"


def token_cap() -> int:
    try:
        n = int((os.environ.get("CHIEF_WHATS_NEW_TOKENS") or "").strip() or TOKENS)
    except ValueError:
        n = TOKENS
    return max(200, min(n, 4000))


def switched_on(biz: Any) -> bool:
    """Off, the platform owner's own businesses, or everyone. It reads (who
    owns the business): call it off the event loop."""
    m = mode()
    if m == "off" or not isinstance(biz, dict) or not biz.get("id"):
        return False
    if m == "on":
        return True
    try:
        import member_asks
        return bool(member_asks.platform_church(biz["id"]))
    except Exception:  # noqa: BLE001: can't tell is off
        return False


def forget() -> None:
    """Drop the kept rows and blocks (a test, or an update just published)."""
    with _LOCK:
        _ROWS.update(hour=None, rows=None, failed_at=0.0)
        _MEMO.clear()
        _ON.clear()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hour(now: Optional[datetime] = None) -> datetime:
    """The start of this clock hour (UTC): the block holds still until the next."""
    return (now or _now()).replace(minute=0, second=0, microsecond=0)


def _published_before(row: Dict[str, Any], hour: datetime) -> bool:
    """Published before this hour began. A row with no publish time (an old
    import) counts as long published."""
    raw = row.get("published_at")
    if not raw:
        return True
    try:
        at = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return True
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at < hour


def _rows(hour: datetime) -> Optional[List[Dict[str, Any]]]:
    """The published updates of the last DAYS days, read once a clock hour
    per replica. None when they couldn't be read (asked again after
    FAIL_SECONDS, not on every turn)."""
    with _LOCK:
        if _ROWS["hour"] == hour and _ROWS["rows"] is not None:
            return _ROWS["rows"]
        if _ROWS["hour"] == hour and time.monotonic() - _ROWS["failed_at"] < FAIL_SECONDS:
            return None
    since = (hour.date() - timedelta(days=DAYS)).isoformat()
    got = sb_clients.sb_get_as_service(
        f"/platform_updates?status=eq.published&date=gte.{quote(since, safe='')}"
        f"&select={COLUMNS}&order=date.desc,id.desc&limit={ROW_LIMIT}", redact=True)
    with _LOCK:
        if not isinstance(got, list):
            _ROWS.update(hour=hour, rows=None, failed_at=time.monotonic())
            return None
        if _ROWS["hour"] != hour:
            _MEMO.clear()
            _ON.clear()
        rows = [r for r in got if isinstance(r, dict) and r.get("id") and _published_before(r, hour)]
        _ROWS.update(hour=hour, rows=rows, failed_at=0.0)
        return rows


_TAGLIKE = re.compile(r"\[\[|\]\]")


def _clean(text: Any) -> str:
    """One plain line: no action tags, no prompt markers, no line breaks."""
    s = " ".join(str(text or "").split())
    try:
        import untrusted_text
        s = untrusted_text.strip_action_tags(s)[0]
    except Exception:  # noqa: BLE001: the markers below still go
        pass
    return _TAGLIKE.sub(lambda m: m.group(0)[0], s)


def _cut(text: str, n: int) -> str:
    if len(text) <= n:
        return text
    return text[:n - 1].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"


def _where(entry: Dict[str, Any], church: bool) -> str:
    """Where the change is, in the menu's own words: a church's door and page
    (church_findway), a business's area (Operate, Grow…)."""
    if church:
        page = entry.get("page")
        if isinstance(page, str) and page:
            try:
                import church_findway
                hit = church_findway.page(page)
                if hit and hit.get("where"):
                    return _clean(hit["where"])
            except Exception:  # noqa: BLE001: no place is fine
                pass
        return ""
    area = _clean(entry.get("area"))
    return "" if area.lower() == "everywhere" else area


def line_for(entry: Dict[str, Any], church: bool) -> str:
    import platform_updates
    words = platform_updates.words_for(entry, church)
    title = _clean(words.get("title"))
    one = _clean(words.get("line"))
    where = _where(entry, church)
    day = str(entry.get("date") or "")[:10]
    text = title + (f" ({where})" if where else "")
    if one and one.rstrip(".") != title.rstrip("."):
        text += f": {one}"
    return _cut(f"- {day} · {text}" if day else f"- {text}", LINE_CHARS)


def render(entries: Sequence[Dict[str, Any]], church: bool, cap_tokens: Optional[int] = None) -> str:
    """The block, in the order given (best first), cut at the cap with how
    many were left out."""
    if not entries:
        return ""
    budget = (cap_tokens or token_cap()) * 4
    who = "church" if church else "business"
    head = (f"WHAT CHANGED IN THE APP LATELY (the What's New list as this login sees it: the last {DAYS} days, "
            "the ones that matter most here first, each with its day, updated hourly):")
    tail = ("How to use it: asked \"what's new?\" or \"what changed?\", answer from this list, "
            f"the few that matter most to this {who}, each in a plain sentence, and offer the rest. When a "
            "question touches something listed here, it already works the new way: answer from how it works "
            "now, not from how it used to. This list says what changed in the app, not what you can do: what "
            "you can do is your manual and your tools. Never name a change that isn't here or in your manual.")
    used = len(head) + len(tail) + 120
    lines: List[str] = []
    for i, e in enumerate(entries):
        line = line_for(e, church)
        if used + len(line) + 1 > budget and lines:
            more = len(entries) - i
            lines.append(f"- and {more} more change{'s' if more != 1 else ''} from the last {DAYS} days "
                         "(the Updates list, behind the bell, has every one)")
            break
        lines.append(line)
        used += len(line) + 1
    return head + "\n" + "\n".join(lines) + "\n" + tail + "\n"


# M-15 (2026-12-01): an update can wait on a page's switch while Chief's verbs for that page have their own.
# Chief's list followed the page's alone, so news about group leaders reached churches where Chief can't name
# one. For these keys Chief's list needs Chief's switch too (the module's church_open: Chief's own switch, read
# once a clock hour with the page's; the page's switch is already asked by `needs`). The screens' list is
# unchanged.
CHIEF_SIDE: Dict[str, str] = {
    "group_leads": "chief_group_leads",     # CHIEF_GROUP_LEADS
    "sunday_hub": "chief_sunday_hub",       # CHIEF_SUNDAY_HUB
}


def _chief_side_on(key: str, business_id: Any) -> bool:
    name = CHIEF_SIDE.get(key)
    if not name:
        return True
    try:
        import importlib
        return bool(importlib.import_module(name).church_open(business_id))
    except Exception:  # noqa: BLE001 — can't tell is off: the update waits
        return False


def _switches_on(hour: datetime, biz: Dict[str, Any], rows: Sequence[Dict[str, Any]]) -> Tuple[str, ...]:
    """The switches this hour's rows wait on that are on for this business,
    read once a clock hour per business (platform_updates.switch_on: a read
    that fails is off). Only the keys the rows name are read: most hours none."""
    import platform_updates
    k = (hour, str(biz["id"]))
    with _LOCK:
        hit = _ON.get(k)
    if hit is not None:
        return hit
    keys = sorted({str(r["needs"]) for r in rows if r.get("needs")})
    on = tuple(n for n in keys if platform_updates.switch_on(n, biz["id"]) and _chief_side_on(n, biz["id"]))
    with _LOCK:
        if len(_ON) >= MEMO_MAX:
            _ON.clear()
        _ON[k] = on
    return on


def block_for(biz: Any, *, role: Optional[str] = None, areas: Optional[Sequence[str]] = None,
              now: Optional[datetime] = None) -> str:
    """WHAT CHANGED IN THE APP LATELY for this login in this business, or ''.

    role: the login's role here ('owner' when None: the owner, or no login).
    areas: the church areas a login is kept to (chief_areas.TURN), None for
    everything. Reads: call it off the event loop. Never raises."""
    try:
        if not switched_on(biz):
            return ""
        import platform_updates
        import vertical_registry
        hour = _hour(now)
        rows = _rows(hour)
        if not rows:
            return ""
        kind = vertical_registry.resolve(biz.get("type") or "")
        church = kind == "ministry"
        role = role or "owner"
        on = _switches_on(hour, biz, rows)
        key = (hour, kind, role, tuple(sorted(areas)) if areas is not None else None, token_cap(), on)
        with _LOCK:
            hit = _MEMO.get(key)
        if hit is not None:
            return hit
        # The hour's switch answers, not a fresh read: the block holds still for the hour.
        v = platform_updates.Viewer(kind=kind, church=church, role=role,
                                    areas=list(areas) if areas is not None else None,
                                    business_id=biz["id"], switches_on=on)
        text = render(platform_updates.rank(rows, v, hour.date().isoformat()), church)
        with _LOCK:
            if len(_MEMO) >= MEMO_MAX:
                _MEMO.clear()
            _MEMO[key] = text
        return text
    except Exception as e:  # noqa: BLE001: no block is today's Chief
        logger.warning(f"[chief whats new] block not built: {type(e).__name__}")
        return ""
