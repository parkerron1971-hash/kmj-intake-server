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
import os
import re
from typing import Any, Optional, Tuple

YES_S = 90.0
MIN_CONFIDENCE = 0.5
MAX_CHARS = 50

# The words of a plain yes. A word or phrase here, said once or more, with only FILLERS around it.
YES_WORDS = ("yes", "yeah", "yep", "yup", "yah", "ya", "sure", "ok", "okay", "alright", "all right",
             "absolutely", "definitely", "certainly", "of course", "correct", "that s right", "sounds good",
             "yes please", "please do", "do it", "do that", "go ahead", "go for it", "send it", "send it out",
             "send that", "send that out", "send them", "send them out", "confirm", "confirmed",
             "approve it", "approve that", "that s approved", "thats approved")
FILLERS = {"please", "now", "then", "chief", "just", "and", "uh", "um", "oh", "so", "well"}
# A yes that ends on one of these was going on ("Yes, and..."): the rest is what matters, and it never came.
TRAILING = {"and", "so", "but", "or", "also", "uh", "um"}

_YES_LONGEST_FIRST = tuple(sorted(set(YES_WORDS), key=lambda p: (-len(p), p)))

_HEARD: "contextvars.ContextVar[Tuple[bool, str]]" = contextvars.ContextVar(
    "chief_spoken_yes.heard", default=(False, "not a call"))


def _min_confidence() -> float:
    try:
        return max(0.0, min(1.0, float(os.environ.get("CHIEF_SPOKEN_YES_MIN_CONFIDENCE") or MIN_CONFIDENCE)))
    except (TypeError, ValueError):
        return MIN_CONFIDENCE


def _words(raw: Any) -> str:
    t = re.sub(r"[.,!;:\"'`’\-]+", " ", str(raw or "").lower())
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
    return found and all(w in FILLERS for w in rest.split())


def _deliberate(message: Any) -> bool:
    import chief_of_staff
    return chief_of_staff._is_voice_confirmation(str(message or ""))


def turn_begins(user_id: Any, business_id: Any, message: Any, *, voice: bool,
                confidence: Optional[float] = None, now: Optional[float] = None) -> Tuple[bool, str]:
    """Count this turn (chief_holds.turn_began) and decide, for a call, whether it is the caller's yes to the
    read-back just before it. Kept for `heard()`. Never raises: a fault is not a yes."""
    try:
        import chief_holds
        chief_holds.turn_began(str(user_id or "") or None, str(business_id or "") or None)
        if not voice:
            said = (False, "typed")
        else:
            said = _decide(str(user_id or ""), str(business_id or ""), message, confidence, now)
            print(f"[chief spoken yes] go={said[0]} why={said[1]} confidence="
                  f"{'none' if confidence is None else round(float(confidence), 3)}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"[chief spoken yes] not read: {type(e).__name__}", flush=True)
        said = (False, "not read")
    _HEARD.set(said)
    return said


def _decide(user_id: str, business_id: str, message: Any, confidence: Optional[float],
            now: Optional[float]) -> Tuple[bool, str]:
    import chief_holds
    plain, deliberate = plain_yes(message), _deliberate(message)
    if not plain and not deliberate:
        return False, "not a plain yes"
    if not chief_holds.next_after_read_back(user_id, business_id, now, within_s=YES_S):
        return False, "not right after a read-back"
    if confidence is not None:
        try:
            if float(confidence) < _min_confidence():
                return False, "not heard clearly"
        except (TypeError, ValueError):
            return False, "not heard clearly"
    if not deliberate and not chief_holds.next_after_read_back(user_id, business_id, now, within_s=YES_S,
                                                               spoken_only=True):
        return False, "this hold needs the words go ahead"
    return True, "yes to the read-back"


def heard() -> Tuple[bool, str]:
    """This turn's verdict from turn_begins: (is it the caller's go-ahead, why)."""
    return _HEARD.get()
