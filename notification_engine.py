"""
notification_engine.py — Solutionist System proactive notifications

Generates ambient notifications the Chief sends throughout the day:
- morning_brief    (cron: 13:05 UTC; a quiet morning in a business's
                    launch window gets one setup step instead of a
                    skip, on its local clock when it has one; see
                    setup_brief.py)
- midday_ping      (cron: ~12:30pm local — only if something urgent)
- evening_summary  (cron: ~6:00pm local)
- urgent_alert     (real-time, called from other agents)
- check-urgent     (polling check for time-sensitive events)

Also exposes /agents/notifications/{id}/act which executes the
notification's stored action_payload via the Chief's ACTION_HANDLERS.

═══════════════════════════════════════════════════════════════════════
DEPLOYMENT
═══════════════════════════════════════════════════════════════════════

1. Drop into Railway alongside chief_of_staff.py (it imports from there).
2. In main.py:
       from notification_engine import router as notif_router
       app.include_router(notif_router)
3. For scheduled briefs, see _patches/notification_engine_scheduler.md
4. For real-time urgent triggers from other agents, see
   _patches/notification_urgent_triggers.md
"""

import asyncio
import hashlib
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

import llm_call
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

import action_proposals
import onboarding_welcome as _welcome
import sb_clients
from auth_supabase import AuthedUser, require_user

# Reuse the Chief's action handlers for "Yes, do that" execution
from chief_of_staff import ACTION_HANDLERS

# ═══════════════════════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════════════════════

# Sonnet by default: the morning brief is the notification people
# actually read, it is written in the practitioner's own voice, and
# picking "ONE specific thing to prioritize today" is the only real
# judgment call in this module. ~$0.01 a brief, and skip-when-empty
# means only a business that had a day pays for one.
#
# An ENV VAR rather than a constant so the decision can be revisited
# without a deploy.
#
# Haiku 5.5 since 2026-10-07. Sonnet 4.5 retires 2026-11-30, and in a
# blind side-by-side on five real-shaped briefs (morning, midday,
# evening; coaching and church) graded by Opus 5.5, Haiku 5.5 was
# preferred over Sonnet 4.5 on 4 of 5 with fewer invented details and
# fewer broken instructions, at about a thirtieth of the cost and a
# third of the time. Roll back with NOTIF_MODEL=claude-sonnet-5-5.
NOTIF_MODEL = os.environ.get("NOTIF_MODEL", "claude-haiku-5-5")
HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0)

MIDDAY_LOOKBACK_HOURS = 4
EVENING_LOOKBACK_HOURS = 12
URGENT_LOOKBACK_MINUTES = 5
URGENT_DEDUP_HOURS = 1
SESSION_IMMINENT_MINUTES = 15

VALID_PRIORITIES = {"urgent", "high", "normal", "low"}

logger = logging.getLogger("notification_engine")
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] notif: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)


def _supabase_url(): return os.environ.get("SUPABASE_URL", "")
def _supabase_anon(): return os.environ.get("SUPABASE_ANON", "")
def _anthropic_key(): return os.environ.get("ANTHROPIC_API_KEY", "")


# ═══════════════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════════════

async def _sb(client: httpx.AsyncClient, method: str, path: str, body=None, *,
              prefer: str = "return=representation"):
    """Service-role Supabase call.

    LEDGER STAGE 0 (2026-08-03): this used the ANON key, which meant every
    read here returned [] under RLS — the notification engine could not
    read its own rows, so /act 404'd and the practitioner's "Yes, do that"
    button silently did nothing. It also masked the real defect: NONE of
    this module's routes had an auth dependency, and /act executes any of
    Chief's 151 handler verbs. Anon-key-by-accident was the only thing
    standing between the internet and arbitrary action execution.

    Both halves are fixed together, and the order matters: every route
    below now authenticates and authorizes the caller against the target
    business FIRST, and only then may this service-role helper run. Never
    call _sb in a request path that hasn't been through _require_access.
    """
    key = sb_clients.sb_service_role()
    if not key:
        logger.error("SUPABASE_SERVICE_ROLE_KEY missing — notification engine disabled")
        return None
    url = f"{_supabase_url()}/rest/v1{path}"
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": prefer,
    }
    resp = await client.request(method, url, headers=headers,
                                content=json.dumps(body) if body else None,
                                timeout=HTTP_TIMEOUT)
    if resp.status_code >= 400:
        logger.error(f"Supabase {method} {path}: {resp.status_code} {resp.text[:300]}")
        return None
    text = resp.text
    return json.loads(text) if text else None


def _require_access(business_id: str, user: AuthedUser,
                    min_role: str = "member") -> Dict[str, Any]:
    """LEDGER STAGE 0 — the gate this module never had.

    Owner passes; an active seat passes by rank via THE one ladder
    (business_users_router.require_role). Returns the business row so the
    caller doesn't re-read it. Generating a notification and acting on one
    are both operator work, so member is the floor — a viewer seat reads
    notifications through RLS but does not fire them.
    """
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{business_id}&select=*&limit=1") or []
    if not rows:
        raise HTTPException(404, "Business not found")
    row = rows[0]
    if str(row.get("owner_id")) == str(user.id):
        return row
    from business_users_router import require_role
    require_role(str(business_id), str(user.id), min_role)
    return row


async def _call_claude(client: httpx.AsyncClient, system: str, user_msg: str,
                       max_tokens: int = 600,
                       business_id: Optional[str] = None) -> str:
    key = _anthropic_key()
    if not key:
        return ""
    try:
        # business_id + units=0 (2026-08-22): these rows were the seam's
        # unattributed poster child — 123 calls in 14 days billed to
        # nobody. Attribution makes the per-business cost visible;
        # units=0 keeps the doctrine that PROACTIVE work the
        # practitioner never asked for (briefs, pings, urgent alerts)
        # bills nothing — same rule as /chief/insights and
        # /chief/playbook in pricing_config.
        import model_ladder
        resp = await llm_call.apost(client, {
            "model": NOTIF_MODEL, "max_tokens": max_tokens, "system": system,
            "messages": [{"role": "user", "content": user_msg}],
            **model_ladder.thinking_off_kwargs(NOTIF_MODEL),
        }, timeout=HTTP_TIMEOUT, key=key, business_id=business_id, units=0)
    except httpx.HTTPError as e:
        logger.warning(f"Claude request failed: {e}")
        return ""
    if resp.status_code >= 400:
        return ""
    data = resp.json()
    if data.get("stop_reason") == "refusal":
        # A declined request falls back to the plain brief.
        logger.info("notification brief declined by the model")
        return ""
    return "".join(b.get("text", "") for b in data.get("content", [])
                   if isinstance(b, dict) and b.get("type") == "text").strip()


def _extract_json(text: str) -> Optional[Dict]:
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    candidate = fence.group(1) if fence else text
    s = candidate.find("{")
    e = candidate.rfind("}")
    if s < 0 or e <= s:
        return None
    try:
        obj = json.loads(candidate[s:e + 1])
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _z(dt: datetime) -> str:
    """Timestamp in the Z form PostgREST actually parses.

    isoformat() on a tz-aware UTC datetime ends '+00:00', and '+' in a
    query string decodes to a SPACE. The filter then matches nothing and
    returns 200 with an empty list — a broken query that looks exactly
    like a quiet day. The evening gather already did this by hand; the
    morning gather, the mid-day gather, the dedup lookups and the urgent
    cutoff did not, so several of these notifications have been reading
    empty windows. One helper, used everywhere, so the next timestamp
    added here cannot reintroduce it.
    """
    return dt.isoformat().replace("+00:00", "Z")


def _normalize_priority(p: str) -> str:
    p = (p or "").strip().lower()
    return p if p in VALID_PRIORITIES else "normal"


def _midnight_iso() -> str:
    now = datetime.now(timezone.utc)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return _z(midnight)


async def _settings_allow(client, biz: Dict, key: str, default: bool = True) -> bool:
    """Check businesses.settings.notifications.<key>_enabled.

    `<key>_enabled` is what the toggles in NotificationCenter and
    Business Settings write (morning_brief_enabled, midday_ping_enabled,
    evening_summary_enabled, urgent_alerts_enabled), and what the push
    brief already reads. This read only the bare `<key>`, which nothing
    in the app writes, so switching a brief off in Settings never
    reached this engine. The bare key is still honored for rows that
    carry it."""
    settings = (biz.get("settings") or {}).get("notifications") or {}
    val = settings.get(f"{key}_enabled")
    if val is None:
        val = settings.get(key)
    if val is None:
        return default
    return bool(val)


async def _existing_today(client, biz_id: str, type_name: str) -> bool:
    rows = await _sb(client, "GET",
        f"/chief_notifications?business_id=eq.{biz_id}&type=eq.{type_name}"
        f"&created_at=gte.{_midnight_iso()}&select=id&limit=1")
    return bool(rows)


async def _existing_within(client, biz_id: str, type_name: str, hours: int) -> bool:
    cutoff = _z(datetime.now(timezone.utc) - timedelta(hours=hours))
    rows = await _sb(client, "GET",
        f"/chief_notifications?business_id=eq.{biz_id}&type=eq.{type_name}"
        f"&created_at=gte.{cutoff}&select=id&limit=1")
    return bool(rows)


async def _dedup_key_exists(client, biz_id: str, dedup_key: str, hours: int = URGENT_DEDUP_HOURS) -> bool:
    if not dedup_key:
        return False
    cutoff = _z(datetime.now(timezone.utc) - timedelta(hours=hours))
    rows = await _sb(client, "GET",
        f"/chief_notifications?business_id=eq.{biz_id}"
        f"&action_payload->>dedup_key=eq.{dedup_key}"
        f"&created_at=gte.{cutoff}&select=id&limit=1")
    return bool(rows)


async def _insert_notification(client, biz_id: str, payload: Dict) -> Optional[Dict]:
    payload = {**payload, "business_id": biz_id}
    if payload.get("id"):
        # Receipt-backed notifications must not duplicate or reset a read alert.
        inserted = await _sb(client, "POST", "/chief_notifications", payload,
                             prefer="resolution=ignore-duplicates,return=representation")
        if inserted == []:
            from urllib.parse import quote
            inserted = await _sb(client, "GET",
                f"/chief_notifications?id=eq.{quote(str(payload['id']), safe='')}"
                f"&business_id=eq.{quote(biz_id, safe='')}&limit=1")
    else:
        inserted = await _sb(client, "POST", "/chief_notifications", payload)
    if inserted and isinstance(inserted, list) and inserted:
        return inserted[0]
    # Surface the failure so it doesn't silently turn into "created:false"
    logger.error(f"Notification insert failed. Payload keys: {sorted(payload.keys())}")
    return None


# ═══════════════════════════════════════════════════════════════════════
# CORE GENERATORS
# ═══════════════════════════════════════════════════════════════════════

# The briefs land in the business's notifications, which every login reads: the owner's own suggestion is
# given to the model only as action_proposals.OWNER_ONLY_WORDS, and the columns read to tell one never go.
_TELL = action_proposals.TELL_COLUMNS


def _shared(rows: Any) -> List[Dict[str, Any]]:
    return action_proposals.shared_rows(rows, drop=("body", "channel", "action_type"))


async def _gather_morning_data(client, biz_id: str) -> Dict:
    now = datetime.now(timezone.utc)
    end_of_day = _z(now.replace(hour=23, minute=59, second=59))
    morning = _z(now.replace(hour=0, minute=0, second=0))

    # Z form — '+00:00' reads as a space in a PostgREST query string.
    day_ago = _z(now - timedelta(hours=24))

    pending, sessions, at_risk, urgent, new_leads, hot_leads, needs_hand = await asyncio.gather(
        _sb(client, "GET", f"/agent_queue?business_id=eq.{biz_id}&status=eq.draft&select=id,priority,subject,{_welcome.SELECT_COLUMNS},{_TELL}&limit=20"),
        _sb(client, "GET", f"/sessions?business_id=eq.{biz_id}&status=eq.scheduled&scheduled_for=gte.{morning}&scheduled_for=lte.{end_of_day}&order=scheduled_for.asc&limit=10&select=id,title,scheduled_for,contacts(name)"),
        _sb(client, "GET", f"/contacts?business_id=eq.{biz_id}&health_score=lt.40&status=in.(active,lead,vip)&order=health_score.asc&limit=5&select=id,name,health_score"),
        _sb(client, "GET", f"/agent_queue?business_id=eq.{biz_id}&status=eq.draft&priority=eq.urgent&select=id,subject,{_TELL}&limit=5"),
        # Leads. A morning brief that reports drafts, invoices and
        # sessions but never mentions the people who just asked to be
        # customers is reporting the wrong day.
        _sb(client, "GET", f"/contacts?business_id=eq.{biz_id}&status=eq.lead&created_at=gte.{day_ago}&order=created_at.desc&select=id,name,lead_score,source&limit=10"),
        _sb(client, "GET", f"/contacts?business_id=eq.{biz_id}&status=eq.lead&lead_score=gte.70&order=lead_score.desc&select=id,name,lead_score,last_interaction&limit=5"),
        # Chief's own proposals waiting on one tap (proposal_life). A
        # brief that never says "two things need your hand" leaves the
        # queue as a screen to remember.
        _sb(client, "GET", f"/agent_queue?business_id=eq.{biz_id}&status=eq.draft&channel=eq.action&select=id,subject,expires_at,{_TELL}&order=created_at.asc&limit=10"),
    )
    held, held_line = await _needs_a_look(biz_id)
    out = {
        # The onboarding welcome note is not a draft waiting on anyone.
        "pending": _shared(_welcome.without_welcome(pending)),
        "needs_your_hand": _shared(needs_hand),
        "sessions_today": sessions or [],
        "at_risk": at_risk or [],
        "urgent": _shared(urgent),
        # A card waiting for a look is not a new lead or guest to greet
        # (inbound_hold): the brief says only how many wait.
        "new_leads_24h": _inbound_hold().without_held(new_leads, held) if held else (new_leads or []),
        "hot_leads": _inbound_hold().without_held(hot_leads, held) if held else (hot_leads or []),
    }
    if held_line:
        out["needs_a_look"] = held_line
    return out


def _inbound_hold():
    import inbound_hold
    return inbound_hold


async def _needs_a_look(biz_id: str):
    """(the ids of people whose cards wait for a look, the brief's one line).
    Nothing while the switch is off; a read that fails leaves the lists as
    they were."""
    try:
        import inbound_risk
        if inbound_risk.mode() == "off":
            return set(), ""
        held = await asyncio.to_thread(_inbound_hold().held_ids, biz_id)
        if not held:
            return set(), ""
        n = len(held)
        return held, (f"{n} card{'s' if n != 1 else ''} need{'s' if n == 1 else ''} a look in Members before "
                      "anything runs. Not guests or leads yet: never name them, welcome them or suggest "
                      "reaching out; say only how many wait.")
    except Exception:  # noqa: BLE001
        return set(), ""


async def _gather_midday_data(client, biz_id: str) -> Dict:
    cutoff = _z(datetime.now(timezone.utc) - timedelta(hours=MIDDAY_LOOKBACK_HOURS))

    new_drafts, urgent_drafts, no_shows, health_drops = await asyncio.gather(
        _sb(client, "GET", f"/agent_queue?business_id=eq.{biz_id}&created_at=gte.{cutoff}&status=eq.draft&select=id,subject,priority,{_welcome.SELECT_COLUMNS},{_TELL}&limit=20"),
        _sb(client, "GET", f"/agent_queue?business_id=eq.{biz_id}&created_at=gte.{cutoff}&status=eq.draft&priority=eq.urgent&select=id,subject,{_TELL}&limit=5"),
        _sb(client, "GET", f"/sessions?business_id=eq.{biz_id}&status=eq.no_show&updated_at=gte.{cutoff}&select=id,title,contacts(name)&limit=5"),
        _sb(client, "GET", f"/contacts?business_id=eq.{biz_id}&health_score=lt.30&updated_at=gte.{cutoff}&select=id,name,health_score&limit=5"),
    )
    return {
        "new_drafts": _shared(_welcome.without_welcome(new_drafts)),
        "urgent_drafts": _shared(urgent_drafts),
        "no_shows": no_shows or [],
        "health_drops": health_drops or [],
    }


async def _gather_evening_data(client, biz_id: str) -> Dict:
    # Z form — '+00:00' reads as a space in PostgREST query strings.
    cutoff = _z(datetime.now(timezone.utc) - timedelta(hours=EVENING_LOOKBACK_HOURS))
    tomorrow_end = _z(datetime.now(timezone.utc) + timedelta(days=2))

    approved, completed, new_contacts, pending, upcoming = await asyncio.gather(
        _sb(client, "GET", f"/agent_queue?business_id=eq.{biz_id}&status=eq.approved&reviewed_at=gte.{cutoff}&select=id,agent,subject,{_TELL}&limit=20"),
        _sb(client, "GET", f"/sessions?business_id=eq.{biz_id}&status=eq.completed&scheduled_for=gte.{cutoff}&select=id,title,contacts(name)&limit=10"),
        _sb(client, "GET", f"/contacts?business_id=eq.{biz_id}&created_at=gte.{cutoff}&select=id,name,status&limit=10"),
        _sb(client, "GET", f"/agent_queue?business_id=eq.{biz_id}&status=eq.draft&select=id,priority,{_welcome.SELECT_COLUMNS}&limit=20"),
        _sb(client, "GET", f"/sessions?business_id=eq.{biz_id}&status=eq.scheduled&scheduled_for=gte.{_z(datetime.now(timezone.utc))}&scheduled_for=lte.{tomorrow_end}&order=scheduled_for.asc&select=id,title,scheduled_for,contacts(name)&limit=10"),
    )
    held, _line = await _needs_a_look(biz_id)
    return {
        "approved_today": _shared(approved),
        "completed_sessions": completed or [],
        "new_contacts": _inbound_hold().without_held(new_contacts, held) if held else (new_contacts or []),
        "pending_carryover": _welcome.without_welcome(pending) or [],
        "tomorrow_sessions": upcoming or [],
    }


def has_anything_to_report(data: Dict) -> bool:
    """True when at least one bucket the brief would talk about has a row.

    These generators used to call the model unconditionally, which meant
    a business with an empty day still paid for a Sonnet call to be told
    it had a clear runway — and got a notification card saying nothing.
    Once these run on a schedule for every active business that is the
    bulk of the spend, and all of it on nothing. A brief about nothing
    should not be written, never mind billed for.
    """
    return any(v for v in (data or {}).values() if isinstance(v, list))


def _format_data_for_prompt(data: Dict) -> str:
    lines = []
    for key, val in data.items():
        if isinstance(val, list):
            lines.append(f"{key.upper()} ({len(val)}):")
            for item in val[:8]:
                if isinstance(item, dict):
                    summary = item.get("subject") or item.get("title") or item.get("name") or json.dumps(item)[:80]
                    extra = []
                    if item.get("priority"): extra.append(f"[{item['priority']}]")
                    if item.get("health_score") is not None: extra.append(f"health {item['health_score']}")
                    if item.get("contacts") and isinstance(item["contacts"], dict):
                        extra.append(f"with {item['contacts'].get('name', '')}")
                    if item.get("scheduled_for"): extra.append(f"@ {item['scheduled_for'][:16]}")
                    lines.append(f"  - {summary} {' '.join(extra)}".strip())
        else:
            lines.append(f"{key.upper()}: {val}")
    return "\n".join(lines) if lines else "(no recent activity)"


async def _ai_generate_notification(
    client, biz: Dict, system_prompt: str, data_summary: str, fallback_title: str, fallback_body: str
) -> Dict:
    """Returns a dict whose keys match chief_notifications columns:
    {title, body, priority, suggested_action, action_payload}.
    The AI is prompted with 'suggested_action_text' for clarity but we
    map it to the DB column name before returning."""
    user_msg = f"DATA:\n{data_summary}\n\nReturn ONLY JSON inside ```json fences with this shape:\n" + (
        '{"title": "...", "body": "...", "priority": "normal|high|urgent|low", '
        '"suggested_action_text": "Yes, do that" | null, '
        '"action_payload": { ... } | null}'
    )
    raw = await _call_claude(client, system_prompt, user_msg, max_tokens=700,
                             business_id=str(biz.get("id") or "") or None)
    parsed = _extract_json(raw)
    if not parsed or not parsed.get("title") or not parsed.get("body"):
        return {
            "title": fallback_title,
            "body": fallback_body,
            "priority": "normal",
            "suggested_action": None,
            "action_payload": None,
        }
    return {
        "title": str(parsed["title"])[:200],
        "body": str(parsed["body"])[:2000],
        "priority": _normalize_priority(parsed.get("priority", "normal")),
        "suggested_action": (str(parsed["suggested_action_text"])[:200] if parsed.get("suggested_action_text") else None),
        "action_payload": parsed.get("action_payload") if isinstance(parsed.get("action_payload"), dict) else None,
    }


async def _setup_brief_or_skip(client, biz: Dict, *,
                               now: Optional[datetime] = None,
                               on_demand: bool = False) -> Dict:
    """Nothing to report. For a business in its launch window with setup
    still to do, that is not nothing: it gets ONE next setup step
    (setup_brief). For everyone else, the skip this always was.

    No model call. The copy is assembled from the plug-in catalog, so an
    empty morning stays free, which is the reason the skip exists."""
    try:
        import setup_brief
        plan = await asyncio.to_thread(setup_brief.plan, biz,
                                       now=now, on_demand=on_demand)
    except Exception as e:
        logger.warning(f"setup brief plan failed for {biz.get('id')}: {e}")
        plan = {}
    if not plan.get("send"):
        out: Dict[str, Any] = {"skipped": "nothing_to_report"}
        if plan.get("window"):
            out["setup_brief"] = plan.get("reason")
        return out

    biz_id = str(biz.get("id") or "")
    notif = plan["notification"]
    inserted = await _insert_notification(client, biz_id, {
        "type": "morning_brief", **notif,
    })
    pushed = 0
    if inserted:
        # The same morning on the phone. send_to_business is a no-op
        # without VAPID keys or a subscribed device, and the tag is the
        # push brief's, so the device keeps one morning card, not two.
        push = plan.get("push") or {}
        try:
            import push_notifications
            pushed = await asyncio.to_thread(
                push_notifications.send_to_business, biz_id,
                title=push.get("title") or "Good morning",
                body=push.get("body") or notif["title"],
                nav=push.get("nav") or "home", tag=push.get("tag"))
        except Exception as e:
            logger.warning(f"setup brief push failed for {biz_id}: {e}")
    return {"created": bool(inserted),
            "notification_id": inserted["id"] if inserted else None,
            "setup_step": (plan.get("step") or {}).get("key"),
            "pushed": pushed, "notif": notif}


async def _generate_morning_brief(client, biz_id: str, *,
                                  setup_only: bool = False,
                                  on_demand: bool = False,
                                  now: Optional[datetime] = None) -> Dict:
    """The morning brief for one business.

    setup_only: the local-morning tick is asking on behalf of a launching
    business's own clock. It may send the setup brief; a morning that
    has something to report is left to the ordinary brief at the
    morning tick.
    on_demand: a person asked for their brief now (the route), so the
    setup brief does not wait for their local morning."""
    biz_rows = await _sb(client, "GET", f"/businesses?id=eq.{biz_id}&select=*&limit=1")
    if not biz_rows:
        return {"skipped": "business_not_found"}
    biz = biz_rows[0]

    if not await _settings_allow(client, biz, "morning_brief"):
        return {"skipped": "disabled"}
    if await _existing_today(client, biz_id, "morning_brief"):
        return {"skipped": "already_sent_today"}

    data = await _gather_morning_data(client, biz_id)
    if not has_anything_to_report(data):
        return await _setup_brief_or_skip(client, biz, now=now, on_demand=on_demand)
    if setup_only:
        return {"skipped": "left_to_the_morning_brief"}
    biz_name = biz.get("name", "")
    practitioner = (biz.get("settings") or {}).get("practitioner_name", "the practitioner")
    voice = biz.get("voice_profile") or {}

    system = f"""You are the Chief of Staff for {biz_name}. Write a brief, warm morning notification for {practitioner} in their voice.
Voice profile: {json.dumps(voice)[:400]}

Cover (in this order): (1) ONE specific thing to prioritize today, (2) anything urgent, and anything in NEEDS_YOUR_HAND (Chief's proposals waiting on one tap in the Approval Queue — say how many, name the first), (3) sessions today if any, (4) one quick stat. Keep under 80 words. End with a clear next step or question.

Set priority='high' if there's anything urgent, otherwise 'normal'. Suggest an action only if there's something obvious to do (run an agent, open a contact, triage queue)."""

    notif = await _ai_generate_notification(
        client, biz, system, _format_data_for_prompt(data),
        fallback_title="Quick morning read",
        fallback_body=f"You have {len(data['pending'])} drafts pending and {len(data['sessions_today'])} sessions today.",
    )

    inserted = await _insert_notification(client, biz_id, {
        "type": "morning_brief", **notif,
    })
    return {"created": bool(inserted), "notification_id": inserted["id"] if inserted else None, "notif": notif}


async def _generate_midday_ping(client, biz_id: str) -> Dict:
    biz_rows = await _sb(client, "GET", f"/businesses?id=eq.{biz_id}&select=*&limit=1")
    if not biz_rows:
        return {"skipped": "business_not_found"}
    biz = biz_rows[0]

    if not await _settings_allow(client, biz, "midday_ping"):
        return {"skipped": "disabled"}
    if await _existing_within(client, biz_id, "midday_ping", MIDDAY_LOOKBACK_HOURS):
        return {"skipped": "recent_ping_exists"}

    data = await _gather_midday_data(client, biz_id)
    if not has_anything_to_report(data):
        return {"skipped": "nothing_to_report"}

    # Significance threshold
    significant = (
        len(data["new_drafts"]) >= 3
        or len(data["urgent_drafts"]) >= 1
        or len(data["no_shows"]) >= 1
        or len(data["health_drops"]) >= 1
    )
    if not significant:
        return {"skipped": "nothing_significant"}

    biz_name = biz.get("name", "")
    practitioner = (biz.get("settings") or {}).get("practitioner_name", "the practitioner")
    voice = biz.get("voice_profile") or {}

    system = f"""You are the Chief of Staff for {biz_name}. Write a brief mid-day check-in for {practitioner} in their voice.
Voice profile: {json.dumps(voice)[:400]}

Something happened in the last few hours that they should know. Be specific and actionable. Under 60 words. Set priority='high' if urgent_drafts or no_shows or health_drops, otherwise 'normal'."""

    fallback_count = len(data["new_drafts"])
    notif = await _ai_generate_notification(
        client, biz, system, _format_data_for_prompt(data),
        fallback_title="Mid-day check-in",
        fallback_body=f"{fallback_count} new draft{'s' if fallback_count != 1 else ''} since this morning. Worth a look when you have a minute.",
    )
    inserted = await _insert_notification(client, biz_id, {
        "type": "midday_ping", **notif,
    })
    return {"created": bool(inserted), "notification_id": inserted["id"] if inserted else None, "notif": notif}


async def _generate_evening_summary(client, biz_id: str) -> Dict:
    biz_rows = await _sb(client, "GET", f"/businesses?id=eq.{biz_id}&select=*&limit=1")
    if not biz_rows:
        return {"skipped": "business_not_found"}
    biz = biz_rows[0]

    if not await _settings_allow(client, biz, "evening_summary"):
        return {"skipped": "disabled"}
    if await _existing_today(client, biz_id, "evening_summary"):
        return {"skipped": "already_sent_today"}

    data = await _gather_evening_data(client, biz_id)
    if not has_anything_to_report(data):
        return {"skipped": "nothing_to_report"}
    biz_name = biz.get("name", "")
    practitioner = (biz.get("settings") or {}).get("practitioner_name", "the practitioner")
    voice = biz.get("voice_profile") or {}

    system = f"""You are the Chief of Staff for {biz_name}. Write a brief end-of-day summary for {practitioner} in their voice.
Voice profile: {json.dumps(voice)[:400]}

Cover: (1) what was accomplished today, (2) what carries to tomorrow, (3) one thing to look forward to. Warm and reflective. Under 80 words. Set priority='low'. Do NOT suggest actions — this is reflective, not actionable."""

    notif = await _ai_generate_notification(
        client, biz, system, _format_data_for_prompt(data),
        fallback_title="End of day",
        fallback_body=f"{len(data['approved_today'])} drafts approved, {len(data['completed_sessions'])} sessions completed, {len(data['new_contacts'])} new contacts. Good day's work.",
    )
    inserted = await _insert_notification(client, biz_id, {
        "type": "evening_summary", **notif,
    })
    return {"created": bool(inserted), "notification_id": inserted["id"] if inserted else None, "notif": notif}


# ═══════════════════════════════════════════════════════════════════════
# URGENT ALERT HELPER (importable + endpoint)
# ═══════════════════════════════════════════════════════════════════════

async def create_urgent_alert(
    client, business_id: str, title: str, body: str,
    *,
    dedup_key: Optional[str] = None,
    priority: str = "urgent",
    suggested_action: Optional[str] = None,
    action_payload: Optional[Dict] = None,
    related_contact_id: Optional[str] = None,
    related_module_id: Optional[str] = None,
    related_session_id: Optional[str] = None,
    dedup_hours: Optional[int] = None,
    notification_id: Optional[str] = None,
) -> Optional[Dict]:
    """Create an urgent_alert notification. Other agents import + call this.
    Honors a per-business urgent_alerts_enabled setting and dedups on
    dedup_key within URGENT_DEDUP_HOURS. A stable notification_id also makes
    receipt-backed alerts atomic across retries, without resetting read status.

    `dedup_hours` widens that window for alerts about a STANDING
    condition rather than a moment. A hot lead arriving is an event and
    an hour is right; a lead that has gone unanswered is a state that
    persists, and re-raising it hourly is how a notification surface
    teaches people to ignore it.
    """
    biz_rows = await _sb(client, "GET", f"/businesses?id=eq.{business_id}&select=*&limit=1")
    if not biz_rows:
        return None
    if not await _settings_allow(client, biz_rows[0], "urgent_alerts"):
        return None
    if dedup_key and await _dedup_key_exists(
            client, business_id, dedup_key,
            hours=dedup_hours if dedup_hours is not None else URGENT_DEDUP_HOURS):
        return None

    payload_extra = dict(action_payload or {})
    if dedup_key:
        payload_extra["dedup_key"] = dedup_key

    return await _insert_notification(client, business_id, {
        **({"id": notification_id, "status": "unread"} if notification_id else {}),
        "type": "urgent_alert",
        "title": title[:200],
        "body": body[:2000],
        "priority": _normalize_priority(priority),
        "suggested_action": suggested_action,
        "action_payload": payload_extra or None,
        "related_contact_id": related_contact_id,
        "related_module_id": related_module_id,
        "related_session_id": related_session_id,
    })


async def _check_urgent(client, biz_id: str) -> Dict:
    """Polling check: scan recent activity for urgent triggers."""
    biz_rows = await _sb(client, "GET", f"/businesses?id=eq.{biz_id}&select=*&limit=1")
    if not biz_rows:
        return {"created": []}
    biz = biz_rows[0]
    if not await _settings_allow(client, biz, "urgent_alerts"):
        return {"skipped": "disabled"}

    now = datetime.now(timezone.utc)
    recent_cutoff = _z(now - timedelta(minutes=URGENT_LOOKBACK_MINUTES))
    soon_cutoff = _z(now + timedelta(minutes=SESSION_IMMINENT_MINUTES))
    created: List[Dict] = []

    # 1. Hot leads — EVERY inquiry door, not just the embeddable form.
    #
    # This filtered `event_type=eq.form_submit`, which only
    # intake_endpoint emits. A lead arriving through the composed site's
    # contact form or the site concierge could never trigger the alert,
    # and since lead_score was also only ever written by that same door,
    # the score test below excluded them a second time. Both halves are
    # fixed: lead_scoring now runs on all four doors, and this reads all
    # three inquiry event types.
    #
    # Booking is deliberately absent. Someone who already picked a time
    # is not a lead to chase today.
    hot_leads = await _sb(client, "GET",
        f"/events?business_id=eq.{biz_id}"
        f"&event_type=in.(form_submit,contact_form_submitted,concierge_lead_captured)"
        f"&created_at=gte.{recent_cutoff}&select=*,contacts(name,lead_score)&limit=10") or []
    for ev in hot_leads:
        contact = ev.get("contacts") or {}
        score = contact.get("lead_score")
        if score is None or score < 70:
            continue
        cid = ev.get("contact_id")
        dedup = f"hot_lead:{cid}"
        arrived = {
            "form_submit": "submitted an intake form",
            "contact_form_submitted": "used the contact form on your site",
            "concierge_lead_captured": "left their details with the site concierge",
        }.get(ev.get("event_type") or "", "reached out")
        # If the standing agent already drafted the reply (proposal_life),
        # the alert hands them the reply, not the contact — one thing to
        # read, one tap, never the alert AND the draft as two items.
        import proposal_life
        draft = await asyncio.to_thread(proposal_life.waiting_for_contact, biz_id, cid)
        body = f"{contact.get('name', 'New contact')} just {arrived} — lead score {score}. Worth a same-day reply."
        if draft:
            body += " Chief drafted the reply — it is waiting in your Approval Queue."
        alert = await create_urgent_alert(
            client, biz_id,
            title=f"Hot lead: {contact.get('name', 'unknown')}",
            body=body,
            dedup_key=dedup,
            suggested_action=("Open the reply" if draft else f"Open {contact.get('name', 'this contact')}"),
            action_payload=({"type": "navigate", "tab": "operate", "sub": "queue"} if draft else
                            {"type": "navigate", "tab": "operate", "sub": "contacts", "contact_id": cid}),
            related_contact_id=cid,
        )
        if alert:
            created.append({"trigger": "hot_lead", "notification_id": alert["id"]})

    # 2. Imminent sessions (start within 15 minutes, not yet alerted)
    imminent = await _sb(client, "GET",
        f"/sessions?business_id=eq.{biz_id}&status=eq.scheduled"
        f"&scheduled_for=gte.{_z(now)}&scheduled_for=lte.{soon_cutoff}"
        f"&select=id,title,scheduled_for,contact_id,contacts(name)&limit=5") or []
    for s in imminent:
        dedup = f"session_imminent:{s['id']}"
        cname = (s.get("contacts") or {}).get("name", "a contact")
        alert = await create_urgent_alert(
            client, biz_id,
            title=f"Session in 15 min: {s.get('title') or 'Upcoming'}",
            body=f"Your session with {cname} starts at {s.get('scheduled_for', '')[11:16]}. Need a quick prep brief?",
            dedup_key=dedup,
            priority="high",
            suggested_action="Prep me now",
            action_payload={"type": "run_agent", "agent": "session_prep"},
            related_contact_id=s.get("contact_id"),
            related_session_id=s["id"],
        )
        if alert:
            created.append({"trigger": "session_imminent", "notification_id": alert["id"]})

    return {"created": created, "checked_at": now.isoformat()}


# ═══════════════════════════════════════════════════════════════════════
# BATCH "FOR ALL" RUNNERS (used by APScheduler)
# ═══════════════════════════════════════════════════════════════════════

async def _all_active_business_ids(client) -> List[str]:
    rows = await _sb(client, "GET", "/businesses?is_active=eq.true&select=id&limit=200") or []
    return [r["id"] for r in rows]


async def urgent_candidates(client, now: Optional[datetime] = None) -> List[str]:
    """Businesses with something in the urgent window RIGHT NOW.

    _check_urgent is per-business and re-reads the business row twice
    (once itself, once inside create_urgent_alert). Running it blindly
    across every tenant every five minutes is hundreds of PostgREST
    round trips a minute to discover that almost nothing happened.

    Two platform-wide reads answer the same question instead, so a quiet
    tick costs two queries total and the per-business work only happens
    for tenants that actually have a new enquiry or an imminent session.
    """
    now = now or datetime.now(timezone.utc)
    # Z form — '+00:00' reads as a space in a PostgREST query string.
    recent = _z(now - timedelta(minutes=URGENT_LOOKBACK_MINUTES))
    soon = _z(now + timedelta(minutes=SESSION_IMMINENT_MINUTES))
    now_z = _z(now)

    events, sessions = await asyncio.gather(
        _sb(client, "GET",
            f"/events?event_type=in.(form_submit,contact_form_submitted,"
            f"concierge_lead_captured)&created_at=gte.{recent}"
            f"&select=business_id&limit=500"),
        _sb(client, "GET",
            f"/sessions?status=eq.scheduled&scheduled_for=gte.{now_z}"
            f"&scheduled_for=lte.{soon}&select=business_id&limit=500"),
    )
    seen = {str(r["business_id"]) for r in (events or []) if r.get("business_id")}
    seen |= {str(r["business_id"]) for r in (sessions or []) if r.get("business_id")}
    return sorted(seen)


# ─── the lead nobody answered ────────────────────────────────────────

# Hours a lead may wait before it is worth interrupting somebody about.
# Per-business override: settings.notifications.lead_response_hours.
LEAD_WAIT_HOURS = int(os.environ.get("LEAD_WAIT_ALERT_HOURS", "4"))

# The floor the platform-wide query uses. Per-business thresholds are
# applied in memory afterwards, so this only has to be lower than the
# lowest one anybody could sensibly set.
LEAD_WAIT_FLOOR_HOURS = 1

# Re-raising a standing condition hourly is how a notification surface
# gets muted. Once a day per business.
LEAD_WAIT_DEDUP_HOURS = 24

# Businesses do not store a timezone (see push_notifications), so the
# same UTC compromise applies here: 13:00-23:00 UTC is roughly 9am-7pm
# Eastern, 6am-4pm Pacific. Nobody needs to be told at three in the
# morning that a lead came in at midnight and is still waiting — and an
# alarm that goes off at 3am is an alarm that gets turned off.
LEAD_WAIT_QUIET_BEFORE_UTC = 13
LEAD_WAIT_QUIET_AFTER_UTC = 23


def _within_waking_hours(now: Optional[datetime] = None) -> bool:
    now = now or datetime.now(timezone.utc)
    return LEAD_WAIT_QUIET_BEFORE_UTC <= now.hour < LEAD_WAIT_QUIET_AFTER_UTC


def _hours_since(ts: Any, now: datetime) -> Optional[float]:
    if not isinstance(ts, str):
        return None
    try:
        at = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if not at.tzinfo:
        at = at.replace(tzinfo=timezone.utc)
    return (now - at).total_seconds() / 3600.0


async def unanswered_lead_sweep(now: Optional[datetime] = None) -> Dict:
    """Raise ONE alert per business for leads nobody has answered.

    Reads contacts.first_response_at, which lead_response.reconcile_tick
    materialises from the outbound record. Null means genuinely nobody
    has replied — not merely that this module has not looked.

    ONE ALERT PER BUSINESS, NOT ONE PER LEAD. A business with thirty
    leads waiting does not need thirty notifications; it needs to be
    told there are thirty and which one has waited longest. Per-lead
    alerts are how a surface stops being read.
    """
    now = now or datetime.now(timezone.utc)
    if not _within_waking_hours(now):
        return {"skipped": "quiet_hours", "hour_utc": now.hour}

    cutoff = _z(now - timedelta(hours=LEAD_WAIT_FLOOR_HOURS))
    async with httpx.AsyncClient() as client:
        waiting = await _sb(client, "GET",
            f"/contacts?status=eq.lead&first_response_at=is.null"
            f"&created_at=lte.{cutoff}"
            f"&select=id,name,business_id,created_at,lead_score,source"
            f"&order=created_at.asc&limit=1000") or []
        if not waiting:
            return {"businesses": 0, "alerts": 0}

        by_biz: Dict[str, List[Dict]] = {}
        for c in waiting:
            bid = str(c.get("business_id") or "")
            if bid:
                by_biz.setdefault(bid, []).append(c)

        active = set(await _all_active_business_ids(client))
        alerts = 0
        for bid, leads in by_biz.items():
            if bid not in active:
                continue
            try:
                biz_rows = await _sb(client, "GET",
                    f"/businesses?id=eq.{bid}&select=settings&limit=1") or []
                notif = ((biz_rows[0].get("settings") or {}).get("notifications")
                         or {}) if biz_rows else {}
                try:
                    threshold = float(notif.get("lead_response_hours")
                                      or LEAD_WAIT_HOURS)
                except (TypeError, ValueError):
                    threshold = float(LEAD_WAIT_HOURS)

                overdue = []
                for c in leads:
                    waited = _hours_since(c.get("created_at"), now)
                    if waited is not None and waited >= threshold:
                        overdue.append((waited, c))
                if not overdue:
                    continue
                overdue.sort(key=lambda x: -x[0])
                worst_hours, worst = overdue[0]

                name = worst.get("name") or "Someone"
                waited_txt = (f"{int(worst_hours)} hours"
                              if worst_hours < 48
                              else f"{int(worst_hours // 24)} days")
                if len(overdue) == 1:
                    title = f"{name} is still waiting"
                    body = (f"{name} came in {waited_txt} ago and nobody has "
                            f"replied yet.")
                else:
                    title = f"{len(overdue)} leads are still waiting"
                    body = (f"{len(overdue)} people have reached out and not "
                            f"heard back. {name} has been waiting the "
                            f"longest — {waited_txt}.")
                score = worst.get("lead_score")
                if isinstance(score, int) and score >= 70:
                    body += f" Their lead score is {score}."

                # A reply Chief already drafted for the longest-waiting
                # lead turns "nobody has replied" into "one tap sends it".
                import proposal_life
                draft = await asyncio.to_thread(
                    proposal_life.waiting_for_contact, bid, worst.get("id"))
                if draft:
                    body += " Chief has a reply drafted — one tap in your Approval Queue sends it."
                alert = await create_urgent_alert(
                    client, bid, title=title, body=body,
                    dedup_key=f"leads_waiting:{bid}",
                    dedup_hours=LEAD_WAIT_DEDUP_HOURS,
                    priority="high",
                    suggested_action=("Open the reply" if draft else f"Open {name}"),
                    action_payload=({"type": "navigate", "tab": "operate", "sub": "queue"} if draft else
                                    {"type": "navigate", "tab": "operate",
                                     "sub": "contacts",
                                     "contact_id": worst.get("id")}),
                    related_contact_id=worst.get("id"),
                )
                if alert:
                    alerts += 1
            except Exception as e:
                logger.exception(f"unanswered_lead_sweep failed for {bid}: {e}")

        return {"businesses": len(by_biz), "alerts": alerts,
                "waiting_total": len(waiting)}


async def check_urgent_for_all() -> Dict:
    """The tick behind the hot-lead alert and the 15-minute session
    warning. Runs every URGENT_LOOKBACK_MINUTES so nothing ages out of
    the window between passes."""
    async with httpx.AsyncClient() as client:
        candidates = await urgent_candidates(client)
        if not candidates:
            return {"candidates": 0, "checked": 0, "results": []}
        active = set(await _all_active_business_ids(client))
        results = []
        for bid in candidates:
            if bid not in active:
                continue
            try:
                results.append({"business_id": bid,
                                **await _check_urgent(client, bid)})
            except Exception as e:
                logger.exception(f"check_urgent failed for {bid}: {e}")
        return {"candidates": len(candidates), "checked": len(results),
                "results": results}


async def generate_morning_brief_for_all() -> Dict:
    async with httpx.AsyncClient() as client:
        ids = await _all_active_business_ids(client)
        results = []
        for bid in ids:
            try: results.append({"business_id": bid, **await _generate_morning_brief(client, bid)})
            except Exception as e: logger.exception(f"morning_brief failed for {bid}: {e}")
        return {"ran": len(ids), "results": results}


async def setup_brief_local_morning_tick(now: Optional[datetime] = None) -> Dict:
    """Hourly (:35). The setup brief on a launching business's own clock.

    The morning tick is 13:05 UTC for everyone: 9am in New York, 6am in
    Los Angeles, 3am in Honolulu. That compromise stands for the ordinary
    brief. But a business in its first days that told us its timezone
    gets its setup step in ITS morning, so this tick looks only at
    launching businesses (created inside the window, or trialing) with a
    timezone set, and asks for the setup brief of those whose local
    morning it is. Businesses without a timezone are the morning tick's.

    One platform read per hour when nobody is launching. The once-a-day
    cap is the brief's own, so a business already briefed today (by the
    morning tick or an earlier hour) costs one lookup and stops.
    """
    import setup_brief
    if not setup_brief.enabled():
        return {"skipped": "disabled"}
    now = now or datetime.now(timezone.utc)
    since = _z(now - timedelta(days=setup_brief.window_days() + 1))
    async with httpx.AsyncClient() as client:
        rows = await _sb(client, "GET",
            f"/businesses?is_active=eq.true"
            f"&or=(created_at.gte.{since},subscription_status.eq.trialing)"
            f"&select=id,settings&limit=500") or []
        due = [str(r["id"]) for r in rows
               if r.get("id") and setup_brief.local_tz(r) is not None
               and setup_brief.is_local_morning(r, now)]
        results = []
        for bid in due:
            try:
                results.append({"business_id": bid, **await _generate_morning_brief(
                    client, bid, setup_only=True, now=now)})
            except Exception as e:
                logger.exception(f"setup brief failed for {bid}: {e}")
        return {"candidates": len(rows), "due": len(due), "results": results}


async def generate_midday_ping_for_all() -> Dict:
    async with httpx.AsyncClient() as client:
        ids = await _all_active_business_ids(client)
        results = []
        for bid in ids:
            try: results.append({"business_id": bid, **await _generate_midday_ping(client, bid)})
            except Exception as e: logger.exception(f"midday_ping failed for {bid}: {e}")
        return {"ran": len(ids), "results": results}


async def generate_evening_summary_for_all() -> Dict:
    async with httpx.AsyncClient() as client:
        ids = await _all_active_business_ids(client)
        results = []
        for bid in ids:
            try: results.append({"business_id": bid, **await _generate_evening_summary(client, bid)})
            except Exception as e: logger.exception(f"evening_summary failed for {bid}: {e}")
        return {"ran": len(ids), "results": results}


# ═══════════════════════════════════════════════════════════════════════
# ROUTER
# ═══════════════════════════════════════════════════════════════════════

router = APIRouter(tags=["notifications"])


class NotifRequest(BaseModel):
    business_id: str


@router.post("/agents/notifications/morning-brief")
async def morning_brief(req: NotifRequest,
                        user: AuthedUser = Depends(require_user)):
    _require_access(req.business_id, user)
    async with httpx.AsyncClient() as client:
        return await _generate_morning_brief(client, req.business_id, on_demand=True)


@router.post("/agents/notifications/midday-ping")
async def midday_ping(req: NotifRequest,
                      user: AuthedUser = Depends(require_user)):
    _require_access(req.business_id, user)
    async with httpx.AsyncClient() as client:
        return await _generate_midday_ping(client, req.business_id)


@router.post("/agents/notifications/evening-summary")
async def evening_summary(req: NotifRequest,
                          user: AuthedUser = Depends(require_user)):
    _require_access(req.business_id, user)
    async with httpx.AsyncClient() as client:
        return await _generate_evening_summary(client, req.business_id)


@router.post("/agents/notifications/check-urgent")
async def check_urgent(req: NotifRequest,
                       user: AuthedUser = Depends(require_user)):
    _require_access(req.business_id, user)
    async with httpx.AsyncClient() as client:
        return await _check_urgent(client, req.business_id)


def _bearer(authorization: Any) -> str:
    """The caller's own token off the request (require_user has verified it)."""
    if not isinstance(authorization, str) or not authorization.lower().startswith("bearer "):
        return ""
    return authorization.split(" ", 1)[1].strip()


async def _run_as(handler, client, biz, action, user_id: str, as_login):
    """Run one of Chief's handlers for a tap. `as_login` None: the owner's
    tap, as it always ran. Otherwise (token, lane, who): the handler runs
    with that login bound the way chief_chat binds it, so the database's
    own row rules, the lane and every "who is asking" check see the person
    who tapped, and all of it is unbound again whatever happens."""
    if as_login is None:
        return await handler(client, biz, action)
    import chief_areas
    import chief_of_staff
    token, scope, who = as_login
    jwt_token = sb_clients.set_user_jwt(token)
    uid_token = chief_of_staff._TURN_USER_ID.set(user_id)
    lane_token = chief_areas.TURN.set(scope)
    who_token = chief_areas.WHO.set(who)
    try:
        return await handler(client, biz, action)
    finally:
        chief_areas.WHO.reset(who_token)
        chief_areas.TURN.reset(lane_token)
        chief_of_staff._TURN_USER_ID.reset(uid_token)
        sb_clients.reset_user_jwt(jwt_token)


@router.post("/agents/notifications/{notification_id}/act")
async def execute_notification_action(notification_id: str,
                                      user: AuthedUser = Depends(require_user),
                                      authorization: Optional[str] = Header(default=None)):
    """Execute the notification's stored action_payload via Chief's handlers.

    This is a real dispatcher into ACTION_HANDLERS — one of six — and it
    used to have no authentication, no authorization, no reversibility
    gate, and no audit row. All four are here now. Order is deliberate:
    read the notification to discover WHICH tenant it belongs to, then
    authorize the caller against that tenant before anything executes.

    A tap by anyone but the owner runs AS THAT LOGIN (2026-11-24): under
    their own sign-in, with them as the person in the turn and inside
    their lane, exactly as their chat turn with Chief would. Before, the
    handler ran here with no login at all, which every handler reads as
    "the server, acting for the owner": a seat that could write its own
    notification row (the tenant write policy lets it) could have Chief
    read back the owner's conversations, or act outside its lane.
    """
    async with httpx.AsyncClient() as client:
        rows = await _sb(client, "GET",
            f"/chief_notifications?id=eq.{notification_id}&limit=1&select=*")
        if not rows:
            raise HTTPException(404, "Notification not found")
        notif = rows[0]

        # AUTHORIZE before anything else runs. The notification names its
        # own business; the caller must hold a seat on it.
        biz = _require_access(str(notif.get("business_id") or ""), user)

        action = notif.get("action_payload") or {}
        atype = action.get("type")
        if not atype:
            raise HTTPException(400, "No action to execute")

        handler = ACTION_HANDLERS.get(atype)
        if not handler:
            raise HTTPException(400, f"Unknown action type: {atype}")

        # Reversibility gate. Clicking "Yes, do that" IS the approval, so
        # class C executes here exactly as it does in chat — but a BULK
        # verb fired from a notification is unattended blast radius with
        # one click behind it, and the registry says those are never
        # autonomy-eligible. Unknown verbs fail closed (registry drift).
        authorized_by = "notification_action"
        try:
            import action_registry
            if action_registry.is_bulk(atype):
                raise HTTPException(400,
                    "Bulk actions can't be fired from a notification — "
                    "open the screen and confirm the list.")
            cls = action_registry.classification(atype)
            if not cls:
                raise HTTPException(400, f"Unclassified action: {atype}")
            authorized_by = f"notification_action:{cls.get('reversibility') or cls.get('effect')}"
        except HTTPException:
            raise
        except Exception as e:
            logger.warning(f"[notif] registry check failed for {atype}: {e}")
            raise HTTPException(503, "Action safety check unavailable")

        # Whose tap this is. The owner's runs as it always has. Anyone
        # else's needs their own sign-in to run under, and stays in their
        # lane: refused here, in the words their chat would use.
        as_login = None
        if str(biz.get("owner_id") or "") != str(user.id):
            token = _bearer(authorization)
            if not token:
                raise HTTPException(401, "Sign in again to do that.")
            import chief_areas
            try:
                scope, who = await asyncio.to_thread(chief_areas.turn_for, str(biz.get("id")), str(user.id))
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[notif] lane read failed for {atype}: {e}")
                raise HTTPException(503, "Action safety check unavailable")
            why = chief_areas.refusal(atype, action, scope)
            if why:
                raise HTTPException(403, why)
            as_login = (token, scope, who)

        ok, err, result = True, None, None
        try:
            result = await _run_as(handler, client, biz, action, str(user.id), as_login)
        except Exception as e:
            ok, err = False, str(e)
            logger.exception(f"Action {atype} failed: {e}")
        finally:
            # This dispatcher had NO audit row before — a whole class of
            # actions happened with nothing recorded anywhere.
            try:
                import audit_log
                audit_log.record(
                    str(biz.get("id")), actor_type="user", actor_id=str(user.id),
                    verb=atype, ok=ok, error=err,
                    summary=(notif.get("title") or "")[:240],
                    payload={"notification_id": notification_id,
                             "authorized_by": authorized_by},
                    result=result, source="notification")
            except Exception:
                pass
        if not ok:
            raise HTTPException(500, f"Action failed: {err}")

        await _sb(client, "PATCH", f"/chief_notifications?id=eq.{notification_id}",
                  {"status": "acted_on"})

        return {"executed": True, "result": result}


@router.get("/agents/notifications/health")
async def notif_health():
    return {
        "status": "ok",
        "supabase_configured": bool(_supabase_url()),
        "anthropic_configured": bool(_anthropic_key()),
        "model": NOTIF_MODEL,
        "midday_lookback_hours": MIDDAY_LOOKBACK_HOURS,
        "evening_lookback_hours": EVENING_LOOKBACK_HOURS,
        "urgent_lookback_minutes": URGENT_LOOKBACK_MINUTES,
    }
