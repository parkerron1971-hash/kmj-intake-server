"""church_languages.py — bilingual churches, Spanish first: the setup, switched off (mission M-15, guidebook PR 8).

Kevin, 2026-12-02 (kai/reviews/M-15-chief-guidebook.md §7): "build the setup so it's ready". Nothing in the system
knows a language today; this is what a Spanish-speaking church needs on the day Kevin finds one, behind
CHURCH_LANGUAGES (off by default; owner opens it at the platform owner's own churches, on for every church).

    The church's languages .... settings.languages: {"church": ["en", "es"], "services": [{"service": "11:00",
                                "language": "es"}]}: English, or English and Spanish, and each service's language.
                                An ordinary settings key (business_settings.merge), saved by the owner or an Admin.
    A person's language ....... contacts.metadata.language ("en" | "es"), set by the office today (the member app
                                and the connect card follow with the app's language files).
    Chief ..................... turn_line(): the church's languages in the per-church part of Chief's instructions,
                                so it answers in the language it's spoken to, and writes a message to people once
                                per language, each to the people who chose it, both shown for approval. The
                                guidebook lookup reads a Spanish chapter when one exists (guidebook/church/es,
                                church_guidebook.translations), and says so when there isn't one yet.

    GET /church/languages?business_id=            the church's languages, the services' and the choices
    PUT /church/languages?business_id=            {church: [...], services: [{service, language}]} (owner, Admin)
    PUT /church/languages/person?business_id=     {contact_id, language} (the office)

The order once a test church is found (§7): the member app's words, then what goes out (texts, emails, the
website, the welcome path), then the office app. Before then: the voice service's Spanish voices and speech, and a
Bible text the app may show (Reina-Valera 1909 is public domain; 1960 is licensed).
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException

import sb_clients
from auth_supabase import UserSession
from business_access import business_access

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/church/languages", tags=["church"])

LANGS = {"en": "English", "es": "Español"}
SPOKEN = {"en": "English", "es": "Spanish"}
DEFAULT = ["en"]
SERVICES_MAX = 12
SERVICE_CHARS = 40
KEY = "languages"
NOT_ON = "Languages aren't switched on for this church yet."


def mode() -> str:
    m = (os.environ.get("CHURCH_LANGUAGES") or "off").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(business_id: Any) -> bool:
    m = mode()
    if m == "off" or not business_id:
        return False
    if m == "on":
        return True
    try:
        import member_asks
        return bool(member_asks.platform_church(business_id))
    except Exception:  # noqa: BLE001 — can't tell: off
        return False


def _q(v: Any) -> str:
    return quote(str(v), safe="")


# ─── Reading ──────────────────────────────────────────────────────────

def of_church(biz: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Pure: {church: [codes], services: [{service, language}]} from the church's settings, English when unset."""
    raw = ((biz or {}).get("settings") or {}).get(KEY)
    raw = raw if isinstance(raw, dict) else {}
    church = [c for c in dict.fromkeys(raw.get("church") or []) if c in LANGS] or list(DEFAULT)
    services = []
    for s in raw.get("services") or []:
        if isinstance(s, dict) and s.get("language") in church and str(s.get("service") or "").strip():
            services.append({"service": " ".join(str(s["service"]).split())[:SERVICE_CHARS],
                             "language": s["language"]})
    return {"church": church, "services": services[:SERVICES_MAX]}


def of_person(contact: Optional[Dict[str, Any]]) -> Optional[str]:
    """Pure: a person's language code, or None when they haven't chosen one."""
    meta = (contact or {}).get("metadata")
    lang = meta.get("language") if isinstance(meta, dict) else None
    return lang if lang in LANGS else None


def bilingual(biz: Optional[Dict[str, Any]]) -> bool:
    return len(of_church(biz)["church"]) > 1


def turn_line(biz: Optional[Dict[str, Any]]) -> str:
    """The per-church part of Chief's instructions (the same for every login, so it caches); '' unless the switch
    is open here and the church speaks more than one language."""
    if not biz or not church_open(biz.get("id")) or not bilingual(biz):
        return ""
    langs = of_church(biz)
    said = " and ".join(SPOKEN[c] for c in langs["church"])
    services = "; ".join(f"the {s['service']} service is in {SPOKEN[s['language']]}" for s in langs["services"])
    first = SPOKEN[langs["church"][0]]
    return ("\n\nLANGUAGES (on here): this church speaks " + said + (f"; {services}" if services else "") + ". "
            "Answer in the language you're spoken to. A text, email or post to people goes in each person's "
            "language: write one version for each language, each going to the people who chose it, and show both "
            f"for approval; anyone who hasn't chosen gets {first}. For the guidebook in Spanish, call guidebook with "
            "language: \"es\".")


# ─── Saving ───────────────────────────────────────────────────────────

def clean(body: Dict[str, Any]) -> Dict[str, Any]:
    """Pure: what may be saved, or ValueError with what to fix."""
    church = [c for c in dict.fromkeys(body.get("church") or []) if isinstance(c, str)]
    bad = [c for c in church if c not in LANGS]
    if bad or not church:
        raise ValueError("Choose English, Spanish or both.")
    services = []
    for s in body.get("services") or []:
        if not isinstance(s, dict):
            continue
        name = " ".join(str(s.get("service") or "").split())[:SERVICE_CHARS]
        if not name:
            continue
        if s.get("language") not in church:
            raise ValueError(f"The {name} service's language isn't one the church speaks.")
        services.append({"service": name, "language": s["language"]})
    if len(services) > SERVICES_MAX:
        raise ValueError(f"At most {SERVICES_MAX} services.")
    return {"church": church, "services": services}


def save_church(biz: Dict[str, Any], body: Dict[str, Any]) -> Dict[str, Any]:
    import business_settings
    value = clean(body)
    out = business_settings.merge(biz["id"], set={KEY: value})
    if out is None:
        raise LookupError("not saved")
    return of_church({"settings": out})


def save_person(biz: Dict[str, Any], contact_id: str, language: Optional[str]) -> Dict[str, Any]:
    """Set (or, with None, clear) one person's language on their record. Only this church's people."""
    if language is not None and language not in LANGS:
        raise ValueError("Choose English or Spanish.")
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", str(contact_id or "")):
        raise ValueError("Which person?")
    rows = sb_clients.sb_get_as_service(f"/contacts?id=eq.{_q(contact_id)}&business_id=eq.{_q(biz['id'])}"
                                        "&select=id,metadata&limit=1")
    if rows is None:
        raise LookupError("not read")
    if not rows:
        raise KeyError("no such person")
    meta = rows[0].get("metadata") if isinstance(rows[0].get("metadata"), dict) else {}
    meta = {k: v for k, v in meta.items() if k != "language"}
    if language:
        meta["language"] = language
    saved = sb_clients.sb_patch_as_service(f"/contacts?id=eq.{_q(contact_id)}&business_id=eq.{_q(biz['id'])}",
                                           {"metadata": meta})
    if saved is None:
        raise LookupError("not saved")
    return {"contact_id": contact_id, "language": language}


# ─── Routes ───────────────────────────────────────────────────────────

def _gate(biz: Dict[str, Any]) -> None:
    import church_follow_up as cfu
    if not cfu.is_church(biz):
        raise HTTPException(404, "not found")
    if not church_open(biz["id"]):
        raise HTTPException(403, NOT_ON)


@router.get("")
def languages(business_id: str, session: UserSession = Depends(sb_clients.authed_request),
              biz: Dict[str, Any] = Depends(business_access("member"))):
    import church_follow_up as cfu
    if not cfu.is_church(biz):
        raise HTTPException(404, "not found")
    if not church_open(biz["id"]):
        return {"on": False}
    return {"on": True, **of_church(biz), "choices": LANGS}


@router.put("")
def languages_save(business_id: str, body: Dict[str, Any] = Body(...),
                   session: UserSession = Depends(sb_clients.authed_request),
                   biz: Dict[str, Any] = Depends(business_access("admin"))):
    _gate(biz)
    try:
        return {"on": True, **save_church(biz, body), "choices": LANGS}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except LookupError:
        raise HTTPException(503, "That didn't save. Nothing was changed. Try again.")


@router.put("/person")
def person_language_save(business_id: str, body: Dict[str, Any] = Body(...),
                         session: UserSession = Depends(sb_clients.authed_request),
                         biz: Dict[str, Any] = Depends(business_access("manager"))):
    _gate(biz)
    try:
        return save_person(biz, str(body.get("contact_id") or ""), body.get("language") or None)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except KeyError:
        raise HTTPException(404, "No one by that id at this church.")
    except LookupError:
        raise HTTPException(503, "That didn't save. Nothing was changed. Try again.")
