"""Mission Control → Money → Cost to serve: what each church and business
cost the platform in the last 30 days (AI plus texts), next to what it pays.

M-10 (section 4, item 3 and 8): Costs showed Anthropic only, with Kevin's
own church and his tests mixed in with paying churches, so nearly 90% of
the AI and texts looked like the cost of serving customers when it was the
cost of Love City and testing. This read keeps them apart:

  paying      a subscription that pays (active or past due), not comped,
              not the owner's
  own_church  the owner's own church (Love City), comped or paying
  own_tests   the owner's other businesses: demos, tests, KMJ
  free        on the house (comped), trials, cancelled, samples, no plan,
              and usage whose business is gone
  unchecked   whose owner couldn't be read this time (never guessed into
              paying or free: Love City would otherwise move to free)
  platform    rows with no business (the platform's own work)

Each line: AI cents, text cents (api_usage rows with endpoint "sms",
sms_usage.py), text parts, the total, and for a paying line what reaches
the bank of its plan a month (after the card fee and Billing's 0.7%) and
what it keeps after its cost. `by_plan` averages the paying lines per plan.

Owner only. api_usage is read in full pages (sb_get_all_as_service,
strict): a short read is said so (`read.usage = failed`), never shown as
the cost. Business names are shown (this is the owner's view, like Costs);
no id, email or owner leaves this module.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Query

import platform_money as pm
import sb_clients
from lead_admin import require_owner

logger = logging.getLogger("platform_money_serve")
router = APIRouter(prefix="/platform/money", tags=["platform-money"],
                   dependencies=[Depends(require_owner)])

WINDOW_DAYS = 30
TEXT_ENDPOINT = "sms"
ID_CHUNK = 80
CACHE_SECONDS = 600.0
FAIL_CACHE_SECONDS = 60.0
READ_TIMEOUT = 45.0

GROUPS = [
    ("paying", "Paying churches and businesses"),
    ("own_church", "Your own church"),
    ("own_tests", "Your test and demo businesses"),
    ("free", "On the house, trials and the rest"),
    ("unchecked", "Couldn't check whose these are"),
    ("platform", "The platform itself"),
]


# ─── Reads ──────────────────────────────────────────────────────────────

def read_usage(now: datetime) -> List[Dict[str, Any]]:
    start = (now - timedelta(days=WINDOW_DAYS)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return sb_clients.sb_get_all_as_service(
        f"/api_usage?created_at=gte.{start}&select=id,business_id,endpoint,cost_cents,input_tokens",
        key="id", strict=True, redact=True) or []


def read_businesses(ids: List[str]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(ids), ID_CHUNK):
        chunk = ",".join(ids[i:i + ID_CHUNK])
        rows = sb_clients.sb_get_all_as_service(
            f"/businesses?id=in.({chunk})&select=id,name,type,owner_id,subscription_status,"
            "subscription_plan,comp_tier,is_sample,founding:settings->founding_church",
            key="id", strict=True, redact=True) or []
        for r in rows:
            out[str(r.get("id"))] = r
    return out


# ─── Grouping (pure) ────────────────────────────────────────────────────

def _sum_usage(rows: List[Dict[str, Any]]) -> Dict[Optional[str], Dict[str, float]]:
    """business id (None = no business) → {ai, texts, segments} in cents."""
    out: Dict[Optional[str], Dict[str, float]] = {}
    for r in rows or []:
        bid = r.get("business_id")
        bid = str(bid) if bid else None
        acc = out.setdefault(bid, {"ai": 0.0, "texts": 0.0, "segments": 0})
        cents = float(r.get("cost_cents") or 0)
        if r.get("endpoint") == TEXT_ENDPOINT:
            acc["texts"] += cents
            acc["segments"] += int(r.get("input_tokens") or 0)
        else:
            acc["ai"] += cents
    return out


def _is_church(biz: Dict[str, Any]) -> bool:
    try:
        import church_billing
        return church_billing.is_church(biz)
    except Exception:  # noqa: BLE001 — unknown type reads as a business
        return False


def classify(biz: Optional[Dict[str, Any]], owner_is_platform: Callable[[Any], Optional[bool]],
             plans: Dict[str, str]) -> Tuple[str, Optional[str]]:
    """(group, plan key or None) for one business row."""
    if biz is None:
        return "free", None
    if biz.get("is_sample") is True:
        return "free", None
    mine = owner_is_platform(biz.get("owner_id"))
    plan = plans.get(str(biz.get("subscription_plan") or "").strip())
    if mine is None:
        return "unchecked", plan
    if mine:
        return ("own_church" if _is_church(biz) else "own_tests"), plan
    comped = bool(str(biz.get("comp_tier") or "").strip())
    if not comped and plan and biz.get("subscription_status") in ("active", "past_due"):
        return "paying", plan
    return "free", plan


def landed_month(price_cents: int) -> int:
    fee = int(round(price_cents * pm.CARD_FEE_PCT / 100)) + pm.CARD_FEE_FIXED_CENTS
    return max(0, price_cents - fee)


def _c(x: float) -> int:
    return int(round(x))


def assemble(usage_rows: List[Dict[str, Any]], businesses: Dict[str, Dict[str, Any]],
             owner_is_platform: Callable[[Any], Optional[bool]], now: datetime,
             price_of: Callable[[str, Dict[str, Any]], int]) -> Dict[str, Any]:
    import feature_gates
    plans = feature_gates.price_to_plan()
    sums = _sum_usage(usage_rows)
    lines: Dict[str, List[Dict[str, Any]]] = {k: [] for k, _ in GROUPS}
    gone = {"ai": 0.0, "texts": 0.0, "segments": 0, "n": 0}
    for bid, s in sums.items():
        if bid is None:
            lines["platform"].append({"name": "Work with no business (keep-warm, checks, the platform's own)",
                                      "kind": "platform", "plan": None, "plan_name": None,
                                      "ai_cents": _c(s["ai"]), "texts_cents": _c(s["texts"]),
                                      "segments": int(s["segments"]), "pays_cents": None})
            continue
        biz = businesses.get(bid)
        if biz is None:
            gone["ai"] += s["ai"]; gone["texts"] += s["texts"]; gone["segments"] += s["segments"]; gone["n"] += 1
            continue
        group, plan = classify(biz, owner_is_platform, plans)
        pays = landed_month(price_of(plan, biz)) if group == "paying" and plan else None
        lines[group].append({
            "name": str(biz.get("name") or "(no name)"),
            "kind": "church" if _is_church(biz) else "business",
            "plan": plan, "plan_name": pm.plan_name(plan) if plan else None,
            "status": "comped" if str(biz.get("comp_tier") or "").strip() else (biz.get("subscription_status") or None),
            "ai_cents": _c(s["ai"]), "texts_cents": _c(s["texts"]), "segments": int(s["segments"]),
            "pays_cents": pays})
    if gone["n"]:
        lines["free"].append({"name": f"Businesses no longer here ({gone['n']})", "kind": "business", "plan": None,
                              "plan_name": None, "status": "gone", "ai_cents": _c(gone["ai"]),
                              "texts_cents": _c(gone["texts"]), "segments": int(gone["segments"]),
                              "pays_cents": None})
    groups = []
    grand = {"ai_cents": 0, "texts_cents": 0, "segments": 0, "cost_cents": 0}
    for key, title in GROUPS:
        rows = lines[key]
        for r in rows:
            r["cost_cents"] = r["ai_cents"] + r["texts_cents"]
            if r.get("pays_cents") is not None:
                r["keeps_cents"] = r["pays_cents"] - r["cost_cents"]
                r["keeps_pct"] = round(100 * r["keeps_cents"] / r["pays_cents"]) if r["pays_cents"] else None
            else:
                r["keeps_cents"] = r["keeps_pct"] = None
        rows.sort(key=lambda r: (-r["cost_cents"], r["name"]))
        tot = {f: sum(r[f] for r in rows) for f in ("ai_cents", "texts_cents", "segments", "cost_cents")}
        paid = [r["pays_cents"] for r in rows if r.get("pays_cents") is not None]
        tot["pays_cents"] = sum(paid) if paid else None
        tot["keeps_cents"] = (tot["pays_cents"] - tot["cost_cents"]) if paid else None
        for f in grand:
            grand[f] += tot[f]
        groups.append({"key": key, "title": title, "count": len(rows), "lines": rows, "totals": tot})
    by_plan: Dict[str, Dict[str, Any]] = {}
    for r in lines["paying"]:
        e = by_plan.setdefault(r["plan"], {"plan": r["plan"], "name": r["plan_name"], "count": 0,
                                           "cost_cents": 0, "pays_cents": 0})
        e["count"] += 1
        e["cost_cents"] += r["cost_cents"]
        e["pays_cents"] += r["pays_cents"] or 0
    plan_rows = []
    for e in sorted(by_plan.values(), key=lambda e: (-e["pays_cents"], e["plan"])):
        n = e["count"]
        plan_rows.append({"plan": e["plan"], "name": e["name"], "count": n,
                          "avg_cost_cents": _c(e["cost_cents"] / n), "avg_pays_cents": _c(e["pays_cents"] / n),
                          "keeps_pct": round(100 * (e["pays_cents"] - e["cost_cents"]) / e["pays_cents"])
                          if e["pays_cents"] else None})
    own = sum(g["totals"]["cost_cents"] for g in groups if g["key"] in ("own_church", "own_tests"))
    return {"ok": True, "window_days": WINDOW_DAYS,
            "as_of": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "groups": groups, "totals": grand, "by_plan": plan_rows,
            "own_share_pct": round(100 * own / grand["cost_cents"]) if grand["cost_cents"] else 0}


# ─── The route ──────────────────────────────────────────────────────────

_cache: Dict[str, Any] = {"at": None, "value": None}


def forget() -> None:
    _cache.update(at=None, value=None)


def _price_of(plan: str, biz: Dict[str, Any]) -> int:
    import church_founding
    cents, _ = pm.monthly_price_cents(
        plan, str(biz.get("subscription_plan") or "").strip(),
        founding_ids=church_founding.founding_price_ids(), founder_ids=pm._price_ids(founder=True),
        annual_ids=pm._price_ids(annual=True), kept_founding=bool(biz.get("founding")))
    return cents


def memo(fn: Callable[[Any], Optional[bool]]) -> Callable[[Any], Optional[bool]]:
    """One owner lookup per owner per read (each is an auth-admin call)."""
    seen: Dict[Any, Optional[bool]] = {}

    def ask(owner_id: Any) -> Optional[bool]:
        if owner_id not in seen:
            seen[owner_id] = fn(owner_id)
        return seen[owner_id]
    return ask


def build(now: datetime) -> Dict[str, Any]:
    import church_founding
    usage = read_usage(now)
    ids = sorted({str(r["business_id"]) for r in usage if r.get("business_id")})
    businesses = read_businesses(ids)
    return assemble(usage, businesses, memo(church_founding._owner_is_platform), now, _price_of)


@router.get("/serve")
async def serve(refresh: bool = Query(False)):
    """The last 30 days' cost to serve, grouped. A failed read answers
    ok: false with why, never a page of zeros."""
    at = _cache["at"]
    if not refresh and at is not None:
        ttl = CACHE_SECONDS if _cache["value"].get("ok") else FAIL_CACHE_SECONDS
        if time.monotonic() - at < ttl:
            return _cache["value"]
    try:
        value = await asyncio.wait_for(asyncio.to_thread(build, pm._now()), READ_TIMEOUT)
    except Exception as e:  # noqa: BLE001 — unread is said so, never a 500 or a zero
        logger.warning("money serve: unread: %s", type(e).__name__)
        value = {"ok": False, "error": "The usage ledger couldn't be read in full just now. Try again in a minute."}
    _cache.update(at=time.monotonic(), value=value)
    return value
