"""feature_switches.py — every three-way switch, on one list (2026-12-02).

WHY THIS EXISTS. A feature ships at `owner` (Kevin's own churches, Love City)
while he tries it, then goes to every church on his word. On 2026-12-01 the
audit (kai/reviews/love-city-only-switches.md) found 28 features still Love
City only, some for weeks after he had said yes, and 12 that were on for every
church only because a Railway variable said so. A switch's truth lived in up
to four places and its plan in a worklog sentence, so nothing came due.

THE RULE. The code default is the record. A push for every church is a small
PR that changes the default from "owner" to "on"; Railway stays the emergency
lever (X=owner or X=off rolls a feature back in about two minutes).

THE LIST. feature_switches.json holds one row per switch: its plain name,
its intent, the day it went to Love City only, the one thing Kevin should try,
and what it needs. CI (__tests__/test_feature_switches.py) holds the code to
it: every switch the scanner below finds is on the list, every row is still
in the code, a switch read in several files has one default, and a switch
that is on for every church never needs one that isn't.

WHAT A SWITCH IS HERE. An environment read whose fallback is one of
off / owner / preview / on, in a module that says "owner" or "preview": the
`(os.environ.get("X") or "owner")` pattern, with the name or the fallback in
a module constant (SWITCH, ENV, DEFAULT) or written in place. Plain on/off
kill switches aren't three-way and aren't listed.

The state a page shows is what THIS process reads: its own environment (a
Railway value) or else the code default. The worker's environment isn't
visible from the web service, so a value set on one service only is a drift
the Railway variables screen has to show.
"""
from __future__ import annotations

import ast
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
REGISTRY_PATH = ROOT / "feature_switches.json"

MODES = ("off", "preview", "owner", "on")
# preview = the platform owner only (Kevin himself); owner = his churches.
LIMITED = ("preview", "owner")

INTENTS = {
    "every_church": "Every church, after Kevin tries it",
    "owner_by_design": "Kevin's churches only, on purpose",
    "opt_in": "Each church turns it on for itself",
    "not_yet": "Not ready for anyone yet",
}

STATE_WORDS = {
    "on": "Every church",
    "owner": "Love City only",
    "preview": "Kevin only",
    "off": "Off",
}

# Names the scanner sees that aren't switches (an address, a commit id).
NOT_SWITCHES = {"PLATFORM_OWNER_EMAIL", "AGENTCARD_ALLOWED_USER_IDS", "RAILWAY_GIT_COMMIT_SHA"}

# The "Love City only for over a week" line in the Monday reminder.
REMIND_AFTER_DAYS = 7


# ─── The scanner (what CI and the page both read) ───────────────────────

def _module_consts(tree: ast.Module) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for st in tree.body:
        if isinstance(st, ast.Assign) and isinstance(st.value, ast.Constant) \
                and isinstance(st.value.value, str):
            for t in st.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = st.value.value
    return out


def _is_env_get(call: ast.AST) -> bool:
    if not isinstance(call, ast.Call) or not call.args:
        return False
    f = ast.unparse(call.func)
    return f in ("os.environ.get", "environ.get", "os.getenv", "getenv")


def scan_source(source: str, filename: str = "") -> List[Dict[str, Any]]:
    """Every three-way switch read in one module's source: name, fallback,
    the function it's read in, and the line."""
    try:
        tree = ast.parse(source.lstrip("﻿"))
    except SyntaxError:
        return []
    strings = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    if not strings & set(LIMITED):
        return []
    consts = _module_consts(tree)

    def value(n: Optional[ast.AST]) -> Optional[str]:
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return n.value
        if isinstance(n, ast.Name):
            return consts.get(n.id)
        return None

    # A module-level tuple of words (MODES = ("off", "owner", "on")).
    tuples: Dict[str, set] = {}
    for st in tree.body:
        if isinstance(st, ast.Assign) and isinstance(st.value, (ast.Tuple, ast.List, ast.Set)):
            words = {e.value for e in st.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
            for t in st.targets:
                if isinstance(t, ast.Name):
                    tuples[t.id] = words

    # Each read belongs to its innermost function, and counts only when
    # that function accepts a limited mode itself (a kill switch in a module
    # that says "owner" elsewhere isn't three-way).
    owner_of: Dict[int, str] = {}
    three_way: Dict[int, bool] = {}
    fns = [fn for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for fn in sorted(fns, key=lambda f: -getattr(f, "lineno", 0)):
        words: set = set()
        for n in ast.walk(fn):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                words.add(n.value)
            elif isinstance(n, ast.Name) and n.id in tuples:
                words |= tuples[n.id]
        ok = bool(words & set(LIMITED))
        for n in ast.walk(fn):
            owner_of.setdefault(id(n), fn.name)
            three_way.setdefault(id(n), ok)

    found: List[Dict[str, Any]] = []
    for n in ast.walk(tree):
        call = fallback = None
        if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) and len(n.values) == 2 \
                and _is_env_get(n.values[0]) and len(n.values[0].args) == 1:
            call, fallback = n.values[0], n.values[1]
        elif _is_env_get(n) and len(n.args) == 2:
            call, fallback = n, n.args[1]
        if call is None or not three_way.get(id(n)):
            continue
        name, default = value(call.args[0]), value(fallback)
        if not name or name in NOT_SWITCHES:
            continue
        if (default or "").strip().lower() not in MODES:
            continue
        found.append({"name": name, "default": default.strip().lower(), "module": filename,
                      "function": owner_of.get(id(n), ""), "line": getattr(n, "lineno", 0)})
    return found


def scan(root: Path = ROOT) -> Dict[str, List[Dict[str, Any]]]:
    """Every switch in the backend's top-level modules, by name."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for p in sorted(root.glob("*.py")):
        try:
            src = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for hit in scan_source(src, p.name):
            out.setdefault(hit["name"], []).append(hit)
    return out


# ─── The list ───────────────────────────────────────────────────────────

def registry(path: Path = REGISTRY_PATH) -> List[Dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["switches"]


_code_defaults: Dict[str, str] = {}


def code_defaults() -> Dict[str, str]:
    """name → the default in the code (read once a process)."""
    if not _code_defaults:
        for name, hits in scan().items():
            _code_defaults[name] = hits[0]["default"]
    return _code_defaults


def _parse_day(v: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def state_of(row: Dict[str, Any], *, env: Optional[Dict[str, str]] = None,
             defaults: Optional[Dict[str, str]] = None, today: Optional[date] = None) -> Dict[str, Any]:
    """One row as the Switches page shows it: the mode this process runs,
    where it comes from (the code or a Railway value), and days limited."""
    env = os.environ if env is None else env
    defaults = code_defaults() if defaults is None else defaults
    today = today or datetime.now(timezone.utc).date()
    name = row["name"]
    code = defaults.get(name)
    raw = (env.get(name) or "").strip().lower()
    source = "railway" if raw else "code"
    mode = raw or (code or "off")
    if mode not in MODES:
        mode = "off"
    since = _parse_day(row.get("owner_since"))
    days = (today - since).days if (mode in LIMITED and since) else None
    return {
        "name": name,
        "words": row.get("words") or name,
        "intent": row.get("intent"),
        "intent_words": INTENTS.get(row.get("intent") or "", ""),
        "mode": mode,
        "state": STATE_WORDS[mode],
        "source": source,
        "code_default": code,
        "railway_value": raw or None,
        "owner_since": row.get("owner_since"),
        "days_limited": days,
        "test": row.get("test") or "",
        "needs": list(row.get("needs") or []),
        "modules": list(row.get("modules") or []),
    }


def needs_warnings(rows: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    """name → the switches it needs that aren't on as widely as it is."""
    rank = {"off": 0, "preview": 1, "owner": 2, "on": 3}
    by = {r["name"]: r for r in rows}
    out: Dict[str, List[str]] = {}
    for r in rows:
        for need in r.get("needs") or []:
            other = by.get(need)
            if other is None or rank[other["mode"]] < rank[r["mode"]]:
                out.setdefault(r["name"], []).append(need)
    return out


def overview(*, env: Optional[Dict[str, str]] = None, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """Every switch, Love City only and the longest waiting first."""
    rows = [state_of(r, env=env, today=today) for r in registry()]
    warn = needs_warnings(rows)
    for r in rows:
        r["needs_waiting"] = warn.get(r["name"], [])
        r["push_ready"] = r["mode"] != "on" and r["intent"] == "every_church"
    order = {"owner": 0, "preview": 1, "off": 2, "on": 3}
    rows.sort(key=lambda r: (order[r["mode"]], -(r["days_limited"] or 0), r["words"].lower()))
    return rows


def waiting(rows: List[Dict[str, Any]], days: int = REMIND_AFTER_DAYS) -> List[Dict[str, Any]]:
    """Meant for every church, still limited, for more than `days` days."""
    return [r for r in rows if r["intent"] == "every_church" and r["mode"] in LIMITED
            and (r["days_limited"] or 0) > days]
