"""
chief_models.py — Chief Layers arc (2026-07-09)

ONE place that decides which Claude model each Chief lane runs on.
Before this module the IDs were hardcoded constants scattered across
chief_of_staff / chief_llm / platform_console — changing Chief's brain
meant a grep hunt. Now every lane is named, defaulted, and
env-overridable without a deploy diff.

Lanes:
  chat        typed conversation — the everyday Chief turn.
  voice       spoken conversation. SAME model as chat ON PURPOSE:
              prompt caching is per-model, and voice + text share the
              same cached UNIVERSAL/per-business prefix. Splitting the
              models would double cache writes and cold-start every
              voice session. Voice differences (short spoken replies,
              smaller token budget) are handled at the call site, not
              by swapping the brain.
  deep        Strategy Coach sessions + future heavy-reasoning turns.
              Coach sessions are long and multi-turn, so they amortize
              their own (per-model) prompt cache.
  draft       inner draft calls (_draft_short — nurture/email drafts in
              the practitioner's voice). Kevin's 2026-07-03 ruling:
              drafts ride the conversational tier, so quality of the
              words that reach clients never drops. Env-switchable if
              that ruling ever changes.
  insight     the weekly longitudinal synthesis (chief_insights.py).
              Low volume — a handful of calls per business per week —
              so it gets the strongest model.
  background  mechanical work: classification, consolidation,
              summarization. Cheap and fast.
  fast        the two-track reply's first track: the opening words of
              every streamed turn, and whole answers for turns that need
              no records and no action (chief_fast_track).
  route       the router's tie-breaker for requests its heuristics
              cannot place (model_router).

Override any lane with CHIEF_MODEL_<LANE>, e.g. CHIEF_MODEL_DEEP.
NOTE: Sonnet 5 / Opus 4.8 / Fable reject the `temperature` param
(see model_ladder.supports_sampling) — callers here don't send it.
"""
from __future__ import annotations

import os

# Sonnet 5.5 (2026-09-28): same price per token as Sonnet 5. Benched on
# the Chief turn eval (2 runs each) it scored the same (67-68/69), ran
# the median turn in 7.9-9.1 s vs 11.2 s and cost ~5% less per turn; the
# factual eval passed 24/24 on both, answer drafts 2.7 s vs 3.9 s and the
# answer check 2.6 s vs 3.2 s. The four conversational lanes move
# together so they keep sharing one model (see "voice" above). Roll back
# with CHIEF_MODEL_<LANE>=claude-sonnet-5.
_LANE_DEFAULTS = {
    "chat":       "claude-sonnet-5-5",
    "voice":      "claude-sonnet-5-5",
    "deep":       "claude-opus-5-5",
    "draft":      "claude-sonnet-5-5",
    "insight":    "claude-opus-5-5",
    # Haiku 5.5 since 2026-10-07 (see `fast` below). Every caller sends
    # quick_call_kwargs: thinking off, as on Haiku 4.5.
    "background": "claude-haiku-5-5",
    # The answer check is a mechanical JSON task that ran on the chat
    # model and took 12-15s of every turn (2026-09-14 timing lines:
    # review=15509ms of total=37576ms). Its own lane, so it can be
    # moved and measured on its own.
    "review":     "claude-sonnet-5-5",
    # A second review when the first comes back malformed (it checked
    # nothing, and an unchecked answer is delivered). On the strongest
    # reviewer, so a misquote is never what decides.
    "review_fallback": "claude-sonnet-5-5",
    # The repair rewrites an answer the check rejected: words the owner
    # reads, so it stays on the conversational writer whatever checks.
    "repair":     "claude-sonnet-5-5",
    # The two-track reply (chief_fast_track, 2026-09-25). `fast` writes the
    # opening that goes out in the first half-second of every streamed
    # turn, and answers alone the turns that need no records and no action
    # (model_router). `route` is the tie-breaker the router asks only when
    # its heuristics are unsure. Both are small prompts on the fastest
    # model: measured first token 383ms median, 433ms p95.
    #
    # All four small lanes run on Haiku 5.5 (2026-10-07). The opening line
    # and the router's tie-breaker went first (Kevin: "move those two"),
    # measured on 12 real-shaped messages against Haiku 4.5: the same opener
    # gate pass rate (11/12), first word 409ms vs 356ms median (p90 478 vs
    # 464), the classifier 520ms vs 762ms with valid JSON 12/12, about 7x
    # cheaper. `fast` and `background` followed the same day (Kevin: "Switch
    # to 5.5 because its cheaper") after the same side-by-side on each of
    # their jobs. Thinking is off on every one of them (quick_call_kwargs).
    # Roll back with CHIEF_MODEL_<LANE>=claude-haiku-4-5-20251001.
    "fast":       "claude-haiku-5-5",
    "opener":     "claude-haiku-5-5",
    "route":      "claude-haiku-5-5",
}

def quick_call_kwargs(model: str) -> dict:
    """The request fields a small helper call adds for its model: thinking
    off on Haiku 5.5, nothing on Haiku 4.5.

    Haiku 5.5 thinks by default, and its thinking counts against max_tokens:
    a 24-token classifier or an 80-token JSON pick would stop inside its
    thinking with no answer, and a streamed line would wait on it. Haiku 4.5
    never thought, so it gets an unchanged request. Any other model (a lane
    overridden to Sonnet, say) is left as its caller sent it."""
    if "haiku-5" not in (model or "").lower():
        return {}
    import model_ladder
    return model_ladder.thinking_off_kwargs(model)


# Per-lane reply budgets. Voice is deliberately tight: replies are read
# aloud by TTS, so 700 tokens ≈ the ceiling of a listenable answer —
# faster to first audio AND cheaper per turn. Coach deliverables
# (save_packages / save_launch_plan) can be large, hence 2400.
_LANE_MAX_TOKENS = {
    "deep":  2400,
    # 700 was set when a voice reply was ONLY spoken words, and ~110 of
    # them fit with room to spare. It stopped being true the day Chief
    # could put things on screen: an [ACTION:] tag is emitted in the
    # same completion as the reply and usually AFTER it, so a rich one
    # — an 8-step show_plan, a 4-block show_readout — ran the budget out
    # mid-JSON. The parser drops a truncated tag, so the practitioner
    # heard "here, look at this" and nothing appeared.
    #
    # This ceiling does not make replies longer; the prompt still asks
    # for under ~110 words. It only stops the tag being cut off.
    "voice": 1400,
}


# Pricing v2 model ladder (Kevin's ruling 2026-07-12, spec §4): the
# HEAVY lanes (deep/insight) scale with the plan tier — Starter thinks
# on Sonnet 5, Professional on Opus 5.5, Practice/Elite on Fable 5.
# chat/voice/draft stay Sonnet 5 for EVERY tier on purpose: latency,
# and the shared per-model prompt cache (splitting would cold-start
# every conversation). Env overrides (CHIEF_MODEL_<LANE>) still win —
# they're the platform kill switch, not a per-tier setting.
_TIER_LADDER = {
    "starter":      "claude-sonnet-5",
    "professional": "claude-opus-5-5",
    "practice":     "claude-fable-5",
    # Barber/salon plans think on the Standard lane: their value is the
    # front desk and the books, not deep analysis (cost measured 10/04).
    "solo":         "claude-sonnet-5",
    "booked":       "claude-sonnet-5",
    "boss":         "claude-sonnet-5",
    # Churches think on the ladder by size: Small ($129, founding $99) on Starter's lane,
    # Growing on Professional's, Established and Large on the top one.
    # Growing went from $149 to $199 on 2026-11-03 and kept its lane.
    "church_small":       "claude-sonnet-5",
    "church_growing":     "claude-opus-5-5",
    "church_established": "claude-fable-5",
    "church_large":       "claude-fable-5",
}
_LADDER_LANES = ("deep", "insight")

# Display names for the ladder, used by billing surfaces (/billing/plans
# plan_details). Keyed by model id so a ladder change flows through.
_TIER_LADDER_LABELS = {
    "claude-sonnet-5": "Claude Sonnet 5",
    "claude-opus-5-5": "Claude Opus 5.5",
    "claude-fable-5": "Claude Fable 5",
}


# Customer-facing wording for the same ladder. Kevin's ruling
# 2026-08-19: public surfaces never name vendor models — other
# providers are coming, and the promise is the CAPABILITY tier, not
# whose model happens to power it today. Owner surfaces (Mission
# Control) keep tier_deep_model_label for the real model names.
_TIER_ANALYSIS_LABELS = {
    "starter": "Standard",
    "professional": "Advanced",
    "practice": "Maximum",
    "solo": "Standard",
    "booked": "Standard",
    "boss": "Standard",
    "church_small": "Standard",
    "church_growing": "Advanced",
    "church_established": "Maximum",
    "church_large": "Maximum",
}


def deep_analysis_label(plan: str | None) -> str | None:
    """Vendor-neutral deep-analysis tier for customer-facing surfaces.

    None while a CHIEF_MODEL_DEEP env override is set — with the ladder
    off every tier runs the same model, so a Standard/Advanced/Maximum
    claim would be false and the surfaces drop the line instead."""
    if (os.environ.get("CHIEF_MODEL_DEEP") or "").strip():
        return None
    return _TIER_ANALYSIS_LABELS.get((plan or "").strip().lower())


def tier_deep_model_label(plan: str | None) -> str | None:
    """The deep-lane model this tier's ladder grants, as a display name
    — for OWNER surfaces (Mission Control) only; customer surfaces use
    deep_analysis_label so vendor models are never marketed.

    None while a CHIEF_MODEL_DEEP env override is set: the override is
    the platform kill switch and wins over the ladder in model_for(), so
    a plan card must not advertise a per-tier model nobody would get."""
    if (os.environ.get("CHIEF_MODEL_DEEP") or "").strip():
        return None
    model = _TIER_LADDER.get((plan or "").strip().lower())
    return _TIER_LADDER_LABELS.get(model or "")


def model_for(lane: str, plan: str | None = None) -> str:
    """Model ID for a lane; unknown lanes fall back to chat. Pass the
    business's plan to apply the tier ladder on heavy lanes — no plan
    (beta, grandfathered, plan-less) keeps the lane default."""
    key = (lane or "chat").strip().lower()
    if key not in _LANE_DEFAULTS:
        key = "chat"
    env = (os.environ.get(f"CHIEF_MODEL_{key.upper()}") or "").strip()
    if env:
        return env
    if key in _LADDER_LANES and plan:
        tiered = _TIER_LADDER.get((plan or "").strip().lower())
        if tiered:
            return tiered
    return _LANE_DEFAULTS[key]


def lane_for_chat(mode: str = "", client_surface: str = "") -> str:
    """Pick the lane for a /agents/chief/chat turn."""
    # Both coaches ride the deep lane. The Business Coach in particular
    # needs the long turn budget: one reply can capture several offerings
    # plus profile writes alongside the conversation itself.
    if (mode or "") in ("strategy_coach", "business_coach"):
        return "deep"
    if (client_surface or "") == "voice":
        return "voice"
    return "chat"


def max_tokens_for(lane: str, default: int = 1600, *, model: str = "") -> int:
    import model_ladder
    tokens = _LANE_MAX_TOKENS.get((lane or "").strip().lower(), default)
    return model_ladder.opus_55_max_tokens(model, tokens, effort_for(lane, model=model))


# How hard the model thinks before it answers (output_config.effort).
# Unset, Sonnet 5 runs adaptive thinking at its default ("high"): a live
# 9/23 turn asking for pricing help spent 2,507 output tokens and 46 s on
# a ~250-token answer — most of a minute of silence was thinking nobody
# reads. A conversation lane answers at "medium"; a spoken turn, where a
# pause is felt most, at "low". The deep lane (coaches, heavy analysis)
# uses high effort on Opus 5.5, as does weekly insight synthesis. Other
# heavy-lane models keep their prior defaults. Override with CHIEF_EFFORT_<LANE>
# (low / medium / high / xhigh / max; "default" = the model's own).
#
# Chat moved medium -> low with Sonnet 5.5 (2026-09-28), whose levels are
# recalibrated: at medium and up it thinks before nearly every reply. On
# five advice questions (pricing, a 30-day client plan, rescheduling,
# group vs 1:1, this week's focus) low gave full, specific answers in a
# median 12.4-14.5 s vs 17.2 s at medium and 19.4 s at high, at 6.2c vs
# 7.3c / 7.4c; the action eval scored the same at low and medium.
_LANE_EFFORT = {
    "chat": "low",
    "voice": "low",
    "deep": "high",
    "insight": "high",
}
_EFFORTS = ("low", "medium", "high", "xhigh", "max")


def effort_for(lane: str, *, model: str = "") -> str | None:
    key = (lane or "chat").strip().lower()
    env = (os.environ.get(f"CHIEF_EFFORT_{key.upper()}") or "").strip().lower()
    if env:
        return env if env in _EFFORTS else None
    if key in _LADDER_LANES and "opus-5-5" not in (model or model_for(key)).lower():
        return None
    return _LANE_EFFORT.get(key)


# Appended to the DYNAMIC tail of the system prompt (after
# [[CHIEF_CACHE_SPLIT]]) on voice turns — never to the cached prefix,
# so the cache stays byte-identical across voice and text turns.
VOICE_DELIVERY_BLOCK = """
VOICE DELIVERY — this message arrived by voice and your reply will be spoken aloud via text-to-speech:
- Keep it under ~110 words: one or two short spoken paragraphs. No markdown, no bullet lists, no headers, no emoji — they sound broken when read aloud.
- For a question with multiple parts, finish the useful answer before one optional follow-up. If a fact is missing, say so briefly and continue with what you know; save requests for that fact until the end. No repeated caveats or extra offers to refine/save what they only asked you to explain. Keep your natural warmth and contractions.
- Say numbers and dates naturally ("about twelve hundred dollars", "next Tuesday").
- [ACTION:{...}] tags still work exactly as normal and are stripped before speech — emit them whenever you act, same as ever. Tools that act work here too; a tool call is silent, so say aloud what its result says.
- If the answer wants a screen (any list, table, or set of figures), PUT IT THERE — emit the show_view tag and say the headline aloud while it lands: "Collection's at seventy-six percent — here, look at this." Never say it is on their screen without emitting the tag that puts it there; on a voice surface there is no transcript behind you, so an unaccompanied "it's on your screen" points at nothing.
- Anything that SENDS, CHARGES, DELETES or PUBLISHES holds the first time you ask for it here and comes back "HELD FOR A SPOKEN YES". That is not a failure and not a refusal — say what is about to happen, out loud, including who it goes to and any amount, then end on one yes-or-no question ("Want me to send it?"). A plain yes as their very next words is the go-ahead: then emit the same action again and it runs. Anything more than a plain yes (a change, a question, "yes, but") runs nothing: read it back again and ask again. NEVER say it is done while it is held; nothing has happened yet.
- Speak the shape, not the rows. Once the view is up, say what it MEANS ("three are genuinely late, about two thousand between them") — reading a table aloud is what the screen is for.
"""
