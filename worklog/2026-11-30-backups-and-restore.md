---
title: Backups and restore (M-12) - second place, real restore drill, missed-backup alert
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: "Solutionist holds churches' giving records, members and kids' check-in data. Kevin must never lose it."
status: waiting on Kevin
prs: [kmj-intake-server#2169, kmj-intake-server#2179]
migrations: []
left_undone:
  - "Kevin: confirm he still holds the age private key file. Nobody has opened a stored copy with it; if it is lost, no nightly copy can be read."
  - "Kevin: yes or no on point-in-time recovery ($100 a month for 7 days)."
  - "Not built: a copy of Supabase dashboard settings (sign-in providers, redirect addresses, email templates) and of Railway's 221 variables. Both are in no backup; docs/RESTORE.md cases D and G."
  - "Not rehearsed: restoring into a brand-new Supabase project (needs a second project; the drill proves an empty Postgres)."
  - "The repo is public, so 89 encrypted backup artifacts are downloadable by any signed-in GitHub user until they age out (90 days). No new ones are made now the second place is live. Deleting the old ones waits for Kevin's word, after the second place has run a week."
  - "Not proven: opening a stored, encrypted night with Kevin's private key (it is not in GitHub). The weekly drill restores a fresh dump until BACKUP_AGE_IDENTITY is set."
decisions:
  - "The ladder is kept by count (newest 30 nightly, 12 monthly), in the job, not by bucket lifecycle rules: a job that died must not be followed by its copies expiring."
  - "No key, no upload: the nightly job fails rather than upload plaintext. The artifact stops the night the second place starts."
  - "The dump is taken with its grants (--no-privileges removed): without them a restore lost the 37 column rights and the server-only revokes."
  - "Recordings: only the lasting copy.mp4 is backed up; the 14-day full-quality segments are not."
  - "The old monthly drill (eight tables copied inside production) is replaced; the new one never writes to production and refuses any target that is not localhost."
  - "The job's bucket key can list, read and write and cannot delete a version; the bucket keeps a hidden or replaced file 90 days; the job fails loudly when a night was hidden by anything but its own ladder (cross-review item 5). Backblaze's website cannot make such a key, so scripts/b2_setup.py does."
  - "A run of backup.yml told not to upload is named a rehearsal and never counts as a backup, for the watch."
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

Before building more here: nothing has yet opened a stored, encrypted copy
end to end. The review with prices and Kevin's decisions is M-12-backups.md
in the Solution Space reviews folder.

Cross-review (M-12-review.md), same day, fixed in #2169: a night's list of
files now goes up before its database and a database with no list keeps
every file; the watch ignores rehearsals and counts "cannot see GitHub" from
its own run rows; the repaired database address and its password are masked
and no failure prints a traceback or a file path; the drill's local-only
check refuses `?host=`; RESTORE.md says what to install and set first and
gains case H (the second place was tampered with). After merge, start the
restore drill once on `main`: the last good one there is the old monthly
drill of Nov 1, and the watch will say so daily until a new one passes.

The second place went live the same day, after #2169 merged. Kevin generated
a new master key on Backblaze; `scripts/b2_setup.py` used it once to make the
job's key (list, read and write in the bucket `solutionist-backups-k7m4qx`,
no delete), set the bucket to keep a hidden or replaced file 90 days, and put
the five `BACKUP_S3_*` secrets into GitHub without showing them. The master
key was kept nowhere. The four `STREAM_R2_*` secrets were copied from Railway
the same way. The first real night was stored by run 46460302691 ("second
place: stored"), recordings included, and the restore drill passed on `main`
(run 46458425366). From that night the public GitHub artifact is no longer
made.

That first run's public log still said how many files each bucket held and
how large the copy was (no names). KAI's rule for this job is no file names
and no counts in the public log, so a follow-up PR takes them out: the
storage pass, the second-place step and the two workflows now say what was
stored, never how many or how large. The numbers are in the night's
encrypted manifest. The log of run 46460302691 itself still carries them
until someone deletes that run's log.
