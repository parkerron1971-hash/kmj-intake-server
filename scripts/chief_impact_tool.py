"""
scripts/chief_impact_tool.py: the chief desk's tool for chief_impact.json.

    python scripts/chief_impact_tool.py report [--full]   today's gaps by area (--full: every route)
    python scripts/chief_impact_tool.py suggest [AREA]    for each gap, the verbs that reach the same code
                                                     (AREA as the report names it, e.g. church/groups)
    python scripts/chief_impact_tool.py seed              rebuild verbs + gaps from the code (keeps
                                                     skip_prefixes, not_for_chief and _next)

HOW IT LINKS A ROUTE TO A VERB (seed and suggest). It reads the source, it
doesn't run anything. A route and a Chief verb do the same thing when the
verb's handler, following its calls a few steps, reaches:
  1. the route's own function (Chief calls the route), or
  2. the route's path as a string (Chief calls it over HTTP), or
  3. a public function the route's own code calls that few other routes
     call (the shared service function: "Chief, by the same functions the
     routes use").
Only verbs action_registry classes as writes can cover a write route. It is
a seed, not a proof: a wrong `verbs` line hides a gap. Move it to gaps.
"""
from __future__ import annotations

import ast
import collections
import json
import pathlib
import re
import sys
import warnings
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

Ref = Tuple[str, str]   # (module, name)

# Modules whose functions say nothing about what a route does.
GENERIC = {
    "sb_clients", "auth_supabase", "business_access", "lead_admin", "logging", "json", "re", "os", "time",
    "datetime", "fastapi", "httpx", "asyncio", "typing", "uuid", "api_usage_logger", "rate_limit",
    "spend_guard", "audit_log", "chief_truth", "untrusted_text", "pii_mask", "authorship", "event_spine",
    "storage_links", "email_sender", "twilio_sms", "push_notifications", "notification_engine",
    "business_users_router", "church_follow_up", "vertical_registry", "chief_areas", "church_areas",
    "feature_gates", "pydantic", "urllib", "urllib.parse", "functools", "contextvars", "math",
    "decimal", "base64", "hashlib", "hmac", "secrets", "random", "collections", "itertools",
}
SPECIFIC_MAX = 3      # a shared function called by more routes than this isn't specific
VERBS_MAX = 2         # ...or reached by write verbs from more Chief modules than this
WRITE_DEPTH = 2       # how far "this function writes" looks
_WRITE_NAME = re.compile(r"^(?:sb_(?:post|patch|put|delete|upsert|rpc)\w*|_?(?:insert|upsert)_?\w*)$")
DEPTH_VERB = 4
DEPTH_ROUTE = 2


def _modname(path: pathlib.Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    return ".".join(rel.parts)


class _Mod:
    """One module's functions: what each references."""

    def __init__(self, path: pathlib.Path):
        self.name = _modname(path)
        self.funcs: Dict[str, Set[Ref]] = {}
        self.local: Dict[str, Set[str]] = {}
        self.paths: Dict[str, Set[str]] = {}
        self.writes: Set[str] = set()
        # A dispatch table (`BODIES = {"ask_to_serve": _ask, ...}`): its name → {key: function}.
        self.tables: Dict[str, Dict[Optional[str], str]] = {}
        self.uses: Dict[str, Set[str]] = {}
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            return
        top_imports = self._imports(tree.body)
        defined = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        # A helper that imports a module and hands it back (`def _sp(): import sunday_planning;
        # return sunday_planning`): `sp = _sp(); sp.ask(...)` and `_sp().ask(...)` call that module.
        hands_back: Dict[str, str] = {}
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
                last, imp = n.body[-1], self._imports(list(ast.walk(n)))
                if isinstance(last, ast.Return) and isinstance(last.value, ast.Name) and isinstance(
                        imp.get(last.value.id), str):
                    hands_back[n.name] = imp[last.value.id]

        for n in tree.body:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)                     and isinstance(n.value, ast.Dict):
                rows = {(k.value if isinstance(k, ast.Constant) and isinstance(k.value, str) else None): v.id
                        for k, v in zip(n.value.keys, n.value.values)
                        if isinstance(v, ast.Name) and v.id in defined}
                if rows:
                    self.tables[n.targets[0].id] = rows

        def helper_module(v: ast.AST) -> Optional[str]:
            if isinstance(v, ast.Call) and isinstance(v.func, ast.Name):
                return hands_back.get(v.func.id)
            return None

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.name in self.funcs:
                continue
            imp = dict(top_imports)
            imp.update(self._imports(list(ast.walk(node))))
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
                    mod = helper_module(sub.value)
                    if mod:
                        imp[sub.targets[0].id] = mod
            refs: Set[Ref] = set()
            local: Set[str] = set()
            paths: Set[str] = set()
            uses: Set[str] = set()
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute):
                    tgt = imp.get(sub.value.id) if isinstance(sub.value, ast.Name) else helper_module(sub.value)
                    if isinstance(tgt, str):
                        refs.add((tgt, sub.attr))
                elif isinstance(sub, ast.Name):
                    tgt = imp.get(sub.id)
                    if isinstance(tgt, tuple):
                        refs.add(tgt)
                    elif sub.id in defined and sub.id != node.name:
                        local.add(sub.id)
                    elif sub.id in self.tables:
                        uses.add(sub.id)
                elif isinstance(sub, ast.Constant) and isinstance(sub.value, str) and sub.value.startswith("/"):
                    paths.add(sub.value)
                elif isinstance(sub, ast.JoinedStr):
                    s = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in sub.values)
                    if s.startswith("/"):
                        paths.add(s)
                if _WRITE_NAME.match(getattr(sub, "attr", None) or getattr(sub, "id", None) or "") or (
                        isinstance(sub, ast.Constant) and sub.value in ("POST", "PATCH", "PUT", "DELETE")):
                    self.writes.add(node.name)
            self.funcs[node.name] = refs
            self.local[node.name] = local
            self.paths[node.name] = paths
            self.uses[node.name] = uses

    @staticmethod
    def _imports(nodes: List[ast.AST]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for n in nodes:
            if isinstance(n, ast.Import):
                for a in n.names:
                    out[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
            elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                for a in n.names:
                    out[a.asname or a.name] = (n.module, a.name)
        return out


class Index:
    def __init__(self) -> None:
        self.mods: Dict[str, _Mod] = {}
        for p in ROOT.glob("*.py"):
            m = _Mod(p)
            self.mods[m.name] = m

    def start_of(self, fn: Any) -> List[Ref]:
        """Where a handler's code is. A factory's handler is renamed (`handle.__name__ =
        "handle_ask_to_serve"`), so its code's own name is the one the source has, and the body a
        factory was handed (`_handler("ask_time_off", _ask_time_off)`) is in its closure."""
        import inspect
        g = inspect.unwrap(fn)
        mod = getattr(g, "__module__", "")
        name = getattr(g, "__name__", "")
        m = self.mods.get(mod)
        if m and name not in m.funcs and getattr(g, "__code__", None) is not None:
            name = g.__code__.co_name
        out = [(mod, name)]
        try:
            held = inspect.getclosurevars(g).nonlocals.values()
        except (TypeError, ValueError):
            held = ()
        for f in held:
            if inspect.isfunction(f):
                out.append((f.__module__, f.__name__))
        return out

    def reach(self, start: Any, depth: int, verb: Optional[str] = None) -> Tuple[Set[Ref], Set[str]]:
        """What a function (or a list of them) reaches in `depth` steps: functions and path strings.
        A dispatch table with the verb as a key is followed to that entry only."""
        seen: Set[Ref] = set()
        paths: Set[str] = set()
        frontier = list(start) if isinstance(start, list) else [start]
        for _ in range(depth + 1):
            nxt: List[Ref] = []
            for mod, fn in frontier:
                if (mod, fn) in seen:
                    continue
                seen.add((mod, fn))
                m = self.mods.get(mod)
                if not m or fn not in m.funcs:
                    continue
                paths |= m.paths.get(fn, set())
                for r in m.funcs[fn]:
                    if r[0] not in GENERIC and r not in seen:
                        nxt.append(r)
                for loc in m.local.get(fn, ()):
                    nxt.append((mod, loc))
                for t in m.uses.get(fn, ()):
                    rows = m.tables[t]
                    for f in ([rows[verb]] if verb in rows else rows.values()):
                        nxt.append((mod, f))
            frontier = nxt
        return seen, paths


def _norm(path: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", path.split("?", 1)[0]).rstrip("/")


def _app():
    warnings.filterwarnings("ignore")
    import kmj_intake_automation
    return kmj_intake_automation.app


def links(app: Any, data: Dict[str, Any]) -> Dict[str, List[str]]:
    """route key → the write verbs that reach the same code, by the three rules."""
    import inspect
    import action_registry
    import chief_impact
    import chief_of_staff
    idx = Index()
    routes = chief_impact.in_scope(app, data)
    route_reach: Dict[str, Set[Ref]] = {}
    callers: Dict[Ref, int] = collections.Counter()
    for r in routes:
        seen, _ = idx.reach((r["module"], r["endpoint"]), DEPTH_ROUTE)
        seen.discard((r["module"], r["endpoint"]))
        specific = {x for x in seen if not x[1].startswith("_") and x[0] not in GENERIC}
        route_reach[r["key"]] = specific
        for x in specific:
            callers[x] += 1
    verb_reach: Dict[str, Tuple[Set[Ref], Set[str]]] = {}
    for verb, fn in chief_of_staff.ACTION_HANDLERS.items():
        if action_registry.effect(verb) != "write":
            continue
        verb_reach[verb] = idx.reach(idx.start_of(fn), DEPTH_VERB, verb)
    # How many Chief modules' write verbs reach a function: one module's verbs often share one
    # dispatcher (chief_church_schedule's nine), which says nothing about how specific it is.
    home = {verb: idx.start_of(chief_of_staff.ACTION_HANDLERS[verb])[0][0] for verb in verb_reach}
    reached_from: Dict[Ref, Set[str]] = collections.defaultdict(set)
    for verb, (seen, _) in verb_reach.items():
        for x in seen:
            reached_from[x].add(home[verb])

    _writes: Dict[Ref, bool] = {}

    def writes(x: Ref) -> bool:
        """It writes, or a function it reaches in WRITE_DEPTH steps does (`withdraw` → its own `_save`)."""
        if x not in _writes:
            seen, _ = idx.reach(x, WRITE_DEPTH)
            _writes[x] = any(y[1] in idx.mods[y[0]].writes for y in seen if y[0] in idx.mods)
        return _writes[x]

    out: Dict[str, List[str]] = {}
    for r in routes:
        own: Ref = (r["module"], r["endpoint"])
        # Rule 2 needs two segments: a one-segment string is as often a Supabase table ("/offerings?…") as a route.
        want = _norm(r["path"]) if _norm(r["path"]).count("/") >= 2 else None
        # Rule 3: a function that writes, specific to a few routes and a few verbs. A shared read
        # (media_library.read, church_duties.standing) links everything to everything.
        shared = {x for x in route_reach[r["key"]]
                  if callers[x] <= SPECIFIC_MAX and len(reached_from[x]) <= VERBS_MAX and writes(x)}
        hits = []
        for verb, (seen, paths) in verb_reach.items():
            if own in seen or any(_norm(p) == want for p in paths) or (shared & seen):
                hits.append(verb)
        # Several verbs: keep the ones whose names share a word with the route (take_back ~ withdraw
        # doesn't, so then all of them stay, for a person to narrow).
        if len(hits) > 1:
            words = _words(r["path"] + " " + r["endpoint"])
            named = [v for v in hits if _words(v) & words]
            hits = named or hits
        if hits:
            out[r["key"]] = sorted(hits)
    return out


_STOP_WORDS = {"church", "business", "id", "set", "add", "new", "the", "a", "of", "to", "post", "put", "get",
               "route", "handle", "do", "my", "own"}


def _words(text: str) -> Set[str]:
    """The words of a path, an endpoint or a verb, roughly stemmed (asks → ask)."""
    out = set()
    for w in re.split(r"[^a-z]+", text.lower()):
        if len(w) > 2 and w not in _STOP_WORDS:
            out.add(w[:-1] if w.endswith("s") and len(w) > 3 else w)
    return out


def seed() -> None:
    """Place every route no list has yet (verbs by the links, else gaps) and drop lines for routes
    that are gone. A line already in the file is a decision and is kept as it is. Only for the
    first seed and for tidying: a NEW route is placed by its own PR, with a verb or a reason."""
    import chief_impact
    app = _app()
    data = chief_impact.load()
    routes = {r["key"]: r for r in chief_impact.in_scope(app, data)}
    found = links(app, data)
    keep = lambda d: {k: v for k, v in (d or {}).items() if k.startswith("_") or k in routes}  # noqa: E731
    verbs, nope = keep(data.get("verbs")), keep(data.get("not_for_chief"))
    gaps: Dict[str, Any] = {}
    for area, keys in (data.get("gaps") or {}).items():
        gaps[area] = keys if area.startswith("_") else [k for k in keys if k in routes]
    placed = set(verbs) | set(nope) | {k for a, ks in gaps.items() if not a.startswith("_") for k in ks}
    for k, r in routes.items():
        if k in placed:
            continue
        if k in found:
            verbs[k] = found[k][0] if len(found[k]) == 1 else found[k]
        else:
            gaps.setdefault(chief_impact.area_of(r["path"]), []).append(k)
    data["verbs"] = dict(sorted(verbs.items(), key=lambda kv: (not kv[0].startswith("_"), kv[0])))
    data["gaps"] = {k: (sorted(v) if isinstance(v, list) else v) for k, v in
                    sorted(gaps.items(), key=lambda kv: (not kv[0].startswith("_"), kv[0]))
                    if v or k.startswith("_")}
    chief_impact.FILE.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    n_gaps = sum(len(v) for k, v in data["gaps"].items() if not k.startswith("_"))
    print(f"seeded: {sum(1 for k in data['verbs'] if not k.startswith('_'))} mapped, {n_gaps} gaps")


def suggest(area: Optional[str]) -> None:
    """Gaps whose code a verb reaches anyway (a read verb, or a looser link): a place to start."""
    import inspect
    import action_registry
    import chief_impact
    import chief_of_staff
    app = _app()
    data = chief_impact.load()
    idx = Index()
    gaps = [k for k in chief_impact._gap_keys(data) if area is None or chief_impact.area_of(k.split(" ", 1)[1]) == area]
    reach = {v: idx.reach(idx.start_of(f), DEPTH_VERB, v) for v, f in chief_of_staff.ACTION_HANDLERS.items()}
    routes = {r["key"]: r for r in chief_impact.in_scope(app, data)}
    for k in gaps:
        r = routes.get(k)
        if not r:
            continue
        own = (r["module"], r["endpoint"])
        mod_hits = sorted(v for v, (seen, _) in reach.items() if any(m == r["module"] for m, _ in seen))
        direct = sorted(v for v, (seen, _) in reach.items() if own in seen)
        print(k)
        if direct:
            print(f"    reaches the route: {', '.join(direct)} ({', '.join(str(action_registry.effect(v)) for v in direct)})")
        elif mod_hits:
            print(f"    same module ({r['module']}): {', '.join(mod_hits[:8])}")


def main(argv: List[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "report"
    if cmd == "report":
        import chief_impact
        print(chief_impact.report(_app(), full="--full" in argv), end="")
    elif cmd == "seed":
        seed()
    elif cmd == "suggest":
        # "church/groups" or "/church/groups" (Git Bash turns a leading slash into a Windows path).
        suggest("/" + argv[2].replace("\\", "/").strip("/") if len(argv) > 2 else None)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
