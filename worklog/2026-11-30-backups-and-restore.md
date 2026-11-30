---
title: Backups and restore (M-12) - second place, real restore drill, missed-backup alert
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: "Solutionist holds churches' giving records, members and kids' check-in data. Kevin must never lose it."
status: waiting on Kevin
prs: [kmj-intake-server#2169]
migrations: []
left_undone:
  - "Kevin: create the second-place bucket and add the BACKUP_S3_* and STREAM_R2_* GitHub secrets (click list in docs/backup_and_restore.md). Until then the only copy outside Supabase is the 90-day GitHub artifact, and service recordings are in no copy."
  - "Kevin: confirm he still holds the age private key file. Nobody has opened a stored copy with it; if it is lost, no nightly copy can be read."
  - "Kevin: yes or no on point-in-time recovery ($100 a month for 7 days)."
  - "Not built: a copy of Supabase dashboard settings (sign-in providers, redirect addresses, email templates) and of Railway's 221 variables. Both are in no backup; docs/RESTORE.md cases D and G."
  - "Not rehearsed: restoring into a brand-new Supabase project (needs a second project; the drill proves an empty Postgres)."
  - "The repo is public, so 89 encrypted backup artifacts are downloadable by any signed-in GitHub user until they age out (90 days). Left alone: they are the only copy outside Supabase today."
decisions:
  - "The ladder is kept by count (newest 30 nightly, 12 monthly), in the job, not by bucket lifecycle rules: a job that died must not be followed by its copies expiring."
  - "No key, no upload: the nightly job fails rather than upload plaintext. The artifact stops the night the second place starts."
  - "The dump is taken with its grants (--no-privileges removed): without them a restore lost the 37 column rights and the server-only revokes."
  - "Recordings: only the lasting copy.mp4 is backed up; the 14-day full-quality segments are not."
  - "The old monthly drill (eight tables copied inside production) is replaced; the new one never writes to production and refuses any target that is not localhost."
related: [2026-09-30-agent-operations-plan.md]
---
Kevin asked for an audit of what is backed up, a priced proposal, the free
parts built, and a restore drill. The audit found a nightly copy already
running green (database + Storage, encrypted, GitHub artifact, 90 days) but
in one place only, on a public repo, with service recordings in no copy and
point-in-time recovery off. The two failed nights since August were both a
DNS blip installing the Postgres client; the alarm issue from the first sat
open for two months because nothing closed it and nobody reads issues.

Built in #2169: `scripts/backup_offsite.py` (a private bucket at another
company, 30 nightly and 12 monthly, each file uploaded once, recordings
included, and `--fetch-night` to bring a whole night back);
`scripts/restore_drill.py` rewritten to restore the dump into a throwaway
Postgres and count every table, with `restore-drill.yml` weekly;
`backup_watch.py`, an hourly backend watcher that alerts Kevin when a backup
failed or went missing; `docs/RESTORE.md` as the runbook by case.

The drill was run on 2026-11-30 (run 46405856820): 518 of 518 tables, every
row, policies, indexes, constraints, functions, triggers and rights the same
as live, restore time 5 seconds. It restored a fresh dump taken the nightly
way, because the stored copies' private key is not in GitHub.

Before building more here: the second place does nothing until the secrets
exist, and nothing has yet opened a stored, encrypted copy end to end. The
review with prices and Kevin's decisions is M-12-backups.md in the Solution
Space reviews folder.
