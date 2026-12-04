"""chief_spoken_yes.py: on a call, what counts as the caller's yes to something Chief read back.

Kevin, 2026-12-01, after Elevation of Grace's call. A pastor asked Chief to text a member, said "Go ahead. Go
ahead." to the read-back and was asked again, then the room talked ("全部。全部。", a line to someone at home)
and each line got the same read-back, until he typed it. His rules:

  1. The read-back ends in a clear yes-or-no question: "Want me to send it?", "Should I add you?"
     (chief_hold_words.question; the sentence is chief_of_staff's, never the model's).
  2. Any short, clear yes is the go-ahead: "yes", "yeah", "yep", "sure", "do it", "go ahead", "send it",
     said once or twice. But only as the caller's reply directly after that question.
  3. Anything more than a plain yes ("yes, but...", "yes and also...", a change, a question) runs nothing.
     Chief reads it back and asks again.
  4. Speech that isn't the caller's answer never approves. So the yes must be the caller's very next turn
     after the read-back (chief_holds.next_after_read_back), within YES_S of it, and when the transcriber
     says how sure it was (voice_stream's `confidence`, from the words' log-probabilities), at least
     MIN_CONFIDENCE.

What a plain yes can answer: a hold made only because the action was asked for on a call. A hold for any
other reason (third-party text shaped like an instruction, a person the office flagged) still needs the
deliberate words, "go ahead" or "send it" (chief_of_staff._is_voice_confirmation), and the same next-turn
rule on a call.

A typed chat is unchanged: asking in writing is the approval, and a typed go-ahead is judged as before.

    turn_begins(user, biz, words, voice=, confidence=)  once per message, before any reply path
    heard()                                             (is this turn the go-ahead, why) for this turn
    plain_yes(words)                                    the grammar of rule 2 and 3
"""
from __future__ import annotations

import contextvars
import hashlib
import math
import os
import re
from collections import OrderedDict
from typing import Any, Optional, Tuple

YES_S = 90.0
MIN_CONFIDENCE = 0.5
MAX_CHARS = 50

# The words of a plain yes. A word or phrase here, said once or more, with only FILLERS around it.
# Not "ok", "okay", "alright" or "sounds good" on their own: on these calls they are usually the start of a
# longer sentence that a pause split in two (chief_call_turns), so alone they are not a yes; beside one they are
# filler ("Okay, yes.").
YES_WORDS = ("yes", "yeah", "yea", "yep", "yup", "yah", "ya", "sure", "absolutely", "definitely", "certainly",
             "of course", "correct", "that s right", "thats right", "yes please", "yes please do", "please do",
             "let s do it", "lets do it",
             "do it", "do that", "go ahead", "go for it", "send it", "send it out", "send that", "send that out",
             "send them", "send them out", "confirm", "confirmed", "approve it", "approve that", "that s approved",
             "thats approved")
FILLERS = {"please", "now", "then", "chief", "just", "and", "uh", "um", "oh", "so", "well", "ok", "okay",
           "alright", "sir", "thanks", "great", "perfect", "good", "fine", "cool"}
# Filler that is more than one word, taken out after the yes-words.
FILLER_PHRASES = ("thank you", "all right", "ma am", "maam", "sounds good", "sounds great", "that s fine",
                  "thats fine", "that s great", "thats great")
# A yes that ends on one of these was going on ("Yes, and..."): the rest is what matters, and it never came.
TRAILING = {"and", "so", "but", "or", "also", "uh", "um"}

_YES_LONGEST_FIRST = tuple(sorted(set(YES_WORDS), key=lambda p: (-len(p), p)))

_HEARD: "contextvars.ContextVar[Tuple[bool, str]]" = contextvars.ContextVar(
    "chief_spoken_yes.heard", default=(False, "not a call"))
# One count and one verdict per request: the stream wrapper decides first (its first track may answer alone and
# never reach chief_chat), and chief_chat, started from it or re-sent as a plain POST, takes the same verdict.
_SEEN: "OrderedDict[Tuple[str, str, str], Tuple[Optional[int], Tuple[bool, str], Optional[str]]]" = OrderedDict()
_SEEN_MAX = 500
# A plain yes, heard clearly and not said over Chief, whatever it answers: the caller's yes to Chief's own question
# about putting them on a serving spot counts for that (chief_serving_spots.yes_to_my_question).
_CLEAR_YES: "contextvars.ContextVar[bool]" = contextvars.ContextVar("chief_spoken_yes.clear_yes", default=False)


def _min_confidence() -> float:
    try:
        return max(0.0, min(1.0, float(os.environ.get("CHIEF_SPOKEN_YES_MIN_CONFIDENCE") or MIN_CONFIDENCE)))
    except (TypeError, ValueError):
        return MIN_CONFIDENCE


def _words(raw: Any) -> str:
    t = re.sub(r"[.,!;:\"'`’\-—–]+", " ", str(raw or "").lower())
    return re.sub(r"\s+", " ", t).strip()


def plain_yes(message: Any) -> bool:
    """Is the whole message a plain yes, said once or more, and nothing else? A question, a "but", a change,
    a name, a time: anything beyond the yes and a filler word is not one."""
    raw = str(message or "").strip()
    if not raw or "?" in raw or len(raw) > MAX_CHARS or raw.endswith(("...", "…")):
        return False
    rest, found = _words(raw), False
    if not rest or rest.split()[-1] in TRAILING:
        return False
    for phrase in _YES_LONGEST_FIRST:
        rest, n = re.subn(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", " ", rest)
        found = found or n > 0
    for phrase in FILLER_PHRASES:
        rest = re.sub(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", " ", rest)
    return found and all(w in FILLERS for w in rest.split())


def _deliberate(message: Any) -> bool:
    import chief_of_staff
    return chief_of_staff._is_voice_confirmation(str(message or ""))


def turn_begins(user_id: Any, business_id: Any, message: Any, *, voice: bool,
                confidence: Optional[float] = None, now: Optional[float] = None,
                request_id: Optional[str] = None, over_reply: Optional[bool] = None) -> Tuple[bool, str]:
    """Count this turn (chief_holds.turn_began) and decide, for a call, whether it is the caller's yes to the
    read-back just before it. Kept for `heard()`, with what a go-ahead may release (chief_holds' release
    scope). The stream wrapper and chief_chat both call it: the same request is counted and decided once.
    Never raises: a fault is not a yes."""
    import chief_holds
    uid, bid = str(user_id or ""), str(business_id or "")
    # The same request is the same id with the same words and marks: a re-sent id with other words is a new turn.
    body = hashlib.sha256(repr((str(message or ""), confidence, bool(over_reply), bool(voice))).encode()).hexdigest()
    seen_key = (uid, bid, f"{request_id}:{body}") if request_id and uid and bid else None
    _CLEAR_YES.set(bool(voice) and not over_reply and plain_yes(message) and _clear(confidence))
    if seen_key is not None and seen_key in _SEEN:
        turn, said, scope = _SEEN[seen_key]
        chief_holds.set_this_turn(turn, request_id)
        chief_holds._RELEASE_SCOPE.set(scope)
        _HEARD.set(said)
        return said
    scope: Optional[str] = None
    try:
        chief_holds.turn_began(uid or None, bid or None, request_id)
        if not voice:
            said = (False, "typed")
        else:
            said = _decide(uid, bid, message, confidence, now, over_reply)
            # On a call a go-ahead releases only the newest read-back, and a plain yes only its spoken holds.
            scope = "last_spoken" if said[0] and not _deliberate(message) else "last"
            print(f"[chief spoken yes] go={said[0]} why={said[1]} confidence="
                  f"{'none' if confidence is None else confidence}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"[chief spoken yes] not read: {type(e).__name__}", flush=True)
        said, scope = (False, "not read"), ("last" if voice else None)
    chief_holds.set_release_scope(scope, uid, bid, now)
    _HEARD.set(said)
    if seen_key is not None:
        _SEEN[seen_key] = (chief_holds.this_turn(), said, chief_holds._RELEASE_SCOPE.get())
        while len(_SEEN) > _SEEN_MAX:
            _SEEN.popitem(last=False)
    return said


def _decide(user_id: str, business_id: str, message: Any, confidence: Optional[float],
            now: Optional[float], over_reply: Optional[bool] = None) -> Tuple[bool, str]:
    import chief_holds
    plain, deliberate = plain_yes(message), _deliberate(message)
    if not plain and not deliberate:
        return False, "not a plain yes"
    # Said while Chief was still thinking or talking (the app queued it, or it cut the read-back off): not an
    # answer to a question the caller hadn't heard to the end.
    if over_reply:
        return False, "said before the question ended"
    if not chief_holds.next_after_read_back(user_id, business_id, now, within_s=YES_S):
        return False, "not right after a read-back"
    if confidence is not None:
        try:
            sure = float(confidence)
        except (TypeError, ValueError):
            return False, "not heard clearly"
        if not math.isfinite(sure) or sure < _min_confidence():
            return False, "not heard clearly"
    if not deliberate and not chief_holds.next_after_read_back(user_id, business_id, now, within_s=YES_S,
                                                               spoken_only=True):
        return False, "this hold needs the words go ahead"  # nothing read back was held only for a spoken yes
    return True, "yes to the read-back"


def _clear(confidence: Optional[float]) -> bool:
    """Heard clearly enough to be a yes: no confidence given, or at least MIN_CONFIDENCE."""
    if confidence is None:
        return True
    try:
        sure = float(confidence)
    except (TypeError, ValueError):
        return False
    return math.isfinite(sure) and sure >= _min_confidence()


def clear_plain_yes() -> bool:
    """Is this call turn a plain yes, heard clearly and not said over Chief (rules 2 to 4, less "right after a
    read-back")? Only chief_serving_spots.yes_to_my_question asks: whether it answers Chief's own question is
    decided there, from that question's words."""
    return _CLEAR_YES.get()


def heard() -> Tuple[bool, str]:
    """This turn's verdict from turn_begins: (is it the caller's go-ahead, why)."""
    return _HEARD.get()
