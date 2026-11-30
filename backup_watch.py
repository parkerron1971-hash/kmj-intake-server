"""backup_watch.py: the owner hears when last night's backup is missing.

The nightly backup and the weekly restore drill run on GitHub
(.github/workflows/backup.yml, restore-drill.yml). When one fails it opens
a GitHub issue, and nobody reads GitHub issues: "Backup FAILED" (#1261)
sat open from 2026-10-04 to 2026-11-30. And an issue is only opened by a
job that RAN. A schedule GitHub stopped firing opens nothing at all.

So the watch sits here, on the backend, a different system from the one
it watches. Every hour, on the scheduler's leader, it asks GitHub for the
runs on `main` and tells the owner (dev_alerts, source "database": a push
to his phone that opens Mission Control → Systems → Database; an urgent
one that cannot be pushed is emailed instead) when:

  * the newest finished backup FAILED and no good one has run since
    (heard within the hour);
  * there has been NO good backup for 38 hours, whether it failed or
    never started. 38, not 24: GitHub starts a scheduled job late when it
    is busy, and this one has started up to 12 hours late;
  * the restore drill failed, or has not passed in 9 days (it is weekly).

A REHEARSAL IS NOT A BACKUP. backup.yml can be run by hand with "do not
upload" ticked; it then names its run "Backup (rehearsal, nothing
stored)". Such a run stores nothing, so it is left out entirely: green, it
does not reset the 38 hours; red, it is not a failed night.

One alert a day for each, while it stays broken. The backup is "urgent"
(it breaks through quiet hours); the drill is "warn".

A WATCH THAT CANNOT SEE says so. Every tick writes a run row
(platform_agent_runs, agent "backup_watch"), `ok` only when GitHub was
read for both. When a tick cannot read GitHub it looks up the last row
that could: 24 hours or more ago, and the owner is told, once a day until
it can see again. The count lives in those rows, not in this process, so
a deploy or a change of leader does not start it over.

It reads GitHub and writes nothing but the alert and its run row.
BACKUP_WATCH=off stops it.
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

import sb_clients

AGENT = "backup_watch"
NAV = "studio:platform-database"
DEFAULT_REPO = "parkerron1971-hash/kmj-intake-server"
HTTP_TIMEOUT = 20.0
BLIND_AFTER = timedelta(hours=24)
# What backup.yml's run-name carries when it was told not to upload
# (__tests__/test_backup_workflows.py holds the two together).
REHEARSAL = "rehearsal"
RUNS = "/platform_agent_runs"

WATCHED: List[Dict[str, Any]] = [
    {"workflow": "backup.yml", "name": "backup", "max_age": timedelta(hours=38), "level": "urgent",
     "what": "the nightly backup"},
    {"workflow": "restore-drill.yml", "name": "drill", "max_age": timedelta(days=9), "level": "warn",
     "what": "the weekly restore drill"},
]


def enabled() -> bool:
    return (os.environ.get("BACKUP_WATCH") or "on").strip().lower() != "off"


def repo() -> str:
    return (os.environ.get("BACKUP_WATCH_REPO") or DEFAULT_REPO).strip()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _at(v: Any) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _when(dt: Optional[datetime]) -> str:
    return f"{dt:%b} {dt.day}, {dt:%H:%M} UTC" if dt else "never, on record"


def is_rehearsal(run: Dict[str, Any]) -> bool:
    return REHEARSAL in str(run.get("display_title") or run.get("name") or "").lower()


def judge(runs: List[Dict[str, Any]], now: datetime, max_age: timedelta) -> Optional[Dict[str, Any]]:
    """None when all is well, else what is wrong. Pure.

    `runs` are GitHub's: {status, conclusion, created_at, display_title}.
    A run still going is neither good nor bad, and neither is a rehearsal."""
    done = [r for r in runs if r.get("status") == "completed" and _at(r.get("created_at"))
            and not is_rehearsal(r)]
    done.sort(key=lambda r: _at(r["created_at"]), reverse=True)
    good = next((_at(r["created_at"]) for r in done if r.get("conclusion") == "success"), None)
    newest = done[0] if done else None
    failed = bool(newest and newest.get("conclusion") != "success")
    if failed:
        return {"kind": "failed", "last_good": good, "failed_at": _at(newest["created_at"])}
    if good is None or now - good > max_age:
        return {"kind": "missing", "last_good": good}
    return None


def words(watched: Dict[str, Any], finding: Dict[str, Any]) -> Dict[str, str]:
    """The alert, in plain words, inside dev_alerts' 90 and 220 characters."""
    what, good = watched["what"], _when(finding.get("last_good"))
    if watched["name"] == "backup":
        title = "Last night's backup failed" if finding["kind"] == "failed" else "The nightly backup did not run"
        body = (f"Last good backup: {good}. Supabase's own daily backup is separate and still there, "
                "but files and recordings are only in this one. Open GitHub, Actions, Backup.")
    else:
        title = "The restore drill failed" if finding["kind"] == "failed" else "The restore drill has not run"
        body = (f"Last good drill: {good}. Until it passes, the backup is not proven to restore. "
                "Open GitHub, Actions, Restore drill.")
    return {"title": title[:90], "body": body[:220], "what": what}


async def read_runs(client: httpx.AsyncClient, workflow: str) -> Optional[List[Dict[str, Any]]]:
    """The last runs of one workflow on main, or None when GitHub could not
    be read. The repo is public, so a refused token is tried again without."""
    url = f"https://api.github.com/repos/{repo()}/actions/workflows/{workflow}/runs"
    params = {"branch": "main", "per_page": "20"}
    token = (os.environ.get("GITHUB_TOKEN") or "").strip()
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "solutionist-backup-watch"}
    tries = [{**headers, "Authorization": f"Bearer {token}"}, headers] if token else [headers]
    for h in tries:
        try:
            r = await client.get(url, params=params, headers=h)
        except httpx.HTTPError:
            return None
        if r.status_code == 200:
            try:
                runs = (r.json() or {}).get("workflow_runs")
            except (ValueError, AttributeError):   # a 200 that is not the JSON it should be
                return None
            return runs if isinstance(runs, list) else None
        if r.status_code not in (401, 403):
            return None
    return None


def last_seen() -> Optional[datetime]:
    """When this watch last read GitHub for everything, from its own run
    rows: the newest `ok` row, or, if it never has, its first row of any
    kind (blind since it began). None when there is nothing to go on (no
    rows yet, or the rows could not be read)."""
    base = f"{RUNS}?agent=eq.{AGENT}&select=started_at&limit=1"
    for more in ("&ok=is.true&order=started_at.desc", "&order=started_at.asc"):
        rows = sb_clients.sb_get_as_service(base + more)
        if not isinstance(rows, list):
            return None                       # a failed read is not "never"
        if rows:
            return _at(rows[0].get("started_at"))
    return None


def is_blind(since: Optional[datetime], now: datetime) -> bool:
    return since is not None and now - since >= BLIND_AFTER


async def _tell(client: httpx.AsyncClient, *, kind: str, key: str, level: str, title: str, body: str) -> str:
    import dev_alerts
    try:
        return await dev_alerts.raise_alert(client, source="database", kind=kind, key=key, level=level,
                                            title=title, body=body, nav=NAV)
    except Exception as e:  # noqa: BLE001: the run row still says it
        print(f"[backup_watch] owner alert failed: {type(e).__name__}", flush=True)
        return "failed"


async def tick(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Hourly, on the scheduler's leader."""
    if not enabled():
        return {"skipped": "off"}
    now = now or _now()
    out: Dict[str, Any] = {"findings": [], "unread": []}
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
            for w in WATCHED:
                try:
                    runs = await read_runs(c, w["workflow"])
                    finding = None if runs is None else judge(runs, now, w["max_age"])
                except Exception as e:  # noqa: BLE001: one workflow's trouble is "unread", not a lost tick
                    print(f"[backup_watch] {w['name']} could not be judged: {type(e).__name__}", flush=True)
                    runs, finding = None, None
                if runs is None:
                    out["unread"].append(w["name"])
                    continue
                if not finding:
                    continue
                say = words(w, finding)
                told = await _tell(c, kind=f"{w['name']}_{finding['kind']}",
                                   key=f"backup-watch:{w['name']}:{now:%Y-%m-%d}", level=w["level"],
                                   title=say["title"], body=say["body"])
                out["findings"].append({"what": w["name"], "kind": finding["kind"], "told": told,
                                        "last_good": _when(finding.get("last_good"))})
            if out["unread"]:
                since = await asyncio.to_thread(last_seen)
                if is_blind(since, now):
                    out["blind_since"] = _when(since)
                    out["blind"] = await _tell(
                        c, kind="watch_blind", key=f"backup-watch:blind:{now:%Y-%m-%d}", level="warn",
                        title="The backup watch cannot see GitHub",
                        body=f"Since {_when(since)} it could not read whether the nightly backup ran. "
                             "Check GitHub, Actions, Backup by hand, and the GITHUB_TOKEN on Railway.")
    except Exception as e:  # noqa: BLE001: a scheduled job never takes the process down
        print(f"[backup_watch] tick failed: {type(e).__name__}", flush=True)
        out["error"] = type(e).__name__
    # Always, whatever happened above: the row is what "blind since" is read from.
    try:
        await asyncio.to_thread(_record, now, out)
    except Exception as e:  # noqa: BLE001
        print(f"[backup_watch] run row not written: {type(e).__name__}", flush=True)
    return out


def _record(started: datetime, out: Dict[str, Any]) -> None:
    """One run row a tick (platform_agent_runs), as every watcher keeps.
    `ok` means GitHub was read for every workflow watched."""
    found = out["findings"]
    seen = not out["unread"] and not out.get("error")
    if found:
        summary = "; ".join(f"{f['what']} {f['kind']} (last good {f['last_good']})" for f in found)
    elif not seen:
        summary = "could not read GitHub for: " + (", ".join(out["unread"]) or "anything")
        if out.get("blind_since"):
            summary += f" (not seen since {out['blind_since']})"
    else:
        summary = "the nightly backup and the restore drill are both good"
    sb_clients.sb_post_as_service(RUNS, {
        "agent": AGENT, "started_at": started.isoformat(), "finished_at": _now().isoformat(),
        "ok": seen, "findings": len(found), "summary": summary[:500],
        "details": {"findings": found, "unread": out["unread"], "error": out.get("error")}},
        prefer="return=minimal")
