"""chief_call_earlier.py: on a call, what Chief's earlier turns looked up and what ran, shown again on the next turns.

Kevin's eleventh test call (2026-12-03). He asked when service was; Chief looked up Sunday, Dec 6 and said 11:00.
He said "Stop.", and Chief took the answer back: "I never actually looked at the December 6 service itself. My
overnight notes said it showed 10:30 AM... That was a guess." It had looked. But a call's history carries only
the words of each earlier turn (the app keeps the replies, never the lookups), each earlier answer that sounds
like work carries the note that prose is not proof (chief_of_staff._enrich_history_with_action_hints), and the
nightly digest, written before the time was fixed, still said 10:30. Replayed on the call's own prompt
(scripts/chief_call_live_turn.py, three runs each): main took the answer back 3 of 3 times; with the earlier
lookups shown, 0 of 3; with only the overnight note's new words (vertical_context), 1 of 3; with both, 0 of 3.

    keep(user, biz, taken)   at the end of a call turn: its lookups (chief_truth's tool:<name> records) and what
                             ran (the actions taken that did not fail), newest last
    block(user, biz)         the next turn's lines: the last MAX_ITEMS, read within MAX_AGE_S, at most MAX_CHARS

Per replica, like chief_context_keep: a turn on another replica shows none, which is today's behaviour. A held
action (waiting for a yes) or a refusal is not something that ran and is never kept. Calls only (a voice turn
with CHIEF_FLOW on); CHIEF_CALL_EARLIER=off turns it off.
"""
from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional, Tuple

MAX_AGE_S = 900.0           # a call's earlier turns: a lookup older than this is read again, not repeated
MAX_ITEMS = 8
MAX_ITEM_CHARS = 1200
MAX_CHARS = 5000
MAX_BUSINESSES = 400
HEAD = ("EARLIER ON THIS CALL: what your own lookups returned, and what ran, on this call's earlier turns, in the "
        "records' own words. You read these yourself; the conversation above does not show them again. Stand by "
        "what they say: a newer lookup, or something that ran since, wins over them, and the OVERNIGHT NOTES are "
        "older than all of them.")

# (user, business) -> [(when, "a lookup" | "ran", name, text)]
_kept: Dict[Tuple[str, str], List[Tuple[float, str, str, str]]] = {}


def mode() -> str:
    m = (os.environ.get("CHIEF_CALL_EARLIER") or "on").strip().lower()
    return "off" if m in ("off", "0", "false", "no") else "on"


def _plain(text: Any) -> str:
    return " ".join(str(text or "").split())


def keep(user_id: Any, biz_id: Any, taken: Optional[List[Any]] = None, now: Optional[float] = None) -> int:
    """Keep this call turn's lookups and what ran, for the turns after it. How many were kept. Never raises."""
    try:
        if mode() == "off" or not user_id or not biz_id:
            return 0
        import chief_truth
        now = time.time() if now is None else now
        items: List[Tuple[float, str, str, str]] = []
        turn = chief_truth._turn.get()
        for sid, v in list((turn.sources if turn is not None else {}).items()):
            if str(sid).startswith("tool:") and isinstance(v, dict) and _plain(v.get("text")):
                items.append((now, "a lookup", str(sid)[5:], _plain(v.get("text"))[:MAX_ITEM_CHARS]))
        for a in taken or []:
            if not isinstance(a, dict) or a.get("failed") or a.get("needs_confirmation"):
                continue
            result, label = _plain(a.get("result")), _plain(a.get("label"))
            text = result if len(result) >= 25 else (label or result)
            if text:
                items.append((now, "ran", str(a.get("type") or "an action"), text[:MAX_ITEM_CHARS]))
        if not items:
            return 0
        key = (str(user_id), str(biz_id))
        live = [i for i in _kept.get(key, []) if now - i[0] < MAX_AGE_S]
        _kept[key] = (live + items)[-MAX_ITEMS:]
        while len(_kept) > MAX_BUSINESSES:
            _kept.pop(next(iter(_kept)))
        return len(items)
    except Exception:  # noqa: BLE001 — never costs the turn; the next one shows less
        return 0


def block(user_id: Any, biz_id: Any, now: Optional[float] = None) -> str:
    """The lines for this turn's prompt (its uncached tail), or "" when nothing earlier on the call is kept."""
    if mode() == "off" or not user_id or not biz_id:
        return ""
    now = time.time() if now is None else now
    key = (str(user_id), str(biz_id))
    live = [i for i in _kept.get(key, []) if now - i[0] < MAX_AGE_S]
    if not live:
        _kept.pop(key, None)
        return ""
    lines: List[str] = []
    for at, kind, name, text in reversed(live):          # newest first while trimming, said oldest first
        mins = max(0, int((now - at) // 60))
        line = f"- {'just now' if mins == 0 else f'{mins} min ago'}, {kind} ({name}): {text}"
        if sum(len(x) + 1 for x in lines) + len(line) > MAX_CHARS:
            break
        lines.append(line)
    return "\n" + HEAD + "\n" + "\n".join(reversed(lines)) + "\n"


def clear() -> None:
    """Tests only."""
    _kept.clear()
