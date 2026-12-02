"""platform_switches.py — Mission Control → Switches, and the Monday reminder.

Part 2 of the Switches page (audit section 8, kai/reviews/love-city-only-switches.md).
feature_switches.py is the list and the state; this is what Kevin presses.

  GET  /platform/switches               every switch: its state (Every church,
                                        Love City only, Kevin only, Off), where
                                        that comes from (the code or a Railway
                                        value), days at Love City only, the test
                                        line, needs warnings, and the rollback
                                        words. Owner-only.
  POST /platform/switches/{name}/push   "Push for every church": files the
                                        code-default PR through the build
                                        bridge (a GitHub issue @claude picks
                                        up), and writes the press to
                                        platform_changelog. Owner-only.

THE MONDAY REMINDER (switches_tick, Mondays 12:30 UTC on the worker): every
switch meant for every church that has been Love City only for more than a
week, in one Today card (platform_changelog, agent "switches", pending) with
each one's test line. Platform Chief reads the same operator log.

WHAT THIS PROCESS CAN SEE. The state is this service's own reading: its
Railway value, or else the code default. The page is served by the web
service and the reminder runs on the worker, and a value set on one service
only (CHIEF_CHURCH_SKILLS=owner is web-only today) shows on that one alone.
Both say so ("service"), and the push answer names both services.

Nothing here changes Railway. A rollback stays a Railway edit Kevin makes
("Set X=owner on kmj-intake-server and kmj-intake-worker"); the page gives
the words.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException

import feature_switches as fs
from lead_admin import require_owner

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/platform", tags=["platform-switches"])

AGENT = "switches"
SERVICES = ("kmj-intake-server", "kmj-intake-worker")
REPEAT_DAYS = 6          # one Monday card a week, even after a redeploy
HTTP_TIMEOUT = 15.0


def _service() -> str:
    return (os.environ.get("RAILWAY_SERVICE_NAME") or os.environ.get("PROCESS_ROLE") or "this service").strip()


def rollback_words(name: str, to: str) -> str:
    both = " and ".join(SERVICES)
    return f"Set {name}={to} on {both} (Railway, Variables). It takes about two minutes."


def whats_new_keys(row: Dict[str, Any]) -> List[str]:
    """The What's New `needs` keys (platform_updates.SWITCHES) that wait on
    this switch: an update there shows once the switch is on."""
    try:
        import platform_updates
        mods = {m[:-3] for m in row.get("modules") or []}
        return sorted(k for k, mod in platform_updates.SWITCHES.items() if mod in mods)
    except Exception:  # noqa: BLE001: the list is a hint, never a blocker
        return []


def checklist(state: Dict[str, Any]) -> List[Dict[str, Any]]:
    """What the push needs besides the default, in the order Kevin reads it."""
    items: List[Dict[str, Any]] = []
    if state["source"] == "railway":
        items.append({"key": "railway", "ok": False,
                      "words": f"Railway sets {state['name']}={state['railway_value']} on {_service()}. "
                               f"After the PR deploys, delete {state['name']} on {' and '.join(SERVICES)}, "
                               "or the Railway value keeps winning."})
    if state["needs_waiting"]:
        items.append({"key": "needs", "ok": False,
                      "words": "It needs " + ", ".join(state["needs_waiting"]) + ", which isn't on as widely. Push that first."})
    keys = whats_new_keys(state)
    items.append({"key": "whats_new", "ok": bool(keys),
                  "words": ("What's New already has an entry that waits on it (" + ", ".join(keys) + ")."
                            if keys else "The PR asks for a What's New entry in the app repo, merged once it's live.")})
    items.append({"key": "test", "ok": bool(state["test"]),
                  "words": ("Kevin's test: " + state["test"]) if state["test"] else "No test line on the list."})
    return items


def page(rows: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    rows = fs.overview() if rows is None else rows
    for r in rows:
        r["rollback_owner"] = rollback_words(r["name"], "owner")
        r["rollback_off"] = rollback_words(r["name"], "off")
    late = fs.waiting(rows)
    return {
        "service": _service(),
        "counts": {
            "every_church": sum(1 for r in rows if r["mode"] == "on"),
            "love_city_only": sum(1 for r in rows if r["mode"] == "owner"),
            "kevin_only": sum(1 for r in rows if r["mode"] == "preview"),
            "off": sum(1 for r in rows if r["mode"] == "off"),
            "railway_set": sum(1 for r in rows if r["source"] == "railway"),
            "waiting_over_a_week": len(late),
        },
        "remind_after_days": fs.REMIND_AFTER_DAYS,
        "switches": rows,
    }


@router.get("/switches")
async def platform_switches(owner=Depends(require_owner)):
    return page()


def push_issue(state: Dict[str, Any], note: str = "") -> Dict[str, str]:
    """The build bridge's issue: the exact PR a push for every church is."""
    name, mods = state["name"], state["modules"]
    old = state["code_default"] or "owner"
    title = f"Push for every church: {state['words']} ({name})"
    lines = [
        f"Kevin pressed **Push for every church** for `{name}` ({state['words']}) in Mission Control → Switches.",
        "",
        "Open ONE small PR in kmj-intake-server that makes the code default `on` (CLAUDE.md, Switches):",
        f"- In {', '.join('`' + m + '`' for m in mods)}: change the `{name}` fallback from `\"{old}\"` to `\"on\"`, "
        "and update the docstring's words about who sees it.",
        f"- `__tests__/conftest.py`: pin `{name}` to `\"{old}\"` with `os.environ.setdefault` so the old tests keep "
        "their value; add one test that unset now reads `on`.",
        f"- `.env.example`: say `{name}` is on by default and `owner` / `off` roll it back.",
        "- A `worklog/` entry and the `Chief impact:` line in the PR body.",
        "- A What's New entry in solutionist-studio (its own PR, merged after this one deploys)"
        + (" — one already waits on this switch: " + ", ".join(whats_new_keys(state)) if whats_new_keys(state) else "") + ".",
    ]
    if state["source"] == "railway":
        lines.append(f"- Railway sets `{name}={state['railway_value']}`: the PR says Kevin deletes it on "
                     f"{' and '.join(SERVICES)} after the deploy.")
    if state["test"]:
        lines.append(f"\nKevin's test before this: {state['test']}")
    if note.strip():
        lines.append(f"\nKevin's note: {note.strip()[:500]}")
    return {"title": title, "body": "\n".join(lines)}


async def _log(c: httpx.AsyncClient, title: str, detail: str, pending: bool) -> None:
    from lead_admin import SUPABASE_URL, _service_headers
    await c.post(f"{SUPABASE_URL}/rest/v1/platform_changelog",
                 headers={**_service_headers(), "Prefer": "return=minimal"},
                 json={"category": "pending" if pending else "note",
                       "status": "pending" if pending else "done",
                       "title": title[:300], "detail": detail[:2000], "agent": AGENT})


@router.post("/switches/{name}/push")
async def push_for_every_church(name: str, body: Optional[Dict[str, Any]] = None,
                                owner=Depends(require_owner)):
    rows = {r["name"]: r for r in fs.overview()}
    state = rows.get(name.strip().upper())
    if state is None:
        raise HTTPException(404, "That isn't a switch on the list.")
    if state["intent"] == "owner_by_design":
        raise HTTPException(409, f"{state['words']} stays at Love City on purpose. "
                                 "Change its intent in feature_switches.json first.")
    if state["mode"] == "on" and state["source"] == "code":
        raise HTTPException(409, f"{state['words']} is already on for every church.")
    issue = push_issue(state, str((body or {}).get("note") or ""))
    import chief_of_staff
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
        url = await chief_of_staff._fire_build_issue(c, issue["title"], issue["body"], "backend")
        if not url:
            raise HTTPException(502, "Couldn't file the push: GitHub didn't take the request "
                                     "(is GITHUB_TOKEN set on this service?). Nothing changed.")
        try:
            await _log(c, issue["title"], f"Pressed by {getattr(owner, 'email', 'the owner')}. {url}", pending=False)
        except Exception as e:  # noqa: BLE001: the issue is filed; the log line is a record
            logger.warning(f"[switches] push filed but not logged: {e}")
    return {"ok": True, "issue_url": url, "checklist": checklist(state),
            "message": f"Filed: the PR that turns {state['words']} on for every church. It merges after its checks pass."}


# ─── The Monday reminder ────────────────────────────────────────────────

def reminder(late: List[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    if not late:
        return None
    n = len(late)
    title = f"{n} feature{'s have' if n != 1 else ' has'} been Love City only for over a week"
    lines = []
    for r in late:
        line = f"• {r['words']} ({r['name']}), {r['days_limited']} days"
        if r["source"] == "railway":
            line += f", set by Railway ({r['railway_value']})"
        if r["test"]:
            line += f". Try: {r['test']}"
        lines.append(line)
    lines.append("Push or keep? Mission Control → Switches.")
    return {"title": title, "detail": "\n".join(lines)}


async def switches_tick(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Mondays: one Today card for what's waited over a week. Never raises."""
    try:
        card = reminder(fs.waiting(fs.overview()))
        if card is None:
            return {"ok": True, "waiting": 0}
        from lead_admin import SUPABASE_URL, _service_headers
        now = now or datetime.now(timezone.utc)
        since = (now - timedelta(days=REPEAT_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
            r = await c.get(f"{SUPABASE_URL}/rest/v1/platform_changelog", headers=_service_headers(), params={
                "select": "id", "agent": f"eq.{AGENT}", "title": f"eq.{card['title']}",
                "created_at": f"gte.{since}", "limit": "1"})
            if r.status_code < 400 and r.json():
                return {"ok": True, "waiting": card["title"], "logged": False}
            await _log(c, card["title"], card["detail"], pending=True)
        return {"ok": True, "waiting": card["title"], "logged": True}
    except Exception as e:  # noqa: BLE001: a reminder never takes the scheduler down
        logger.warning(f"[switches] Monday reminder failed: {e}")
        return {"ok": False, "error": str(e)[:200]}
