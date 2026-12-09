"""grant_budget_router.py: a grant's budget lines, through the server.

A grant is a work_pipeline entry (module_entries); its budget is the rows of
grant_budget_lines that hang off it (budgeted and actual, one row a line, in
the funder's form order). The grant's page used to read and write those rows
straight from the browser with the login's own token. At a church or a
nonprofit they're the books, and the database lets the books' rows open only
for the owner, an Admin, the accountant and a login the owner gave Giving &
money (supabase/APPLY-2026-12-09-church-money-books.sql). For anyone else a
read from the browser would come back empty and look like a budget of
nothing. Through the server they're told in words instead.

Who may (the same people the database's own rules let in today):
- read: the owner, or any active seat (Viewer and up);
- add, change, delete: the owner, or a Member, Manager or Admin seat;
- and at a church or a nonprofit, first the money wall, as every other door
  to the books asks it (giving_records.require_ministry_finance, "books"):
  "see" to read, "work" to change.

The server reads and writes with the service role, pinned to the business
and to a grant of that business.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

import sb_clients
from auth_supabase import AuthedUser, require_user

router = APIRouter(prefix="/grant-budget", tags=["grant_budget"])

FIELDS = "id,category,description,budgeted,actual,sort_order"
READ_503 = "The grant's budget couldn't be read just now. Try again."
WRITE_503 = "The grant's budget couldn't be saved just now. Try again."
LIMIT = 200          # a budget is a funder's form: tens of lines, not thousands
MOST = 1_000_000_000_000   # numeric(14,2)


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _id(v: Any, what: str) -> str:
    from business_users_router import safe_id
    if not safe_id(str(v or "")):
        raise HTTPException(404, f"{what} not found")
    return str(v)


def _door(business_id: str, user: AuthedUser, *, change: bool) -> Dict[str, Any]:
    """The business row, when this login may read (or, with `change`, write)
    its grants' budgets; the refusal in words otherwise."""
    business_id = _id(business_id, "business")
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{_q(business_id)}&select=id,owner_id,type&limit=1")
    if rows is None:
        raise HTTPException(503, READ_503)
    if not rows:
        raise HTTPException(404, "business not found")
    row = rows[0]
    from giving_records import require_ministry_finance
    require_ministry_finance(business_id, user, row, part="books", need="work" if change else "see")
    if str(row.get("owner_id") or "") == str(user.id):
        return row
    from business_users_router import require_role
    require_role(business_id, str(user.id), "member" if change else "viewer")
    return row


def _grant(business_id: str, entry_id: str) -> str:
    """The grant (a module entry) of this business, or 404."""
    entry_id = _id(entry_id, "grant")
    rows = sb_clients.sb_get_as_service(
        f"/module_entries?id=eq.{_q(entry_id)}&business_id=eq.{_q(business_id)}&select=id&limit=1")
    if rows is None:
        raise HTTPException(503, READ_503)
    if not rows:
        raise HTTPException(404, "grant not found")
    return entry_id


def _line(business_id: str, line_id: str) -> Dict[str, Any]:
    line_id = _id(line_id, "budget line")
    rows = sb_clients.sb_get_as_service(
        f"/grant_budget_lines?id=eq.{_q(line_id)}&business_id=eq.{_q(business_id)}&select={FIELDS}&limit=1")
    if rows is None:
        raise HTTPException(503, READ_503)
    if not rows:
        raise HTTPException(404, "budget line not found")
    return rows[0]


def _shape(row: Dict[str, Any]) -> Dict[str, Any]:
    """A line as the grant's page reads it: these six fields, nothing else."""
    return {k: row.get(k) for k in FIELDS.split(",")}


def _amount(v: Optional[float]) -> Optional[float]:
    if v is None:
        return None
    if not math.isfinite(v) or abs(v) >= MOST:
        raise ValueError("an amount is too large")
    return round(v, 2)


class NewLine(BaseModel):
    category: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = Field(None, max_length=2000)
    budgeted: float = 0
    actual: float = 0
    sort_order: int = Field(0, ge=0, le=100_000)

    @field_validator("budgeted", "actual")
    @classmethod
    def _amounts(cls, v: float) -> float:
        return _amount(v)

    @field_validator("category")
    @classmethod
    def _named(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("a line needs its category")
        return v.strip()


class LineChange(BaseModel):
    category: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = Field(None, max_length=2000)
    budgeted: Optional[float] = None
    actual: Optional[float] = None
    sort_order: Optional[int] = Field(None, ge=0, le=100_000)

    @field_validator("budgeted", "actual")
    @classmethod
    def _amounts(cls, v: Optional[float]) -> Optional[float]:
        return _amount(v)

    @field_validator("category")
    @classmethod
    def _named(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not v.strip():
            raise ValueError("a line needs its category")
        return v.strip() if v is not None else None


@router.get("/{business_id}/{entry_id}")
def read_budget(business_id: str, entry_id: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """One grant's budget, in the funder's form order."""
    _door(business_id, user, change=False)
    entry_id = _grant(business_id, entry_id)
    rows = sb_clients.sb_get_as_service(
        f"/grant_budget_lines?module_entry_id=eq.{_q(entry_id)}&business_id=eq.{_q(business_id)}"
        f"&order=sort_order.asc,created_at.asc&limit={LIMIT}&select={FIELDS}")
    if not isinstance(rows, list):
        raise HTTPException(503, READ_503)
    return {"lines": [_shape(r) for r in rows]}


@router.post("/{business_id}/{entry_id}")
def add_line(business_id: str, entry_id: str, body: NewLine,
             user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """A new line on one grant's budget."""
    _door(business_id, user, change=True)
    entry_id = _grant(business_id, entry_id)
    made = sb_clients.sb_post_as_service("/grant_budget_lines", {
        "business_id": business_id, "module_entry_id": entry_id, "category": body.category,
        "description": (body.description or "").strip() or None, "budgeted": body.budgeted, "actual": body.actual,
        "sort_order": body.sort_order, "created_by": str(user.id)})
    if not isinstance(made, list) or not made:
        raise HTTPException(503, WRITE_503)
    return {"line": _shape(made[0])}


@router.patch("/{business_id}/lines/{line_id}")
def change_line(business_id: str, line_id: str, body: LineChange,
                user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Change what was sent of one line, and nothing else."""
    _door(business_id, user, change=True)
    line = _line(business_id, line_id)
    patch = body.model_dump(exclude_unset=True)
    if "category" in patch and patch["category"] is None:
        raise HTTPException(422, "a line needs its category")
    if "description" in patch:
        patch["description"] = (patch["description"] or "").strip() or None
    for k in ("budgeted", "actual", "sort_order"):
        if k in patch and patch[k] is None:
            patch.pop(k)
    if not patch:
        return {"line": _shape(line)}
    done = sb_clients.sb_patch_as_service(
        f"/grant_budget_lines?id=eq.{_q(line['id'])}&business_id=eq.{_q(business_id)}", patch)
    if not isinstance(done, list) or not done:
        raise HTTPException(503, WRITE_503)
    return {"line": _shape(done[0])}


@router.delete("/{business_id}/lines/{line_id}")
def delete_line(business_id: str, line_id: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Take one line off a grant's budget."""
    _door(business_id, user, change=True)
    line = _line(business_id, line_id)
    if not sb_clients.sb_delete_as_service(
            f"/grant_budget_lines?id=eq.{_q(line['id'])}&business_id=eq.{_q(business_id)}"):
        raise HTTPException(503, WRITE_503)
    return {"deleted": True, "id": line["id"]}

