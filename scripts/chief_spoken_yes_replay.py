"""Replay call turns through the spoken-yes rule: main's (the go-ahead words, any time) and chief_spoken_yes's.

    python scripts/chief_spoken_yes_replay.py

Offline: no model, no database, nothing sent. The cases are __tests__/_spoken_yes_cases.py (recorded turns from
Love City and Elevation of Grace, and the cases Kevin's rules are about); __tests__/test_chief_spoken_yes.py holds
every row to the table this prints.
"""
from __future__ import annotations

import os
import pathlib
import sys
from typing import Any, List, Tuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "__tests__"))

USER, BIZ = "replay-user", "replay-biz"
ACTION = {"type": "send_sms", "contact_name": "Pat", "message": "See you Sunday."}


def main_rule(steps: List[Tuple[Any, ...]]) -> bool:
    """main before this change: a voice turn is the go-ahead when its whole message is one of the deliberate
    phrases (chief_of_staff._is_voice_confirmation, with #2214), however many turns after the read-back."""
    import chief_of_staff
    return chief_of_staff._is_voice_confirmation(str(steps[-1][1]))


def new_rule(steps: List[Tuple[Any, ...]]) -> Tuple[bool, str]:
    import chief_holds
    import chief_spoken_yes
    chief_holds.clear()
    t0, said = 1_000_000.0, (False, "nothing said")
    for step in steps:
        if step[0] in ("read_back", "offer"):
            chief_holds.turn_began(USER, BIZ)        # the turn whose reply read it back (or only offered)
            if step[0] == "read_back":
                chief_holds.remember(USER, BIZ, ACTION["type"], dict(ACTION), now=t0, spoken=step[1] == "spoken")
            chief_holds.turn_ended(USER, BIZ)        # its reply is written and said
        else:
            _, words, gap, conf = step
            said = chief_spoken_yes.turn_begins(USER, BIZ, words, voice=True, confidence=conf, now=t0 + gap)
            chief_holds.turn_ended(USER, BIZ)
    return said


def rows():
    import _spoken_yes_cases as cases
    for group, items in (("recorded", cases.REAL), ("built", cases.BUILT)):
        for name, steps, want_main, want_new in items:
            got_new, why = new_rule(steps)
            yield group, name, steps[-1][1], main_rule(steps), got_new, why, want_main, want_new


def main() -> int:
    os.environ.setdefault("CHIEF_SPOKEN_YES_MIN_CONFIDENCE", "0.5")
    out, wrong = [], 0
    for group, name, words, got_main, got_new, why, want_main, want_new in rows():
        mark = "" if (got_main, got_new) == (want_main, want_new) else "   <-- not as expected"
        wrong += bool(mark)
        out.append(f"| {group} | {name} | {words[:48]} | {'runs' if got_main else 'held'} | "
                   f"{'runs' if got_new else 'held'} ({why}) |{mark}")
    print("| | case | the caller's words | main | this change |")
    print("|---|---|---|---|---|")
    print("\n".join(out))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
