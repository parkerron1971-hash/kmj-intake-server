# Restoring Solutionist

What to do when data is gone. Written 2026-11-30 from measured state and a
restore that was actually run that day. How the copies are made is in
`docs/backup_and_restore.md`; this page is for the day you need one.

## What is kept, and how far back

| Copy | Holds | How far back | Finest step |
|---|---|---|---|
| Supabase daily backup | the database (not files) | 7 days (8 on record) | one a day, about 06:49 UTC |
| Nightly copy, GitHub artifact | database + Storage files, encrypted | 90 days | one a night, about 07:40 UTC |
| Nightly copy, the second place (once `BACKUP_S3_*` is set) | database + Storage files + service recordings, encrypted | 30 nightly, then 12 monthly | one a night |
| Point-in-time recovery | the database, to the minute | **OFF** (7 days for $100 a month) | seconds |

So today the most that can be lost is **one day of work**: everything since
the last nightly copy. Point-in-time recovery would make that a minute or
two; turning it on is the owner's decision (it is paid).

Every stored copy is encrypted with `age`. **It can only be opened with the
private key file** (`AGE-SECRET-KEY-...`), which is not in this repo, not in
GitHub and not on Railway. If that file is lost, every nightly copy is
unreadable and only Supabase's own 7 days remain. Keep it in two places.

## Three rules before you touch anything

1. **Stop the writers first.** In Railway, pause the service (or set it to
   zero replicas) before any restore of the live database. An app writing
   into a database that is being rolled back leaves you with neither state.
2. **Never restore in place to "test".** Supabase's restore (the dashboard
   button, and `POST /v1/projects/{ref}/restore`) overwrites the live
   database. There is no dry run and no undo. To look inside a backup, use
   a throwaway database (below).
3. **The whole dump, never a few tables by hand.** A dump restored whole
   brings the policies, indexes and rights with it. Rows copied across by
   hand arrive with row level security off: every church's records
   readable by every other login.

## Open a backup in a throwaway database

Most recoveries start here: put a night's copy somewhere that is not
production, then take from it what you need.

You need three things on the machine first:

- **Python with boto3**: `pip install boto3`
- **age**, to decrypt (https://github.com/FiloSottile/age/releases, or
  `winget install FiloSottile.age` on Windows, `brew install age` on a Mac,
  `apt install age` on Linux), and the private key file (`key.txt` below).
- **The bucket's address and a key that can read it**, as environment
  variables. The values are the GitHub secrets of the same names; GitHub
  never shows a secret back, so if they are not saved anywhere else, make a
  new read-only key on Backblaze's Application Keys page (that bucket only,
  Read Only) and use it here:

```bash
export BACKUP_S3_BUCKET=solutionist-backups-...
export BACKUP_S3_ENDPOINT=https://s3.us-east-005.backblazeb2.com   # the bucket page shows it
export BACKUP_S3_REGION=us-east-005                                 # the middle of the endpoint
export BACKUP_S3_ACCESS_KEY_ID=...                                  # the key's keyID
export BACKUP_S3_SECRET_ACCESS_KEY=...                              # the key's applicationKey
# (PowerShell:  $env:BACKUP_S3_BUCKET = "solutionist-backups-..."  and so on)
```

Then:

```bash
# 1. Bring a night back, decrypted (from the second place):
python scripts/backup_offsite.py --fetch-night latest --out restored --identity key.txt
#    ...or a named night:  --fetch-night 2026-11-29     a monthly one:  --fetch-night 2026-11
#    While only the GitHub artifact exists:
#      gh run list --workflow backup.yml --status success --limit 5
#      gh run download <run id> --dir stored
#      age -d -i key.txt stored/*/*.age | tar -xzf - -C restored

# 2. A Postgres 17 that is not production (pgvector is the one extension needed):
docker run -d --name restore -e POSTGRES_PASSWORD=restore -p 5433:5432 pgvector/pgvector:pg17

# 3. Restore it and check it. The script makes the roles and extensions a
#    Supabase dump expects, loads the whole dump, and counts every table.
python scripts/restore_drill.py --dump restored/db.sql \
    --target postgresql://postgres:restore@localhost:5433/postgres --show-counts
```

`restore_drill.py` refuses any target that is not on your own machine, so
it cannot be pointed at production by mistake. `--show-counts` prints row
counts; leave it off anywhere the output is public.

Kevin's PC had neither Docker nor `psql` on 2026-11-30. Install Postgres 17
for Windows (it brings `psql`), or run step 3 in a GitHub job the way the
weekly drill does.

## Which case are you in

### A. Some rows were deleted or overwritten (one church, one table)

The common one: a bad delete, a bad import, an action that did too much.

1. Find when it happened (Mission Control, the audit log, the church).
   Pick the last night **before** it.
2. Open that night in a throwaway database (above).
3. Read the rows there, by church: `select ... where business_id = '...'`.
4. Put them back into production as ordinary inserts or updates, in the
   Supabase SQL editor, one table at a time, parents before children
   (a household before its children, a child before its check-ins).
   Compare counts before and after.

Rows made after that night's copy are not in it. With point-in-time
recovery off there is no copy of the hours in between.

### B. A migration damaged the schema or the data

1. Stop the writers.
2. If the migration has a `ROLLBACK-*.sql` in `supabase/`, and the damage
   is only to the schema, run it. Read back with the queries in
   `docs/MIGRATIONS.md`.
3. If rows were changed or dropped: case A for a few tables, case C for
   the lot.

### C. The whole database is wrong, and the Supabase project is fine

1. Stop the writers.
2. Supabase dashboard → Database → Backups → pick the newest backup from
   **before** the damage → Restore. Note its time first. This overwrites
   the live database and loses everything after that time.
3. Run the checks under "After any restore".
4. Storage files are untouched by this (they are not in a database
   backup). If files were lost too, case E.

### D. The Supabase project or account is gone

Supabase's own backups went with it. This is what the nightly copy is for.

1. Create a new Supabase project: same region (`us-east-2`), Postgres 17,
   compute Small or larger.
2. Bring the newest night back (above, step 1).
3. Load the dump with the new project's **Session pooler** address (port
   5432, not 6543):
   `psql "<new session pooler uri>" -f restored/db.sql`
   A new project already has the empty `auth` and `storage` tables, so
   "already exists" errors for those are expected. Any other error, stop
   and read it.
4. Put the files back: for each bucket folder under `restored/storage/`,
   `supabase storage cp -r restored/storage/<bucket> ss:///<bucket> --experimental`.
   Check private buckets are still private (`select id, public from
   storage.buckets`).
5. Point everything at the new project: Railway (`SUPABASE_URL`,
   `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_ANON`, `SUPABASE_JWT_SECRET`),
   Vercel (the app's Supabase address and anon key), GitHub
   (`SUPABASE_DB_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`).
6. Set up again by hand what lives only in the Supabase dashboard: sign-in
   providers, redirect addresses, email templates, the sender. **These are
   in no backup.**
7. Run the checks under "After any restore". Everyone signs in again (the
   new project signs sessions with a new secret); passwords still work.

This path has been proven into an empty Postgres (the weekly drill). It has
**not** been run against a brand-new Supabase project; that needs a second
project and is the owner's call.

### E. A file in Storage was deleted

1. Bring back the last night that had it (above, step 1).
2. It is under `restored/storage/<bucket>/<path>`, checked against the
   checksum taken when it was backed up (recordings too).
3. Upload it to the same bucket and path (dashboard, or `supabase storage cp`).

### F. A service recording is gone from R2

Only in the second place, and only the lasting copy of each service
(`copy.mp4`). The full-quality segments are kept 14 days by design and are
not backed up.

1. Bring back the last night that had it. It is under
   `restored/recordings/live/<church>/<session>/copy.mp4`.
2. Upload it to the same key in the `solutionist-media` bucket (Cloudflare
   dashboard, or any S3 tool with the write token).

### G. Railway is gone

The code is in GitHub and redeploys. What is **only** in Railway is its 221
variables. Twelve are keys that data in the database is, or can be, locked
with; without the same key, a perfect database restore still cannot read
those columns:

`TIN_ENCRYPTION_KEY`, `PLAID_ENCRYPTION_KEY`, `STREAM_DEST_ENCRYPTION_KEY`,
`SQUARE_TOKEN_ENCRYPTION_KEY`, `VAULT_ENCRYPTION_KEY`,
`LANE_WALLET_ENCRYPTION_KEY`, `LINK_WALLET_ENCRYPTION_KEY`,
`CARD_CONNECTION_ENCRYPTION_KEY`, `AGENTCARD_ENCRYPTION_KEY`,
`CHIEF_LINK_PILOT_ENCRYPTION_KEY`, `VAPID_PRIVATE_KEY`,
`SUPABASE_JWT_SECRET`.

(On 2026-11-30 eleven of the twelve were set on Railway.
`LINK_WALLET_ENCRYPTION_KEY` was not, so nothing was locked with it yet;
the day it is set, it joins the list of keys to keep.)

Keep an export of the variables in a password manager, and refresh it when
a key is added. Nothing does this for you yet.

### H. If the second place was tampered with

The nightly job failed saying nights "were hidden by something other than
this job", or copies you expect are not listed in the bucket.

The job's own key cannot destroy anything: it can only hide a file, and
the bucket keeps a hidden file for 90 days. So nothing is lost yet, and
there are 90 days to act.

1. Treat the job's key as leaked. Backblaze → Application Keys → delete
   `solutionist-backup-job`. Run `python scripts/b2_setup.py <bucket>`
   again; it makes a fresh key and puts it in GitHub.
2. Find out how it leaked before trusting GitHub's secrets again (who can
   change workflows in the repo; recent changes to `.github/workflows/`).
3. Put the hidden copies back. A hidden file still has its real version;
   on top of it sits a zero-byte "hide" marker, which is the newest
   version. Remove only that marker and the file shows again: in
   Backblaze's file browser open the file's versions and delete the hide
   marker, or use Backblaze's `b2` command line (`b2 file unhide`). This
   needs the website or the master key; the job's key cannot do it, on
   purpose. I have not done this on a real bucket: check Backblaze's help
   for "unhide" before deleting anything.
4. Run the Backup workflow by hand. It passes once no kept night is hidden.

The same message can appear, harmlessly, if someone lowered the number of
nights kept and raised it again. Step 3 clears it.

## After any restore

Do not assume the guard came back; count it. In the SQL editor:

```sql
select
 (select count(*) from pg_policies where schemaname in ('public','auth','storage')) as policies,
 (select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace
   where n.nspname in ('public','auth','storage') and c.relkind = 'r' and c.relrowsecurity) as rls_tables,
 (select count(*) from pg_attribute a join pg_class c on c.oid = a.attrelid
   join pg_namespace n on n.oid = c.relnamespace
   where n.nspname = 'public' and a.attacl is not null and not a.attisdropped) as column_rights;
```

On 2026-11-30 that was **481 policies, row level security on 505 of the 518
tables (479 of the 481 in `public`), and 37 columns with their own
rights**. Zero policies or zero RLS tables means every church's records are
open: stop and do not let the app back on.

Then:

- `/health/ready` on the backend says `ready: true, supabase: true`.
- Sign in as a church. Its people, giving and children are there, and it
  cannot see another church's.
- Start the writers again.
- Run the nightly backup by hand (GitHub → Actions → Backup → Run workflow)
  so the first copy of the restored state exists tonight.

## What a restore does not bring back

- **Anything since the copy was taken.** Up to a day, with point-in-time
  recovery off.
- **Supabase dashboard settings**: sign-in providers, redirect addresses,
  email templates. Not in any backup.
- **Railway's variables** (case G). Not in any backup.
- **Full-quality service segments** in R2: kept 14 days by design.
- **The stream relay droplet** (DigitalOcean): it holds a service only
  while it is streaming and uploading. Rebuild it from `stream_relay/`.
- **Money that moved**: Stripe is the record of every charge and payout.
  A restored database is brought back in line with Stripe, never the other
  way round.
- **Solution Space** (`C:\Users\kmccl\claude-bench`): no git remote. It is
  on one disk.

## The drill

`.github/workflows/restore-drill.yml`, Mondays 08:20 UTC and on demand
(GitHub → Actions → Restore drill → Run workflow). It restores the nightly
dump into a throwaway Postgres inside the job and fails unless every table
and every row came back, row level security and its policies are on, and
the indexes, constraints, functions, triggers and rights match live.

First run, 2026-11-30: **518 of 518 tables, every row, everything matched
live, restore time 5 seconds.**

What it does not yet prove: that the stored, encrypted file opens. The
private key is not in GitHub, so the drill restores a fresh dump taken the
same way. To prove the stored file, either add the private key as the
`BACKUP_AGE_IDENTITY` secret (the drill then opens last night's stored
copy), or run "Open a backup in a throwaway database" by hand once.

If a backup or the drill fails, the backend tells the owner with a push to
his phone, and by email when a failed backup's push cannot be delivered
(`backup_watch.py`). The job also opens a GitHub issue that closes itself
on the next good run.
