"""chief_call_turns.py — on a call, a turn the person talked over is stopped and never saved.

Kevin's fourth test call, 2026-11-30 (kai/reviews/chief-progress.md). A 0.9 second pause ends his turn, so
"OK." and "That sounds good. So, one..." reached the server as two turns three seconds apart, and so did
"OK, great." and "And what is today, Monday." Each first half:

  * started Chief talking 1.4 to 1.7 s later, over the rest of his sentence;
  * kept running after he interrupted it (19 s and 14 s, three model rounds and a review, about 12 cents);
  * was saved as a turn, with a reply he never heard. One of the two was "Sorry, I couldn't confirm that
    answer".

The stream endpoint leaves a turn running when its caller goes away, on purpose: an action may already have
run, and a cancelled turn's re-POST ran everything twice (2026-09-06). So the rule here is narrow:

  begin()        a call turn is noted when it arrives. A NEW call turn from the same login at the same
                 business means they are still talking: the one before it is superseded, and it is cancelled
                 only if it has changed nothing. Its reads are thrown away; nothing was said that has to be
                 kept, and nothing is saved.
  note_change()  the door calls this before anything that is not a read. From then on the turn is never
                 cancelled: it finishes and is saved, as today.
  bare_ack()     "OK.", "OK, great.", "That sounds good.": on a call these are held for a beat before Chief
                 says anything (HOLD_S), because they are usually the start of a longer sentence. If the rest
                 arrives, the first half is dropped in silence. If it doesn't, the turn goes on as before.
                 "Yes", "go ahead" and "do it" are answers, never held.

The length of the pause that ends a turn is the app's setting (the frontend); this is the server's half.
CHIEF_CALL_TURNS=off turns all of it off. A typed chat is never touched.
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import re
import time
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("chief.call_turns")

HOLD_S = 1.5
# A turn older than this is not "still being said": never superseded by a later one.
LIVE_S = 180.0


class Turn:
    __slots__ = ("key", "request_id", "started", "task", "changed", "superseded", "done", "words")

    def __init__(self, key: Tuple[str, str], request_id: str, words: str = "") -> None:
        self.key = key
        self.request_id = request_id
        self.words = words
        self.started = time.monotonic()
        self.task: Optional["asyncio.Task[Any]"] = None
        self.changed = False
        self.superseded = False
        self.done = False


_LIVE: Dict[Tuple[str, str], Turn] = {}
TURN: contextvars.ContextVar[Optional[Turn]] = contextvars.ContextVar("chief.call_turn", default=None)


def on() -> bool:
    return (os.environ.get("CHIEF_CALL_TURNS") or "on").strip().lower() != "off"


def _hold_s() -> float:
    try:
        return max(0.0, min(3.0, int(os.environ.get("CHIEF_CALL_ACK_HOLD_MS") or HOLD_S * 1000) / 1000.0))
    except (TypeError, ValueError):
        return HOLD_S


def begin(user_id: Any, business_id: Any, request_id: Any, *, voice: bool, words: Any = "") -> Optional[Turn]:
    """Note a call turn as it arrives, and supersede the one this login was still waiting on here.
    None for a typed chat, with the switch off, or without a login."""
    if not voice or not on() or not user_id or not business_id:
        return None
    key = (str(user_id), str(business_id))
    prev = _LIVE.get(key)
    turn = Turn(key, str(request_id or ""), words if isinstance(words, str) else "")
    _LIVE[key] = turn
    if prev is not None and not prev.done and time.monotonic() - prev.started < LIVE_S:
        _supersede(prev)
    return turn


def _supersede(prev: Turn) -> None:
    prev.superseded = True
    stopped = False
    if not prev.changed and prev.task is not None and not prev.task.done():
        prev.task.cancel()
        stopped = True
    if not prev.changed and (prev.task is None or stopped) and _gives_back(prev.words):
        # A yes or a bare acknowledgment that changed nothing and is never said gives its turn number back, so
        # the rest is still the caller's next turn after a read-back ("Yes." ... "Go ahead." is one answer;
        # chief_spoken_yes). Anything else ("Actually, make it nine", "No, wait") keeps its number: the yes
        # after it is not the answer to the read-back.
        try:
            import chief_holds
            chief_holds.turn_withdrawn(prev.key[0], prev.key[1], prev.request_id)
        except Exception:  # noqa: BLE001
            pass


def _gives_back(words: str) -> bool:
    try:
        import chief_spoken_yes
        import chief_of_staff
        return bool(words) and (chief_spoken_yes.plain_yes(words) or chief_of_staff._is_voice_confirmation(words)
                                or bare_ack(words))
    except Exception:  # noqa: BLE001
        return False
    logger.info("[chief call] turn superseded %s", {
        "request_id": prev.request_id, "after_ms": int((time.monotonic() - prev.started) * 1000),
        "stopped": stopped, "changed": prev.changed})


def attach(turn: Optional[Turn], task: "asyncio.Task[Any]") -> None:
    """The full turn's task, once it starts. A turn superseded before it started is stopped at once."""
    if turn is None:
        return
    turn.task = task

    def _done(_task: "asyncio.Task[Any]") -> None:
        turn.done = True
        if _LIVE.get(turn.key) is turn:
            _LIVE.pop(turn.key, None)
        if _task.cancelled():
            return
        _task.exception()    # retrieved, so a stopped turn leaves no "never retrieved" line

    task.add_done_callback(_done)
    if turn.superseded and not turn.changed:
        task.cancel()


def finish(turn: Optional[Turn]) -> None:
    """A turn that ended without ever starting its task (the first track answered, or it was dropped)."""
    if turn is None or turn.task is not None:
        return
    turn.done = True
    if _LIVE.get(turn.key) is turn:
        _LIVE.pop(turn.key, None)


def note_change() -> None:
    """This turn is about to do something that is not a read: it will never be stopped now."""
    turn = TURN.get()
    if turn is not None:
        turn.changed = True


def superseded(turn: Optional[Turn] = None) -> bool:
    turn = turn if turn is not None else TURN.get()
    return bool(turn is not None and turn.superseded)


# "OK.", "OK, great.", "That sounds good.", "Alright then.": an acknowledgment and nothing else. Never a
# yes to an offer ("yes", "go ahead", "do it", "sure"): those are answers and get the usual quick reply.
_ACK = (r"(?:ok(?:ay)?|alright|all right|great|good|got it|cool|nice|perfect|right|i see|mm+-?hm+|uh-?huh|"
        r"(?:that\s+)?sounds\s+(?:good|great)|thanks|thank you)")
_BARE_ACK = re.compile(r"^\W*" + _ACK + r"(?:[\s,.!]+(?:then|" + _ACK + r"))*\W*$", re.I)


def bare_ack(message: Any) -> bool:
    m = (message or "").strip() if isinstance(message, str) else ""
    return bool(m) and len(m.split()) <= 5 and bool(_BARE_ACK.match(m))


async def hold(turn: Optional[Turn], message: Any) -> bool:
    """Wait a beat before the first sound of a bare acknowledgment on a call. True when the rest of the
    sentence arrived meanwhile (this turn was superseded): say nothing at all."""
    if turn is None or not bare_ack(message):
        return False
    wait = _hold_s() - (time.monotonic() - turn.started)
    step = 0.05
    while wait > 0 and not turn.superseded:
        await asyncio.sleep(min(step, wait))
        wait -= step
    return turn.superseded
