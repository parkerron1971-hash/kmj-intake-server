"""
support_staff.py: the platform staff role (support-level Mission Control).

Kevin (2026-11-28): his wife gets Mission Control access, "support-level ...
for people on the support team list": the tickets queue, assigning, replying
to churches, bookings, and read-only church accounts. NOT the owner-only
things (money, pricing and Stripe, platform settings, deploys, coupons)
unless he grants more later. PLATFORM_OWNER_EMAIL stays the one owner.

Who counts as staff: a signed-in login (verified JWT, the same check
require_owner trusts) whose email is on support_team and active. Kevin adds
her by email in Mission Control; she signs in with her own login. Turning
her off, or removing her, closes the door on her next request.

    require_support   FastAPI dependency: the owner, or active staff. 403
                      otherwise, the same status require_owner answers, so
                      the app tells "not signed in" from "not allowed".
    role_of(user)     'owner' | 'staff' | None.

Everything else in Mission Control keeps require_owner. Only routes that
opt in with Depends(require_support) open to staff; a test pins the list
(test_support_staff.py), so a new staff route is a decision, not drift.

Fails CLOSED: a support_team read that fails is "not staff". The owner is
never read from the table, so the owner is never locked out by it.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException, status

from auth_supabase import AuthedUser, require_user
from lead_admin import PLATFORM_OWNER_EMAIL

logger = logging.getLogger("support_staff")

_EMAIL = re.compile(r"^[^@\s,()]+@[^@\s,()]+\.[^@\s,()]+$")


@dataclass
class SupportUser:
    """The signed-in person, and which door they came through."""
    id: str
    email: str
    role: str                         # 'owner' | 'staff'
    person: Optional[Dict[str, Any]]  # their support_team row (staff), or None

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"


def staff_row(email: Optional[str]) -> Optional[Dict[str, Any]]:
    """The active support_team row for this email, or None. Fails closed."""
    e = (email or "").strip().lower()
    if not e or not _EMAIL.match(e):
        return None
    try:
        import sb_clients
        from urllib.parse import quote
        rows = sb_clients.sb_get_as_service(
            f"/support_team?email=eq.{quote(e, safe='@.+-_')}&active=eq.true"
            "&select=id,name,email,active&limit=1", redact=True)
    except Exception as err:
        logger.warning(f"support staff read failed: {type(err).__name__}")
        return None
    if not isinstance(rows, list) or not rows:
        return None
    row = rows[0]
    # Belt and braces: the filter is exact, and the row must say so too.
    if (row.get("email") or "").strip().lower() != e or row.get("active") is not True:
        return None
    return row


def role_of(user: Optional[AuthedUser]) -> Optional[str]:
    email = ((user.email if user else None) or "").strip().lower()
    if not email:
        return None
    if email == PLATFORM_OWNER_EMAIL:
        return "owner"
    return "staff" if staff_row(email) else None


def require_support(user: AuthedUser = Depends(require_user)) -> SupportUser:
    """The owner, or a person on the support team. 403 for anyone else."""
    email = (user.email or "").strip().lower()
    if email and email == PLATFORM_OWNER_EMAIL:
        return SupportUser(id=user.id, email=email, role="owner", person=None)
    row = staff_row(email)
    if row:
        return SupportUser(id=user.id, email=email, role="staff", person=row)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Support access is for the Solutionist support team.",
    )
