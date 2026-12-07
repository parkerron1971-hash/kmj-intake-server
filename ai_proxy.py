"""
ai_proxy.py — Solutionist System AI Proxy

Self-contained FastAPI router that proxies Anthropic Claude API calls
from the Solutionist Studio Tauri client to Anthropic's API server-side.
The Anthropic API key never leaves Railway.

═══════════════════════════════════════════════════════════════════════
DEPLOYMENT — how to wire this into your existing Railway FastAPI app
═══════════════════════════════════════════════════════════════════════

1. Drop this file into your Railway project (e.g. alongside your main.py).

2. In your existing main.py, add:

       from ai_proxy import router as ai_proxy_router
       app.include_router(ai_proxy_router)

   This adds POST /ai/proxy without touching any of your existing routes.

3. Set the environment variable in the Railway dashboard:

       ANTHROPIC_API_KEY=sk-ant-api03-...

   (Use a NEW key — the old one was leaked in the desktop client and
   should be rotated in the Anthropic dashboard.)

4. Make sure httpx is in your requirements.txt:

       httpx>=0.27.0

5. CORS — the Tauri desktop client runs from a non-http origin
   (typically `tauri://localhost` or `https://tauri.localhost` on
   Windows). Confirm your existing CORSMiddleware allowlist includes
   that origin, or use `allow_origins=["*"]` for the single-user
   desktop app. This file does NOT touch your CORS config.

6. Optional hardening (TODO, not required for v1):
   - Add a shared-secret header check (X-Studio-Secret) so only the
     Tauri client can hit /ai/proxy
   - Add per-IP rate limiting via slowapi
   - Add request body size limits

═══════════════════════════════════════════════════════════════════════
ENDPOINT
═══════════════════════════════════════════════════════════════════════

POST /ai/proxy

Request body (JSON):
    {
      "task_type":     "plan" | "build" | "score" | "draft" | "volume" | "briefing" | null,
      "messages":      [{"role": "user"|"assistant", "content": "..."}],
      "system":        "...",        # optional system prompt
      "max_tokens":    4096,         # optional, default 4096
      "temperature":   1.0,          # optional, default 1.0
      "model_override": null,        # optional escape hatch — server respects if present
      "metadata":      {}            # optional, passed through to Anthropic
    }

Response (JSON):
    {
      "content":     "...joined text from all text blocks...",
      "model":       "claude-sonnet-5-5",
      "stop_reason": "end_turn",
      "usage":       {"input_tokens": 123, "output_tokens": 456},
      "raw":         { ...full Anthropic response... }
    }

On Anthropic error (4xx/5xx), returns the matching status with:
    { "error": "...", "status": N }
"""

import logging
import os
import time
from typing import Any, Dict, List, Optional

import httpx

import llm_call
from fastapi import APIRouter, HTTPException, Request, Depends
from auth_supabase import require_user, AuthedUser
from pydantic import BaseModel, Field

import rate_limit

from api_usage_logger import log_api_usage

# ═══════════════════════════════════════════════════════════════════════
# CONFIGURATION
# ═══════════════════════════════════════════════════════════════════════

ANTHROPIC_VERSION = "2023-06-01"

# Server-owned model selection. Change here, no client redeploy needed.
# Sonnet 4.5 retires 2026-11-30: its tiers are on Sonnet 5.5 (Anthropic's
# named replacement; a third cheaper per token). Each rolls back without a
# deploy: AI_PROXY_<TASK>_MODEL, and AI_PROXY_DEFAULT_MODEL for the rest.
TASK_MODEL_MAP: Dict[str, str] = {
    "plan":     os.environ.get("AI_PROXY_PLAN_MODEL") or "claude-sonnet-5-5",
    # Kevin's ruling (2026-07-03): builds (custom modules, page builder)
    # run on Opus (upgraded to 5.5 on 2026-10-12).
    "build":    "claude-opus-5-5",
    "score":    os.environ.get("AI_PROXY_SCORE_MODEL") or "claude-sonnet-5-5",
    "draft":    os.environ.get("AI_PROXY_DRAFT_MODEL") or "claude-sonnet-5-5",
    # AI_PROXY_VOLUME_MODEL rolls the volume tier back without a deploy.
    "volume":   os.environ.get("AI_PROXY_VOLUME_MODEL") or "claude-haiku-5-5",
    "briefing": os.environ.get("AI_PROXY_BRIEFING_MODEL") or "claude-sonnet-5-5",
}
DEFAULT_MODEL = os.environ.get("AI_PROXY_DEFAULT_MODEL") or "claude-sonnet-5-5"

# A client that still names a retiring model gets its current equivalent
# instead of having the override dropped. Opus 4.7/4.8 are upgraded, too.
# Sonnet 4.5 retires 2026-11-30;
# Haiku 4.5 is only promised to 2026-10-15; Sonnet 4 is already gone.
_RETIRING_MODELS: Dict[str, str] = {
    "claude-opus-4-7": "claude-opus-5-5",
    "claude-opus-4-8": "claude-opus-5-5",
    "claude-sonnet-4-5-20250929": "claude-sonnet-5-5",
    "claude-sonnet-4-5": "claude-sonnet-5-5",
    "claude-sonnet-4-20250514": "claude-sonnet-5-5",
    "claude-haiku-4-5-20251001": "claude-haiku-5-5",
    "claude-haiku-4-5": "claude-haiku-5-5",
}

DEFAULT_MAX_TOKENS = 4096
# Beta-readiness audit (adversarial + AI-spend): /ai/proxy honored a
# client-supplied model_override and max_tokens with no ceiling, so a
# caller could force Opus/Fable at 32k+ tokens. Clamp both. Overrides
# are only honored if they name a model the server already uses.
MAX_PROXY_TOKENS = 8192
_ALLOWED_OVERRIDE_MODELS = set(TASK_MODEL_MAP.values()) | {
    DEFAULT_MODEL, "claude-opus-5-5", "claude-sonnet-5", "claude-sonnet-5-5",
    "claude-haiku-5-5",
}
DEFAULT_TEMPERATURE = 1.0

# Generous timeout — Opus completions can take 60+ seconds.
HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0)

logger = logging.getLogger("ai_proxy")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] ai_proxy: %(message)s"
    ))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


# ═══════════════════════════════════════════════════════════════════════
# REQUEST / RESPONSE MODELS
# ═══════════════════════════════════════════════════════════════════════

class Message(BaseModel):
    role: str
    content: Any  # str OR list of content blocks (passthrough for future use)


class ProxyRequest(BaseModel):
    task_type: Optional[str] = None
    messages: List[Message]
    system: Optional[str] = None
    max_tokens: Optional[int] = Field(default=DEFAULT_MAX_TOKENS)
    temperature: Optional[float] = Field(default=DEFAULT_TEMPERATURE)
    model_override: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


# ═══════════════════════════════════════════════════════════════════════
# ROUTER
# ═══════════════════════════════════════════════════════════════════════

router = APIRouter(tags=["ai_proxy"])


def _select_model(task_type: Optional[str], override: Optional[str]) -> str:
    """Pick the model: override > task_type lookup > default. An override
    is only honored when it names a model the server already uses —
    otherwise a caller could force an arbitrary/expensive model."""
    override = _RETIRING_MODELS.get(override or "", override)
    if override and override in _ALLOWED_OVERRIDE_MODELS:
        return override
    if override:
        logger.warning(f"[ai_proxy] ignoring disallowed model_override={override!r}")
    if task_type and task_type in TASK_MODEL_MAP:
        return TASK_MODEL_MAP[task_type]
    return DEFAULT_MODEL


def _join_text_blocks(content: Any) -> str:
    """
    Anthropic returns `content` as a list of typed blocks. We join all
    text blocks for callers that just want the prose. Non-text blocks
    are skipped here but remain available via the `raw` field.
    """
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts)


@router.post("/ai/proxy")
async def ai_proxy(req: ProxyRequest, request: Request, user: AuthedUser = Depends(require_user)):
    """Proxy a Claude Messages API call. The API key never leaves Railway."""

    # Per-caller rate limit (beta-readiness audit) — stop one source from
    # firing thousands of paid calls. Fail-open. Cheapest check first.
    #
    # Keyed on the authenticated user id. It keyed on
    # req.metadata.business_id falling back to client_ip — both values
    # the CALLER supplies, so an account could reset its own budget by
    # varying a field in its own request body. This endpoint already
    # requires a session, so the one identifier the caller cannot edit
    # was available the whole time.
    _rl_key = str(getattr(user, "id", "") or "") or rate_limit.trusted_client_ip(request)
    if not rate_limit.allow("proxy", _rl_key):
        raise HTTPException(status_code=429, detail={"error": "rate_limited",
            "message": "Too many requests — give it a moment and try again."},
            headers={"Retry-After": str(rate_limit.retry_after("proxy"))})

    # Phase E v1.1 — Chief message cap (dormant until BILLING_ENFORCE=on).
    _cap_biz = (req.metadata or {}).get("business_id") if hasattr(req, "metadata") else None

    # A sample church spends nothing (sample_church.py, BE-3): the call is
    # refused before it is attributed, rate-counted against the spend
    # ceiling, or sent. The id sits in metadata, below what the write guard
    # reads, so it is checked here.
    if _cap_biz:
        import sample_church
        await sample_church.refuse_async(str(_cap_biz), "ai")
        # Nor does a paused church, until it resumes (plan_pause.py).
        import plan_pause
        await plan_pause.refuse_async(str(_cap_biz), "ai")

    # Whose bill this call lands on. The business id arrives in
    # req.metadata — caller-supplied, and unlike the Chief handler there
    # is no RLS-backed read here to corroborate it. So it is checked
    # against the caller's actual role before anything is attributed.
    #
    # Attributing on trust would let a signed-in account name a
    # stranger's business and have its spend recorded there. That is
    # merely untidy while the ceiling is global; it becomes a way to
    # exhaust a competitor's allowance the moment the ceiling is
    # per-tenant. Verify first, attribute second.
    #
    # This runs BEFORE the spend check below, and the order is
    # load-bearing: over_budget() reads the ambient tenant to decide
    # WHICH ceiling applies. Attribute afterwards and every proxy call
    # would be measured against the platform ceiling alone, which is the
    # shared-fate behaviour this arc exists to remove.
    if _cap_biz:
        try:
            import billing_context
            from business_users_router import role_of
            if role_of(str(_cap_biz), str(getattr(user, "id", "") or "")):
                billing_context.set_current(str(_cap_biz))
            else:
                logger.warning(
                    "[ai_proxy] caller %s named business %s it has no role on "
                    "— spend left unattributed",
                    getattr(user, "id", "?"), _cap_biz)
        except Exception as _attr_err:
            logger.warning(f"[ai_proxy] attribution failed (non-fatal): {_attr_err}")

    # Spend circuit breaker (beta-readiness audit): soft-block once the
    # account crosses its daily-dollar ceiling. Fail-open.
    try:
        import spend_guard
        if spend_guard.over_budget():
            raise HTTPException(
                status_code=503,
                detail={"error": "daily_spend_cap", "message": spend_guard.block_message()})
    except HTTPException:
        raise
    except Exception:
        pass

    if _cap_biz:
        try:
            import billing_limits
            if not billing_limits.chief_can_send(str(_cap_biz)):
                # Inside the Android app, never "upgrade" (android_app;
                # Google Play's payments policy). A 429, which the app's
                # 402 replacement doesn't cover.
                import android_app
                used_up = "This month's included Chief messages are used up on your plan."
                raise HTTPException(
                    status_code=429,
                    detail={"error": "chief_message_cap",
                            "message": android_app.wording(
                                used_up + " Upgrade for unlimited Chief.", used_up)})
        except HTTPException:
            raise
        except Exception as _cap_err:
            logger.warning(f"[ai_proxy] cap check failed (fail-open): {_cap_err}")

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        logger.error("ANTHROPIC_API_KEY env var is not set on Railway")
        raise HTTPException(
            status_code=500,
            detail="AI proxy is not configured: ANTHROPIC_API_KEY missing on server",
        )

    model = _select_model(req.task_type, req.model_override)

    # Build the Anthropic payload. Only include fields Anthropic expects.
    import model_ladder
    # The current models count the same text as ~30% more tokens than the
    # ones the app's budgets were written for; the budget grows with it,
    # inside the same ceiling.
    anthropic_payload: Dict[str, Any] = {
        "model": model,
        "max_tokens": min(int((req.max_tokens or DEFAULT_MAX_TOKENS) * 1.3), MAX_PROXY_TOKENS),
        "messages": [m.model_dump() for m in req.messages],
    }
    # Only where the model takes one: Haiku 5.5, Sonnet 5, Opus 4.7+ and
    # Fable 400 on a temperature (model_ladder.supports_sampling).
    anthropic_payload.update(model_ladder.sampling_kwargs(
        model, req.temperature if req.temperature is not None else DEFAULT_TEMPERATURE))
    # Haiku 5.5 and the Sonnet 5 family think by default and their thinking
    # counts against the caller's max_tokens; these tiers never thought on
    # Haiku 4.5 / Sonnet 4.5. Opus keeps its own (it cannot turn it off).
    anthropic_payload.update(model_ladder.thinking_off_kwargs(model))
    if "opus-5-5" in model:
        anthropic_payload.update(model_ladder.effort_kwargs(model, "medium"))
        anthropic_payload["max_tokens"] = min(
            model_ladder.opus_55_max_tokens(model, anthropic_payload["max_tokens"]),
            MAX_PROXY_TOKENS)
    if req.system:
        anthropic_payload["system"] = req.system
    if req.metadata:
        anthropic_payload["metadata"] = req.metadata

    # Identifying context for cost tracking + the inference gate. Frontend
    # passes these via metadata; missing values are fine (logged as NULL).
    # HOTFIX (Arc 20B diagnostic Finding 1): these MUST be assigned before
    # the gate block below — referencing business_id pre-assignment raised
    # UnboundLocalError on every request and 500'd the whole endpoint.
    metadata = req.metadata or {}
    business_id = metadata.get("business_id") or metadata.get("user_id")
    user_id = metadata.get("auth_user_id")

    # Arc 20B Part 9 — Layer-2 gate for cacheable task_types (fail-open).
    _gate_req_text = None
    _gate_emb = None
    if business_id and req.task_type:
        try:
            import inference_gate
            if inference_gate.surface_cacheable("ai_proxy", req.task_type):
                import json as _json
                _gate_req_text = (req.system or "") + "\n###\n" + _json.dumps(
                    [m.model_dump() for m in req.messages], default=str)[:8000]
                hit = inference_gate.lookup(str(business_id), "ai_proxy",
                                            _gate_req_text, req.task_type)
                if hit and hit.get("cached"):
                    # Alignment fix (2026-07-03): meter the hit — cached
                    # answers count as interactions (docs/inference_layer.md
                    # §5) instead of vanishing from telemetry/billing.
                    try:
                        await log_api_usage(
                            endpoint="/ai/proxy", model="layer2_cache",
                            input_tokens=0, output_tokens=0,
                            business_id=str(business_id),
                            task_type=req.task_type, ok=True, error=None)
                    except Exception as _log_err:
                        logger.warning(f"ai_proxy cached-hit usage log failed: {_log_err}")
                    try:
                        import usage_metering
                        usage_metering.check_thresholds(str(business_id))
                    except Exception as _m_err:
                        logger.warning(f"ai_proxy cached-hit threshold check failed: {_m_err}")
                    return {
                        "content": hit["response"],
                        "model": model,
                        "stop_reason": "cached",
                        "usage": {"input_tokens": 0, "output_tokens": 0,
                                  "cache_layer2_hit": True,
                                  "confidence": hit.get("confidence")},
                        "raw": {"cached": True},
                    }
                _gate_emb = (hit or {}).get("_embedding")
        except Exception as _g_err:
            logger.warning(f"ai_proxy gate failed open: {_g_err}")

    headers = {
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "content-type": "application/json",
    }

    started_ms = int(time.time() * 1000)
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            resp = await llm_call.apost(client, anthropic_payload,
                                        extra_headers=headers, key=api_key)
    except httpx.TimeoutException as e:
        logger.error(f"Anthropic request timed out: {e}")
        # Log the failed call so we still see it in api_usage
        await log_api_usage(
            endpoint="/ai/proxy", model=model, input_tokens=0, output_tokens=0,
            business_id=business_id, user_id=user_id, task_type=req.task_type,
            duration_ms=int(time.time() * 1000) - started_ms, ok=False, error=f"timeout: {e}",
        )
        raise HTTPException(status_code=504, detail="Anthropic API timed out")
    except httpx.HTTPError as e:
        logger.error(f"Anthropic request failed: {e}")
        await log_api_usage(
            endpoint="/ai/proxy", model=model, input_tokens=0, output_tokens=0,
            business_id=business_id, user_id=user_id, task_type=req.task_type,
            duration_ms=int(time.time() * 1000) - started_ms, ok=False, error=f"http: {e}",
        )
        raise HTTPException(status_code=502, detail=f"Anthropic API request failed: {e}")

    # Pass through Anthropic errors with their status code
    if resp.status_code >= 400:
        try:
            err_body = resp.json()
        except Exception:
            err_body = {"error": resp.text}
        logger.warning(
            f"Anthropic returned {resp.status_code} for task_type={req.task_type} model={model}: {err_body}"
        )
        await log_api_usage(
            endpoint="/ai/proxy", model=model, input_tokens=0, output_tokens=0,
            business_id=business_id, user_id=user_id, task_type=req.task_type,
            duration_ms=int(time.time() * 1000) - started_ms, ok=False,
            error=f"{resp.status_code}: {str(err_body)[:200]}",
        )
        raise HTTPException(status_code=resp.status_code, detail=err_body)

    data = resp.json()

    # Normalize the response so the client doesn't have to dig
    content_text = _join_text_blocks(data.get("content"))
    usage = data.get("usage", {})

    logger.info(
        f"ai_proxy ok task_type={req.task_type} model={model} "
        f"input_tokens={usage.get('input_tokens')} output_tokens={usage.get('output_tokens')}"
    )

    # Fire-and-forget cost log (won't raise even if Supabase is down).
    await log_api_usage(
        endpoint="/ai/proxy",
        model=data.get("model", model),
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        business_id=business_id,
        user_id=user_id,
        task_type=req.task_type,
        duration_ms=int(time.time() * 1000) - started_ms,
    )

    # Arc 20B Part 9 — store the fresh answer for the gate.
    if _gate_req_text and content_text:
        try:
            import inference_gate
            inference_gate.store(str(business_id), "ai_proxy", _gate_req_text,
                                 content_text, data.get("model", model),
                                 int(usage.get("input_tokens") or 0),
                                 int(usage.get("output_tokens") or 0),
                                 task_type=req.task_type, embedding=_gate_emb)
        except Exception as _g_err:
            logger.warning(f"ai_proxy gate store failed soft: {_g_err}")

    # Arc 19 — usage-threshold check (50/80/100/cap). Fire-and-forget;
    # email is unavailable here (metadata carries ids only) so this writes
    # the notification rows that power the UI banner + dedupe emails.
    if business_id:
        try:
            import usage_metering
            usage_metering.check_thresholds(str(business_id))
        except Exception as _th_err:
            logger.warning(f"ai_proxy threshold check failed: {_th_err}")

    return {
        "content": content_text,
        "model": data.get("model", model),
        "stop_reason": data.get("stop_reason"),
        "usage": usage,
        "raw": data,
    }


@router.get("/ai/proxy/health")
async def ai_proxy_health():
    """Liveness probe — confirms the router is mounted and the key is present."""
    return {
        "status": "ok",
        "key_present": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "default_model": DEFAULT_MODEL,
        "task_types": list(TASK_MODEL_MAP.keys()),
    }
