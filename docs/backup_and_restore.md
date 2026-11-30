# Backup: how the copies are made

What is copied, where it goes, and what is still the owner's to set up.
Measured 2026-11-30. What to do when data is gone is `docs/RESTORE.md`.

## The data

| | Size (2026-11-30) | Where it lives |
|---|---|---|
| Database | 153 MB, 518 tables (a 74 MB dump) | Supabase Postgres 17, `us-east-2`, compute Small |
| Storage files | 1.13 GB, 526 files, 15 buckets | Supabase Storage (not in a database backup) |
| Service recordings | 0.66 GB, 6 recordings, 2 churches | Cloudflare R2, bucket `solutionist-media` |
| Railway | no volumes; 221 variables | Railway |
| Stream relay | nothing lasting (a service while it streams) | DigitalOcean droplet |

In August this was 90 MB in all. Storage is now seven times the database
and recordings add about 1.3 GB for each two-hour service, so the copy is
no longer "one small tarball".

## The layers

### 1. Supabase's daily backup (on, nothing to do)

One a day about 06:49 UTC, 7 days kept. The database only. It lives in the
same account as the database, so it does not survive losing the account,
and it cannot reach back past a week. **Point-in-time recovery is OFF**, so
the finest step is a day.

### 2. The nightly copy (`.github/workflows/backup.yml`, 07:40 UTC)

Runs on GitHub, not Railway or Supabase: a backup kept inside the thing it
backs up is lost with it. Each night it:

1. dumps `public`, `auth` and `storage` with `pg_dump` (with their grants);
2. downloads every Storage file (`scripts/backup_storage.py`);
3. checks the result against the live database
   (`scripts/verify_backup.py`: sign-ins, policies, tables, file count);
4. encrypts everything with `age`. **No key, no upload**: the job fails;
5. stores it (below), and closes its alarm issue if one was open.

**Where it is stored** depends on what is set up:

- **The second place** (when the `BACKUP_S3_*` secrets exist): a private
  bucket at another company. `scripts/backup_offsite.py` keeps the newest
  **30 nightly and 12 monthly** copies, uploads each file once (a night
  costs the database plus what changed), and adds the **service
  recordings** from R2. Layout and rules are in that script's header.
- **A GitHub artifact** (today, while there is no bucket): the database and
  Storage files, 90 days, no recordings.

**This repo is public.** A workflow artifact can be downloaded by any
signed-in GitHub user, and every job log can be read by anyone. The
artifact is encrypted, and encryption is the only thing protecting it, so
the artifact stops the night the second place starts. The logs print no
file names and no row counts.

The ladder is kept by **count, not age**: a job that stopped running
removes nothing. Do not add lifecycle rules that delete by age on the
bucket; they would empty it a month after a silent failure.

### 3. The restore drill (`.github/workflows/restore-drill.yml`, Mondays)

Restores the dump into a throwaway Postgres inside the job and counts every
table against it and against live (`scripts/restore_drill.py`). It never
writes to production. See "The drill" in `docs/RESTORE.md`.

### 4. The watch (`backup_watch.py`, hourly, on the backend)

Asks GitHub whether the backup and the drill ran, from a different system
than the one that runs them, and alerts the owner: a failed backup within
the hour, no good backup for 38 hours, a failed or stale drill.
`BACKUP_WATCH=off` on Railway stops it.

## Secrets (GitHub → Settings → Secrets and variables → Actions)

Set today:

| Secret | What it is |
|---|---|
| `SUPABASE_DB_URL` | The **Session pooler** address (`...pooler.supabase.com:5432`). Not the direct one (no IPv4, a GitHub runner cannot reach it) and not `:6543` (`pg_dump` cannot use it). The job refuses both by name. |
| `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_URL` | Reads private buckets. |
| `SUPABASE_ACCESS_TOKEN` | Reads the live counts the copy is checked against. |
| `BACKUP_AGE_PUBLIC_KEY` | The public half (`age1...`). The private half (`AGE-SECRET-KEY-...`) is the owner's, kept off GitHub; without it no copy can be opened. |

Not set yet (the second place and the recordings):

| Secret | What it is |
|---|---|
| `BACKUP_S3_BUCKET` | The bucket's name. |
| `BACKUP_S3_ACCESS_KEY_ID`, `BACKUP_S3_SECRET_ACCESS_KEY` | A key limited to that one bucket: read, write, list, delete. |
| `BACKUP_S3_ENDPOINT` | Backblaze: `https://s3.<region>.backblazeb2.com`. R2: `https://<account id>.r2.cloudflarestorage.com`. |
| `BACKUP_S3_REGION` | Backblaze: the region in the endpoint (`us-east-005`). R2: `auto`. |
| `STREAM_R2_ENDPOINT`, `STREAM_R2_BUCKET`, `STREAM_R2_ACCESS_KEY_ID`, `STREAM_R2_SECRET_ACCESS_KEY` | The same four values Railway already has (the READ token for the recordings bucket). Without them the job still runs and says "recordings: NOT COPIED". |
| `BACKUP_AGE_IDENTITY` (optional) | The private key, if the owner chooses to keep a copy here so the weekly drill opens last night's **stored** file. Without it the drill restores a fresh dump. |

## Setting up the second place (about ten minutes)

Backblaze B2 is the recommendation: a different company from Supabase,
Cloudflare and GitHub, $6.95 per TB a month with the first 10 GB free.

1. backblaze.com → sign up → **B2 Cloud Storage** → **Create a Bucket**:
   name `solutionist-backups-<something>`, **Private**, encryption on,
   Object Lock off.
2. On the bucket → **Lifecycle Settings** → **Keep only the last version**.
   (The job replaces nothing and removes old nights itself.)
3. **Application Keys** → **Add a New Application Key**: allow access to
   that bucket only, **Read and Write**, tick "Allow List All Bucket
   Names" off. Copy the keyID and applicationKey (shown once).
4. GitHub → the backend repo → Settings → Secrets and variables → Actions →
   add the five `BACKUP_S3_*` secrets from the table above (the endpoint is
   on the bucket's page).
5. Add the four `STREAM_R2_*` secrets (copy the values from Railway).
6. GitHub → Actions → **Backup** → **Run workflow**. The summary should say
   "second place: stored" with a files and a recordings line.

The first night uploads everything (about 1.8 GB today); after that, only
what changed.

## Two traps this job was built around

**`auth` is its own schema.** A `--schema=public` dump leaves out
`auth.users`: restored, nobody can sign in and every owner points at
nobody. The job dumps `auth` and the verifier counts its rows against live.

**The dump must carry its grants.** Until 2026-11-30 it was taken with
`--no-privileges`. The rows and policies restored, but not what each login
may touch: the 37 columns with their own rights (what keeps an app login
to the owner columns of `businesses`) and the server-only tables' revokes
were gone. The drill now compares both with live.

## What this does not protect

- **The hours since last night's copy.** Point-in-time recovery is the fix.
- **Supabase dashboard settings** (sign-in providers, redirect addresses,
  email templates) and **Railway's variables**. In no copy. See
  `docs/RESTORE.md`, cases D and G.
- **A change nobody notices for over a year.** The monthly rung is 12 deep.
- The action ledger's hash chain proves data was not altered. It cannot
  bring data back.
