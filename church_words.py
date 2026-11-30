"""church_words.py — at a church, Chief says members and guests, never clients.

Kevin, 2026-11-30 (through KAI): "Chief keeps calling church MEMBERS 'clients'. 'Clients' must only be used
for practitioner or business accounts, never for a church."

What the records showed (read-only, the 60 days to 2026-11-30): of 354 saved replies at 5 churches, the
model's own words said "client" for a church's people in none. The rule it reads (chief_prompt, since #1831)
works. The word reached a church from what does NOT read that rule:

  * lines the server writes: "FAQ added ... live on the website FAQ and in my answers to clients." (6 times
    at one church on 11-07; that line has since been reworded), "New client form", "Client forms — none
    yet", and the step line "List client forms" (a verb with no phrase of its own is shown by its name);
  * the first line on a call and the quick answer lane, which are told only "a small-business owner's app"
    and never that this is a church (their words are not saved, so they can't be counted);
  * what a lookup returns to the model ("Client: ...").

So one place holds the church's words, and each of those reads it:

  RULE          one sentence for every writer. It rides conversation_style, which the main prompt, the call's
                first line and the quick lane all carry.
  say(text)     a server-written line in a church's words: client → member, customer → member, from the
                app's own church dictionary (vertical_terminology, the mirror of the screens' useTerm).
                Never inside quotation marks (someone's own words), a link, an email address or an id.
  slips(reply)  the times a reply calls a church's people clients or customers: the eval's check and the
                turn's log line.

No switch: CHURCH_WORDS=off turns say() and the rule off (rollback), and a business that is not a church is
never touched.
"""
from __future__ import annotations

import contextvars
import os
import re
from typing import Any, Dict, Iterable, List, Optional

# Whether the turn in flight is a church's, for the lines written where the business is not at hand
# (a step line is named before its action runs). Set by the chat turn; False anywhere else.
TURN: contextvars.ContextVar[bool] = contextvars.ContextVar("church_words.turn", default=False)

RULE = ("THE CHURCH'S WORDS: this is a church. Its people are members, and newcomers are guests; say people, "
        "families, volunteers or givers where that fits. Never call them clients or customers, even where a "
        "screen, a lookup or these instructions say client or customer.")

_KEYS = ("client", "clients", "customer", "customers")
_WORD = re.compile(r"\b(clients?|customers?)\b", re.I)
# Someone's own words, kept as they are: a quoted FAQ question, a note, a subject line.
_QUOTED = re.compile(r"(“[^”]*”|\"[^\"\n]*\"|«[^»]*»)")
# A link, an email address, a path or an id is never reworded: the word in it is not a word said.
_NOT_PROSE = re.compile(r"://|@|/|\\|_|=|^www\.", re.I)
# Reads that return someone else's writing (mail, texts, notes, the web): only their label is ours.
_OTHERS_WRITING = re.compile(r"mail|inbox|sms|text|message|thread|research|web|memor|recall|note|learn", re.I)
# "members and guests, not clients": Chief saying the rule is not Chief breaking it.
_SAYING_THE_RULE = re.compile(
    r"\b(?:not|never|instead of|rather than|aren't|are not|isn't|is not|don't (?:say|call (?:them|you))|"
    r"no longer|n't call (?:them|you))(?:\s+\w+){0,2}\s+$", re.I)


def on() -> bool:
    return (os.environ.get("CHURCH_WORDS") or "on").strip().lower() != "off"


def is_church(business: Any) -> bool:
    """A church, by the app's own rule (its type resolves to the ministry vertical). False when that can't
    be told: nobody else's words change."""
    if not isinstance(business, dict):
        return False
    try:
        import vertical_registry
        return vertical_registry.resolve(business.get("type") or "") == "ministry"
    except Exception:  # noqa: BLE001 — can't tell: not a church
        return False


def _terms() -> Dict[str, str]:
    """client → member ..., read from the church dictionary the screens use, so the two can't drift."""
    try:
        import vertical_terminology
        got = {k: (vertical_terminology.get_term("ministry", k) or "").strip().lower() for k in _KEYS}
    except Exception:  # noqa: BLE001
        got = {}
    plain = {"client": "member", "clients": "members", "customer": "member", "customers": "members"}
    return {k: (got.get(k) if got.get(k) and not _WORD.fullmatch(got.get(k) or "") else plain[k]) for k in _KEYS}


def _cased(word: str, new: str) -> str:
    if word.isupper() and len(word) > 1:
        return new.upper()
    return new[:1].upper() + new[1:] if word[:1].isupper() else new


def say(text: Any) -> Any:
    """A server-written line in a church's words. Anything that is not a string comes back as it was."""
    if not isinstance(text, str) or not text or not _WORD.search(text):
        return text
    terms = _terms()

    def prose(part: str) -> str:
        out = []
        for token in re.split(r"(\s+)", part):
            if token and not token.isspace() and not _NOT_PROSE.search(token):
                token = _WORD.sub(lambda m: _cased(m.group(1), terms[m.group(1).lower()]), token)
            out.append(token)
        return "".join(out)

    return "".join(piece if i % 2 else prose(piece) for i, piece in enumerate(_QUOTED.split(text)))


def say_if_church(text: Any, business: Optional[Dict[str, Any]] = None) -> Any:
    """say() when this is a church (the business given, else the turn in flight) and the switch is on."""
    if not on():
        return text
    church = is_church(business) if business is not None else TURN.get()
    return say(text) if church else text


def say_results(business: Any, results: Iterable[Any], verb: Optional[str] = None) -> None:
    """Each action's `label` and `result`, in a church's words, in place. Safe to run twice. A read of
    someone else's writing (mail, texts, notes) keeps its result word for word: only its label is ours.
    `verb` names the action when the result does not carry its own type (a lookup mid-turn). Never raises."""
    try:
        if not on() or not is_church(business):
            return
        for r in results or ():
            if not isinstance(r, dict):
                continue
            if isinstance(r.get("label"), str):
                r["label"] = say(r["label"])
            if isinstance(r.get("result"), str) and not _OTHERS_WRITING.search(str(verb or r.get("type") or "")):
                r["result"] = say(r["result"])
    except Exception:  # noqa: BLE001 — a word never costs the action
        return


def slips(reply: Any, heard: Any = "") -> List[str]:
    """The words of a reply that call a church's people clients or customers. None when the person used
    the word themselves this turn (Chief may answer in their terms), and never the word inside quotation
    marks or right after "not" / "never" / "instead of" ("members and guests, not clients")."""
    if not isinstance(reply, str) or not reply:
        return []
    said_by_them = {w.lower().rstrip("s") for w in _WORD.findall(heard if isinstance(heard, str) else "")}
    out: List[str] = []
    for i, piece in enumerate(_QUOTED.split(reply)):
        if i % 2:
            continue
        for m in _WORD.finditer(piece):
            if m.group(1).lower().rstrip("s") in said_by_them:
                continue
            if _SAYING_THE_RULE.search(piece[:m.start()]):
                continue
            out.append(m.group(1))
    return out
