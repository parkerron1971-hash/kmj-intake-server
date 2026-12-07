"""chief_call_stop.py: on a call, "Stop" is answered at once, and the answer it cut is not taken up again.

Kevin's thirteenth test call (2026-12-06, through KAI). He said "Stop" part-way through a long answer about Sunday.
The app cut the voice at once, then sent "Stop" as a turn, and the whole model turn ran: about five seconds of
silence, then "Okay, I'll stop there. One correction before I do..." and a correction of the answer he had just
stopped. KAI: "'Stop' should be answered instantly without a full model turn, like the other call cues. It should
also drop the rest of the cut answer, so nothing from it is corrected or picked up later."

    answers_at_once(req) .. a lone "Stop" on a call where the natural flow is on: the stream answers "Okay." with no
                            model turn (chief_of_staff.chief_chat_stream).
    withdrawn(messages) ... the turns after it: an answer a "Stop" cut is taken out of the history the model reads,
                            with one line saying it was stopped. The app keeps the whole answer in its history and
                            sends it back each turn; this is where it stops being read.

A lone stop only: "Stop.", "Okay, stop.", "No, stop it.", "Chief, stop talking, please." Never "Stop the stream",
"Stop texting Mary" or "Don't stop": those are asks, and the turn reads them.

What is never withdrawn: a reply short enough to have been heard to the end ("Want me to send it?" then "Stop" is a
no, and the question stays), and a reply that reports work or describes an action, by the turn's own tests for that
(chief_of_staff._looks_like_action_description, _described_action_phrase): "Done, I sent the reminder" then "Stop"
must not make Chief forget the reminder went. A pending read-back is not held open by a stop either: the stop is
counted as a turn (chief_spoken_yes.turn_begins) and lapses what waited (chief_said_again.turn_begins) before the
"Okay.", so a "yes" after it is not the yes to the read-back.

THE SWITCH. Rides CHIEF_FLOW for the church (chief_flow.on_for), as the rest of the call's natural flow does. Kill
switch CHIEF_CALL_STOP=off puts back the full turn for a "Stop" and the cut answer in the history.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List

REPLY = "Okay."
# Said in place of the answer a "Stop" cut, in the history the model reads.
WITHDRAWN = ("(Your answer here was cut off: they said “Stop.” Treat it as never said. Don't repeat it, "
             "correct it or come back to it unless they ask.)")

# A reply this short was heard to the end before anyone could stop it: it stays.
HEARD_WHOLE_WORDS = 30

_LEAD = frozenset("ok okay no nope alright chief hey oh please".split())
_TAIL = frozenset("please now chief thanks".split())
_CORE = frozenset({("stop",), ("stop", "it"), ("stop", "that"), ("stop", "talking"), ("stop", "there"),
                   ("stop", "stop"), ("stop", "stop", "stop")})


def mode() -> str:
    m = (os.environ.get("CHIEF_CALL_STOP") or "on").strip().lower()
    return "off" if m in ("off", "0", "false", "no") else "on"


def is_stop(message: Any) -> bool:
    """A lone "Stop": the word, a stop-it/stop-talking, with at most a few soft words before or after."""
    if not isinstance(message, str):
        return False
    words = re.findall(r"[a-z]+", message.lower().replace("all right", "alright").replace("thank you", "thanks"))
    if not words or len(words) > 7:
        return False
    while words and words[0] in _LEAD:
        words = words[1:]
    while words and words[-1] in _TAIL:
        words = words[:-1]
    return tuple(words) in _CORE


async def answers_at_once(req: Any) -> bool:
    """Is this turn a lone "Stop" on a call, at a church where the natural flow is on?"""
    if mode() == "off" or not is_stop(getattr(req, "message", None)):
        return False
    import chief_models
    if chief_models.lane_for_chat(getattr(req, "mode", None) or "", getattr(req, "client_surface", None) or "") != "voice":
        return False
    import chief_flow
    return await chief_flow.on_for_turn(getattr(req, "business_id", None))


def final_payload() -> Dict[str, Any]:
    """The turn's answer, in /chat's shape: nothing was read, nothing done."""
    return {"response": REPLY, "actions_taken": [],
            "grounding": {"status": "stopped", "reason": "they said stop", "sources": []}}


async def _frames(req: Any, user_id: Any, call_turn: Any):
    """The stream's frames: the same preamble as any call turn (so the edge flushes at once), "Okay." as a delta,
    then the final. Remembered first, so the app's plain re-send of this turn gets the same answer."""
    import chief_call_turns
    try:
        payload = final_payload()
        try:
            import chief_stream_replay
            if user_id:
                chief_stream_replay.remember(req, user_id, payload)
        except Exception:  # noqa: BLE001
            pass
        print(f"[chief call] stop answered at once {{'request_id': {getattr(req, 'request_id', None)!r}}}", flush=True)
        yield ":" + (" " * 16384) + "\n\n"
        yield "data: " + json.dumps({"type": "delta", "text": REPLY}) + "\n\n"
        yield "data: " + json.dumps({"type": "final", "payload": payload}) + "\n\n"
    finally:
        chief_call_turns.finish(call_turn)


def response(req: Any, user_id: Any, call_turn: Any):
    """The whole turn, as the stream endpoint returns it."""
    from fastapi.responses import StreamingResponse
    return StreamingResponse(_frames(req, user_id, call_turn), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "Connection": "keep-alive", "X-Accel-Buffering": "no"})


def _stays(content: Any) -> bool:
    """Is this answer kept though a "Stop" followed it? Yes when it was short enough to be heard whole, and when
    it reports work or describes an action. A test that can't be run keeps it: hiding a report of work done is
    the worse mistake."""
    text = str(content or "")
    if not text.strip() or text == REPLY or len(re.findall(r"[A-Za-z0-9']+", text)) <= HEARD_WHOLE_WORDS:
        return True
    try:
        import chief_of_staff
        return bool(chief_of_staff._looks_like_action_description(text)
                    or chief_of_staff._described_action_phrase(text))
    except Exception:  # noqa: BLE001
        return True


def withdrawn(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The history with each answer a lone "Stop" cut said as WITHDRAWN. Only the assistant turn just before the
    stop, and never one that _stays; the stop and the "Okay." after it stay, so the model knows they asked it to
    stop."""
    if mode() == "off":
        return messages
    out = [dict(m) for m in messages]
    for i in range(1, len(out)):
        m, prev = out[i], out[i - 1]
        if m.get("role") == "user" and prev.get("role") == "assistant" and is_stop(m.get("content")):
            if not _stays(prev.get("content")):
                prev["content"] = WITHDRAWN
    return out
