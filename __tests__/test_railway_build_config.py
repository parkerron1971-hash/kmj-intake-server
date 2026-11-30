"""The Railway build and deploy settings kept in the repo (2026-11-28).

nixpacks.toml: the install phase sees only requirements.txt and the
Chromium phase no repo files, so the image carries the repo once instead of
three times (a faster push). It does not let Railway reuse those layers:
nixpacks declares every service variable as a build ARG before them, and some
change on every deploy (see nixpacks.toml). Copying requirements.txt alone is
only right while it needs nothing else from the repo, so that is pinned too.

railway.toml gives both services (kmj-intake-server, kmj-intake-worker) a
healthcheck on /health. Railway waits for a 200 there before it sends
traffic to a new deploy, and keeps the old one serving if it never comes, so
/health must answer without touching the database.
"""
from __future__ import annotations

import asyncio
import pathlib
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _toml(name):
    return tomllib.loads((ROOT / name).read_text(encoding="utf-8"))


def test_install_and_chromium_layers_see_only_what_they_need():
    phases = _toml("nixpacks.toml")["phases"]
    assert phases["install"]["onlyIncludeFiles"] == ["requirements.txt"]
    assert phases["playwright"]["onlyIncludeFiles"] == []
    assert phases["playwright"]["dependsOn"] == ["install"]
    cmds = phases["playwright"]["cmds"]
    assert len(cmds) == 2
    # First: point apt at an official mirror only when the archive doesn't answer.
    assert cmds[0].startswith("if ! timeout 15 python -c ") and "http://archive.ubuntu.com/ubuntu/" in cmds[0]
    assert "azure.archive.ubuntu.com" in cmds[0]
    # Then: the same install as before, with one retry on the mirror.
    assert cmds[1].startswith("python -m playwright install --with-deps chromium || (")
    assert cmds[1].count("python -m playwright install --with-deps chromium") == 2
    # ffmpeg stays on the runtime PATH (private clip jobs).
    assert "ffmpeg" in phases["setup"]["aptPkgs"]
    assert _toml("nixpacks.toml")["variables"]["PLAYWRIGHT_BROWSERS_PATH"] == "/app/.ms-playwright"


def test_requirements_need_no_other_repo_file():
    # The install phase copies requirements.txt alone; a line that points at
    # another file (-r, -c, -e, a local path) would fail the build.
    for raw in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        assert not line.startswith("-"), f"requirements.txt line needs another file: {raw!r}"
        assert "file:" not in line and not line.startswith((".", "/")), raw


def test_both_services_have_a_fast_healthcheck():
    deploy = _toml("railway.toml")["deploy"]
    assert deploy["healthcheckPath"] == "/health"
    assert 30 <= deploy["healthcheckTimeout"] <= 300
    assert deploy["startCommand"] == "python kmj_intake_automation.py"


def test_health_answers_without_the_database(monkeypatch):
    import kmj_intake_automation as kia
    import sb_clients

    def _no_db(*a, **k):
        raise AssertionError("/health must not call the database")

    for name in ("sb_get_as_service", "sb_get", "sb_post_as_service"):
        if hasattr(sb_clients, name):
            monkeypatch.setattr(sb_clients, name, _no_db)
    for role in ("web", "worker", "all"):
        monkeypatch.setenv("PROCESS_ROLE", role)
        body = asyncio.run(kia.health())
        assert body["status"] == "running"
    paths = {getattr(r, "path", None) for r in kia.app.routes}
    assert "/health" in paths


def _switch(cmd: str) -> str:
    """The sed that moves apt to the mirror, as the build runs it."""
    start = cmd.index("sed -i -E")
    end = cmd.index(" 2>/dev/null", start)
    return cmd[start:end]


def test_mirror_switch_rewrites_both_source_formats(tmp_path):
    """The sed really rewrites a noble deb822 file and an old sources.list
    (archive and security, nothing else), run by bash as the build would."""
    import shutil
    import subprocess

    import pytest
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("no bash here")
    d = tmp_path / "apt"
    (d / "sources.list.d").mkdir(parents=True)
    (d / "sources.list.d" / "ubuntu.sources").write_text(
        "Types: deb\nURIs: http://archive.ubuntu.com/ubuntu/\nSuites: noble noble-updates\n\n"
        "Types: deb\nURIs: http://security.ubuntu.com/ubuntu/\nSuites: noble-security\n", encoding="utf-8")
    (d / "sources.list").write_text(
        "deb http://archive.ubuntu.com/ubuntu noble main\ndeb http://ppa.launchpadcontent.net/x/y/ubuntu noble main\n",
        encoding="utf-8")
    cmd = _switch(_toml("nixpacks.toml")["phases"]["playwright"]["cmds"][0])
    cmd = cmd.replace("/etc/apt", d.as_posix())
    subprocess.run([bash, "-c", cmd + " 2>/dev/null || true"], check=True)
    deb822 = (d / "sources.list.d" / "ubuntu.sources").read_text(encoding="utf-8")
    assert "archive.ubuntu.com/ubuntu" not in deb822.replace("azure.archive.ubuntu.com", "")
    assert deb822.count("http://azure.archive.ubuntu.com/ubuntu/") == 2
    legacy = (d / "sources.list").read_text(encoding="utf-8")
    assert "deb http://azure.archive.ubuntu.com/ubuntu noble main" in legacy
    assert "ppa.launchpadcontent.net" in legacy        # other sources are left alone
    # The retry uses the same switch.
    assert _switch(_toml("nixpacks.toml")["phases"]["playwright"]["cmds"][1]).split(" /etc")[0] == \
        _switch(_toml("nixpacks.toml")["phases"]["playwright"]["cmds"][0]).split(" /etc")[0]
