"""
chief_impact.py: every new thing a person can do in the app either teaches
Chief or says why not (M-9 step 3, the check).

Kevin, 2026-11-28: "Any changes we do in the system, Chief needs to be aware
of, at all times." M-7 (the Sunday hub's roles) and M-8 (group leaders)
shipped routes a pastor uses every week, and Chief had no verb for either:
asked to make someone a group's co-leader, it could only say where the page
is. Nothing failed, so nobody noticed.

THE RULE (CLAUDE.md, docs/desks/README.md, docs/desks/chief.md, the PR
template): a PR that adds or changes something a user can do teaches Chief
(a verb, prompt text or a skill) or says why not.

THE CHECK (__tests__/test_chief_impact.py, in CI): every write route a
signed-in practitioner or church login can call is in chief_impact.json,
in exactly one of

    verbs           the route → the Chief verb that does the same thing
                    (in ACTION_HANDLERS and action_registry)
    not_for_chief   the route → why Chief should never do it (a reason a
                    reviewer can read: more than 15 characters and three
                    words, not only placeholders like "later" or "TBD")
    gaps            today's routes Chief can't do yet (seeded 2026-11-28).
                    This list only shrinks: a new route never goes here.
                    Every gap must be one of the seed's own routes
                    (chief_impact_seeded_gaps.txt, frozen), so a gap can be
                    removed but never added or swapped for a new route.

So a new route fails CI until its PR maps it to a verb or opts it out with a
reason, and the chief desk works `gaps` down (`python scripts/chief_impact_tool.py
report`). The test also pins the exact set of `skip_prefixes`: a new prefix
exempts a whole area, so adding one is a reviewed change to the test.

WHICH ROUTES. A write route (POST, PUT, PATCH, DELETE) on the app whose
dependencies include a signed-in login (auth_supabase.require_user /
require_user_session, sb_clients.authed_request, business_access) and not
the platform owner's gate (lead_admin.require_owner: Mission Control).
Routes with no login at all (public pages, webhooks, the member app's own
token) are not Chief's: no practitioner is acting. `skip_prefixes` in the
file names the rest of what isn't a person's work in their business (Chief's
own endpoints, the AI plumbing), each with its reason.

WHAT IT CAN'T SEE. Writes the app makes straight to the database (Supabase
from the browser) have no route here. The rule still applies to them; the
check can't.
"""
from __future__ import annotations

import json
import pathlib
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

FILE = pathlib.Path(__file__).with_name("chief_impact.json")
SEEDED_FILE = pathlib.Path(__file__).with_name("chief_impact_seeded_gaps.txt")
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")

# A login's dependencies (qualname tails), and the platform owner's gate.
LOGIN_DEPS = ("require_user", "require_user_session", "authed_request", "business_access.<locals>._dep")
OWNER_DEPS = ("require_owner",)

# A reason has to say something a reviewer can read. The cross-review (M4) found ".", "x", "no", "skip",
# "n.a.", "TBD." and "later." all passing the old pattern. Now: more than REASON_MIN_CHARS characters, at
# least three words, and not only placeholder words once the punctuation is gone ("TBD - fix later, todo"
# fails). skip_prefixes are held to the same rule (test_the_file_is_tidy).
REASON_MIN_CHARS = 15
REASON_MIN_WORDS = 3
_LAZY_WORDS = frozenset({
    "todo", "tbd", "tba", "tk", "later", "soon", "yet", "na", "n", "a", "none", "nothing", "skip", "skipped",
    "no", "nope", "x", "xx", "xxx", "fix", "fixme", "wip", "pending", "unknown", "placeholder", "temp", "tmp",
    "not", "for", "chief", "now", "ok", "idk", "misc", "other", "etc", "see", "above", "same", "reason", "why",
    "because", "it", "is", "the", "this", "that", "to", "do", "done", "needed", "required", "needs", "review",
})


def real_reason(why: Any) -> bool:
    """A reason a reviewer can read: not a placeholder (see _LAZY_WORDS)."""
    if not isinstance(why, str):
        return False
    text = why.strip()
    words = re.findall(r"[a-z0-9]+", text.casefold())
    return (len(text) > REASON_MIN_CHARS and len(words) >= REASON_MIN_WORDS
            and any(w not in _LAZY_WORDS for w in words))


def load(path: Optional[pathlib.Path] = None) -> Dict[str, Any]:
    return json.loads((path or FILE).read_text(encoding="utf-8"))


def seeded_text(path: Optional[pathlib.Path] = None) -> str:
    """The frozen seed file, with LF line endings whatever the checkout did to them."""
    return (path or SEEDED_FILE).read_bytes().decode("utf-8").replace("\r\n", "\n")


def seeded_gaps(path: Optional[pathlib.Path] = None) -> frozenset:
    """The routes gaps was seeded with (2026-11-28). gaps may only ever hold these."""
    return frozenset(line.strip() for line in seeded_text(path).split("\n")
                     if line.strip() and not line.lstrip().startswith("#"))


def _deps(dependant: Any, out: set) -> set:
    for d in getattr(dependant, "dependencies", None) or []:
        call = d.call
        out.add(getattr(call, "__qualname__", None) or getattr(call, "__name__", None) or type(call).__name__)
        _deps(d, out)
    return out


def _has(deps: Iterable[str], names: Tuple[str, ...]) -> bool:
    return any(d == n or d.endswith("." + n) for d in deps for n in names)


def route_key(method: str, path: str) -> str:
    return f"{method} {path}"


def login_write_routes(app: Any) -> List[Dict[str, str]]:
    """Every write route a signed-in login (not the platform owner's gate)
    can call: {key, method, path, module, endpoint}, sorted by key."""
    from fastapi.routing import APIRoute
    seen: Dict[str, Dict[str, str]] = {}
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        methods = [m for m in sorted(r.methods or ()) if m in WRITE_METHODS]
        if not methods:
            continue
        deps = _deps(r.dependant, set())
        if not _has(deps, LOGIN_DEPS) or _has(deps, OWNER_DEPS):
            continue
        for m in methods:
            key = route_key(m, r.path)
            seen.setdefault(key, {"key": key, "method": m, "path": r.path,
                                  "module": getattr(r.endpoint, "__module__", ""),
                                  "endpoint": getattr(r.endpoint, "__name__", "")})
    return [seen[k] for k in sorted(seen)]


def skipped(path: str, data: Dict[str, Any]) -> Optional[str]:
    """Why a path isn't a person's work in their business, or None."""
    for prefix, why in (data.get("skip_prefixes") or {}).items():
        if prefix.startswith("_"):
            continue
        if path == prefix.rstrip("/") or path.startswith(prefix if prefix.endswith("/") else prefix + "/"):
            return why
    return None


def in_scope(app: Any, data: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    data = data if data is not None else load()
    return [r for r in login_write_routes(app) if skipped(r["path"], data) is None]


def _gap_keys(data: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for k, v in (data.get("gaps") or {}).items():
        if k.startswith("_"):
            continue
        out.extend(v if isinstance(v, list) else [])
    return out


def check(app: Any, data: Optional[Dict[str, Any]] = None, *, handlers: Optional[Iterable[str]] = None,
          known: Optional[Iterable[str]] = None,
          effect_of: Optional[Callable[[str], Optional[str]]] = None,
          seeded: Optional[Iterable[str]] = None) -> Dict[str, List[str]]:
    """What's wrong, by kind. Every list empty is a pass.

    new          a route in none of the three lists
    twice        a route in more than one
    gone         a listed route the app no longer has (delete the line)
    bad_verb     a mapped verb Chief doesn't have, the registry doesn't class,
                 or that isn't a write (a read or a navigate doesn't do it)
    no_reason    a not_for_chief line with no real reason (real_reason)
    unseeded     a gap that isn't one of `seeded` (the frozen seed,
                 seeded_gaps()): a new route put in gaps, or swapped in for
                 one Chief learned. Only checked when `seeded` is given.
    """
    data = data if data is not None else load()
    routes = {r["key"] for r in in_scope(app, data)}
    verbs = {k: v for k, v in (data.get("verbs") or {}).items() if not k.startswith("_")}
    nope = {k: v for k, v in (data.get("not_for_chief") or {}).items() if not k.startswith("_")}
    gaps = _gap_keys(data)
    listed: Dict[str, int] = {}
    for k in list(verbs) + list(nope) + gaps:
        listed[k] = listed.get(k, 0) + 1
    out: Dict[str, List[str]] = {"new": [], "twice": [], "gone": [], "bad_verb": [], "no_reason": [],
                                 "unseeded": []}
    out["new"] = sorted(routes - set(listed))
    out["twice"] = sorted(k for k, n in listed.items() if n > 1)
    out["gone"] = sorted(set(listed) - routes)
    handlers = set(handlers) if handlers is not None else None
    known = set(known) if known is not None else None
    for k, v in sorted(verbs.items()):
        names = v if isinstance(v, list) else [v]
        for verb in names:
            if not isinstance(verb, str) or (handlers is not None and verb not in handlers) or (
                    known is not None and verb not in known) or (
                    effect_of is not None and effect_of(verb) != "write"):
                out["bad_verb"].append(f"{k} → {verb!r}")
    out["no_reason"] = sorted(k for k, why in nope.items() if not real_reason(why))
    if seeded is not None:
        out["unseeded"] = sorted(set(gaps) - set(seeded))
    return out


def area_of(path: str) -> str:
    """A route's area for the report: its first segment, and the second
    under /church (/church/groups, /church/sunday …)."""
    parts = [p for p in path.split("/") if p and not p.startswith("{")]
    if not parts:
        return "/"
    if parts[0] == "church" and len(parts) > 1:
        return f"/church/{parts[1]}"
    return "/" + parts[0]


def report(app: Any, data: Optional[Dict[str, Any]] = None, *, full: bool = False) -> str:
    """Today's gaps, by area, largest first: what the chief desk works down."""
    data = data if data is not None else load()
    routes = {r["key"]: r for r in in_scope(app, data)}
    verbs = [k for k in (data.get("verbs") or {}) if not k.startswith("_") and k in routes]
    nope = [k for k in (data.get("not_for_chief") or {}) if not k.startswith("_") and k in routes]
    gaps = [k for k in _gap_keys(data) if k in routes]
    by_area: Dict[str, List[str]] = {}
    for k in gaps:
        by_area.setdefault(area_of(k.split(" ", 1)[1]), []).append(k)
    lines = [f"CHIEF IMPACT: {len(routes)} write routes a signed-in login can call; "
             f"{len(verbs)} have a Chief verb, {len(nope)} aren't for Chief, {len(gaps)} are gaps.",
             ""]
    for note in (data.get("gaps") or {}).get("_next", []) if isinstance((data.get("gaps") or {}).get("_next"), list) else []:
        lines.append(f"NEXT: {note}")
    if lines[-1] != "":
        lines.append("")
    for area, keys in sorted(by_area.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        lines.append(f"{area}  ({len(keys)})")
        if full:
            lines.extend(f"    {k}" for k in sorted(keys))
    return "\n".join(lines).rstrip() + "\n"
