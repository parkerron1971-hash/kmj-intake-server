#!/usr/bin/env python3
"""restore_drill.py: put a backup back into an empty database, and count.

A backup nobody has restored is a guess. This restores the nightly dump
(db.sql, as .github/workflows/backup.yml writes it) into a THROWAWAY
Postgres and checks what came back:

  * every table's rows: the count in the restored database equals the
    count in the dump, for every table the dump carries, not a sample
  * the tables a church cannot lose are named one by one (churches,
    people, households, children, kids' check-ins, giving, sign-ins)
  * the guard around the rows: row level security, policies, indexes,
    constraints, functions, triggers and what the app's logins may touch,
    each compared with the live database when its address is given
  * what the restore itself complained about: any error psql printed that
    is not on the short list of ones understood below fails the drill

IT NEVER TOUCHES PRODUCTION. The target must be on this machine
(localhost); anything else is refused before a single statement runs. The
live database is only ever read (counts), and only when --live-env names
the variable holding its address.

The version before this one copied eight tables into a side schema INSIDE
the production database every month. That wrote to production, tested no
backup, and proved only that a table can be copied.

THE LOG IS PUBLIC (the repo is). Row counts are a church's business, so
they are printed only with --show-counts; without it a line says "every
row came back" and no number. Of what psql complains about, only its own
ERROR sentence is kept (DETAIL and CONTEXT can quote a row), and that is
cut at the first quoted value unless the quote is a table's, role's or
constraint's name (`invalid input syntax for type uuid: "..."` quotes the
value). Nothing that goes wrong here prints a traceback: a traceback from
a timed-out psql call carries the database's address.

Usage (the drill workflow):
  python scripts/restore_drill.py --dump db.sql \
      --target postgresql://postgres:drill@localhost:5432/postgres \
      --live-env DB_URL --summary drill.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

SCHEMAS = ("public", "auth", "storage")

# The tables a church cannot lose, in the words the result uses.
KEY_TABLES: List[Tuple[str, str]] = [
    ("public.businesses", "churches and businesses"),
    ("public.contacts", "people"),
    ("public.households", "households"),
    ("public.children", "children"),
    ("public.child_checkins", "kids' check-ins"),
    ("public.giving_counts", "giving counts"),
    ("public.attendance", "attendance"),
    ("public.invoices", "invoices"),
    ("auth.users", "sign-ins"),
]

# What an empty Postgres needs before a Supabase dump goes in: the roles
# the policies and grants name, and the extensions the columns use. A new
# Supabase project has all of these already.
ROLES = ("anon", "authenticated", "service_role", "authenticator", "supabase_admin",
         "supabase_auth_admin", "supabase_storage_admin", "supabase_realtime_admin",
         "supabase_replication_admin", "supabase_read_only_user", "supabase_etl_admin",
         "dashboard_user", "pgbouncer")
PREP_SQL = (
    "do $$ declare r text; begin foreach r in array array[" + ",".join(f"'{r}'" for r in ROLES) + "] loop "
    "if not exists (select 1 from pg_roles where rolname = r) then execute format('create role %I', r); "
    "end if; end loop; end $$;\n"
    "create schema if not exists extensions;\n"
    'create extension if not exists pgcrypto with schema extensions;\n'
    'create extension if not exists "uuid-ossp" with schema extensions;\n'
    "create extension if not exists btree_gist with schema extensions;\n"
    "create extension if not exists vector with schema public;\n"
)

# Errors a restore into an empty database is expected to print, each with
# why it is harmless. Anything else fails the drill.
ALLOWED_ERRORS: List[Tuple[str, str]] = [
    (r'schema "public" already exists', "every database is born with a public schema"),
]

FACTS_SQL = """
select json_build_object(
 'tables', (select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace
             where n.nspname in ('public','auth','storage') and c.relkind = 'r'),
 'rls_tables', (select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace
             where n.nspname in ('public','auth','storage') and c.relkind = 'r' and c.relrowsecurity),
 'policies', (select count(*) from pg_policies where schemaname in ('public','auth','storage')),
 'indexes', (select count(*) from pg_indexes where schemaname in ('public','auth','storage')),
 'constraints', (select count(*) from pg_constraint c join pg_namespace n on n.oid = c.connamespace
             where n.nspname in ('public','auth','storage')),
 'functions', (select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname in ('public','auth','storage')),
 'triggers', (select count(*) from pg_trigger t join pg_class c on c.oid = t.tgrelid
             join pg_namespace n on n.oid = c.relnamespace
             where not t.tgisinternal and n.nspname in ('public','auth','storage')),
 'views', (select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace
             where n.nspname in ('public','auth','storage') and c.relkind in ('v','m')),
 'app_login_table_rights', (select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace,
             lateral aclexplode(c.relacl) a join pg_roles r on r.oid = a.grantee
             where n.nspname = 'public' and c.relkind in ('r','v','m')
               and r.rolname in ('anon','authenticated')),
 'column_rights', (select count(*) from pg_attribute a join pg_class c on c.oid = a.attrelid
             join pg_namespace n on n.oid = c.relnamespace
             where n.nspname = 'public' and a.attacl is not null and not a.attisdropped)
)::text
"""

FACT_WORDS = {
    "tables": "tables", "rls_tables": "tables with row level security on", "policies": "access policies",
    "indexes": "indexes", "constraints": "constraints (keys and checks)", "functions": "functions",
    "triggers": "triggers", "views": "views",
    "app_login_table_rights": "rights the app's logins hold on tables",
    "column_rights": "columns with their own rights (the server-only columns)",
}


# --- the dump -----------------------------------------------------------

_COPY = re.compile(r'^COPY "?([A-Za-z0-9_]+)"?\."?([A-Za-z0-9_]+)"? \(.*\) FROM stdin;$')


def dump_facts(path: str) -> Dict[str, Any]:
    """One pass over the dump: rows per table (its COPY block), and how
    many policies, tables and grants it carries. Data lines are never kept."""
    rows: Dict[str, int] = {}
    counts = {"CREATE POLICY": 0, "CREATE TABLE": 0, "GRANT": 0}
    table: Optional[str] = None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if table is not None:
                if line.rstrip("\r\n") == "\\.":
                    table = None
                else:
                    rows[table] += 1
                continue
            if line.startswith("COPY "):
                m = _COPY.match(line.rstrip("\r\n"))
                if m:
                    table = f"{m.group(1)}.{m.group(2)}"
                    rows[table] = 0
                continue
            for word in counts:
                if line.startswith(word + " "):
                    counts[word] += 1
    return {"rows": rows, "policies": counts["CREATE POLICY"], "tables": counts["CREATE TABLE"],
            "grants": counts["GRANT"], "ended_inside_a_table": table}


# --- the databases ------------------------------------------------------

# libpq lets the query string move the connection somewhere else:
# postgresql://x@localhost/db?host=db.example.com connects to db.example.com.
_REDIRECTS = {"host", "hostaddr", "service", "port", "servicefile"}


def is_local(url: str) -> bool:
    """Only a plain postgres:// address whose host is this machine, with
    nothing in its query string that could send the connection elsewhere."""
    try:
        u = urlparse(url)
        if u.scheme not in ("postgres", "postgresql"):
            return False
        if (u.hostname or "") not in ("localhost", "127.0.0.1", "::1"):
            return False
        asked = {k.strip().lower() for k in parse_qs(u.query, keep_blank_values=True)}
        return not (asked & _REDIRECTS)
    except ValueError:
        return False


def _run(cmd: List[str], timeout: int) -> "subprocess.CompletedProcess[str]":
    """subprocess.run, with the failures that would print the command (and
    so the database's address) turned into a sentence."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"psql did not finish in {timeout} seconds") from None
    except OSError as e:
        raise RuntimeError(f"psql could not be started ({type(e).__name__})") from None


def psql(url: str, sql: str, *, timeout: int = 300) -> str:
    out = _run(["psql", url, "-X", "-qtA", "-v", "ON_ERROR_STOP=1", "-c", sql], timeout)
    if out.returncode != 0:
        said = [shown(e) for e in error_lines(out.stderr)[:1]] or ["psql could not run it"]
        raise RuntimeError("a query failed: " + said[0])
    return out.stdout.strip()


# A quoted NAME is safe to print and says where to look; a quoted VALUE is a row's.
_NAMED = re.compile(r'\b(schema|relation|role|table|column|constraint|function|type|extension|index|'
                    r'policy|trigger|language|sequence|view) "[A-Za-z0-9_.$-]{1,63}"')


def shown(error: str, private: bool = False) -> str:
    """An ERROR sentence as it may appear in a public log: cut at its first
    quote, unless that quote is the name of a table, role, constraint..."""
    q = error.find('"')
    if private or q < 0:
        return error
    m = _NAMED.search(error)
    if m and m.start() < q < m.end():
        return error[:m.end()] + (" [...]" if len(error) > m.end() else "")
    return error[:q].rstrip() + " [...]"


def error_lines(stderr: str) -> List[str]:
    """psql's ERROR sentences only. DETAIL and CONTEXT can quote a row."""
    out = []
    for line in (stderr or "").splitlines():
        at = line.find("ERROR:")
        if at >= 0:
            out.append(line[at:at + 200].strip())
    return out


def sort_errors(errors: List[str]) -> Tuple[List[str], Dict[str, int]]:
    """(the ones that fail the drill, the understood ones by reason)."""
    bad: List[str] = []
    fine: Dict[str, int] = {}
    for e in errors:
        for pattern, why in ALLOWED_ERRORS:
            if re.search(pattern, e):
                fine[why] = fine.get(why, 0) + 1
                break
        else:
            bad.append(e)
    return bad, fine


def restore(target: str, dump: str) -> Tuple[List[str], float]:
    """Load the whole dump. Errors do not stop it: the point is to see all
    of them in one run."""
    psql(target, PREP_SQL)
    started = time.time()
    out = _run(["psql", target, "-X", "-q", "-f", dump], 3000)
    return error_lines(out.stderr), time.time() - started


def facts(url: str) -> Dict[str, int]:
    return {k: int(v) for k, v in json.loads(psql(url, FACTS_SQL)).items()}


def restored_rows(url: str, tables: List[str]) -> Dict[str, Optional[int]]:
    """count(*) for each table, None where the table did not come back."""
    there = set(psql(url, "select table_schema || '.' || table_name from information_schema.tables "
                          "where table_schema in ('public','auth','storage')").splitlines())
    out: Dict[str, Optional[int]] = {t: None for t in tables}
    todo = [t for t in tables if t in there]
    for i in range(0, len(todo), 100):
        sql = " union all ".join(
            "select '{0}' || '=' || count(*) from \"{1}\".\"{2}\"".format(t, *t.split(".", 1))
            for t in todo[i:i + 100])
        for line in psql(url, sql).splitlines():
            name, _, n = line.rpartition("=")
            out[name] = int(n)
    return out


def live_rows(url: str, tables: List[str]) -> Dict[str, Optional[int]]:
    return restored_rows(url, tables)


# --- the verdict --------------------------------------------------------

def within_drift(restored: int, live: int) -> bool:
    """The live database kept moving after the dump was taken."""
    return abs(restored - live) <= max(5, int(0.05 * max(restored, live)))


def judge(dump: Dict[str, Any], rows: Dict[str, Optional[int]], bad_errors: List[str],
          restored: Dict[str, int], live: Optional[Dict[str, int]],
          live_key_rows: Optional[Dict[str, Optional[int]]], *, show_counts: bool = False
          ) -> Tuple[List[Tuple[bool, str]], Dict[str, Any]]:
    """Every check as (passed, the line). Pure."""
    lines: List[Tuple[bool, str]] = []

    def n(v: Any) -> str:
        return f" ({v})" if show_counts else ""

    lines.append((dump["ended_inside_a_table"] is None and bool(dump["rows"]),
                  "the dump is whole (it ends where a dump ends)"))
    lines.append((not bad_errors, f"the restore ran clean ({len(bad_errors)} error(s) not understood)"))

    wanted = dump["rows"]
    missing = [t for t in wanted if rows.get(t) is None]
    short = [t for t in wanted if rows.get(t) is not None and rows[t] != wanted[t]]
    total = sum(wanted.values())
    lines.append((not missing, f"every table came back ({len(wanted) - len(missing)} of {len(wanted)})"))
    lines.append((not short and not missing,
                  f"every row came back in every table{n(total)}"
                  + ("" if not short else f": {len(short)} table(s) differ, first {short[:5]}")))

    for table, label in KEY_TABLES:
        if table not in wanted:
            lines.append((False, f"{label}: the dump has no {table} table"))
            continue
        ok = rows.get(table) == wanted[table]
        line = f"{label}: every row came back{n(wanted[table])}"
        if ok and live_key_rows is not None and live_key_rows.get(table) is not None:
            near = within_drift(rows[table] or 0, live_key_rows[table] or 0)
            ok = near
            line += " and it matches the live count" if near else " but the live count is far from it"
        lines.append((ok, line))

    lines.append((restored.get("rls_tables", 0) > 0 and restored.get("policies", 0) >= dump["policies"] > 0,
                  f"row level security is back on, with its policies{n(restored.get('policies'))}"))
    if live is not None:
        for key, label in FACT_WORDS.items():
            same = restored.get(key) == live.get(key)
            lines.append((same, f"{label}: same as live{n(restored.get(key))}" if same
                          else f"{label}: {restored.get(key)} restored, {live.get(key)} live"))
    else:
        lines.append((True, "not compared with live (no live address given)"))

    summary = {"ok": all(ok for ok, _ in lines), "tables": len(wanted), "tables_missing": len(missing),
               "tables_short": len(short), "errors": len(bad_errors), "compared_with_live": live is not None}
    return lines, summary


def main(argv: Optional[List[str]] = None, *, run_restore: Callable[..., Any] = restore) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", required=True)
    ap.add_argument("--target", required=True, help="a throwaway Postgres on this machine")
    ap.add_argument("--live-env", help="name of the env var holding the live address (read-only counts)")
    ap.add_argument("--show-counts", action="store_true", help="print row counts (not in a public log)")
    ap.add_argument("--summary")
    args = ap.parse_args(argv)

    if not is_local(args.target):
        print("REFUSED: the target is not on this machine. A drill never restores over a real database.",
              file=sys.stderr)
        return 2
    live_url = "".join((os.environ.get(args.live_env) or "").split()) if args.live_env else ""

    print("RESTORE DRILL: the nightly dump into a throwaway database\n")
    dump = dump_facts(args.dump)
    errors, seconds = run_restore(args.target, args.dump)
    bad, fine = sort_errors(errors)
    rows = restored_rows(args.target, list(dump["rows"]))
    restored = facts(args.target)
    live = facts(live_url) if live_url else None
    live_key = live_rows(live_url, [t for t, _ in KEY_TABLES]) if live_url else None

    lines, summary = judge(dump, rows, bad, restored, live, live_key, show_counts=args.show_counts)
    for ok, line in lines:
        print(f"{'ok  ' if ok else 'FAIL'}  {line}")
    print(f"\n  the restore took {seconds:.0f} seconds")
    for why, count in fine.items():
        print(f"  {count} expected complaint(s): {why}")
    if bad:
        print(f"\n  {len(bad)} error(s) the drill does not understand (first 15):")
        for e in bad[:15]:
            print(f"    {shown(e, private=args.show_counts)}")
    summary.update({"seconds": round(seconds), "expected_errors": sum(fine.values())})
    if args.summary:
        with open(args.summary, "w", encoding="utf-8") as fh:
            json.dump(summary, fh)
    print("\nRESTORE PROVEN" if summary["ok"] else "\nRESTORE NOT PROVEN")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    try:
        code = main()
    except RuntimeError as exc:          # ours: already a sentence with no address in it
        print(f"RESTORE NOT PROVEN: {exc}", file=sys.stderr)
        code = 1
    except Exception as exc:  # noqa: BLE001: anything else prints its kind and nothing more
        print(f"RESTORE NOT PROVEN: {type(exc).__name__}", file=sys.stderr)
        code = 1
    raise SystemExit(code)
