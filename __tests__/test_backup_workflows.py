"""The two backup workflows, held to the rules a later edit must not undo.

This repo is public: a workflow artifact can be downloaded by any signed-in
GitHub user, and every job log can be read by anyone. So:

  * the nightly job uploads nothing it did not encrypt, and fails rather
    than fall back to plaintext
  * the dump carries its grants, and the drill takes its dump the same way
  * the drill has a throwaway database of its own and never the restore
    endpoint that overwrites production
"""
from __future__ import annotations

import io
import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
BACKUP = ROOT / ".github" / "workflows" / "backup.yml"
DRILL = ROOT / ".github" / "workflows" / "restore-drill.yml"


def _text(p: pathlib.Path) -> str:
    return io.open(p, encoding="utf-8").read()


def _steps(p: pathlib.Path, job: str):
    return yaml.safe_load(_text(p))["jobs"][job]["steps"]


def _step(p: pathlib.Path, job: str, name: str):
    got = [s for s in _steps(p, job) if (s.get("name") or "").startswith(name)]
    assert len(got) == 1, f"{name!r}: {len(got)} step(s)"
    return got[0]


def _dump_flags(text: str):
    """The flags of the one pg_dump call, without where it writes."""
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    calls = re.findall(r'pg_dump "\$DB_URL"((?:\s*\\\n\s*--[^\n]+)+)', code)
    assert len(calls) == 1, f"{len(calls)} pg_dump call(s)"
    flags = re.findall(r"--[a-z-]+(?:=[^\s\\]+)?", calls[0])
    return sorted(f for f in flags if not f.startswith("--file="))


def test_nothing_is_uploaded_unencrypted():
    encrypt = _step(BACKUP, "backup", "Encrypt")["run"]
    assert 'if [ -z "$AGE_KEY" ]' in encrypt and "exit 1" in encrypt
    assert "encrypted=no" not in _text(BACKUP)
    # The only file an upload step is handed is the encrypted one.
    artifact = _step(BACKUP, "backup", "Keep as a GitHub artifact")
    assert artifact["with"]["path"] == "${{ steps.encrypt.outputs.file }}"
    assert artifact["with"]["if-no-files-found"] == "error"
    # ...and a run with no key stops before it reads the database.
    assert 'missing="$missing BACKUP_AGE_PUBLIC_KEY"' in _step(BACKUP, "backup", "Preflight")["run"]


def test_the_artifact_stops_when_the_second_place_starts():
    """A public repo's artifact is a public file; it is the floor only while
    there is nowhere private to put the copy."""
    assert "steps.pre.outputs.s3 != 'yes'" in _step(BACKUP, "backup", "Keep as a GitHub artifact")["if"]
    second = _step(BACKUP, "backup", "Store in the second place")
    assert "steps.pre.outputs.s3 == 'yes'" in second["if"]
    assert "scripts/backup_offsite.py" in second["run"] and "pipefail" in second["run"]
    assert second["env"]["BACKUP_AGE_PUBLIC_KEY"] == "${{ secrets.BACKUP_AGE_PUBLIC_KEY }}"


def test_the_dump_carries_its_grants_and_the_drill_dumps_the_same_way():
    backup, drill = _dump_flags(_text(BACKUP)), _dump_flags(_text(DRILL))
    assert backup == drill
    assert "--no-privileges" not in backup
    assert {"--schema=public", "--schema=auth", "--schema=storage"} <= set(backup)


def test_the_drill_restores_into_its_own_database_and_never_over_production():
    job = yaml.safe_load(_text(DRILL))["jobs"]["drill"]
    assert "throwaway" in job["services"]
    restore = _step(DRILL, "drill", "Restore it into the throwaway database")["run"]
    assert "@localhost:5432" in restore and "scripts/restore_drill.py" in restore
    code = "\n".join(line for line in _text(DRILL).splitlines() if not line.lstrip().startswith("#"))
    assert "/restore" not in code.replace("scripts/restore_drill.py", "")
    assert "--show-counts" not in code            # the log is public


def test_a_good_run_closes_its_alarm():
    for path, job, label in ((BACKUP, "backup", "backup-failure"), (DRILL, "drill", "restore-drill-failure")):
        close = _step(path, job, "Close the alarm")
        assert "success()" in close["if"] and label in close["with"]["script"]
        assert "state: 'closed'" in close["with"]["script"]


def test_the_secrets_the_jobs_name_are_only_read_from_secrets():
    for path in (BACKUP, DRILL):
        text = _text(path)
        for name in re.findall(r"secrets\.([A-Z0-9_]+)", text):
            assert name.isupper()
        # No key, token or address is written into a workflow file.
        assert not re.search(r"(AGE-SECRET-KEY-|postgres(ql)?://[^\"\s]*:[^\"\s@]+@(?!localhost))", text)


def test_the_repaired_address_and_its_password_are_hidden_from_the_log():
    """GitHub hides a secret as saved. The address with its whitespace
    stripped is a different string, and a password can appear on its own."""
    for path, job, step in ((BACKUP, "backup", "Preflight"), (DRILL, "drill", "Get the dump")):
        run = _step(path, job, step)["run"]
        assert 'echo "::add-mask::$CLEAN"' in run and 'echo "::add-mask::$PW"' in run
        # ...before the repaired address is handed to later steps.
        assert run.index("::add-mask::$CLEAN") < run.index(">> $GITHUB_ENV")


def test_with_a_second_place_no_tarball_is_built():
    for name in ("Package", "Encrypt"):
        assert "steps.pre.outputs.s3 != 'yes'" in _step(BACKUP, "backup", name)["if"]
    summary = _step(BACKUP, "backup", "Summary")["run"]
    assert "NOT STORED tonight" in summary and "a rehearsal: nothing was stored" in summary
