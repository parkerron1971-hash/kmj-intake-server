"""chief_hold_words.py: what a held action is about to do, said so a person can say yes to it.

Kevin's seventh test call, 2026-11-30. He asked for a reminder and heard "Before I schedule action I need
your spoken go-ahead — nothing has run yet." It did not say what would be scheduled, for whom, or when. He
said "go ahead" anyway, and the model wrote the action a second time with a different hour.

Two things live here, both read from the held action itself, never from the model's words about it:

    says(biz, action) .......... the plain words after "Before I ": "schedule a reminder to your phone and
                                 the app for Tuesday, December 1 at 9:00 AM (“Staff meeting at 10”)", "add
                                 you to Greeters", "ask Maria Diaz to serve on Sound, Sunday, December 6".
                                 '' for a verb with no words here: the hold then reads as it did before.
    waiting_block(user, biz) ... on the turn that says "go ahead": the held action, word for word, for the
                                 model, with the plain order to write the same one again. What runs is the
                                 held one whatever it writes (chief_of_staff._gate_class_c).
    still_waiting(user, biz, words) / still_waiting_block(held)
                                 on a call, the turn right after a read-back that is NOT its yes (he asked
                                 something else first): what still waits, and the model's note to answer
                                 him and leave the asking to the server, which ends the reply on the same
                                 read-back once more (chief_of_staff._read_back_again, chief_holds
                                 .read_back_again), so his next plain yes counts.

Times are said on the business's own clock (chief_strategy_actions.when_words), in words.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

WORDS_MAX = 140
# Kevin's eighth test call (2026-12-01): "Can you put me on the greeter team for this Sunday?" Only adding
# him to the team was read back. He said "go ahead", was added, and was told that serving this Sunday "is a
# separate step, so tell me which service". He had already said which. Measured on the call's own prompt,
# the go-ahead turn stopped there 5 of 5 times; with this sentence it went on to the ask 5 of 5.
NEXT_STEP = ("If what they first asked for needs one more action after it (they asked to serve this Sunday, and "
             "only adding them to the team was read back), write that next action after it in this same reply, as "
             "its own tag. It will be read back to them for its own yes, so never ask them to say again what they "
             "already said.")


def _quote(text: Any) -> str:
    words = " ".join(str(text or "").split())
    if not words:
        return ""
    return "“" + (words if len(words) <= WORDS_MAX else words[: WORDS_MAX - 1].rstrip() + "…") + "”"


def _to_whom(action: Dict[str, Any]) -> str:
    """Who a text goes to, as it would be said: "you" for the person speaking, else the name given."""
    import chief_text_me
    if action.get("_to_me") or chief_text_me.asked(action):
        return "you"
    name = str(action.get("contact_name") or action.get("name") or "").strip()
    if name:
        return name
    number = "".join(ch for ch in str(action.get("to") or action.get("phone") or "") if ch.isdigit())
    return f"the number ending {number[-4:]}" if len(number) >= 4 else "that contact"


def _when(biz: Any, action: Dict[str, Any]) -> str:
    """When a scheduled action is set to run, in words; '' when the action carries no time that parses (the
    schedule itself then refuses it)."""
    raw = str(action.get("run_at") or "").strip()
    at: Optional[datetime] = None
    if raw:
        try:
            import chief_strategy_actions
            at = chief_strategy_actions.run_at_moment(biz, raw)     # a plain time is on the business's clock
        except (ValueError, LookupError):
            return ""
    elif action.get("in_minutes") is not None:
        try:
            at = datetime.now(timezone.utc) + timedelta(minutes=max(1, int(action["in_minutes"])))
        except (TypeError, ValueError):
            return ""
    if at is None:
        return ""
    import chief_strategy_actions
    return chief_strategy_actions.when_words(biz, at)


def _serving_person(raw: Any) -> str:
    said = " ".join(str(raw or "").split())
    import chief_text_me
    return "you" if said.lower() in chief_text_me.ME else said[:80]


def _serving_day(action: Dict[str, Any]) -> str:
    """The service a serving ask is for, as it would be said: "Sunday, December 6 at 9:00am", or "this coming
    Sunday" when no day was given (the ask's own default)."""
    raw, at = str(action.get("day") or "").strip(), " ".join(str(action.get("time") or "").split())
    day = "this coming Sunday"
    if raw:
        try:
            d = datetime.fromisoformat(raw[:10])
            day = f"{d.strftime('%A')}, {d.strftime('%B')} {d.day}"
        except ValueError:
            day = raw[:40]
    return day + (f" at {at[:20]}" if at else "")


def says(biz: Any, action: Optional[Dict[str, Any]]) -> str:
    """The plain words of what this held action will do, to follow "Before I "; '' when this verb has none
    here. Reads the business's clock; call off the loop."""
    try:
        a = action if isinstance(action, dict) else {}
        kind = str(a.get("type") or "")
        if kind == "send_sms":
            words = _quote(a.get("message"))
            return f"text {_to_whom(a)}" + (f" {words}" if words else "")
        if kind in ("add_to_serving_team", "ask_to_serve"):
            who, place = _serving_person(a.get("person")), " ".join(str(a.get("place") or a.get("team") or "").split())
            if not who or not place:
                return ""
            if kind == "add_to_serving_team":
                learning = str(a.get("level") or "").strip().lower() == "learning"
                return f"add {who} to {place}" + (", as still learning it" if learning else "")
            # The person speaking (Kevin, 2026-12-03): put straight on when they schedule that team, else their
            # team's leader is asked. Call 10 heard "ask you to serve on Usher", then an ask texted to himself.
            import chief_serving_spots as css
            mine = css.for_me(biz, a)
            if mine and mine["mode"] == "put":
                return (f"put you on {mine['place']}, {_serving_day(a)}" if mine["on_team"] else
                        f"add you to {mine['place']} on the {mine['team']} team and put you on it, {_serving_day(a)}")
            if mine:
                whom = (f"{mine['leaders'][0]}, who leads {mine['team']}," if len(mine["leaders"]) == 1 else
                        f"{mine['team']}'s leaders" if mine["leaders"] else f"whoever schedules {mine['team']}")
                return f"ask {whom} to put you on {mine['place']}, {_serving_day(a)}"
            return f"ask {who} to serve on {place}, {_serving_day(a)}"
        if kind == "schedule_action":
            inner = a.get("action") if isinstance(a.get("action"), dict) else {}
            when = _when(biz, a)
            if not when:
                return ""
            again = str(a.get("recurrence") or "").strip().lower()
            every = f", repeating {again}" if again in ("daily", "weekdays", "weekly") else ""
            itype = str(inner.get("type") or "")
            if itype == "notify_practitioner":
                words = _quote(inner.get("title") or inner.get("message"))
                return f"schedule a reminder to your phone and the app for {when}{every}" + (f" ({words})" if words else "")
            if itype == "send_sms":
                words = _quote(inner.get("message"))
                return f"schedule a text to {_to_whom(inner)} for {when}{every}" + (f" ({words})" if words else "")
            label = _quote(a.get("label"))
            return f"schedule {label} for {when}{every}" if label else ""
    except Exception as e:  # noqa: BLE001 — no plain words: the hold reads as it did before
        print(f"[chief_hold_words] no plain words for a hold: {type(e).__name__}", flush=True)
    return ""


def question(action: Optional[Dict[str, Any]]) -> str:
    """The yes-or-no question a spoken read-back ends on (Kevin, 2026-12-01: "Want me to send it?", "Should
    I add you?"). Asked of one held action; several held together are asked once (`question_for_all`)."""
    try:
        a = action if isinstance(action, dict) else {}
        kind = str(a.get("type") or "")
        if kind in ("send_sms", "send_email", "send_invoice", "send_message"):
            return "Want me to send it?"
        if kind == "add_to_serving_team":
            who = _serving_person(a.get("person"))
            return f"Should I add {'you' if who == 'you' else 'them'}?"
        if kind == "ask_to_serve":
            import chief_serving_spots as css
            mine = css.seen_for_me(a)
            if mine:
                return "Should I put you on?" if mine["mode"] == "put" else "Should I ask them?"
            who = _serving_person(a.get("person"))
            return f"Should I ask {'you' if who == 'you' else 'them'}?"
        if kind == "schedule_action":
            return "Want me to set it?"
    except Exception:  # noqa: BLE001
        pass
    return "Should I go ahead?"


def question_for_all(count: int) -> str:
    """One question for several things read back together: one yes covers them all (#2205)."""
    return "Should I do both?" if count == 2 else "Should I do all of them?"


def waiting_block(user_id: Any, business_id: Any) -> str:
    """For the model, on a turn whose whole message is a go-ahead: what was read back and is waiting. ''
    when nothing waits."""
    try:
        import chief_holds
        # Only what the last reply read back, and only while a bare go-ahead can still mean it: an older
        # hold he walked away from is never put in front of the model as "they have just said yes to that".
        held = chief_holds.waiting(str(user_id or ""), str(business_id or ""), last_read_back=True)
    except Exception:  # noqa: BLE001
        held = []
    if not held:
        return ""
    lines = []
    for h in held[-5:]:
        action = {k: v for k, v in (h.get("action") or {}).items() if not str(k).startswith("_")}
        action.setdefault("type", h.get("type"))
        lines.append("  [ACTION:" + json.dumps(action, ensure_ascii=False, default=str) + "]")
    return ("\n\nHELD AND WAITING FOR THIS GO-AHEAD (you read this back a moment ago; nothing has run yet):\n"
            + "\n".join(lines)
            + "\nThey have just said yes to exactly that. Emit that same action again, unchanged: the same time, "
              "the same words, the same person. Do not improve it or pick a new time. What runs is what was read "
              "back, whatever you write, so speak of it as it stands above, and say every time on the church's "
              "own clock.\n"
              + NEXT_STEP + "\n")


# KEVIN'S NINTH TEST CALL (2026-12-02). The reminder text was read back ("Want me to set it?"); he asked the date
# first. Chief answered and then asked about the text in its own words ("Want me to … set the 8 AM text?"). His
# "Yes." was a yes to Chief's own words, not to a read-back, so by the call's rule (chief_spoken_yes: only the turn
# right after a read-back) nothing ran, the same read-back came round again, and the text was never set.
# A no, or leaving it, is never read back again.
_NO = re.compile(r"\b(?:no|nope|nah|don['’]?t|do not|never ?mind|cancel|stop|leave it|forget (?:it|that|about it)|"
                 r"not now|hold off|skip (?:it|that)|wait)\b", re.I)


def still_waiting(user_id: Any, business_id: Any, words: Any, now: Optional[float] = None) -> List[Dict[str, Any]]:
    """On a call, on the turn right after a read-back when this turn is not its yes: the read-back's spoken holds
    that wait, to be read back once more at the end of this turn's answer. [] when nothing waits, when they were
    already read back a second time, or when what he said is a no."""
    try:
        if _NO.search(str(words or "")):
            return []
        import chief_holds
        uid, bid = str(user_id or ""), str(business_id or "")
        if not chief_holds.next_after_read_back(uid, bid, now):
            return []
        return chief_holds.to_read_again(uid, bid, now)
    except Exception:  # noqa: BLE001 — nothing read back again; the hold waits as before
        return []


def still_waiting_block(held: List[Dict[str, Any]]) -> str:
    """For the model, on that turn: what still waits, and to leave the asking to the server. '' when none."""
    if not held:
        return ""
    lines = []
    for h in held[-5:]:
        action = {k: v for k, v in (h.get("action") or {}).items() if not str(k).startswith("_")}
        action.setdefault("type", h.get("type"))
        lines.append("  [ACTION:" + json.dumps(action, ensure_ascii=False, default=str) + "]")
    return ("\n\nSTILL WAITING FOR THEIR YES (you read this back on your last reply; they asked something else "
            "first; nothing has run):\n" + "\n".join(lines)
            + "\nAnswer what they asked now. Don't write that action again and don't ask about it in your own "
              "words: right after your answer it is read back to them once more, word for word, with its own "
              "yes-or-no question. If what they said changes it (another time, other words, another person), "
              "write the changed action instead; it will be read back for their yes.\n")
