"""church_guidebook.py — the guidebook: one book for Chief, the Help Center and new staff (mission M-15).

Kevin, 2026-12-02: the Help Center IS the guidebook, every chapter in one fixed layout, so Chief and people read
the same thing and Chief can find its way reliably (kai/reviews/M-15-chief-guidebook.md, approved as mocked).

    guidebook/church/<id>.md ... one chapter per file: frontmatter (id, title, group, covers, for, owner,
                                 checked, spoken, pages, verbs, routes, never, related, four guided
                                 questions, not_yet) and the written parts (What it is, Off-limits,
                                 Common questions). The ids never change: a link, a search result and
                                 Chief's lookup all point at `serving#how/offer-an-open-spot`
    chapters() ................. the 26 church chapters, read once
    toc_block() ................ the table of contents for the per-church part of Chief's instructions
                                 (the same for every login of a church, so it caches)
    chapter_text() ............. one chapter or one section, as THIS login may see it

One source per fact. A chapter's how-tos are the Help Center map's own answers (church_findway, exported from the
app), what Chief can do is the code (ACTION_HANDLERS, the switches, the login's lane), what it can't yet is
chief_impact.json. Only what nothing else knows is written here.

The walls are the screens': a page's `sees` (church_findway.shown_to), the login's areas and duties. A chapter
whose pages this login has none of is not read to it, and a how-to on a page it hasn't is left out.

Switched by CHIEF_GUIDEBOOK: off | owner | on (default owner: the platform owner's own churches, for Kevin's
testing). "Push for everyone" is setting it to on (docs/M-15-PUSH-LIST.md).
"""
from __future__ import annotations

import json
import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

DIR = Path(__file__).with_name("guidebook") / "church"
SECTIONS = ("what", "who", "ours", "how", "questions", "chief", "off-limits", "related")
GROUPS = ("The office", "Sunday", "People and care", "Money", "Messages and reach", "Planning, account and help")
KINDS = ("time", "person", "choice", "text", "days", "number", "yesno")
FOR = ("church", "team", "group")
RESULT_MAX = 4000       # one lookup's result
HOW_MAX = 14            # how-tos a whole-chapter read lists by name before "more"
AREA_WORDS = {"worship_media": "Worship & media", "kids_youth": "Kids & youth", "people_care": "People & care",
              "groups_classes": "Groups & classes", "office": "the office", "website_outreach": "Website & outreach",
              "messages_safety": "Messages & safety"}


# ─── The switch ───────────────────────────────────────────────────────

def mode() -> str:
    m = (os.environ.get("CHIEF_GUIDEBOOK") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(business_id: Any) -> bool:
    """Off; the platform owner's own churches (member_asks.platform_church, kept ten minutes); or every church.
    A read that fails is a no."""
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


def open_here(business_id: Any) -> bool:
    """For the answer check's list of what Chief can do: on here, without a read. Can't tell is no."""
    m = mode()
    if not business_id or m == "off":
        return False
    if m == "on":
        return True
    try:
        import member_asks
        return member_asks.platform_church_kept(business_id) is True
    except Exception:  # noqa: BLE001
        return False


# ─── Reading the chapters ─────────────────────────────────────────────

def _parse(text: str) -> Dict[str, Any]:
    import yaml
    if not text.startswith("---\n"):
        raise ValueError("no frontmatter")
    head, body = text[4:].split("\n---\n", 1)
    ch = yaml.safe_load(head) or {}
    parts: Dict[str, str] = {}
    for block in re.split(r"^## ", body, flags=re.M)[1:]:
        title, _, rest = block.partition("\n")
        parts[title.strip().lower()] = rest.strip()
    ch["what"] = parts.get("what it is", "")
    ch["off_limits"] = [ln[2:].strip() for ln in parts.get("off-limits", "").splitlines() if ln.startswith("- ")]
    common: List[Tuple[str, str]] = []
    for m in re.finditer(r"^### (.+?)\n(.+?)(?=^### |\Z)", parts.get("common questions", ""), flags=re.M | re.S):
        common.append((m.group(1).strip(), m.group(2).strip()))
    ch["common"] = common
    return ch


# What a chapter's `reach_social:` part replaces where the Reach redesign is on (REACH_SOCIAL, M-18): the app draws
# Social media as one page there, Outreach on the Messages door, and Video studio and Clips on Media.
REACH_KEYS = ("title", "covers", "spoken", "what", "pages", "not_yet", "checked")


def chapters() -> Dict[str, Dict[str, Any]]:
    """Every church chapter by id, in the table of contents' order (its group, then the file's `order`). Where the
    Reach redesign is on for this turn or request (church_findway.REACH), a chapter's `reach_social` part replaces
    its own words and pages, so the book says what this login's menu shows."""
    import church_findway as cf
    return _chapters(cf._reach())


def _switched(ch: Dict[str, Any]) -> Dict[str, Any]:
    over = ch.get("reach_social") or {}
    return {**ch, **{k: v for k, v in over.items() if k in REACH_KEYS}}


@lru_cache(maxsize=2)
def _chapters(reach: bool = False) -> Dict[str, Dict[str, Any]]:
    if reach:
        return {cid: _switched(ch) for cid, ch in _chapters(False).items()}
    out: List[Dict[str, Any]] = []
    for path in sorted(DIR.glob("*.md")):
        try:
            ch = _parse(path.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — CI holds every file to parse; at runtime a bad one is skipped
            logger.warning("guidebook: %s didn't parse (%s)", path.name, type(e).__name__)
            continue
        out.append(ch)
    out.sort(key=lambda c: (GROUPS.index(c["group"]) if c.get("group") in GROUPS else 99, int(c.get("order") or 0)))
    return {c["id"]: c for c in out}


def find(words: Any) -> Optional[Dict[str, Any]]:
    """A chapter by its id ("serving", "serving#how/x"), its title, or everyday words ("volunteers", "payroll"):
    the chapter whose id, title, covers and pages' names and search words share the most words with what was
    asked."""
    said = str(words or "").strip().lower()
    if not said:
        return None
    cid = said.split("#", 1)[0].strip()
    chs = chapters()
    if cid in chs:
        return chs[cid]
    import church_findway as cf
    asked = set(cf.key_words(said))
    if not asked:
        return None
    best, score = None, 0.0
    for ch in chs.values():
        pages = [cf.page(k) or {} for k in ch.get("pages") or []]
        names = " ".join(f"{p.get('name', '')} {' '.join(p.get('words') or [])}" for p in pages)
        own = set(cf.key_words(f"{ch['id'].replace('-', ' ')} {ch['title']}"))
        rest = set(cf.key_words(f"{ch.get('covers', '')} {names}"))
        s = 2.0 * len(asked & own) + len(asked & rest)
        if s > score:
            best, score = ch, s
    return best


# ─── The table of contents (per church, cached) ───────────────────────

def _toc_text() -> str:
    rows: List[str] = []
    group = None
    for ch in chapters().values():
        if ch["group"] != group:
            group = ch["group"]
            rows.append(f"  {group}:")
        rows[-1] += f" {ch['id']} ({ch['title']});"
    return "\n".join(r.rstrip(";") for r in rows)


def toc_block(biz: Optional[Dict[str, Any]]) -> str:
    """The guidebook's table of contents, for the per-church part of the prompt: the same for every login of a
    church. Empty unless the business is a church and the switch is open for it."""
    try:
        import church_follow_up as cfu
        if mode() == "off" or not biz or not cfu.is_church(biz) or not church_open(biz.get("id")):
            return ""
        toc = _toc_text()
    except Exception as e:  # noqa: BLE001 — no table means today's Chief
        print(f"[church_guidebook] the table of contents wasn't read: {type(e).__name__}", flush=True)
        return ""
    if not toc:
        return ""
    return (
        "THE GUIDEBOOK — this church's system, chapter by chapter, the same book its Help Center shows. Every "
        "chapter has the same parts: what (what it is), who (who uses it and what each sees), how (the steps, "
        "how/<answer id>), questions, chief (what you can do there at this church, and what not yet), off-limits, "
        "related. Chapters, by id:\n" + toc + "\n"
        "  How to use it: when someone asks how a part of the system works, what it's for, who uses it, or what you "
        "can do there, call guidebook with the chapter's id (and a section for one part). It is filtered to this "
        "login's walls; say what it says, give the place door first, and offer to open the page or do the step. "
        "For who does what at this church, whos_who stays the lookup.\n" + _answers_prompt(biz)
    )


def _answers_prompt(biz: Dict[str, Any]) -> str:
    """How to save a church's answer, where the guided questions are switched on (chief_guide_answer)."""
    try:
        import church_guide_answers
        import chief_guide_answer
        return (chief_guide_answer.PROMPT.strip() + "\n") if church_guide_answers.church_open(biz.get("id")) else ""
    except Exception:  # noqa: BLE001 — no line means the questions aren't offered
        return ""


# ─── One chapter, as this login may see it ────────────────────────────

def _pages(ch: Dict[str, Any]) -> List[Dict[str, Any]]:
    import church_findway as cf
    return [p for p in (cf.page(k) for k in ch.get("pages") or []) if p]


def readable(ch: Dict[str, Any], scope: Optional[Dict[str, Any]], duties: Any = None) -> bool:
    """A chapter is this login's when it has at least one of its pages (a chapter with no pages, like
    Talking with Chief, is everyone's)."""
    import church_findway as cf
    pages = _pages(ch)
    return not pages or any(cf.shown_to(p, scope, duties) for p in pages)


def who_part(ch: Dict[str, Any]) -> str:
    """Who uses it, from the screens' own walls (each page's `sees`)."""
    every, money, areas, owner = False, False, [], False
    for p in _pages(ch):
        sees = p.get("sees")
        if sees == "every":
            every = True
        elif sees == "money":
            money = True
        elif isinstance(sees, list) and sees:
            areas += [AREA_WORDS.get(a, a) for a in sees if AREA_WORDS.get(a, a) not in areas]
        else:
            owner = True
    bits = []
    if every:
        bits.append("every login")
    if areas:
        bits.append("logins with " + ", ".join(areas))
    if money:
        bits.append("money pages: the pastor, Admins and the treasurer only")
    if owner and not (every or areas):
        bits.append("the pastor and Admins")
    seats = ", ".join(ch.get("for") or [])
    out = f"For: {seats}." if seats else ""
    if bits:
        out += " Who sees its pages: " + "; ".join(bits) + ". The pastor and Admins see everything."
    return out.strip()


def how_items(ch: Dict[str, Any], scope: Optional[Dict[str, Any]], duties: Any = None) -> List[Dict[str, Any]]:
    """Every how-to on the chapter's pages this login has: {id, q, a, where, path}."""
    import church_findway as cf
    out: List[Dict[str, Any]] = []
    for p in _pages(ch):
        if not cf.shown_to(p, scope, duties):
            continue
        for a in p.get("answers") or []:
            out.append({"id": a.get("id") or "", "q": a.get("q") or "", "a": a.get("a") or "",
                        "where": p.get("where") or "",
                        "path": "build/settings" if a.get("settings") else cf._path(p)})
    return out


def _impact() -> Dict[str, Any]:
    try:
        return json.loads(Path(__file__).with_name("chief_impact.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _under(route_path: str, prefixes: List[str]) -> bool:
    return any(route_path == p or route_path.startswith(p.rstrip("/") + "/") for p in prefixes)


def gap_count(ch: Dict[str, Any]) -> int:
    """Write routes in the chapter's area Chief has no verb for yet (chief_impact.json gaps)."""
    gaps = _impact().get("gaps") or {}
    pre = ch.get("routes") or []
    return sum(1 for k, routes in gaps.items() if not k.startswith("_")
               for r in routes if _under(r.split(" ", 1)[-1], pre))


def never_lines(ch: Dict[str, Any]) -> List[str]:
    """What Chief must never do here, in chief_impact.json's own words (not_for_chief), each reason once."""
    nf = _impact().get("not_for_chief") or {}
    pre = ch.get("never") or []
    out: List[str] = []
    for route, why in nf.items():
        if route.startswith("_") or not _under(route.split(" ", 1)[-1], pre):
            continue
        if why not in out:
            out.append(why)
    return out


def chief_verbs(ch: Dict[str, Any], business_id: Any, *, handlers: Optional[Dict[str, Any]] = None,
                allowed: Optional[Callable[[str], bool]] = None) -> List[str]:
    """The chapter's verbs that exist, are switched on at this church (chief_truth._switched_off) and this login
    may use."""
    if handlers is None:
        import chief_of_staff
        handlers = chief_of_staff.ACTION_HANDLERS
    import chief_truth
    out: List[str] = []
    for v in ch.get("verbs") or []:
        if v in out or v not in handlers:
            continue
        if chief_truth._switched_off(handlers[v], business_id):
            continue
        if allowed is not None and not allowed(v):
            continue
        out.append(v)
    return out


def _not_yet(ch: Dict[str, Any]) -> List[str]:
    import church_findway as cf
    out = []
    for n in ch.get("not_yet") or []:
        p = cf.page(n.get("page"))
        out.append(f"{n.get('does')}: a person does it at {p['where']}" if p else str(n.get("does")))
    return out


def _part(ch: Dict[str, Any], sec: str, *, scope, duties, business_id, handlers, allowed, ours="") -> str:
    if sec == "what":
        return ch.get("what") or ""
    if sec == "who":
        return who_part(ch)
    if sec == "ours":
        return ours  # the church's answers to the guided questions (church_guide_answers.ours_for)
    if sec == "how":
        items = how_items(ch, scope, duties)
        if not items:
            return "No written steps for this login's pages yet."
        rows = [f"- {i['q']} (how/{i['id']}; {i['where']})" for i in items[:HOW_MAX]]
        if len(items) > HOW_MAX:
            rows.append(f"- …{len(items) - HOW_MAX} more: ask for one by its words or id")
        return "\n".join(rows)
    if sec == "questions":
        return "\n".join(f"- {q}: {a}" for q, a in ch.get("common") or []) or "None written yet."
    if sec == "chief":
        verbs = chief_verbs(ch, business_id, handlers=handlers, allowed=allowed)
        lines = [("You can, here and for this login: " + ", ".join(verbs) + ".") if verbs
                 else "You have no verb for this chapter at this church for this login."]
        ny = _not_yet(ch)
        if ny:
            lines.append("Not yet (send them to the page): " + "; ".join(ny) + ".")
        gaps = gap_count(ch)
        if gaps:
            lines.append(f"{gaps} of this area's write actions have no Chief verb yet; when asked for one you "
                         "can't do, say so and give the page.")
        nev = never_lines(ch)
        if nev:
            lines.append("Never: " + "; ".join(nev) + ".")
        return "\n".join(lines)
    if sec == "off-limits":
        return "\n".join(f"- {x}" for x in ch.get("off_limits") or []) or "Nothing beyond the screens' own walls."
    if sec == "related":
        chs = chapters()
        return ", ".join(f"{r} ({chs[r]['title']})" for r in ch.get("related") or [] if r in chs)
    return ""


TITLES = {"what": "What it is", "who": "Who uses it", "ours": "At our church", "how": "How to",
          "questions": "Common questions", "chief": "What Chief can do here", "off-limits": "Off-limits",
          "related": "Related chapters"}


def chapter_text(ch: Dict[str, Any], section: Optional[str] = None, *, scope: Optional[Dict[str, Any]] = None,
                 duties: Any = None, business_id: Any = None, handlers: Optional[Dict[str, Any]] = None,
                 allowed: Optional[Callable[[str], bool]] = None, ours: str = "") -> Dict[str, Any]:
    """{text, found, section}: the whole chapter in its fixed order, or one section ("how", "chief") or one
    how-to ("how/offer-an-open-spot"), as this login may see it. Not this login's: found False and who to ask.
    `ours`: the church's answers and this login's open questions (church_guide_answers.ours_for)."""
    if not readable(ch, scope, duties):
        return {"found": False, "section": None,
                "text": (f"“{ch['title']}” isn't part of this login's areas. Say so plainly and that the pastor or "
                         "an Admin handles it; don't describe its pages or steps.")}
    sec = (section or "").strip().lower().lstrip("#")
    kw = dict(scope=scope, duties=duties, business_id=business_id, handlers=handlers, allowed=allowed, ours=ours)
    head = f"GUIDEBOOK · {ch['title']} (#{ch['id']}, checked {ch.get('checked')})"
    if sec.startswith("how/"):
        want = sec[4:]
        items = how_items(ch, scope, duties)
        hit = next((i for i in items if i["id"] == want), None)
        if not hit:
            import church_findway as cf
            asked = cf.key_words(want.replace("-", " "))

            def score(i: Dict[str, Any]) -> float:
                q = cf.key_words(i["q"])
                # Shared words; the first word (a how-to starts with what you do: "offer", "fill") weighs a
                # little more; then the Help Center's own fit.
                return (len(set(asked) & set(q)) + (0.5 if asked and asked[0] in q else 0.0)
                        + cf._fit(asked, q))
            scored = sorted(items, key=score, reverse=True)
            hit = scored[0] if scored and set(asked) & set(cf.key_words(scored[0]["q"])) else None
        if not hit:
            return {"found": False, "section": sec,
                    "text": f"{head}\nNo how-to “{want}” on this login's pages. The chapter's how-tos:\n"
                            + _part(ch, "how", **kw)}
        return {"found": True, "section": f"how/{hit['id']}",
                "text": (f"{head} › how/{hit['id']}\n{hit['q']} — {hit['where']} (open with navigate "
                         f"{hit['path']}): {hit['a']}")}
    if sec and sec not in SECTIONS:
        sec = ""
    order = [sec] if sec else list(SECTIONS)
    lines = [head, f"Spoken (for a call): {ch.get('spoken', '')}"] if not sec else [head]
    for s in order:
        body = _part(ch, s, **kw)
        if body:
            lines.append(f"{TITLES[s]} (#{s}):\n{body}")
    text = "\n".join(lines)
    if len(text) > RESULT_MAX:
        text = text[:RESULT_MAX - 60].rsplit("\n", 1)[0] + "\n…(cut to fit: ask for one section by its id)"
    return {"found": True, "section": sec or None, "text": text}


# ─── Staying current (the CI check, __tests__/test_guidebook.py, and the What's New sync) ─────────────

OUTSIDE = Path(__file__).with_name("guidebook") / "outside.json"
ES_DIR = DIR / "es"          # Spanish chapters, when the Spanish setup adds them (CHURCH_LANGUAGES)


def outside() -> Dict[str, Dict[str, str]]:
    """Abilities and route groups that belong in no church chapter, each with its reason."""
    try:
        data = json.loads(OUTSIDE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"verbs": {}, "routes": {}}
    return {k: dict(data.get(k) or {}) for k in ("verbs", "routes")}


def chapter_for_route(route: str) -> Optional[str]:
    """The chapter whose area holds a "METHOD /path" route (its routes or never prefixes), or None."""
    path = route.split(" ", 1)[-1]
    for ch in chapters().values():
        if _under(path, list(ch.get("routes") or []) + list(ch.get("never") or [])):
            return ch["id"]
    return None


def _day(value: Any) -> str:
    return str(value or "")[:10]


def stale_chapters(entries: Any) -> List[Tuple[str, str, str]]:
    """(chapter, its checked date, the newest What's New entry's date) for each chapter a What's New entry
    points at (`chapter:`) after the chapter was last checked. The chapter needs a re-read until its
    `checked` date moves."""
    newest: Dict[str, str] = {}
    for e in entries or []:
        cid, day = (e or {}).get("chapter"), _day((e or {}).get("date"))
        if isinstance(cid, str) and day and day > newest.get(cid, ""):
            newest[cid] = day
    chs = chapters()
    return sorted((cid, _day(chs[cid].get("checked")), day) for cid, day in newest.items()
                  if cid in chs and _day(chs[cid].get("checked")) < day)


def unknown_chapters(entries: Any) -> List[Tuple[str, str]]:
    """(entry id, chapter) for each What's New entry naming a chapter that doesn't exist."""
    chs = chapters()
    return [(str(e.get("id")), str(e.get("chapter"))) for e in entries or []
            if isinstance(e, dict) and e.get("chapter") is not None and e.get("chapter") not in chs]


def translations(es_dir: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """Each Spanish chapter by its id, parsed like the English ones. It names the English chapter it
    translates (`translates`) and the English `checked` date it was made from (`from_checked`)."""
    out: Dict[str, Dict[str, Any]] = {}
    for path in sorted((es_dir or ES_DIR).glob("*.md")):
        ch = _parse(path.read_text(encoding="utf-8"))
        out[str(ch.get("id") or path.stem)] = ch
    return out


def to_refresh(es_dir: Optional[Path] = None) -> List[Tuple[str, str, str]]:
    """(Spanish chapter, the English date it was made from, the English chapter's newer date): the
    translations a newer English version has left behind."""
    chs = chapters()
    out = []
    for cid, es in translations(es_dir).items():
        en = chs.get(str(es.get("translates") or ""))
        if en and _day(es.get("from_checked")) < _day(en.get("checked")):
            out.append((cid, _day(es.get("from_checked")), _day(en.get("checked"))))
    return sorted(out)
