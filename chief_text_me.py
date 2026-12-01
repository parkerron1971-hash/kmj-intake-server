"""chief_text_me.py: "text me" reaches the person Chief is talking with.

Kevin's seventh test call, 2026-11-30: "Text me a reminder that the staff
meeting is Tuesday at 10." Chief had no way to say "this person". It knew
names and it could text a contact, but it had no number for whoever was
speaking, so once it stopped believing texting was off it asked the pastor
to read out his own mobile number.

    send_sms with "to":"me" ... the text goes to the mobile number on the
                               signed-in person's own record at the church.

WHOSE RECORD. The one the church already holds for that login
(church_over.Church.login_person: the seat's tied record, else the one
person its sign-in email names; the owner's is the church's own pick first).
It is the rule assignments, the leaders schedule and the job descriptions
use. Chief never sees the number and is never asked to type one.

WHAT IT REFUSES, in words the person can act on:
  * nobody is signed in (an unattended run): "me" is nobody.
  * not a church: there is no record of the login to read.
  * the church can't tell which of its people this login is.
  * that record has no mobile number (said by send_sms, which reads it).

A SCHEDULED "text me" is settled when it is scheduled, into that person's
record, because the run that sends it later has nobody signed in.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

ME = frozenset({"me", "myself", "self", "my phone", "my cell", "my mobile", "my number", "my own phone"})
NOBODY = "there is nobody signed in on this run, so \"me\" is nobody. Name the person to text."
NOT_A_CHURCH = "I don't have a mobile number on record for you here. Give me the number to text."
UNREAD = "I couldn't read your own record just now, so nothing was sent. Try again in a moment."
NOT_KNOWN = ("I can't tell which of the church's people you are, so I have no mobile number for you. "
             "Give me the number to text, or tie your login to your record in People.")
NO_NUMBER = ("Your own record has no mobile number yet, so I can't text you. Add one to your record in People, "
             "or give me the number to text.")
_WHO_KEYS = ("to", "phone", "contact_name", "name")


def asked(action: Optional[Dict[str, Any]]) -> bool:
    """Whether this text is addressed to the person speaking: no record named, and "me" where a number or a
    name would go."""
    if not isinstance(action, dict) or str(action.get("contact_id") or "").strip():
        return False
    said = [str(action.get(k) or "").strip().lower() for k in _WHO_KEYS]
    said = [s for s in said if s]
    return bool(said) and all(s in ME for s in said)


def own_record(biz: Optional[Dict[str, Any]], user_id: Any) -> Tuple[Optional[str], str]:
    """(the signed-in person's own record at this church, '') or (None, why not). Reads; call off the loop."""
    uid = str(user_id or "").strip()
    if not uid:
        return None, NOBODY
    try:
        import church_follow_up as cfu
        if not isinstance(biz, dict) or not biz.get("id") or not cfu.is_church(biz):
            return None, NOT_A_CHURCH
        import church_over
        cid = church_over.Church(biz).login_person.get(uid)
    except Exception as e:  # noqa: BLE001 — a failed read is said, never guessed past
        print(f"[chief_text_me] the login's own record wasn't read: {type(e).__name__}", flush=True)
        return None, UNREAD
    return (str(cid), "") if cid else (None, NOT_KNOWN)


def to_record(action: Dict[str, Any], contact_id: str) -> Dict[str, Any]:
    """The same text, addressed to that record and to nothing else."""
    out = {k: v for k, v in action.items() if k not in _WHO_KEYS}
    out["contact_id"] = contact_id
    out["_to_me"] = True
    return out
