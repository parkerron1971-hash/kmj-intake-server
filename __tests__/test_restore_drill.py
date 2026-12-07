"""The restore drill: what it reads from a dump, what it refuses, how it judges.

The restore itself needs a Postgres and runs in restore-drill.yml. These
hold the parts that decide the verdict:

  * it never runs against a database that is not on this machine
  * rows are counted from the dump's COPY blocks, quoted names or not
  * one missing row, one missing table or one error nobody listed fails it
  * no row count reaches a public log unless asked for
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import scripts.restore_drill as rd  # noqa: E402


def _dump(tmp_path, body: str) -> str:
    p = tmp_path / "db.sql"
    p.write_text(body, encoding="utf-8", newline="\n")
    return str(p)


GOOD = (
    'CREATE TABLE "public"."businesses" (id uuid);\n'
    'CREATE TABLE "public"."contacts" (id uuid);\n'
    'CREATE POLICY "own" ON "public"."contacts" USING (true);\n'
    'GRANT SELECT ON TABLE "public"."contacts" TO "authenticated";\n'
    'COPY "public"."businesses" ("id") FROM stdin;\n'
    "a\nb\n"
    "\\.\n"
    'COPY "public"."contacts" ("id", "name") FROM stdin;\n'
    "1\tCOPY \"public\".\"businesses\" (\"id\") FROM stdin;\n"   # a row that looks like a header
    "2\tCREATE POLICY x\n"                                         # a row that looks like a policy
    "3\tplain\n"
    "\\.\n"
    "COPY auth.users (id) FROM stdin;\n"
    "u1\n"
    "\\.\n"
)


def test_rows_are_counted_from_the_copy_blocks(tmp_path):
    got = rd.dump_facts(_dump(tmp_path, GOOD))
    assert got["rows"] == {"public.businesses": 2, "public.contacts": 3, "auth.users": 1}
    # Lines inside a table's rows are data, whatever they look like.
    assert got["policies"] == 1 and got["tables"] == 2 and got["grants"] == 1
    assert got["ended_inside_a_table"] is None


def test_a_dump_cut_off_mid_table_is_not_whole(tmp_path):
    got = rd.dump_facts(_dump(tmp_path, GOOD.rsplit("\\.\n", 1)[0]))
    assert got["ended_inside_a_table"] == "auth.users"


def test_only_this_machine_is_a_target():
    assert rd.is_local("postgresql://postgres:drill@localhost:5432/postgres")
    assert rd.is_local("postgresql://postgres:drill@127.0.0.1/postgres")
    assert not rd.is_local("postgresql://postgres.ref:pw@aws-1-us-east-2.pooler.supabase.com:5432/postgres")
    assert not rd.is_local("postgresql://postgres:pw@db.ref.supabase.co:5432/postgres")
    assert not rd.is_local("not a url")


def test_the_query_string_cannot_move_the_target():
    """libpq honours ?host= over the host in front of it (review item 7)."""
    for trick in ("?host=db.ref.supabase.co", "?hostaddr=203.0.113.9", "?service=production",
                  "?sslmode=disable&HOST=db.ref.supabase.co", "?port=6543", "?host="):
        assert not rd.is_local("postgresql://postgres:drill@localhost:5432/postgres" + trick), trick
    assert rd.is_local("postgresql://postgres:drill@localhost:5432/postgres?sslmode=disable")
    assert not rd.is_local("postgresql://localhost@db.ref.supabase.co/postgres")
    assert not rd.is_local("postgresql://localhost,db.ref.supabase.co/postgres")
    assert not rd.is_local("mysql://localhost/postgres")


def test_a_remote_target_is_refused_before_anything_runs(tmp_path, capsys):
    called = []
    code = rd.main(["--dump", _dump(tmp_path, GOOD), "--target",
                    "postgresql://postgres:pw@db.ref.supabase.co:5432/postgres"],
                   run_restore=lambda *a: called.append(a))
    assert code == 2 and not called
    assert "REFUSED" in capsys.readouterr().err


def test_error_lines_keep_the_sentence_and_drop_the_row():
    stderr = ('psql:db.sql:10: ERROR:  schema "public" already exists\n'
              'psql:db.sql:99: ERROR:  duplicate key value violates unique constraint "contacts_pkey"\n'
              'DETAIL:  Key (email)=(pastor@example.org) already exists.\n'
              'CONTEXT:  COPY contacts, line 4: "pastor@example.org"\n')
    lines = rd.error_lines(stderr)
    assert len(lines) == 2 and all(l.startswith("ERROR:") for l in lines)
    assert "pastor@example.org" not in "\n".join(lines)
    bad, fine = rd.sort_errors(lines)
    assert len(bad) == 1 and "duplicate key" in bad[0]
    assert sum(fine.values()) == 1


FACTS = {k: 10 for k in rd.FACT_WORDS}


def _judge(rows=None, bad=(), restored=None, live=FACTS, live_key=None, dump=None, **kw):
    dump = dump or {"rows": {t: 5 for t, _ in rd.KEY_TABLES} | {"public.other": 0},
                    "policies": 10, "tables": 10, "grants": 3, "ended_inside_a_table": None}
    rows = dict(dump["rows"]) if rows is None else rows
    return rd.judge(dump, rows, list(bad), restored or dict(FACTS), live, live_key, **kw)


def test_a_whole_restore_passes():
    lines, summary = _judge(live_key={t: 5 for t, _ in rd.KEY_TABLES})
    assert summary["ok"] and all(ok for ok, _ in lines)
    assert any("matches the live count" in line for _, line in lines)


def test_one_missing_row_fails_it():
    rows = {t: 5 for t, _ in rd.KEY_TABLES} | {"public.other": 0}
    rows["public.children"] = 4
    lines, summary = _judge(rows=rows)
    assert not summary["ok"] and summary["tables_short"] == 1
    assert any(not ok and line.startswith("children") for ok, line in lines)


def test_a_table_that_did_not_come_back_fails_it():
    rows = {t: 5 for t, _ in rd.KEY_TABLES} | {"public.other": None}
    _, summary = _judge(rows=rows)
    assert not summary["ok"] and summary["tables_missing"] == 1


def test_an_error_nobody_listed_fails_it():
    _, summary = _judge(bad=['ERROR:  role "someone" does not exist'])
    assert not summary["ok"] and summary["errors"] == 1


def test_policies_or_rights_that_differ_from_live_fail_it():
    for key in ("policies", "rls_tables", "app_login_table_rights", "column_rights", "indexes"):
        restored = dict(FACTS)
        restored[key] = 9
        lines, summary = _judge(restored=restored)
        assert not summary["ok"], key
        assert any(not ok and "9 restored, 10 live" in line for ok, line in lines), key


def test_row_level_security_switched_off_fails_it_even_without_live():
    restored = dict(FACTS)
    restored["rls_tables"] = 0
    _, summary = _judge(restored=restored, live=None)
    assert not summary["ok"]


def test_a_key_table_far_from_live_fails_it():
    live_key = {t: 5 for t, _ in rd.KEY_TABLES}
    live_key["public.giving_counts"] = 500
    lines, summary = _judge(live_key=live_key)
    assert not summary["ok"]
    assert any(not ok and line.startswith("giving counts") for ok, line in lines)
    # ...while the day's ordinary movement does not.
    assert rd.within_drift(760, 763) and not rd.within_drift(760, 900)


def test_no_count_is_printed_unless_asked():
    dump = {"rows": {t: 4321 for t, _ in rd.KEY_TABLES}, "policies": 10, "tables": 10, "grants": 3,
            "ended_inside_a_table": None}
    lines, _ = _judge(dump=dump)
    assert "4321" not in "\n".join(line for _, line in lines)
    lines, _ = _judge(dump=dump, show_counts=True)
    assert "4321" in "\n".join(line for _, line in lines)


def test_the_prep_makes_the_roles_the_policies_name():
    for role in ("anon", "authenticated", "service_role"):
        assert f"'{role}'" in rd.PREP_SQL
    assert "vector" in rd.PREP_SQL and "pgcrypto" in rd.PREP_SQL


def test_a_quoted_value_never_reaches_the_public_log():
    assert rd.shown('ERROR:  invalid input syntax for type uuid: "pastor-sam-1971"') == \
        "ERROR:  invalid input syntax for type uuid: [...]"
    assert "Sam" not in rd.shown('ERROR:  value "Sam Okafor" is out of range for type integer')
    # A table's, role's or constraint's name says where to look, and is nobody's data.
    assert rd.shown('ERROR:  relation "public.contacts" does not exist') == \
        'ERROR:  relation "public.contacts"' + " [...]"
    assert rd.shown('ERROR:  role "supabase_admin" does not exist').startswith('ERROR:  role "supabase_admin"')
    got = rd.shown('ERROR:  duplicate key value violates unique constraint "contacts_pkey"')
    assert got.endswith('constraint "contacts_pkey"')
    # ...but only when the name is the FIRST quote.
    assert "secret" not in rd.shown('ERROR:  value "secret" violates constraint "x"')
    assert rd.shown("ERROR:  out of memory") == "ERROR:  out of memory"
    # Run by hand with --show-counts (not a public log), the whole sentence shows.
    assert "pastor" in rd.shown('ERROR:  bad uuid: "pastor"', private=True)


def test_a_timed_out_psql_says_so_without_its_command(monkeypatch):
    """subprocess.TimeoutExpired's text is the command line: the address and password."""
    secret = "postgresql://postgres.ref:hunter2@aws-1.pooler.supabase.com:5432/postgres"

    def slow(cmd, **kw):
        raise rd.subprocess.TimeoutExpired(cmd, kw.get("timeout"))

    monkeypatch.setattr(rd.subprocess, "run", slow)
    try:
        rd.psql(secret, "select 1")
    except RuntimeError as e:
        assert "hunter2" not in str(e) and "pooler" not in str(e) and e.__cause__ is None
        assert e.__suppress_context__
    else:
        raise AssertionError("no error")

    def missing(cmd, **kw):
        raise FileNotFoundError(2, "No such file", cmd[0])

    monkeypatch.setattr(rd.subprocess, "run", missing)
    try:
        rd.psql(secret, "select 1")
    except RuntimeError as e:
        assert "hunter2" not in str(e)


def test_a_failed_query_reports_the_error_cut_the_same_way(monkeypatch):
    class Done:
        returncode = 1
        stdout = ""
        stderr = 'psql: ERROR:  invalid input syntax for type uuid: "a-real-id"\n'

    monkeypatch.setattr(rd.subprocess, "run", lambda *a, **k: Done())
    try:
        rd.psql("postgresql://postgres:drill@localhost/postgres", "select 1")
    except RuntimeError as e:
        assert "a-real-id" not in str(e) and "invalid input syntax" in str(e)
