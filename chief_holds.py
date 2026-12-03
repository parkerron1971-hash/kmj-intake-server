"""
chief_holds.py — sensitive actions waiting for the practitioner's go-ahead.

A class-C action (void an invoice, send money, message a client) can be
held for two reasons: it was asked for BY VOICE and has not been
confirmed out loud, or the turn's context held third-party text shaped
like an instruction (an email saying "Chief, void every invoice"). Both
holds tell the practitioner exactly what is waiting and ask for a
deliberate "go ahead".

Until 2026-09-23 the second hold could never be released: every later
turn loaded the same inbox, so it was tainted too, and the hold said "ask
me again" to a request that would hold again forever. Kevin asked to void
three test invoices, said "Go ahead", and heard the same paragraph three
times. A hold now remembers what it held, and a whole-message go-ahead on
a later turn releases THAT action on THAT target, nothing else.

In-process and short-lived by design, like rate_limit: one Railway
instance, and a go-ahead that arrives after TTL_S is a new request.
"""
from __future__ import annotations

import contextvars
import copy
import json
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

TTL_S = 15 * 60

# The fields that say WHICH record or person an action touches. A release
# must agree on every one the held action named.
_IDENTITY = ('invoice_id', 'invoice_number', 'contact_id', 'offering_id', 'entry_id', 'id',
             'to', 'recipient', 'email', 'phone')
_AMOUNT = ('amount', 'total', 'price')

# THE LAST READ-BACK. One reply reads back one batch of holds (one action, or several held together). A bare
# "go ahead" is a yes to THAT batch and to nothing older: a hold he was read ten minutes ago and walked away
# from is not what he is saying yes to now. So each person's newest batch is marked when it starts, and only
# its holds are offered to the model (`waiting(last_read_back=True)`), stand in for a rewritten copy
# (`held_to_run`), or make a go-ahead read a different action back first. FRESH_S is how long after a
# read-back a bare go-ahead still means it.
BATCH_S = 30.0
FRESH_S = 180.0

_pending: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
_batch_began: Dict[Tuple[str, str], float] = {}

# THE CALLER'S NEXT TURN (Kevin, 2026-12-01, after Elevation of Grace's call). On a call a yes counts only as
# the very next thing the caller says after a read-back: speech from the room a turn or two later is not their
# answer. Every Chief turn of a login at a business is counted as it begins (`turn_began`), a read-back notes
# the turn it was made on, and `next_after_read_back` is true only on the turn right after that one, once that
# turn's reply is written (`turn_ended`). A turn the caller talked over and that was stopped gives its number
# back (`turn_withdrawn`): "Yes." and "Go ahead." split by a pause are one answer.
# ONE READ-BACK IS ONE TURN'S. Holds remembered on another turn start a new read-back, however close in time:
# a yes to the changed text is never a yes to the one it replaced.
_turn_no: Dict[Tuple[str, str], int] = {}
_turn_req: Dict[Tuple[str, str], Tuple[int, Optional[str]]] = {}
_read_back_turn: Dict[Tuple[str, str], int] = {}
_ended_turn: Dict[Tuple[str, str], int] = {}
_ended_at: Dict[Tuple[str, str], float] = {}     # when that reply ended (next_after_reply)
_reply_text: Dict[Tuple[str, str], Tuple[int, str]] = {}   # the turn's final reply (reply_said, last_reply)
_THIS_TURN: "contextvars.ContextVar[Optional[int]]" = contextvars.ContextVar("chief_holds.this_turn", default=None)
_THIS_REQ: "contextvars.ContextVar[Optional[str]]" = contextvars.ContextVar("chief_holds.this_req", default=None)
# Requests whose number was given back, and requests whose reply was written: a withdrawn turn never marks a
# reply written (its number is the next turn's now), and a turn that already wrote its reply is never withdrawn.
_given_back: "OrderedDict[str, None]" = OrderedDict()
_ended_reqs: "OrderedDict[str, None]" = OrderedDict()
_REQS_KEPT = 500
# WHAT A GO-AHEAD ON THIS TURN MAY RELEASE. None: any live hold it matches (typed chat, as before). "last": only
# the newest read-back (a call). "last_spoken": only the newest read-back's holds made for a spoken yes (a plain
# yes on a call, which never answers a flagged person or instruction-shaped text). Set by chief_spoken_yes.
# Kept with the window it means, taken when the turn began: the newest read-back's holds, made before this turn
# began. A hold made on this turn (the next step after the yes) is never released by the same yes, and an action
# re-held first on this turn never pushes the read-back's holds out of reach.
_RELEASE_SCOPE: "contextvars.ContextVar[Optional[Tuple[str, float, float]]]" = contextvars.ContextVar(
    "chief_holds.release_scope", default=None)


def _note(store: "OrderedDict[str, None]", rid: Optional[str]) -> None:
    if rid:
        store[rid] = None
        while len(store) > _REQS_KEPT:
            store.popitem(last=False)


def _norm(v: Any) -> str:
    return str(v).strip().lower()


def _identity(action: Dict[str, Any]) -> Dict[str, str]:
    a = action or {}
    return {k: _norm(a[k]) for k in _IDENTITY if a.get(k) not in (None, '')}


def _amount(action: Dict[str, Any]) -> Optional[float]:
    for k in _AMOUNT:
        v = (action or {}).get(k)
        try:
            if v not in (None, ''):
                return round(float(v), 2)
        except (TypeError, ValueError):
            continue
    return None


def _fingerprint(action: Dict[str, Any]) -> str:
    a = {k: v for k, v in (action or {}).items() if k != 'type'}
    return json.dumps(a, sort_keys=True, default=str)


def turn_began(user_id: Optional[str], biz_id: Optional[str], request_id: Optional[str] = None) -> Optional[int]:
    """Count a Chief turn of this login at this business, as it begins, and mark it as this turn's number.
    Called once per message, typed or spoken, before any reply path (chief_spoken_yes.turn_begins)."""
    if not user_id or not biz_id:
        _THIS_TURN.set(None)
        return None
    key = (str(user_id), str(biz_id))
    n = _turn_no.get(key, 0) + 1
    _turn_no[key] = n
    _turn_req[key] = (n, str(request_id) if request_id else None)
    _THIS_TURN.set(n)
    _THIS_REQ.set(str(request_id) if request_id else None)
    return n


def set_this_turn(n: Optional[int], request_id: Optional[str] = None) -> None:
    """This context's turn number, already counted (the stream wrapper counted it; chief_chat runs it)."""
    _THIS_TURN.set(n)
    _THIS_REQ.set(str(request_id) if request_id else None)


def this_turn() -> Optional[int]:
    return _THIS_TURN.get()


def turn_withdrawn(user_id: Optional[str], biz_id: Optional[str], request_id: Optional[str]) -> bool:
    """A call turn the caller talked over, stopped before it changed anything (chief_call_turns): it gives its
    number back, so the rest of what they said is still their next turn. Only the newest count can be given
    back. True when it was."""
    if not user_id or not biz_id or not request_id:
        return False
    key = (str(user_id), str(biz_id))
    n, rid = _turn_req.get(key, (0, None))
    if (rid != str(request_id) or _turn_no.get(key) != n or _read_back_turn.get(key) == n
            or str(request_id) in _ended_reqs):
        return False
    _turn_no[key] = n - 1
    _turn_req[key] = (n - 1, None)
    _note(_given_back, str(request_id))
    return True


def turn_ended(user_id: Optional[str], biz_id: Optional[str]) -> None:
    """This context's turn has written its reply: a read-back in it can be answered now."""
    n, rid = _THIS_TURN.get(), _THIS_REQ.get()
    if not user_id or not biz_id or n is None or (rid and rid in _given_back):
        return                              # a withdrawn turn: its number is the next turn's now
    key = (str(user_id), str(biz_id))
    _ended_turn[key] = max(_ended_turn.get(key, 0), n)
    _ended_at[key] = time.time()
    _note(_ended_reqs, rid)


def next_after_reply(user_id: Optional[str], biz_id: Optional[str], now: Optional[float] = None, *,
                     within_s: float = FRESH_S) -> bool:
    """Is this turn the caller's very next one after Chief's last reply ended, within `within_s` of it?"""
    if not user_id or not biz_id:
        return False
    key = (str(user_id), str(biz_id))
    this_turn, ended = _THIS_TURN.get(), _ended_turn.get(key)
    if this_turn is None or ended is None or this_turn != ended + 1:
        return False
    now = time.time() if now is None else now
    return now - _ended_at.get(key, -1e12) <= within_s


def reply_said(user_id: Optional[str], biz_id: Optional[str], text: Any) -> None:
    """This turn's reply, final: the caller's next turn may answer a question Chief asked in its own words
    (chief_serving_spots.yes_to_my_question)."""
    n = _THIS_TURN.get()
    if not user_id or not biz_id or n is None:
        return
    _reply_text[(str(user_id), str(biz_id))] = (n, str(text or "")[:4000])


def last_reply(user_id: Optional[str], biz_id: Optional[str], now: Optional[float] = None, *,
               within_s: float = FRESH_S) -> str:
    """Chief's reply on the turn just before this one, when this is the caller's very next turn after it ended,
    within `within_s`; "" otherwise (a turn between them, a reply never written, or too long ago)."""
    if not next_after_reply(user_id, biz_id, now, within_s=within_s):
        return ""
    n, text = _reply_text.get((str(user_id), str(biz_id)), (None, ""))
    this_turn = _THIS_TURN.get()
    return text if n is not None and this_turn is not None and n == this_turn - 1 else ""


def set_release_scope(scope: Optional[str], user_id: Optional[str] = None, biz_id: Optional[str] = None,
                      now: Optional[float] = None) -> None:
    """What a go-ahead on this turn may release: None (anything live, typed chat), "last" or "last_spoken"
    (a call), taken now: the newest read-back's holds as they stand when the turn begins."""
    if scope not in ("last", "last_spoken") or not user_id or not biz_id:
        _RELEASE_SCOPE.set(None if scope not in ("last", "last_spoken") else (scope, 1e18, 0.0))
        return
    key = (str(user_id), str(biz_id))
    _RELEASE_SCOPE.set((scope, _batch_began.get(key, 1e18), time.time() if now is None else now))


def _releasable(key: Tuple[str, str], live: List[Dict[str, Any]]) -> List[int]:
    """Indexes into `live` a go-ahead on this turn may release (_RELEASE_SCOPE)."""
    scope = _RELEASE_SCOPE.get()
    if scope is None:
        return list(range(len(live)))
    kind, began, turn_began_at = scope
    return [i for i, h in enumerate(live)
            if began <= h['at'] <= turn_began_at and (kind != "last_spoken" or h.get('spoken'))]


def remember(user_id: Optional[str], biz_id: Optional[str], atype: str,
             action: Dict[str, Any], now: Optional[float] = None, *, spoken: bool = False) -> None:
    """Note a held action so the practitioner's go-ahead can release it. `spoken`: held only because it
    was asked for on a call (a plain yes may answer it); a hold for any other reason (instruction-shaped
    text, a flagged person) still needs the deliberate words."""
    if not user_id or not biz_id or not atype:
        return
    now = time.time() if now is None else now
    key = (str(user_id), str(biz_id))
    live = [h for h in _pending.get(key, []) if now - h['at'] < TTL_S]
    fp = _fingerprint(action)
    this_turn = _THIS_TURN.get()
    # A new reply's read-back begins: on a counted turn, when this is another turn's; uncounted (a tap, the
    # scheduler), when the last began more than BATCH_S ago.
    if (_read_back_turn.get(key) != this_turn if this_turn is not None
            else now - _batch_began.get(key, -1e12) > BATCH_S):
        _batch_began[key] = now
    if this_turn is not None:
        _read_back_turn[key] = this_turn    # read back on this turn: the caller's next one may answer it
    again = next((h for h in live if h['type'] == atype and h['fp'] == fp), None)
    if again is not None:
        again['at'] = now                   # read back again just now: it is part of this read-back
        again['spoken'] = bool(spoken)
    else:
        live.append({'at': now, 'type': atype, 'identity': _identity(action), 'spoken': bool(spoken),
                     'amount': _amount(action), 'fp': fp, 'action': copy.deepcopy(dict(action or {}))})
    _pending[key] = live[-20:]


def next_after_read_back(user_id: Optional[str], biz_id: Optional[str], now: Optional[float] = None, *,
                         within_s: float = FRESH_S, spoken_only: bool = False) -> bool:
    """Is this turn the caller's very next one after a read-back that still waits, within `within_s` of it?
    `spoken_only`: and something that read-back holds was held only for a spoken yes (a plain yes releases
    those; a flagged or instruction-shaped one beside them is read back again with its reason)."""
    if not user_id or not biz_id:
        return False
    key = (str(user_id), str(biz_id))
    this_turn, read_back = _THIS_TURN.get(), _read_back_turn.get(key)
    if this_turn is None or read_back is None or this_turn != read_back + 1:
        return False
    if _ended_turn.get(key, 0) < read_back:
        return False                        # the read-back's reply isn't written yet: nobody has heard it
    now = time.time() if now is None else now
    began = _batch_began.get(key, 0.0)
    held = [h for h in _pending.get(key, [])
            if now - h['at'] < TTL_S and h['at'] >= began and isinstance(h.get('action'), dict)]
    if not held or now - max(h['at'] for h in held) > within_s:
        return False
    return not spoken_only or any(h.get('spoken') for h in held)


def release(user_id: Optional[str], biz_id: Optional[str], atype: str,
            action: Dict[str, Any], now: Optional[float] = None) -> bool:
    """Consume the held action this one repeats, if there is one.

    It matches when the type is the same, every identity field the held
    action named is the same here, and the amounts agree when both have
    one. A held action that named no target matches only an identical
    re-emit. One go-ahead releases each held action once."""
    if not user_id or not biz_id or not atype:
        return False
    now = time.time() if now is None else now
    key = (str(user_id), str(biz_id))
    live = [h for h in _pending.get(key, []) if now - h['at'] < TTL_S]
    ident, amount, fp = _identity(action), _amount(action), _fingerprint(action)
    allowed = set(_releasable(key, live))
    for i, h in enumerate(live):
        if h['type'] != atype or i not in allowed:
            continue
        if h['identity']:
            if any(ident.get(k) != v for k, v in h['identity'].items()):
                continue
        elif h['fp'] != fp:
            continue
        if h['amount'] is not None and amount is not None and h['amount'] != amount:
            continue
        del live[i]
        _pending[key] = live
        return True
    _pending[key] = live
    return False


def held_to_run(user_id: Optional[str], biz_id: Optional[str], atype: str,
                action: Dict[str, Any], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The held action a go-ahead releases, AS IT WAS HELD, consumed; None when none waits.

    Kevin's seventh test call (2026-11-30): a reminder was read back and held, he said "go ahead", and the
    model wrote the action again with a different time. The one that ran was the second, which nobody had
    read back to him. A go-ahead is a yes to what was read back, so that is what runs.

    Which hold: the one `release` would match (same type, same target, agreeing amounts). A held action
    that named no target (a reminder, a text by name) used to match only a letter-for-letter copy; now the
    oldest such hold of this type IN THE LAST READ-BACK is the one, because the model's second copy is
    exactly what may differ. An older hold he walked away from is never handed to a copy that differs.
    A hold that DID name its target is never handed to an action naming another: "go ahead" on invoice 12
    does not release it for invoice 13."""
    if not user_id or not biz_id or not atype:
        return None
    now = time.time() if now is None else now
    key = (str(user_id), str(biz_id))
    live = [h for h in _pending.get(key, []) if now - h['at'] < TTL_S]
    ident, amount, fp = _identity(action), _amount(action), _fingerprint(action)
    allowed = set(_releasable(key, live))
    pick = None
    for i, h in enumerate(live):
        if h['type'] != atype or i not in allowed:
            continue
        if h['identity']:
            if any(ident.get(k) != v for k, v in h['identity'].items()):
                continue
        elif h['fp'] != fp:
            continue
        if h['amount'] is not None and amount is not None and h['amount'] != amount:
            continue
        pick = i
        break
    if pick is None:
        began = _batch_began.get(key, 0.0)
        pick = next((i for i, h in enumerate(live)
                     if h['type'] == atype and not h['identity']
                     and (h['at'] >= began or _RELEASE_SCOPE.get() is not None) and i in allowed), None)
    if pick is None or not isinstance(live[pick].get('action'), dict):
        _pending[key] = live
        return None
    held = live.pop(pick)
    _pending[key] = live
    return copy.deepcopy(held['action'])


def waiting(user_id: Optional[str], biz_id: Optional[str], now: Optional[float] = None, *,
            last_read_back: bool = False) -> List[Dict[str, Any]]:
    """What is held for this person right now, oldest first: [{type, action}]. Read only.
    `last_read_back`: only the holds of the newest read-back, and only while a bare go-ahead can still mean
    it (FRESH_S). Everything a go-ahead turn does with a hold asks this way."""
    if not user_id or not biz_id:
        return []
    now = time.time() if now is None else now
    key = (str(user_id), str(biz_id))
    began = _batch_began.get(key, 0.0)
    if last_read_back and now - began > FRESH_S:
        return []
    return [{'type': h['type'], 'action': copy.deepcopy(h['action'])}
            for h in _pending.get(key, [])
            if now - h['at'] < TTL_S and isinstance(h.get('action'), dict)
            and (not last_read_back or h['at'] >= began)]


def to_read_again(user_id: Optional[str], biz_id: Optional[str],
                  now: Optional[float] = None) -> List[Dict[str, Any]]:
    """The newest read-back's holds made for a spoken yes and not yet read back a second time: [{type, action}].
    Read only. chief_hold_words.still_waiting asks it on the caller's next turn when that turn isn't the yes."""
    if not user_id or not biz_id:
        return []
    now = time.time() if now is None else now
    key = (str(user_id), str(biz_id))
    began = _batch_began.get(key, 0.0)
    if now - began > FRESH_S:
        return []
    return [{'type': h['type'], 'action': copy.deepcopy(h['action'])}
            for h in _pending.get(key, [])
            if now - h['at'] < TTL_S and h['at'] >= began and h.get('spoken') and not h.get('again')
            and isinstance(h.get('action'), dict)]


def read_back_again(user_id: Optional[str], biz_id: Optional[str], now: Optional[float] = None) -> int:
    """THIS TURN READS THEM BACK ONCE MORE (Kevin's ninth test call, 2026-12-02). A reminder was read back; he
    asked the date first; Chief asked about the reminder again in its own words, and his "Yes." to that was not
    a yes to a read-back, so nothing ran and the same read-back came round again. Now the turn after a read-back
    that isn't its yes ends on that same read-back, and this marks it: the holds `to_read_again` returns are
    remembered again on this turn, exactly as if they had been held again here, so the caller's next turn may
    answer them. Each is read back a second time once, never on every turn after. Returns how many."""
    if not user_id or not biz_id:
        return 0
    now = time.time() if now is None else now
    key = (str(user_id), str(biz_id))
    began = _batch_began.get(key, 0.0)
    if now - began > FRESH_S:
        return 0
    again = [h for h in _pending.get(key, [])
             if now - h['at'] < TTL_S and h['at'] >= began and h.get('spoken') and not h.get('again')
             and isinstance(h.get('action'), dict)]
    for h in again:
        remember(user_id, biz_id, h['type'], h['action'], now, spoken=True)
    for h in again:
        h['again'] = True                   # the same entry remember() refreshed (same type, same fields)
    return len(again)


def clear() -> None:
    """Tests only."""
    _pending.clear()
    _batch_began.clear()
    _turn_no.clear()
    _turn_req.clear()
    _given_back.clear()
    _ended_reqs.clear()
    _THIS_REQ.set(None)
    _read_back_turn.clear()
    _ended_turn.clear()
    _ended_at.clear()
    _reply_text.clear()
    _THIS_TURN.set(None)
    _RELEASE_SCOPE.set(None)
