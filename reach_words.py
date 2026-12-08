"""reach_words.py: the places the server's own words name for posts and social accounts, as this business's
menu draws them (REACH_SOCIAL, M-18).

Where the Reach redesign is on for a business (reach_social.business_open), Grow → Marketing is the Social
media page (a post waits for an OK on its This week tab) and Build's Social Media is its Accounts tab
(connecting an account, where each post went, cancelling one still scheduled). Chief's replies, the notes a
post or the desk carries and the desk's refusals say so there. Where it is off, say() hands back the words it
was given, unchanged.

The words are changed where they are said or shown, after the sentence is put together: a sentence split over
two string literals is still found, and a note kept from before (a plan that didn't run, a partly sent post)
reads the new way where the page is new.
"""
from __future__ import annotations

import functools
from typing import Any, Dict, Iterable, List

# The old place, and what the new page calls it. Most specific first: the first ones carry the sentence's own
# verb or preposition, the last ones catch a bare name.
NEW_PLACES = (
    ("Open Build, Social Media to see why", "Social media's Accounts tab shows why, under Where your posts went"),
    ("post it from Build, Social Media", "post it from Social media"),
    ("in Build, Social Media", "on Social media's Accounts tab"),
    ("Build, Social Media", "Social media's Accounts tab"),
    ("on the desk in Grow → Marketing", "on Social media's This week"),
    ("in Grow → Marketing", "on Social media's This week"),
    ("Grow → Marketing", "Social media"),
    ("Grow, Marketing", "Social media"),
)

# The words that send someone to connect an account, either way (chief_marketing_actions picks its button by them).
ACCOUNTS_PLACES = ("Build, Social Media", "Social media's Accounts tab")

TURN_LINE = ("PLACES HERE: this business has the new Social media page, one page with five tabs: This week, "
             "Create, Calendar, Results and Accounts. Where your instructions name Build, Social Media, say "
             "Social media's Accounts tab (connecting an account, where each post went, cancelling one still "
             "scheduled); where they name Grow → Marketing, say Social media (a post waits for an OK on This week).")


def on_for(business_id: Any) -> bool:
    """Whether this business has the new Social media page. No business, or a read that fails, is today's."""
    if not business_id:
        return False
    try:
        import reach_social
        return bool(reach_social.business_open(business_id))
    except Exception:  # noqa: BLE001 — can't tell: today's words
        return False


def say(text: Any, business_id: Any) -> Any:
    """text with the old places named as this business's menu names them. Unchanged where the page is today's,
    and for anything that isn't text or names no old place (no read is made for those)."""
    if not isinstance(text, str) or not any(old in text for old, _ in NEW_PLACES):
        return text
    if not on_for(business_id):
        return text
    for old, new in NEW_PLACES:
        text = text.replace(old, new)
    return text


def said(out: Any, business_id: Any, keys: Iterable[str] = ("result", "label")) -> Any:
    """A reply or a note (a dict) with its words said for this business; the same object when nothing changes."""
    if not isinstance(out, dict):
        return out
    changed = {k: say(out[k], business_id) for k in keys if isinstance(out.get(k), str)}
    changed = {k: v for k, v in changed.items() if v != out[k]}
    return {**out, **changed} if changed else out


def said_all(rows: List[Dict[str, Any]], business_id: Any, keys: Iterable[str] = ("title", "detail")
             ) -> List[Dict[str, Any]]:
    keys = tuple(keys)
    return [said(r, business_id, keys) for r in rows]


def speaks(handler):
    """A Chief action handler (client, biz, action): its reply names this business's places."""
    @functools.wraps(handler)
    async def wrapped(client, biz, action):
        out = await handler(client, biz, action)
        return said(out, (biz or {}).get("id") if isinstance(biz, dict) else None)
    return wrapped


def names_accounts(text: Any) -> bool:
    """Whether these words send someone to connect an account (the old place or the new)."""
    return any(p in str(text or "") for p in ACCOUNTS_PLACES)


def turn_line(business_id: Any) -> str:
    """One line for a marketing-shaped turn where the page is new, so Chief's own words follow its replies;
    '' where it is today's."""
    return TURN_LINE if on_for(business_id) else ""
