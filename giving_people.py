"""Finding a giver by name, for the treasurer's screens (Kevin, 2026-11-30:
"picking the giver means scrolling a whole list. Make it so we type their
name and matching names pop up as we type").

Recording a gift, a service count's rows, a pledge: each picks a person.
They used to load every person in the church into one long list. This is
the search behind the type-ahead that replaced it:

  GET /giving/{business_id}/people?q=jo sm&limit=20&offset=0

  · Only this church's people, through the gift ledger's own doors
    (giving_records.require_finance, then the Giving keeper's wall), so
    the people who may record a gift are the people who may search.
  · Every word must match the name or the email, in any order: "smith
    john" finds John Smith, "jsmith@" finds him by email.
  · A page at a time, alphabetical, `has_more` when there is another page,
    so a church with thousands of people sends twenty names, not all.
  · Each person comes back with their email and their household's name,
    so two John Smiths can be told apart. A household read that fails
    leaves the household blank; it never fails the search.
  · A failed read is a 503, never an empty list (an empty list would say
    "no one by that name").
  · `?ids=a,b` instead names people already chosen (a Zelle row or a sheet
    line matched on the server), so the box shows who the gift will go
    to, not the bank's or the sheet's spelling. Only this church's.
"""
from __future__ import annotations

import logging
import re
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import HTTPException

from merged_contacts import NOT_MERGED
import sb_clients

logger = logging.getLogger(__name__)

DEFAULT_LIMIT = 20
MAX_LIMIT = 50
MAX_OFFSET = 5000
MAX_WORDS = 4
MAX_QUERY = 80

# Kept: letters (any language), digits, and the marks names and emails use.
# Everything else (PostgREST's own , ( ) " * and LIKE's % _ \) is dropped,
# so a typed character can never change the filter's shape.
_DROP = re.compile(r"[^\w\s'.@+\-]|_", re.UNICODE)


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def words_of(q: Optional[str]) -> List[str]:
    """The search's words: cleaned, at most MAX_WORDS, empty for no search."""
    text = _DROP.sub(" ", str(q or "")[:MAX_QUERY])
    return [w for w in text.split() if w][:MAX_WORDS]


def name_filter(words: List[str]) -> str:
    """PostgREST filter: every word is in the name or the email."""
    if not words:
        return ""
    parts = [f'or(name.ilike."*{w}*",email.ilike."*{w}*")' for w in words]
    return "&and=" + _q("(" + ",".join(parts) + ")")


def _clamp(v: Any, low: int, high: int, default: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, n))


def households_of(business_id: str, contact_ids: List[str]) -> Dict[str, str]:
    """contact id -> their household's name. Blank on any failure."""
    if not contact_ids:
        return {}
    try:
        links = sb_clients.sb_get_as_service(
            f"/household_adults?business_id=eq.{_q(business_id)}"
            f"&contact_id=in.({','.join(_q(c) for c in contact_ids)})"
            f"&select=contact_id,household_id&limit=500")
        if not isinstance(links, list) or not links:
            return {}
        homes = sorted({str(l["household_id"]) for l in links if l.get("household_id")})
        if not homes:
            return {}
        rows = sb_clients.sb_get_as_service(
            f"/households?business_id=eq.{_q(business_id)}"
            f"&id=in.({','.join(_q(h) for h in homes)})&select=id,name&limit=500")
        if not isinstance(rows, list):
            return {}
        names = {str(r["id"]): str(r.get("name") or "").strip() for r in rows if r.get("id")}
        out: Dict[str, str] = {}
        for l in links:
            name = names.get(str(l.get("household_id")))
            if name and str(l.get("contact_id")) not in out:
                out[str(l["contact_id"])] = name
        return out
    except Exception as e:  # households are a nicety; the names still come back
        logger.warning(f"[giving_people] household read failed: {type(e).__name__}")
        return {}


def _uuid(v: str) -> Optional[str]:
    try:
        return str(uuid.UUID(str(v).strip()))
    except (ValueError, AttributeError):
        return None


def lookup(business_id: str, ids: str) -> Dict[str, Any]:
    """The people named by id (at most MAX_LIMIT), only this church's."""
    wanted = sorted({u for u in (_uuid(v) for v in str(ids or "").split(",")[:MAX_LIMIT]) if u})
    if not wanted:
        return {"people": [], "has_more": False, "offset": 0, "q": ""}
    rows = sb_clients.sb_get_as_service(
        f"/contacts?business_id=eq.{_q(business_id)}&id=in.({','.join(wanted)})"
        f"&select=id,name,email&limit={MAX_LIMIT}", redact=True)
    if not isinstance(rows, list):
        raise HTTPException(503, "Your people couldn't be read just now. Please try again.")
    homes = households_of(business_id, [str(r["id"]) for r in rows if r.get("id")])
    return {"people": [{
        "id": str(r["id"]), "name": str(r.get("name") or "").strip(),
        "email": str(r.get("email") or "").strip(), "household": homes.get(str(r["id"]), ""),
    } for r in rows if r.get("id")], "has_more": False, "offset": 0, "q": ""}


def search(business_id: str, q: Optional[str] = None, limit: Any = DEFAULT_LIMIT,
           offset: Any = 0) -> Dict[str, Any]:
    """One page of this church's people matching `q`. The caller has
    checked who may ask."""
    words = words_of(q)
    size = _clamp(limit, 1, MAX_LIMIT, DEFAULT_LIMIT)
    start = _clamp(offset, 0, MAX_OFFSET, 0)
    rows = sb_clients.sb_get_as_service(
        f"/contacts?business_id=eq.{_q(business_id)}{name_filter(words)}{NOT_MERGED}"
        f"&select=id,name,email&order=name.asc.nullslast,id.asc"
        f"&limit={size + 1}&offset={start}", redact=True)
    if not isinstance(rows, list):
        raise HTTPException(503, "Your people couldn't be searched just now. Please try again.")
    page = rows[:size]
    homes = households_of(business_id, [str(r["id"]) for r in page if r.get("id")])
    people = [{
        "id": str(r["id"]),
        "name": str(r.get("name") or "").strip(),
        "email": str(r.get("email") or "").strip(),
        "household": homes.get(str(r["id"]), ""),
    } for r in page if r.get("id")]
    return {"people": people, "has_more": len(rows) > size, "offset": start, "q": " ".join(words)}
