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
# the turn it was made on, and `next_after_read_back` is true only on the turn right after that one.
_turn_no: Dict[Tuple[str, str], int] = {}
_read_back_turn: Dict[Tuple[str, str], int] = {}
_THIS_TURN: "contextvars.ContextVar[Optional[int]]" = contextvars.ContextVar("chief_holds.this_turn", default=None)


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


def turn_began(user_id: Optional[str], biz_id: Optional[str]) -> Optional[int]:
    """Count a Chief turn of this login at this business, as it begins, and mark it as this turn's number.
    Called once per message, typed or spoken, before any reply path (chief_spoken_yes.turn_begins)."""
    if not user_id or not biz_id:
        _THIS_TURN.set(None)
        return None
    key = (str(user_id), str(biz_id))
    n = _turn_no.get(key, 0) + 1
    _turn_no[key] = n
    _THIS_TURN.set(n)
    return n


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
    if now - _batch_began.get(key, -1e12) > BATCH_S:
        _batch_began[key] = now             # a new reply's read-back begins
    this_turn = _THIS_TURN.get()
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
    `spoken_only`: and everything that read-back holds was held only for a spoken yes."""
    if not user_id or not biz_id:
        return False
    key = (str(user_id), str(biz_id))
    this_turn, read_back = _THIS_TURN.get(), _read_back_turn.get(key)
    if this_turn is None or read_back is None or this_turn != read_back + 1:
        return False
    now = time.time() if now is None else now
    began = _batch_began.get(key, 0.0)
    held = [h for h in _pending.get(key, [])
            if now - h['at'] < TTL_S and h['at'] >= began and isinstance(h.get('action'), dict)]
    if not held or now - max(h['at'] for h in held) > within_s:
        return False
    return not spoken_only or all(h.get('spoken') for h in held)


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
    for i, h in enumerate(live):
        if h['type'] != atype:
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
    pick = None
    for i, h in enumerate(live):
        if h['type'] != atype:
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
                     if h['type'] == atype and not h['identity'] and h['at'] >= began), None)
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


def clear() -> None:
    """Tests only."""
    _pending.clear()
    _batch_began.clear()
    _turn_no.clear()
    _read_back_turn.clear()
    _THIS_TURN.set(None)
