"""
growth_engine.py — Solutionist System Growth Engine

Three endpoints feed the GROW tab:
1. /agents/growth/briefing     — AI-generated weekly briefing (stored as insight)
2. /agents/growth/health-report — structured contact-health JSON (no AI)
3. /agents/growth/insights     — AI scans last 30d → 3-5 actionable insights

═══════════════════════════════════════════════════════════════════════
DEPLOYMENT
═══════════════════════════════════════════════════════════════════════

1. Drop into the Railway project alongside the other agent files.

2. In main.py:
       from growth_engine import router as growth_router
       app.include_router(growth_router)

3. Env vars (already set): SUPABASE_URL, SUPABASE_ANON, ANTHROPIC_API_KEY

Briefings are stored in `insights` with insight_type='observation' and
evidence.kind='weekly_briefing' so the client can distinguish them from
the general insights feed (the `insight_type` CHECK constraint does not
allow 'weekly_briefing' directly).
"""

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

import briefing_verticals
import llm_call
from fastapi import APIRouter, Depends, HTTPException
from auth_supabase import AuthedUser, require_user
from business_users_router import require_business_admin
from pydantic import BaseModel

# ═══════════════════════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════════════════════

# Sonnet 5.5 since 2026-10-07 (Sonnet 4.5 retires 2026-11-30). Haiku 5.5
# was tried and won only half the blind-graded cases (it lost three of
# four client drafts and got two insight figures wrong), so these stay on
# Sonnet. GROWTH_BRIEFING_MODEL / GROWTH_INSIGHTS_MODEL roll back without
# a deploy.
BRIEFING_MODEL = os.environ.get("GROWTH_BRIEFING_MODEL") or "claude-sonnet-5-5"
INSIGHTS_MODEL = os.environ.get("GROWTH_INSIGHTS_MODEL") or "claude-sonnet-5-5"
HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0)

BRIEFING_WINDOW_DAYS = 7
INSIGHTS_WINDOW_DAYS = 30

# Briefing action-generation caps
ACTION_CAP_AT_RISK = 3
ACTION_CAP_INACTIVE = 2
ACTION_CAP_SESSION_FOLLOWUP = 3
ACTION_TOTAL_CAP = 8
ACTION_DEDUP_DAYS = 7
INACTIVE_THRESHOLD_DAYS = 14
SESSION_LOOKBACK_DAYS = 14

VALID_CATEGORIES = {"revenue", "engagement", "churn", "opportunity", "operations", "content", "growth", "other"}
VALID_TYPES = {"observation", "suggestion", "alert", "milestone"}
VALID_PRIORITIES = {"urgent", "high", "medium", "low"}
VALID_ACTION_TYPES = {"email", "sms", "follow_up", "proposal", "invoice", "check_in", "onboarding", "alert", "other"}

CATEGORY_ALIASES = {"retention": "churn", "growth_ops": "operations", "marketing": "content"}

PAYMENT_EVENT_TYPES = ("payment_received", "giving_received", "donation_received", "deposit_paid", "balance_paid")

logger = logging.getLogger("growth_engine")
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] growth: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)


def _supabase_url(): return os.environ.get("SUPABASE_URL", "")
def _supabase_anon(): return os.environ.get("SUPABASE_ANON", "")
def _anthropic_key(): return os.environ.get("ANTHROPIC_API_KEY", "")


# ═══════════════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════════════

async def _sb(client, method: str, path: str, body=None):
    """RLS-readiness migration: delegates to sb_clients.sb_as_current_context.
    User JWT bound by the handler (via sb_clients.set_user_jwt) is forwarded.
    Falls back to service-role for server-initiated paths."""
    import sb_clients
    return await sb_clients.sb_as_current_context(
        client, method, path, body, allow_service_fallback=True,
    )




async def _call_claude(client: httpx.AsyncClient, system: str, user_msg: str,
                       model: str = BRIEFING_MODEL, max_tokens: int = 1200) -> str:
    key = _anthropic_key()
    if not key:
        return ""
    import model_ladder
    resp = await llm_call.apost(client, {
        "model": model, "max_tokens": max_tokens, "system": system,
        "messages": [{"role": "user", "content": user_msg}],
        **model_ladder.thinking_off_kwargs(model),
    }, timeout=HTTP_TIMEOUT, key=key)
    if resp.status_code >= 400:
        logger.warning(f"Claude error: {resp.status_code} {resp.text[:400]}")
        return ""
    data = resp.json()
    if data.get("stop_reason") == "refusal":
        return ""   # every caller already handles an empty reply
    return "".join(b.get("text", "") for b in data.get("content", [])
                   if isinstance(b, dict) and b.get("type") == "text").strip()


def _sum_amount(events: List[Dict]) -> float:
    total = 0.0
    for e in events:
        amt = (e.get("data") or {}).get("amount")
        if amt is not None:
            try: total += float(amt)
            except (TypeError, ValueError): pass
    return total


def _normalize_category(cat: str) -> str:
    cat = (cat or "").strip().lower()
    cat = CATEGORY_ALIASES.get(cat, cat)
    return cat if cat in VALID_CATEGORIES else "growth"


def _normalize_type(t: str) -> str:
    t = (t or "").strip().lower()
    return t if t in VALID_TYPES else "observation"


def _normalize_priority(p: str) -> str:
    p = (p or "").strip().lower()
    return p if p in VALID_PRIORITIES else "medium"


def _normalize_action_type(a: str) -> str:
    a = (a or "").strip().lower()
    return a if a in VALID_ACTION_TYPES else "other"


def _extract_json_block(text: str) -> Optional[Any]:
    """Pull the first JSON array or object out of a model response."""
    if not text:
        return None
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.DOTALL)
    candidate = fence.group(1).strip() if fence else text.strip()
    for start_ch, end_ch in (("[", "]"), ("{", "}")):
        s = candidate.find(start_ch)
        e = candidate.rfind(end_ch)
        if s >= 0 and e > s:
            try: return json.loads(candidate[s:e + 1])
            except json.JSONDecodeError: continue
    return None


# ═══════════════════════════════════════════════════════════════════════
# ENDPOINT: WEEKLY BRIEFING
# ═══════════════════════════════════════════════════════════════════════

class GrowthRequest(BaseModel):
    business_id: str


async def _gather_briefing_data(client: httpx.AsyncClient, biz: Dict) -> Dict:
    biz_id = biz["id"]
    now = datetime.now(timezone.utc)
    window_start = (now - timedelta(days=BRIEFING_WINDOW_DAYS)).isoformat()
    window_end = now.isoformat()
    upcoming_end = (now + timedelta(days=BRIEFING_WINDOW_DAYS)).isoformat()

    # New contacts in window
    new_contacts = await _sb(client, "GET",
        f"/contacts?business_id=eq.{biz_id}&created_at=gte.{window_start}"
        f"&select=id,name,status,source&limit=50"
    ) or []

    # Contacts at risk / thriving right now
    at_risk = await _sb(client, "GET",
        f"/contacts?business_id=eq.{biz_id}&health_score=lt.40"
        f"&status=in.(active,lead,vip)&select=id,name,health_score&limit=20"
    ) or []
    thriving = await _sb(client, "GET",
        f"/contacts?business_id=eq.{biz_id}&health_score=gt.70"
        f"&select=id,name,health_score&limit=10"
    ) or []

    # Events in window, bucketed by type
    events = await _sb(client, "GET",
        f"/events?business_id=eq.{biz_id}&created_at=gte.{window_start}"
        f"&select=event_type,data,created_at&limit=300"
    ) or []
    event_counts: Dict[str, int] = {}
    for ev in events:
        event_counts[ev["event_type"]] = event_counts.get(ev["event_type"], 0) + 1

    payment_events = [e for e in events if e["event_type"] in PAYMENT_EVENT_TYPES]
    payment_sum = _sum_amount(payment_events)

    # Agent queue activity. The onboarding welcome note is not a draft
    # anyone is waiting on, so week one's briefing does not count it.
    import onboarding_welcome
    queue_window = onboarding_welcome.without_welcome(await _sb(client, "GET",
        f"/agent_queue?business_id=eq.{biz_id}&created_at=gte.{window_start}"
        f"&select=status,{onboarding_welcome.SELECT_COLUMNS}&limit=300"
    )) or []
    drafts_by_agent: Dict[str, Dict[str, int]] = {}
    for q in queue_window:
        bucket = drafts_by_agent.setdefault(q["agent"], {"draft": 0, "approved": 0, "dismissed": 0, "sent": 0})
        bucket[q["status"]] = bucket.get(q["status"], 0) + 1

    # The briefing is saved where every login reads it: the owner's own suggestion is given to the model only
    # as action_proposals.OWNER_ONLY_WORDS, and the columns read to tell one never go.
    import action_proposals
    pending = action_proposals.shared_rows(onboarding_welcome.without_welcome(await _sb(client, "GET",
        f"/agent_queue?business_id=eq.{biz_id}&status=eq.draft"
        f"&select=id,action_type,subject,priority,{onboarding_welcome.SELECT_COLUMNS},channel,body"
        f"&order=priority.asc&limit=5"
    )), drop=("body", "channel"))

    # Sessions
    sessions_completed = await _sb(client, "GET",
        f"/sessions?business_id=eq.{biz_id}&status=eq.completed"
        f"&scheduled_for=gte.{window_start}&scheduled_for=lte.{window_end}"
        f"&select=id,title,scheduled_for&limit=50"
    ) or []
    sessions_upcoming = await _sb(client, "GET",
        f"/sessions?business_id=eq.{biz_id}&status=eq.scheduled"
        f"&scheduled_for=gte.{window_end}&scheduled_for=lte.{upcoming_end}"
        f"&select=id,title,scheduled_for&limit=50"
    ) or []

    # Vertical-aware sections (S12): the briefing resolves the business's
    # vertical INTERNALLY and reads that vertical's real tables — a lawyer's
    # deadline sweep reads deadlines, a therapist's practice review reads
    # scheduling+billing only. Nothing plumbed through the scheduler.
    # gather() never raises — a failed branch degrades to the generic
    # briefing ({"sections": []}), it does not take the briefing down.
    vertical_stats = await briefing_verticals.gather(_sb, client, biz)

    # A church's letter is about a church's week (church_weekly_briefing):
    # the Sunday counts, first-time guests, follow-up, the places still
    # open and what is coming, read from the church's own records. Read
    # off the event loop (they are sync, service-role reads); it never
    # raises, and a part that couldn't be read is left out, not zeroed.
    import church_follow_up
    church = church_follow_up.is_church(biz)
    church_week = None
    if church:
        import church_weekly_briefing
        church_week = await asyncio.to_thread(church_weekly_briefing.week, biz)

    return {
        "church": church, "church_week": church_week,
        "window_start": window_start, "window_end": window_end,
        "new_contacts": new_contacts, "new_contact_count": len(new_contacts),
        "at_risk": at_risk, "thriving": thriving,
        "event_counts": event_counts, "total_events": len(events),
        "payment_event_count": len(payment_events), "payment_sum": payment_sum,
        "drafts_by_agent": drafts_by_agent,
        "pending_items": pending,
        "sessions_completed_count": len(sessions_completed),
        "sessions_upcoming_count": len(sessions_upcoming),
        "sessions_upcoming": sessions_upcoming[:5],
        "vertical": vertical_stats,
    }


def _format_briefing_data_for_ai(stats: Dict) -> str:
    new_names = ", ".join(c["name"] for c in stats["new_contacts"][:5]) or "none"
    at_risk_names = ", ".join(f"{c['name']} ({c['health_score']})" for c in stats["at_risk"][:5]) or "none"
    thriving_names = ", ".join(f"{c['name']} ({c['health_score']})" for c in stats["thriving"][:5]) or "none"

    drafts_lines = []
    for agent, buckets in stats["drafts_by_agent"].items():
        total = sum(buckets.values())
        drafts_lines.append(f"- {agent}: {total} total ({buckets.get('approved',0)} approved, {buckets.get('draft',0)} pending, {buckets.get('dismissed',0)} dismissed)")

    pending_lines = [f"- [{p.get('priority','?')}] {p['agent']}/{p['action_type']}: {p.get('subject') or '(no subject)'}"
                     for p in stats["pending_items"][:5]]

    events_lines = [f"- {t}: {n}" for t, n in sorted(stats["event_counts"].items(), key=lambda kv: -kv[1])]

    vertical_block = briefing_verticals.format_for_ai(stats.get("vertical"))
    vertical_tail = f"\n{vertical_block}\n" if vertical_block else ""

    return f"""DATA WINDOW: last 7 days (ending {stats['window_end'][:10]})

NEW CONTACTS: {stats['new_contact_count']}
  {new_names}

AT-RISK CONTACTS (health < 40): {len(stats['at_risk'])}
  {at_risk_names}

THRIVING CONTACTS (health > 70): {len(stats['thriving'])}
  {thriving_names}

SESSIONS COMPLETED THIS WEEK: {stats['sessions_completed_count']}
SESSIONS UPCOMING (next 7 days): {stats['sessions_upcoming_count']}

PAYMENT ACTIVITY: {stats['payment_event_count']} events, ${stats['payment_sum']:.2f} total

EVENT BREAKDOWN:
{chr(10).join(events_lines) or '  (no events)'}

AGENT DRAFTS THIS WEEK:
{chr(10).join(drafts_lines) or '  (no draft activity)'}

TOP PENDING ITEMS NEEDING REVIEW:
{chr(10).join(pending_lines) or '  (queue empty)'}
{vertical_tail}"""


router = APIRouter(tags=["growth_engine"])


# ═══════════════════════════════════════════════════════════════════════
# BRIEFING ACTION GENERATION
# ═══════════════════════════════════════════════════════════════════════
#
# After the AI writes the briefing, this phase turns the data-driven
# problems into actual drafts queued for approval. The practitioner
# reads the letter, then finds the work already waiting for them.

def _money_tone_for(biz_type: str) -> str:
    if biz_type == "church":
        return "Be pastoral, never transactional about money. Frame it as stewardship and partnership."
    if biz_type == "nonprofit":
        return "Be appreciative and mission-focused."
    return "Warm but clear about the business relationship. Professional, not stiff."


def _days_since(iso_str: Optional[str]) -> Optional[int]:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - dt).days
    except (ValueError, TypeError):
        return None


async def _existing_draft(client: httpx.AsyncClient, biz_id: str, contact_id: str,
                          agent: str, action_type: str, cutoff_iso: str) -> Optional[Dict]:
    """Return the most recent matching row still waiting in Approvals (any
    age), or approved within the window, or None.

    A waiting draft of any age counts: one a week old fell outside the
    window and the client got a second identical draft (2026-10-08). The
    cutoff goes in the Z form: '+00:00' reads as a space in a PostgREST
    query string, and every one of these checks came back 400 and found
    nothing."""
    cutoff = cutoff_iso.replace("+00:00", "Z")
    rows = await _sb(client, "GET",
        f"/agent_queue?business_id=eq.{biz_id}&contact_id=eq.{contact_id}"
        f"&agent=eq.{agent}&action_type=eq.{action_type}"
        f"&or=(status.eq.draft,and(status.eq.approved,created_at.gte.{cutoff}))"
        f"&order=created_at.desc&limit=1&select=id,created_at"
    )
    return rows[0] if rows else None


async def _draft_nurture_check_in(client: httpx.AsyncClient, biz: Dict, contact: Dict,
                                  kind: str) -> Optional[Dict]:
    """kind = 'at-risk' or 'inactive'. Returns {subject, body, reasoning} or None."""
    biz_name = biz.get("name", "")
    biz_type = biz.get("type", "general")
    voice = biz.get("voice_profile") or {}
    practitioner = (biz.get("settings") or {}).get("practitioner_name", "the team")
    tone = voice.get("tone", "warm and professional")
    money_tone = _money_tone_for(biz_type)

    name = contact.get("name", "there")
    role = contact.get("role") or ""
    health = contact.get("health_score") or 0
    days = _days_since(contact.get("last_interaction"))
    days_str = f"{days} days ago" if days is not None else "quite some time ago"

    # One of a church's people is never "at-risk" with a "health score".
    import church_follow_up
    if church_follow_up.is_church(biz):
        import church_weekly_briefing as cwb
        sender = cwb.reader_of(biz) or "the church office"
        system_prompt, user_msg, reasoning = cwb.check_in_prompts(biz, contact, days, sender, tone)
        body = await _call_claude(client, system_prompt, user_msg, max_tokens=400)
        if not body:
            return None
        return {"subject": "Checking in" if kind == "at-risk" else "Thinking of you",
                "body": body, "reasoning": reasoning}

    system_prompt = f"""You are the Nurture Agent for {biz_name}. Draft a short re-engagement check-in from {practitioner} to {name}.

{money_tone}

Voice: "{tone}". Keep it under 4 sentences. Don't be aggressive or guilt-inducing. Sign off as {practitioner}."""

    if kind == "at-risk":
        user_msg = (f"Contact: {name}{f' ({role})' if role else ''}\n"
                    f"Health score is {health} (at-risk). Last interaction was {days_str}.\n\n"
                    f"Draft a gentle, low-pressure check-in to re-open the conversation.")
    else:
        user_msg = (f"Contact: {name}{f' ({role})' if role else ''}\n"
                    f"Last interaction was {days_str}. Nothing urgent, but worth staying connected.\n\n"
                    f"Draft a brief, warm check-in.")

    body = await _call_claude(client, system_prompt, user_msg, max_tokens=400)
    if not body:
        return None

    subject = ("Checking in" if kind == "at-risk"
               else "Thinking of you")
    reasoning = (f"{kind} nurture: health={health}, last_interaction={days_str}. "
                 f"Drafted by Growth Engine during weekly briefing.")
    return {"subject": subject, "body": body, "reasoning": reasoning}


async def _draft_session_followup(client: httpx.AsyncClient, biz: Dict, contact: Dict,
                                  session: Dict) -> Optional[Dict]:
    biz_name = biz.get("name", "")
    biz_type = biz.get("type", "general")
    voice = biz.get("voice_profile") or {}
    practitioner = (biz.get("settings") or {}).get("practitioner_name", "the team")
    tone = voice.get("tone", "warm and professional")
    money_tone = _money_tone_for(biz_type)

    name = contact.get("name", "there")
    session_title = session.get("title") or "our recent session"
    session_notes = (session.get("notes") or "")[:400]

    # A church has meetings, not sessions.
    import church_follow_up
    if church_follow_up.is_church(biz):
        import church_weekly_briefing as cwb
        sender = cwb.reader_of(biz) or "the church office"
        system_prompt, user_msg, subject, reasoning = cwb.meeting_followup_prompts(
            biz, contact, session.get("title") or "", session_notes, sender, tone)
        body = await _call_claude(client, system_prompt, user_msg, max_tokens=400)
        if not body:
            return None
        return {"subject": subject, "body": body, "reasoning": reasoning}

    system_prompt = f"""You are the Session Agent for {biz_name}. Draft a follow-up message from {practitioner} to {name} after the session they just completed.

{money_tone}

Voice: "{tone}". Keep it under 5 sentences. Reference the session concretely. Include one specific next step or question. Sign off as {practitioner}."""

    user_msg = (f"Contact: {name}\n"
                f"Session: {session_title}\n"
                f"Session notes: {session_notes or '(none recorded)'}\n\n"
                f"Draft a follow-up message.")

    body = await _call_claude(client, system_prompt, user_msg, max_tokens=400)
    if not body:
        return None

    return {
        "subject": f"Following up on {session_title}",
        "body": body,
        "reasoning": f"Session follow-up generated by Growth Engine during weekly briefing. Session: {session_title}.",
    }


async def _generate_briefing_actions(client: httpx.AsyncClient, biz: Dict) -> Dict:
    """Generate drafts for actionable items. Returns action records + counts."""
    biz_id = biz["id"]

    # Vertical wall: a therapist's briefing is ADMIN ONLY — its autopilot
    # job promises "never client outreach", and every draft this phase
    # creates (check-ins, session follow-ups) IS client outreach. Suppress
    # the whole phase rather than filtering item-by-item, so a new draft
    # type added below can never leak through for this vertical.
    if briefing_verticals.outreach_restricted(biz.get("type")):
        return {"actions": [], "total_created": 0, "total_skipped": 0,
                "pending_proposals_count": 0, "outreach_suppressed": True}

    now = datetime.now(timezone.utc)
    dedup_cutoff = (now - timedelta(days=ACTION_DEDUP_DAYS)).isoformat()

    actions: List[Dict] = []
    total_created = 0
    total_skipped = 0

    def _cap_reached() -> bool:
        return (total_created + total_skipped) >= ACTION_TOTAL_CAP

    # A child gets no automated note from an adult at their church, and a
    # failed read of who is a child stops the check-ins for this briefing.
    import church_families
    import church_follow_up
    church = church_follow_up.is_church(biz)
    minors = await asyncio.to_thread(church_families.minor_ids, str(biz_id)) if church else set()

    def _is_minor(c: Dict) -> bool:
        return church and church_families.is_minor(c, minors)

    def _why(c: Dict, business_words: str) -> str:
        """Why this draft exists, as the briefing page shows it. A church
        reads how long since anything was recorded, never a score."""
        if not church:
            return business_words
        import church_weekly_briefing
        return church_weekly_briefing.recorded_words(_days_since(c.get("last_interaction")))

    # ── 1. At-risk contacts (health < 40) ─────────────────────────────
    at_risk = [] if minors is None else await _sb(client, "GET",
        f"/contacts?business_id=eq.{biz_id}&health_score=lt.40"
        f"&status=in.(active,lead,vip)&order=health_score.asc&limit={ACTION_CAP_AT_RISK}"
        f"&select=id,name,role,health_score,last_interaction,metadata,birthdate,tags"
    ) or []

    import contact_fields
    for c in at_risk:
        if _cap_reached(): break
        # An unsubscribe holds: no automated check-in is drafted for them.
        if contact_fields.email_opted_out(c) or _is_minor(c):
            continue
        existing = await _existing_draft(client, biz_id, c["id"], "nurture", "check_in", dedup_cutoff)
        if existing:
            actions.append({
                "kind": "already_queued", "agent": "nurture", "action_type": "check_in",
                "contact_id": c["id"], "contact_name": c["name"],
                "queue_id": existing["id"], "existing_created_at": existing["created_at"],
                "reason": _why(c, f"health {c.get('health_score')}"),
            })
            total_skipped += 1
            continue

        draft = await _draft_nurture_check_in(client, biz, c, kind="at-risk")
        if not draft:
            logger.warning(f"Draft failed for at-risk contact {c.get('name')}")
            continue

        priority = "high" if (c.get("health_score") or 0) < 20 else "medium"
        inserted = await _sb(client, "POST", "/agent_queue", {
            "business_id": biz_id, "contact_id": c["id"],
            "agent": "nurture", "action_type": "check_in",
            "subject": draft["subject"], "body": draft["body"],
            "channel": "email", "status": "draft",
            "priority": priority,
            "ai_reasoning": draft["reasoning"], "ai_model": BRIEFING_MODEL,
        })
        if inserted and isinstance(inserted, list) and inserted:
            actions.append({
                "kind": "created", "agent": "nurture", "action_type": "check_in",
                "contact_id": c["id"], "contact_name": c["name"],
                "queue_id": inserted[0]["id"],
                "reason": _why(c, f"health {c.get('health_score')}"),
            })
            total_created += 1

    # ── 2. Inactive contacts (health >= 40, no contact in 14+ days) ───
    inactive_cutoff = (now - timedelta(days=INACTIVE_THRESHOLD_DAYS)).isoformat()
    inactive = [] if minors is None else await _sb(client, "GET",
        f"/contacts?business_id=eq.{biz_id}&health_score=gte.40"
        f"&status=in.(active,lead,vip)"
        f"&last_interaction=lt.{inactive_cutoff}"
        f"&order=last_interaction.asc&limit={ACTION_CAP_INACTIVE}"
        f"&select=id,name,role,health_score,last_interaction,metadata,birthdate,tags"
    ) or []

    for c in inactive:
        if _cap_reached(): break
        if contact_fields.email_opted_out(c) or _is_minor(c):
            continue
        existing = await _existing_draft(client, biz_id, c["id"], "nurture", "check_in", dedup_cutoff)
        if existing:
            actions.append({
                "kind": "already_queued", "agent": "nurture", "action_type": "check_in",
                "contact_id": c["id"], "contact_name": c["name"],
                "queue_id": existing["id"], "existing_created_at": existing["created_at"],
                "reason": _why(c, f"{_days_since(c.get('last_interaction'))}d inactive"),
            })
            total_skipped += 1
            continue

        draft = await _draft_nurture_check_in(client, biz, c, kind="inactive")
        if not draft:
            logger.warning(f"Draft failed for inactive contact {c.get('name')}")
            continue

        inserted = await _sb(client, "POST", "/agent_queue", {
            "business_id": biz_id, "contact_id": c["id"],
            "agent": "nurture", "action_type": "check_in",
            "subject": draft["subject"], "body": draft["body"],
            "channel": "email", "status": "draft", "priority": "medium",
            "ai_reasoning": draft["reasoning"], "ai_model": BRIEFING_MODEL,
        })
        if inserted and isinstance(inserted, list) and inserted:
            actions.append({
                "kind": "created", "agent": "nurture", "action_type": "check_in",
                "contact_id": c["id"], "contact_name": c["name"],
                "queue_id": inserted[0]["id"],
                "reason": _why(c, f"{_days_since(c.get('last_interaction'))}d inactive"),
            })
            total_created += 1

    # ── 3. Completed sessions needing follow-ups ──────────────────────
    session_cutoff = (now - timedelta(days=SESSION_LOOKBACK_DAYS)).isoformat()
    sessions = await _sb(client, "GET",
        f"/sessions?business_id=eq.{biz_id}&status=eq.completed"
        f"&scheduled_for=gte.{session_cutoff}"
        f"&order=scheduled_for.desc&limit={ACTION_CAP_SESSION_FOLLOWUP}"
        f"&select=id,title,scheduled_for,contact_id,notes"
    ) or []

    for s in sessions:
        if _cap_reached(): break
        cid = s.get("contact_id")
        if not cid:
            continue

        existing = await _existing_draft(client, biz_id, cid, "session", "follow_up", dedup_cutoff)
        if existing:
            # Need the contact name for display
            contact_rows = await _sb(client, "GET",
                f"/contacts?id=eq.{cid}&select=id,name&limit=1") or []
            name = contact_rows[0]["name"] if contact_rows else "a contact"
            actions.append({
                "kind": "already_queued", "agent": "session", "action_type": "follow_up",
                "contact_id": cid, "contact_name": name,
                "queue_id": existing["id"], "existing_created_at": existing["created_at"],
                "reason": s.get("title") or "session",
            })
            total_skipped += 1
            continue

        contact_rows = await _sb(client, "GET",
            f"/contacts?id=eq.{cid}&select=id,name,role&limit=1") or []
        if not contact_rows:
            continue
        contact = contact_rows[0]

        draft = await _draft_session_followup(client, biz, contact, s)
        if not draft:
            logger.warning(f"Session follow-up draft failed for {contact.get('name')}")
            continue

        inserted = await _sb(client, "POST", "/agent_queue", {
            "business_id": biz_id, "contact_id": cid,
            "agent": "session", "action_type": "follow_up",
            "subject": draft["subject"], "body": draft["body"],
            "channel": "email", "status": "draft", "priority": "medium",
            "ai_reasoning": draft["reasoning"], "ai_model": BRIEFING_MODEL,
        })
        if inserted and isinstance(inserted, list) and inserted:
            actions.append({
                "kind": "created", "agent": "session", "action_type": "follow_up",
                "contact_id": cid, "contact_name": contact["name"],
                "queue_id": inserted[0]["id"],
                "reason": s.get("title") or "completed session",
            })
            total_created += 1

    # ── 4. Pending proposals — count only ─────────────────────────────
    pending = await _sb(client, "GET",
        f"/agent_queue?business_id=eq.{biz_id}&agent=eq.contract"
        f"&action_type=eq.proposal&status=eq.draft&select=id&limit=50"
    ) or []

    return {
        "actions": actions,
        "total_created": total_created,
        "total_skipped": total_skipped,
        "pending_proposals_count": len(pending),
    }


def _format_actions_section(actions: List[Dict], pending_proposals_count: int) -> str:
    """Programmatically build the 'Actions I've Queued For You' markdown section.
    Returns '' when there's nothing to show."""
    if not actions and pending_proposals_count == 0:
        return ""

    lines = ["## Actions I've Queued For You"]
    for a in actions:
        name = a.get("contact_name") or "a contact"
        if a["kind"] == "created":
            if a["agent"] == "nurture":
                detail = f" ({a['reason']})" if a.get("reason") else ""
                lines.append(f"- Drafted a check-in email for {name}{detail} → waiting in your Queue")
            elif a["agent"] == "session":
                lines.append(f"- Drafted a follow-up for your session with {name} → waiting in your Queue")
            else:
                lines.append(f"- Drafted a {a.get('action_type', 'message')} for {name} → waiting in your Queue")
        elif a["kind"] == "already_queued":
            existing_days = _days_since(a.get("existing_created_at"))
            when = (f"{existing_days}d ago" if existing_days and existing_days > 0
                    else "earlier today")
            verb = "follow-up" if a.get("action_type") == "follow_up" else "check-in"
            lines.append(f"- A {verb} for {name} is already in your Queue from {when}")

    if pending_proposals_count > 0:
        s = "s" if pending_proposals_count != 1 else ""
        verb = "are" if pending_proposals_count != 1 else "is"
        lines.append(f"- {pending_proposals_count} proposal{s} {verb} already in your Queue from earlier this week")

    lines.append("")
    lines.append("Open your Queue to review and approve these actions.")
    return "\n".join(lines)


# What the business letter reads that a church's letter never says or
# hands back: payments (giving), names, health scores.
_NOT_A_CHURCHS = frozenset({
    "new_contacts", "at_risk", "thriving", "event_counts", "total_events",
    "payment_event_count", "payment_sum", "church_vertical_block", "vertical_shown",
})


async def run_growth_briefing(business_id: str) -> Dict[str, Any]:
    async with httpx.AsyncClient() as client:
        businesses = await _sb(client, "GET", f"/businesses?id=eq.{business_id}&select=*&limit=1")
        if not businesses:
            raise HTTPException(404, "Business not found")
        biz = businesses[0]
        biz_name = biz.get("name", "your business")
        voice = biz.get("voice_profile") or {}
        practitioner = (biz.get("settings") or {}).get("practitioner_name", "the practitioner")
        voice_tone = voice.get("tone", "warm and direct")

        stats = await _gather_briefing_data(client, biz)

        window_end_dt = datetime.fromisoformat(stats["window_end"].replace("Z", "+00:00"))
        window_start_dt = datetime.fromisoformat(stats["window_start"].replace("Z", "+00:00"))
        date_range = (
            f"{window_start_dt.strftime('%B')} {window_start_dt.day} – "
            f"{window_end_dt.strftime('%B')} {window_end_dt.day}, {window_end_dt.year}"
        )

        system_prompt = f"""You are the Growth Intelligence Engine for {biz_name}. Write a weekly briefing TO {practitioner} in their voice.

Voice: {voice_tone}. Voice profile details: {json.dumps(voice)[:600]}

Structure the briefing EXACTLY as five markdown sections with these exact headers:

## The Headline
One sentence capturing the most important thing that happened this week.

## Wins This Week
2-3 specific positive things (new contacts, sessions completed, proposals approved, payments received). Use bullet points.

## Needs Your Attention
2-3 things {practitioner} should focus on (disengaged contacts, pending approvals, overdue follow-ups). Use bullet points. Be specific — name names when possible.

## By The Numbers
Key metrics in a quick scannable format. Use bullet points with bold labels like **New contacts:** N.

## This Week's Focus
One specific recommendation for what to prioritize this week, grounded in the data.

Rules:
- Keep total length under 400 words.
- Warm, direct, actionable. No fluff. No corporate hedging.
- Sound like a trusted advisor over morning coffee, not a software report.
- Do NOT invent data. Only reference facts in the stats below.
- Every number in the stats is precomputed from a real query. Repeat numbers EXACTLY as given — never compute, extrapolate, total, or invent a number.
- If a VERTICAL SECTIONS block appears in the stats, its detail is appended to the briefing verbatim after your letter — reference its numbers in your five sections when they matter, but do NOT reproduce those sections or their headers yourself.
- Address {practitioner} by name at least once."""

        user_msg = _format_briefing_data_for_ai(stats)

        # A church's letter: its own instructions and its own facts
        # (church_weekly_briefing). Same model, same one call. Of the
        # vertical sections only the deadline boards carry over (a
        # church's Grants); the people and roster lines are said by the
        # church's own week, in a church's words.
        church = bool(stats.get("church"))
        if church:
            import church_weekly_briefing as cwb
            vertical = stats.get("vertical") or {}
            stats["vertical_shown"] = {**vertical, "sections": [
                sec for sec in (vertical.get("sections") or []) if sec.get("key") == "pipeline"]}
            stats["church_vertical_block"] = briefing_verticals.format_for_ai(stats["vertical_shown"])
            system_prompt = cwb.system_prompt(biz)
            user_msg = cwb.facts(stats)

        body = await _call_claude(client, system_prompt, user_msg, model=BRIEFING_MODEL, max_tokens=1400)

        body_fallback = not body
        if body_fallback and church:
            body = cwb.fallback_body()
        elif body_fallback:
            body = ("## The Headline\n"
                    "Briefing text unavailable — but here are the actions I've queued based on your data.\n\n"
                    "## By The Numbers\n"
                    f"- **New contacts:** {stats['new_contact_count']}\n"
                    f"- **At-risk contacts:** {len(stats['at_risk'])}\n"
                    f"- **Sessions completed:** {stats['sessions_completed_count']}\n"
                    f"- **Pending drafts:** {len(stats['pending_items'])}\n")

        # ── Vertical sections (deterministic — the numbers are ours) ──
        # Rendered from the same precomputed data the model saw. The
        # letter above is the model's; these lines never are, so a
        # deadline date cannot be paraphrased into a different date.
        if church:
            # The church's numbers, places still open and calendar, printed
            # as read; then its deadline boards.
            for block in (cwb.numbers_markdown(stats),
                          briefing_verticals.format_markdown(stats.get("vertical_shown"))):
                if block:
                    body = body.rstrip() + "\n\n" + block + "\n"
        else:
            vertical_section = briefing_verticals.format_markdown(stats.get("vertical"))
            if vertical_section:
                body = body.rstrip() + "\n\n" + vertical_section + "\n"

        # ── Action generation phase ───────────────────────────────────
        try:
            action_result = await _generate_briefing_actions(client, biz)
        except Exception as e:
            logger.exception(f"Action generation failed: {e}")
            action_result = {"actions": [], "total_created": 0, "total_skipped": 0, "pending_proposals_count": 0}

        actions_section = (
            cwb.actions_markdown(action_result["actions"], action_result["pending_proposals_count"], _days_since)
            if church else
            _format_actions_section(action_result["actions"], action_result["pending_proposals_count"]))
        if actions_section:
            body = body.rstrip() + "\n\n" + actions_section + "\n"

        title = f"Weekly Briefing — {date_range}"
        insight = await _sb(client, "POST", "/insights", {
            "business_id": business_id,
            "category": "growth",
            "insight_type": "observation",
            "title": title,
            "body": body,
            "priority": "medium",
            "evidence": {
                "kind": "weekly_briefing",
                "window_start": stats["window_start"],
                "window_end": stats["window_end"],
                "body_fallback": body_fallback,
                # One letter is kept for the whole church and the page opens
                # to logins that never see giving or the roll: a church's
                # kept numbers are its week's counts and nothing else.
                "stats": ({
                    "sessions_completed": stats["sessions_completed_count"],
                    "sessions_upcoming": stats["sessions_upcoming_count"],
                    "drafts_by_agent": stats["drafts_by_agent"],
                } if church else {
                    "new_contacts": stats["new_contact_count"],
                    "at_risk": len(stats["at_risk"]),
                    "thriving": len(stats["thriving"]),
                    "sessions_completed": stats["sessions_completed_count"],
                    "sessions_upcoming": stats["sessions_upcoming_count"],
                    "payment_sum": stats["payment_sum"],
                    "event_counts": stats["event_counts"],
                    "drafts_by_agent": stats["drafts_by_agent"],
                }),
                **({"church_week": stats.get("church_week")} if church else {}),
                "vertical": stats.get("vertical"),
                "outreach_suppressed": bool(action_result.get("outreach_suppressed")),
                "actions_generated": action_result["actions"],
                "total_actions_created": action_result["total_created"],
                "total_actions_skipped": action_result["total_skipped"],
                "pending_proposals_count": action_result["pending_proposals_count"],
            },
        })

        stored = insight[0] if isinstance(insight, list) and insight else None
        return {
            "insight_id": stored["id"] if stored else None,
            "title": title,
            "body": body,
            "date_range": date_range,
            # Handed back to whoever pressed the button: for a church, never
            # the payment lines or the names the business letter read.
            "stats": ({k: v for k, v in stats.items() if k not in _NOT_A_CHURCHS}
                      if church else stats),
            "actions_generated": action_result["total_created"],
            "actions_skipped": action_result["total_skipped"],
            "pending_proposals": action_result["pending_proposals_count"],
            "actions": action_result["actions"],
        }


# ═══════════════════════════════════════════════════════════════════════
# ENDPOINT: HEALTH REPORT (structured, no AI)
# ═══════════════════════════════════════════════════════════════════════

def _bucket_of(score: int) -> str:
    if score <= 20: return "0-20"
    if score <= 40: return "21-40"
    if score <= 60: return "41-60"
    if score <= 80: return "61-80"
    return "81-100"


@router.post("/agents/growth/health-report")
async def growth_health_report(req: GrowthRequest,
                               user: AuthedUser = Depends(require_user)):
    """Admin only. Reads the whole contact book's health."""
    require_business_admin(req.business_id, user)
    async with httpx.AsyncClient() as client:
        contacts = await _sb(client, "GET",
            f"/contacts?business_id=eq.{req.business_id}"
            f"&select=id,name,role,status,health_score,last_interaction&limit=1000"
        ) or []

        by_status = {"active": 0, "lead": 0, "vip": 0, "inactive": 0, "churned": 0}
        distribution = {"0-20": 0, "21-40": 0, "41-60": 0, "61-80": 0, "81-100": 0}
        scores: List[int] = []
        at_risk: List[Dict] = []
        thriving: List[Dict] = []
        now = datetime.now(timezone.utc)

        for c in contacts:
            score = int(c.get("health_score") or 0)
            status = c.get("status") or "active"
            if status in by_status:
                by_status[status] += 1
            distribution[_bucket_of(score)] += 1
            scores.append(score)

            days_since = None
            if c.get("last_interaction"):
                try:
                    dt = datetime.fromisoformat(c["last_interaction"].replace("Z", "+00:00"))
                    days_since = (now - dt).days
                except (ValueError, TypeError):
                    days_since = None

            if score < 40:
                at_risk.append({
                    "contact_id": c["id"], "name": c.get("name"),
                    "health_score": score, "status": status,
                    "days_since_last_interaction": days_since,
                })
            elif score > 80:
                thriving.append({
                    "contact_id": c["id"], "name": c.get("name"),
                    "health_score": score, "status": status,
                })

        at_risk.sort(key=lambda x: x["health_score"])
        thriving.sort(key=lambda x: -x["health_score"])

        avg = round(sum(scores) / len(scores), 1) if scores else 0.0

        return {
            "total_contacts": len(contacts),
            "by_status": by_status,
            "average_health": avg,
            "distribution": distribution,
            "at_risk": at_risk[:15],
            "thriving": thriving[:10],
            "contacts": contacts,
        }


# ═══════════════════════════════════════════════════════════════════════
# ENDPOINT: INSIGHTS (AI pattern/anomaly/opportunity detection)
# ═══════════════════════════════════════════════════════════════════════

async def forecast_revenue(client: httpx.AsyncClient, biz_id: str) -> Optional[Dict[str, Any]]:
    """Predict next month's revenue using a weighted moving average of
    the last 6 months plus an assumed conversion of the current
    pipeline. Returns None when there isn't enough history (< 3 paid
    invoices) — let callers render a "not enough data yet" state.

    Output:
      {
        "forecast_next_month": int,         # blended forecast
        "current_month_pace":  int,         # straight-line projection
        "current_month_actual": int,        # collected so far this month
        "pipeline_total":      int,         # outstanding sent/viewed invoices
        "trend":               "up"|"down"|"steady",
        "monthly_history":     [{"month": "YYYY-MM", "revenue": float}, ...],
      }
    """
    now = datetime.now(timezone.utc)
    six_months_ago = (now - timedelta(days=180)).isoformat().replace('+00:00', 'Z')
    paid_rows = await _sb(client, "GET",
        f"/invoices?business_id=eq.{biz_id}&status=eq.paid&paid_at=gte.{six_months_ago}"
        f"&select=total,paid_at&limit=500"
    ) or []

    if len(paid_rows) < 3:
        return None

    monthly: Dict[str, float] = {}
    for inv in paid_rows:
        month = (inv.get("paid_at") or "")[:7]
        if not month:
            continue
        monthly[month] = monthly.get(month, 0.0) + float(inv.get("total") or 0)

    months_sorted = sorted(monthly.items())
    values = [v for _, v in months_sorted]

    # Weighted moving average — recent months count more.
    if len(values) >= 3:
        weights = list(range(1, len(values) + 1))
        weighted_sum = sum(v * w for v, w in zip(values, weights))
        weight_total = sum(weights)
        forecast = weighted_sum / weight_total if weight_total else 0.0
    else:
        forecast = sum(values) / max(len(values), 1)

    # Pipeline (sent + viewed invoices) — assume ~70% converts.
    pipeline_rows = await _sb(client, "GET",
        f"/invoices?business_id=eq.{biz_id}&status=in.(sent,viewed)&select=total&limit=200"
    ) or []
    pipeline_total = sum(float(i.get("total") or 0) for i in pipeline_rows)
    pipeline_contribution = pipeline_total * 0.7

    # Blend the two signals.
    adjusted_forecast = forecast * 0.6 + pipeline_contribution * 0.4

    # Current-month pace via straight-line projection.
    this_month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat().replace('+00:00', 'Z')
    this_month_rows = await _sb(client, "GET",
        f"/invoices?business_id=eq.{biz_id}&status=eq.paid&paid_at=gte.{this_month_start}"
        f"&select=total&limit=500"
    ) or []
    current_month_total = sum(float(i.get("total") or 0) for i in this_month_rows)
    day_of_month = now.day
    days_in_month = 30
    pace = (current_month_total / max(day_of_month, 1)) * days_in_month

    # Trend
    trend = "steady"
    if len(values) >= 2:
        if values[-1] > values[-2] * 1.05:
            trend = "up"
        elif values[-1] < values[-2] * 0.95:
            trend = "down"

    return {
        "forecast_next_month": round(adjusted_forecast),
        "current_month_pace": round(pace),
        "current_month_actual": round(current_month_total),
        "pipeline_total": round(pipeline_total),
        "trend": trend,
        "monthly_history": [{"month": m, "revenue": round(v, 2)} for m, v in months_sorted],
    }


async def _gather_cross_domain_data(client: httpx.AsyncClient, biz_id: str) -> Dict[str, Any]:
    """Build per-contact profiles spanning contacts, sessions, invoices,
    and engagement events. The insights generator uses these to find
    correlations the practitioner can't see looking at one tab at a time."""
    contacts = await _sb(client, "GET",
        f"/contacts?business_id=eq.{biz_id}&select=id,name,status,health_score,source,created_at,last_interaction&limit=500"
    ) or []
    sessions = await _sb(client, "GET",
        f"/sessions?business_id=eq.{biz_id}&select=contact_id,status,scheduled_for&limit=1000"
    ) or []
    invoices = await _sb(client, "GET",
        f"/invoices?business_id=eq.{biz_id}&select=contact_id,total,status,paid_at,due_date,sent_at&limit=1000"
    ) or []
    events = await _sb(client, "GET",
        f"/events?business_id=eq.{biz_id}&order=created_at.desc&limit=500&select=contact_id,event_type,data,created_at"
    ) or []

    now = datetime.now(timezone.utc)
    profiles: Dict[str, Dict[str, Any]] = {}

    for c in contacts:
        cid = c.get("id")
        if not cid:
            continue
        c_sessions = [s for s in sessions if s.get("contact_id") == cid]
        c_invoices = [i for i in invoices if i.get("contact_id") == cid]
        c_events = [e for e in events if e.get("contact_id") == cid]

        # days_as_client = days since contact created
        days_as_client = 0
        try:
            created = datetime.fromisoformat((c.get("created_at") or now.isoformat()).replace("Z", "+00:00"))
            days_as_client = max(0, (now - created).days)
        except (ValueError, TypeError):
            days_as_client = 0

        # avg days from sent_at -> paid_at on paid invoices
        pay_lags: List[int] = []
        for inv in c_invoices:
            if inv.get("status") != "paid":
                continue
            sent = inv.get("sent_at")
            paid = inv.get("paid_at")
            if not sent or not paid:
                continue
            try:
                sd = datetime.fromisoformat(sent.replace("Z", "+00:00"))
                pd = datetime.fromisoformat(paid.replace("Z", "+00:00"))
                pay_lags.append(max(0, (pd - sd).days))
            except (ValueError, TypeError):
                continue
        avg_pay_lag = round(sum(pay_lags) / len(pay_lags), 1) if pay_lags else None

        profiles[cid] = {
            "name": c.get("name"),
            "status": c.get("status"),
            "health": c.get("health_score"),
            "source": c.get("source"),
            "days_as_client": days_as_client,
            "sessions_completed": sum(1 for s in c_sessions if s.get("status") == "completed"),
            "sessions_noshow": sum(1 for s in c_sessions if s.get("status") == "no_show"),
            "sessions_scheduled": sum(1 for s in c_sessions if s.get("status") == "scheduled"),
            "total_invoiced": round(sum(float(i.get("total") or 0) for i in c_invoices), 2),
            "total_paid": round(sum(float(i.get("total") or 0) for i in c_invoices if i.get("status") == "paid"), 2),
            "invoices_overdue": sum(
                1 for i in c_invoices
                if i.get("status") in ("sent", "viewed")
                and i.get("due_date")
                and (lambda d: d.date() < now.date() if d else False)(_safe_dt(i.get("due_date")))
            ),
            "avg_pay_lag_days": avg_pay_lag,
            "emails_sent": sum(1 for e in c_events if e.get("event_type") in ("email_sent", "draft_and_send", "batch_email_sent")),
        }

    # Aggregate views the model can use to spot lifts
    by_source: Dict[str, Dict[str, float]] = {}
    for p in profiles.values():
        src = p.get("source") or "unknown"
        slot = by_source.setdefault(src, {"count": 0, "total_paid": 0.0})
        slot["count"] += 1
        slot["total_paid"] += p["total_paid"]
    for src, slot in by_source.items():
        slot["avg_paid"] = round(slot["total_paid"] / slot["count"], 2) if slot["count"] else 0.0

    return {
        "profiles": profiles,
        "source_summary": by_source,
    }


def _format_cross_domain_for_ai(cd: Dict[str, Any]) -> str:
    """Compact rendering of profiles + source summary for the prompt."""
    profiles = cd.get("profiles") or {}
    if not profiles:
        return ""

    # Top 15 by total_paid then engagement; the model doesn't need all 500.
    items = list(profiles.values())
    items.sort(key=lambda p: (p.get("total_paid") or 0, p.get("sessions_completed") or 0), reverse=True)
    top = items[:15]

    lines = []
    for p in top:
        lines.append(
            f"- {p.get('name')}: status={p.get('status')}, health={p.get('health')}, "
            f"source={p.get('source') or 'unknown'}, days_in={p.get('days_as_client')}, "
            f"sessions={p.get('sessions_completed')}c/{p.get('sessions_noshow')}ns, "
            f"paid=${p.get('total_paid'):.0f}/invoiced=${p.get('total_invoiced'):.0f}, "
            f"avg_pay_lag={p.get('avg_pay_lag_days')}, emails={p.get('emails_sent')}"
        )

    src_lines = []
    for src, slot in (cd.get("source_summary") or {}).items():
        src_lines.append(
            f"- {src}: {int(slot.get('count', 0))} contacts, "
            f"avg paid ${slot.get('avg_paid', 0):.2f}"
        )

    return (
        "CROSS-DOMAIN PROFILES (top 15 by revenue):\n"
        + "\n".join(lines)
        + "\n\nSOURCE SUMMARY (avg revenue by acquisition channel):\n"
        + ("\n".join(src_lines) if src_lines else "  (none)")
    )


def _safe_dt(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


CROSS_DOMAIN_PROMPT = """
Look for connections ACROSS domains that the practitioner wouldn't see looking at each area separately:

1. ENGAGEMENT vs REVENUE: Are the most engaged contacts also the highest-paying? If someone is very engaged but hasn't paid, they might need a proposal. If someone pays but isn't engaged, they might churn.
2. SOURCE vs VALUE: Where do the most valuable clients come from? Are booking-page leads worth more than intake-form leads?
3. SESSION FREQUENCY vs RETENTION: Do clients who have more frequent sessions stay longer? Is there an optimal session cadence?
4. INVOICE SPEED vs PAYMENT: Do contacts who get invoiced quickly pay faster? What's the avg_pay_lag spread?
5. REFERRAL CHAINS: Has any contact referred others? What's the total value of a referrer's network?

Generate 2-3 cross-domain insights that connect dots. Be specific — name contacts, cite numbers, show the connection clearly.
"""


async def _gather_insights_data(client: httpx.AsyncClient, biz_id: str) -> Dict:
    now = datetime.now(timezone.utc)
    window_start = (now - timedelta(days=INSIGHTS_WINDOW_DAYS)).isoformat()
    prior_start = (now - timedelta(days=INSIGHTS_WINDOW_DAYS * 2)).isoformat()
    prior_end = window_start

    contacts = await _sb(client, "GET",
        f"/contacts?business_id=eq.{biz_id}&select=id,name,status,health_score,lead_score,created_at,last_interaction&limit=500"
    ) or []

    events_recent = await _sb(client, "GET",
        f"/events?business_id=eq.{biz_id}&created_at=gte.{window_start}"
        f"&select=event_type,data,contact_id,created_at&limit=500"
    ) or []
    events_prior = await _sb(client, "GET",
        f"/events?business_id=eq.{biz_id}&created_at=gte.{prior_start}&created_at=lt.{prior_end}"
        f"&select=event_type,data,contact_id,created_at&limit=500"
    ) or []

    queue_recent = await _sb(client, "GET",
        f"/agent_queue?business_id=eq.{biz_id}&created_at=gte.{window_start}"
        f"&select=agent,status,priority&limit=500"
    ) or []

    def _counts(events):
        out: Dict[str, int] = {}
        for e in events:
            out[e["event_type"]] = out.get(e["event_type"], 0) + 1
        return out

    # Stale leads — status=lead and created >30 days ago, no interaction in 14 days
    stale_leads = []
    for c in contacts:
        if c.get("status") != "lead": continue
        try:
            created = datetime.fromisoformat(c["created_at"].replace("Z", "+00:00"))
            if (now - created).days < 30: continue
        except (ValueError, TypeError, KeyError):
            continue
        last = c.get("last_interaction")
        days_since = None
        if last:
            try:
                days_since = (now - datetime.fromisoformat(last.replace("Z", "+00:00"))).days
            except (ValueError, TypeError):
                days_since = None
        if days_since is None or days_since >= 14:
            stale_leads.append({"id": c["id"], "name": c["name"], "days_since_last": days_since})

    return {
        "window_start": window_start, "window_end": now.isoformat(),
        "total_contacts": len(contacts),
        "events_recent_counts": _counts(events_recent),
        "events_prior_counts": _counts(events_prior),
        "events_recent_total": len(events_recent),
        "events_prior_total": len(events_prior),
        "queue_counts_by_agent": {
            agent: sum(1 for q in queue_recent if q["agent"] == agent)
            for agent in {q["agent"] for q in queue_recent}
        },
        "stale_leads": stale_leads[:10],
        "payment_sum_recent": _sum_amount([e for e in events_recent if e["event_type"] in PAYMENT_EVENT_TYPES]),
        "payment_sum_prior": _sum_amount([e for e in events_prior if e["event_type"] in PAYMENT_EVENT_TYPES]),
    }


def _format_insights_data_for_ai(stats: Dict) -> str:
    recent_lines = [f"- {t}: {n}" for t, n in sorted(stats["events_recent_counts"].items(), key=lambda kv: -kv[1])]
    prior_lines = [f"- {t}: {n}" for t, n in sorted(stats["events_prior_counts"].items(), key=lambda kv: -kv[1])]
    stale = "\n".join(
        f"- {c['name']} ({c['days_since_last']}d since last interaction)" if c["days_since_last"] is not None
        else f"- {c['name']} (no interactions recorded)"
        for c in stats["stale_leads"]
    ) or "  (none)"

    return f"""DATA WINDOW: last 30 days vs prior 30 days.

CONTACTS TOTAL: {stats['total_contacts']}

EVENT COUNTS (last 30d, total {stats['events_recent_total']}):
{chr(10).join(recent_lines) or '  (none)'}

EVENT COUNTS (prior 30d, total {stats['events_prior_total']}):
{chr(10).join(prior_lines) or '  (none)'}

PAYMENT VOLUME: recent ${stats['payment_sum_recent']:.2f} vs prior ${stats['payment_sum_prior']:.2f}

QUEUE ACTIVITY BY AGENT (last 30d):
{chr(10).join(f'- {a}: {n}' for a, n in stats['queue_counts_by_agent'].items()) or '  (none)'}

STALE LEADS (status=lead, 30+ days old, 14+ days no contact):
{stale}
"""


async def run_growth_insights(business_id: str) -> Dict[str, Any]:
    async with httpx.AsyncClient() as client:
        businesses = await _sb(client, "GET", f"/businesses?id=eq.{business_id}&select=*&limit=1")
        if not businesses:
            raise HTTPException(404, "Business not found")
        biz = businesses[0]
        biz_name = biz.get("name", "your business")

        stats = await _gather_insights_data(client, business_id)
        cross_domain = await _gather_cross_domain_data(client, business_id)

        system_prompt = f"""You are the Growth Intelligence Engine for {biz_name}. Analyze 30 days of business data and return 3-5 actionable insights.

{CROSS_DOMAIN_PROMPT}

Return a JSON array. No prose, no markdown, just valid JSON. Each element must be an object with these exact keys:

{{
  "category": one of: revenue, engagement, churn, opportunity, operations, content, growth, other
  "insight_type": one of: observation, suggestion, alert, milestone
  "title": short punchy title (under 80 chars)
  "body": 1-3 sentences explaining the insight — reference specific numbers from the data
  "priority": one of: urgent, high, medium, low
  "evidence": object with supporting metrics you drew from (keep small)
  "suggested_action": OPTIONAL object — include when the insight has a clear follow-up. Shape: {{
      "agent": one of: nurture, session, contract, payment, intake
      "action_type": one of: email, sms, follow_up, proposal, invoice, check_in, onboarding, alert, other
      "subject": short subject line
      "body_draft": 1-2 sentence draft the practitioner can approve
      "ai_reasoning": why this action makes sense
  }}
}}

Categories of insights to look for:
- Pattern detection (correlations, cohort behaviors)
- Anomaly detection (sudden drops or spikes vs prior period)
- Opportunity identification (stale leads, upsell moments)
- Performance insights (what's working, what isn't)

Be specific and actionable. Do NOT invent numbers. Only reference data present in the stats below."""

        user_msg = _format_insights_data_for_ai(stats)
        cd_block = _format_cross_domain_for_ai(cross_domain)
        if cd_block:
            user_msg = f"{user_msg}\n\n{cd_block}"
        raw = await _call_claude(client, system_prompt, user_msg, model=INSIGHTS_MODEL, max_tokens=3000)
        parsed = _extract_json_block(raw)

        if not isinstance(parsed, list):
            logger.warning(f"Insights AI returned non-list response: {raw[:300]}")
            return {"generated": 0, "insights": [], "error": "AI returned invalid format"}

        generated = []
        for item in parsed[:5]:
            if not isinstance(item, dict) or not item.get("title"):
                continue
            row = {
                "business_id": business_id,
                "category": _normalize_category(item.get("category", "")),
                "insight_type": _normalize_type(item.get("insight_type", "")),
                "title": str(item["title"])[:200],
                "body": item.get("body") or "",
                "priority": _normalize_priority(item.get("priority", "")),
                "evidence": item.get("evidence") or {},
                "suggested_action": None,
            }
            sa = item.get("suggested_action")
            if isinstance(sa, dict) and sa.get("subject") and sa.get("body_draft"):
                row["suggested_action"] = {
                    "agent": (sa.get("agent") or "nurture").lower(),
                    "action_type": _normalize_action_type(sa.get("action_type", "")),
                    "subject": str(sa.get("subject"))[:200],
                    "body_draft": str(sa.get("body_draft"))[:4000],
                    "ai_reasoning": str(sa.get("ai_reasoning") or "")[:1000],
                }
            inserted = await _sb(client, "POST", "/insights", row)
            if inserted and isinstance(inserted, list):
                generated.append(inserted[0])

        return {"generated": len(generated), "insights": generated}


# ═══════════════════════════════════════════════════════════════════════
# HEALTH
# ═══════════════════════════════════════════════════════════════════════

@router.get("/agents/growth/health")
async def growth_health():
    return {
        "status": "ok",
        "supabase_configured": bool(_supabase_url()),
        "anthropic_configured": bool(_anthropic_key()),
        "briefing_window_days": BRIEFING_WINDOW_DAYS,
        "insights_window_days": INSIGHTS_WINDOW_DAYS,
    }


# ── The doors ─────────────────────────────────────────────────────────


@router.post("/agents/growth/briefing")
async def growth_briefing(req: GrowthRequest, user: AuthedUser = Depends(require_user)):
    """Owner/admin only. This makes the business ACT — drafts client
    messages and spends model budget — so a caller proves who they are
    rather than merely knowing a uuid. Chief calls run_growth_briefing() in-process."""
    require_business_admin(req.business_id, user)
    return await run_growth_briefing(req.business_id)


@router.post("/agents/growth/insights")
async def growth_insights(req: GrowthRequest, user: AuthedUser = Depends(require_user)):
    """Owner/admin only. This makes the business ACT — drafts client
    messages and spends model budget — so a caller proves who they are
    rather than merely knowing a uuid. Chief calls run_growth_insights() in-process."""
    require_business_admin(req.business_id, user)
    return await run_growth_insights(req.business_id)
