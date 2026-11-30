#!/usr/bin/env python3
"""backup_offsite.py: last night's copy, kept in a second place.

The nightly job (.github/workflows/backup.yml) dumps the database and
downloads every Supabase Storage file. Until this script, the only place
that copy went was a GitHub artifact: 90 days at most, and (the repo is
public) a file any signed-in GitHub user can download, encrypted or not.
Service recordings in Cloudflare R2 were in no copy at all.

This puts the night's copy in a private bucket somewhere else (Backblaze
B2, or R2 in a different Cloudflare account: anything that speaks S3).

WHAT IS KEPT, AND FOR HOW LONG

  db/daily/2026-11-30.sql.gz.age       the database, one a night, newest 30
  db/monthly/2026-11.sql.gz.age        the first good night of a month, newest 12
  manifests/daily/2026-11-30.json.age  what files existed that night, and where
  manifests/daily/2026-11-30.keys      only the files/ names that night needs
  manifests/monthly/2026-11.*          the same, for the monthly rung
  files/<id>.age                       each file once, however many nights list it

A file is uploaded the first night it is seen and never again: a Storage
file is named by its sha256, a recording by its bucket key + ETag + size
(a 1.4 GB recording is not downloaded again each night to hash it). So a
night costs the database plus what changed, not another full copy.

Any kept night can be put back whole: its database, and every file its
manifest lists. A file deleted in the app stays here until the last night
that listed it leaves the ladder.

THE LADDER IS BY COUNT, NOT BY AGE. The job keeps the newest 30 nightly
and the newest 12 monthly and removes the rest. Bucket lifecycle rules
would delete by age whether or not new copies were arriving, so a job
that died quietly would be followed, a month later, by every copy it ever
made. Here a dead job removes nothing.

RECORDINGS: only the lasting copy of a service (copy.mp4, recording_copy.
py) is kept. The full-quality segments live 14 days by design and the
stream also went to YouTube / Facebook.

THE JOB CANNOT ERASE WHAT IT STORED. Its bucket key may list, read and
write, and nothing else (scripts/b2_setup.py makes it that way). "Remove"
here is a delete BY NAME, which on Backblaze only hides the file; the
bucket keeps a hidden version for 90 days before it is gone. So a leaked
key, or a workflow someone tampered with, can hide every copy and cannot
destroy one, and there are 90 days to put them back. And it would be
noticed: each night, after storing its own copy, the job looks for kept
nights that something other than its own ladder has hidden, and fails
loudly if it finds one (tampered()).

A NIGHT IS WRITTEN IN THIS ORDER: its files, then its list of files, then
its manifest, then its database. The database is the last thing in, so a
night that has a database always has its list; the ladder only removes
files when every database beside it has a list it could read.

EVERYTHING IS ENCRYPTED before it leaves the runner (age, to the public
key in BACKUP_AGE_PUBLIC_KEY). No key, no upload: this refuses to run.
The .keys lists are plain on purpose and hold nothing but hashes: the job
has only the PUBLIC key, so it cannot read its own manifests, and pruning
needs to know which files a kept night still wants.

Nothing here prints a file name or a path. The job's log is public.

Usage (the nightly job):
  python scripts/backup_offsite.py --dump backup/db.sql --storage backup/storage
Usage (the restore drill):
  python scripts/backup_offsite.py --fetch-latest-db out.sql.gz.age
Usage (a person restoring; docs/RESTORE.md): bring one whole night back
to a folder, decrypted, with the private key file only that person holds:
  python scripts/backup_offsite.py --fetch-night latest --out restored --identity key.txt
  (a night is 2026-11-30, a monthly one 2026-11, or "latest")

Env: BACKUP_S3_BUCKET, BACKUP_S3_ACCESS_KEY_ID, BACKUP_S3_SECRET_ACCESS_KEY,
BACKUP_S3_ENDPOINT, BACKUP_S3_REGION, BACKUP_AGE_PUBLIC_KEY. Optional, for
recordings: STREAM_R2_ENDPOINT, STREAM_R2_BUCKET, STREAM_R2_ACCESS_KEY_ID,
STREAM_R2_SECRET_ACCESS_KEY (the READ token).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

KEEP_DAILY = 30
KEEP_MONTHLY = 12
RECORDING_NAME = "copy.mp4"

DB_DAILY = "db/daily/"
DB_MONTHLY = "db/monthly/"
MAN_DAILY = "manifests/daily/"
MAN_MONTHLY = "manifests/monthly/"
FILES = "files/"
DB_SUFFIX = ".sql.gz.age"


# --- the bucket ---------------------------------------------------------

class Store:
    """The few things this needs from an S3 bucket (boto3 underneath).
    The tests swap in a dict."""

    def __init__(self, client: Any, bucket: str):
        self.client, self.bucket = client, bucket

    def keys(self, prefix: str) -> List[str]:
        out: List[str] = []
        token: Optional[str] = None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": prefix}
            if token:
                kw["ContinuationToken"] = token
            page = self.client.list_objects_v2(**kw)
            out.extend(o["Key"] for o in page.get("Contents") or [])
            token = page.get("NextContinuationToken")
            if not page.get("IsTruncated") or not token:
                return out

    def put_file(self, key: str, path: str, sha256: Optional[str] = None) -> None:
        """`sha256` (of the file BEFORE encryption) rides along as metadata,
        so a restore can check a file whose manifest entry has none."""
        extra = {"ExtraArgs": {"Metadata": {"sha256": sha256}}} if sha256 else {}
        self.client.upload_file(path, self.bucket, key, **extra)

    def sha256_of(self, key: str) -> Optional[str]:
        try:
            return (self.client.head_object(Bucket=self.bucket, Key=key).get("Metadata") or {}).get("sha256")
        except Exception:  # noqa: BLE001: no checksum on record is not a failed restore
            return None

    def hidden(self, prefix: str) -> List[str]:
        """Names under `prefix` that exist only as a hidden version (their
        newest version is a delete marker). Empty where the bucket keeps
        no versions."""
        out: List[str] = []
        kw: Dict[str, Any] = {"Bucket": self.bucket, "Prefix": prefix}
        while True:
            page = self.client.list_object_versions(**kw)
            out.extend(m["Key"] for m in page.get("DeleteMarkers") or [] if m.get("IsLatest"))
            if not page.get("IsTruncated"):
                return out
            kw["KeyMarker"] = page.get("NextKeyMarker") or ""
            kw["VersionIdMarker"] = page.get("NextVersionIdMarker") or ""

    def put_bytes(self, key: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)

    def get_bytes(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def get_file(self, key: str, path: str) -> None:
        self.client.download_file(self.bucket, key, path)

    def copy(self, src: str, dest: str) -> None:
        self.client.copy({"Bucket": self.bucket, "Key": src}, self.bucket, dest)

    def delete(self, keys: Iterable[str]) -> None:
        """By NAME, never by version: where the bucket keeps versions this
        hides the file and the bucket's own rule removes it later. The job's
        key is not allowed to do more."""
        for k in keys:
            self.client.delete_object(Bucket=self.bucket, Key=k)


def _client(endpoint: str, key_id: str, secret: str, region: str) -> Any:
    import boto3  # installed by the job; not a backend dependency
    from botocore.config import Config
    # Newer boto3 adds a checksum header to every request by default, which
    # S3 look-alikes (Backblaze B2, Cloudflare R2) have refused. Only send
    # one where the operation requires it.
    try:
        config = Config(request_checksum_calculation="when_required",
                        response_checksum_validation="when_required")
    except TypeError:  # an older botocore, which never sent them
        config = Config()
    return boto3.client("s3", endpoint_url=endpoint or None, aws_access_key_id=key_id,
                        aws_secret_access_key=secret, region_name=region or "us-east-1", config=config)


def destination() -> Optional[Store]:
    e = os.environ.get
    bucket = (e("BACKUP_S3_BUCKET") or "").strip()
    key_id, secret = (e("BACKUP_S3_ACCESS_KEY_ID") or "").strip(), (e("BACKUP_S3_SECRET_ACCESS_KEY") or "").strip()
    if not (bucket and key_id and secret):
        return None
    return Store(_client((e("BACKUP_S3_ENDPOINT") or "").strip(), key_id, secret,
                         (e("BACKUP_S3_REGION") or "").strip()), bucket)


def recordings_source() -> Optional[Store]:
    e = os.environ.get
    endpoint, bucket = (e("STREAM_R2_ENDPOINT") or "").strip(), (e("STREAM_R2_BUCKET") or "").strip()
    key_id, secret = (e("STREAM_R2_ACCESS_KEY_ID") or "").strip(), (e("STREAM_R2_SECRET_ACCESS_KEY") or "").strip()
    if not (endpoint and bucket and key_id and secret):
        return None
    return Store(_client(endpoint, key_id, secret, "auto"), bucket)


# --- encryption ---------------------------------------------------------

def encrypt_file(src: str, dest: str, recipient: str) -> None:
    subprocess.run(["age", "-r", recipient, "-o", dest, src], check=True)


def decrypt_file(src: str, dest: str, identity: str) -> None:
    subprocess.run(["age", "-d", "-i", identity, "-o", dest, src], check=True)


def encrypt_bytes(data: bytes, recipient: str, encrypt: Callable[[str, str, str], None]) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        src, dest = os.path.join(tmp, "in"), os.path.join(tmp, "out")
        with open(src, "wb") as fh:
            fh.write(data)
        encrypt(src, dest, recipient)
        with open(dest, "rb") as fh:
            return fh.read()


# --- what a night holds -------------------------------------------------

def storage_id(sha256: str) -> str:
    return f"s-{sha256}"


def recording_id(key: str, etag: str, size: int) -> str:
    return "r-" + hashlib.sha256(f"{key}\n{etag}\n{size}".encode("utf-8")).hexdigest()


def file_key(file_id: str) -> str:
    return f"{FILES}{file_id}.age"


def list_recordings(src: Store) -> List[Dict[str, Any]]:
    """The lasting copy of each recording: key, ETag, size."""
    out: List[Dict[str, Any]] = []
    token: Optional[str] = None
    while True:
        kw = {"Bucket": src.bucket}
        if token:
            kw["ContinuationToken"] = token
        page = src.client.list_objects_v2(**kw)
        for o in page.get("Contents") or []:
            if o["Key"].rsplit("/", 1)[-1] == RECORDING_NAME:
                out.append({"key": o["Key"], "etag": str(o.get("ETag") or "").strip('"'),
                            "bytes": int(o.get("Size") or 0)})
        token = page.get("NextContinuationToken")
        if not page.get("IsTruncated") or not token:
            return out


def night_files(storage_manifest: Dict[str, Any], recordings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every file this night should be able to put back, with the name it is
    kept under."""
    out: List[Dict[str, Any]] = []
    for o in storage_manifest.get("objects") or []:
        out.append({"source": "storage", "bucket": o["bucket"], "path": o["path"], "bytes": o["bytes"],
                    "sha256": o["sha256"], "stored_as": file_key(storage_id(o["sha256"]))})
    for r in recordings:
        out.append({"source": "recordings", "path": r["key"], "bytes": r["bytes"], "etag": r["etag"],
                    "stored_as": file_key(recording_id(r["key"], r["etag"], r["bytes"]))})
    return out


# --- the ladder ---------------------------------------------------------

def _stamp(key: str, prefix: str) -> str:
    """'db/daily/2026-11-30.sql.gz.age' -> '2026-11-30'."""
    return key[len(prefix):].split(".", 1)[0]


def rung(keys: List[str], prefix: str, keep: int) -> Tuple[Set[str], List[str]]:
    """(the stamps kept, the keys to remove) for one rung: the newest `keep`
    stamps stay, whatever their age."""
    stamps = sorted({_stamp(k, prefix) for k in keys}, reverse=True)
    kept = set(stamps[:keep])
    return kept, [k for k in keys if _stamp(k, prefix) not in kept]


def prune(dest: Store, *, keep_daily: int = KEEP_DAILY, keep_monthly: int = KEEP_MONTHLY) -> Dict[str, Any]:
    """Remove what has left the ladder, then the files no kept night lists.

    Only a COMPLETE night (a database and its list of files) counts toward
    the ladder or is ever removed. A database with no list beside it is
    left alone, and while one exists no file is removed at all: nobody can
    say which files it needs. The same when a list cannot be read."""
    gone: List[str] = []
    wanted: Set[str] = set()
    unreadable = unlisted = nights = 0
    for db_prefix, man_prefix, keep in ((DB_DAILY, MAN_DAILY, keep_daily),
                                       (DB_MONTHLY, MAN_MONTHLY, keep_monthly)):
        dbs, mans = dest.keys(db_prefix), dest.keys(man_prefix)
        with_db = {_stamp(k, db_prefix) for k in dbs}
        with_list = {_stamp(k, man_prefix) for k in mans if k.endswith(".keys")}
        complete = sorted(with_db & with_list, reverse=True)
        kept, leaving = set(complete[:keep]), set(complete[keep:])
        unlisted += len(with_db - with_list)
        # A list with no database (a night that died before its database)
        # only protects files; it goes once it is older than every kept night.
        strays = {_stamp(k, man_prefix) for k in mans} - with_db
        leaving |= {x for x in strays if kept and x < min(kept)}
        old = ([k for k in dbs if _stamp(k, db_prefix) in leaving]
               + [k for k in mans if _stamp(k, man_prefix) in leaving])
        dest.delete(old)
        gone += old
        for k in mans:
            if k in old or not k.endswith(".keys"):
                continue
            nights += 1
            try:
                wanted.update(line for line in dest.get_bytes(k).decode("utf-8").split("\n") if line)
            except Exception:  # noqa: BLE001: one unread list means no file is removed tonight
                unreadable += 1
    files_removed = 0
    safe = bool(nights and not unreadable and not unlisted and wanted)
    if safe:
        orphans = [k for k in dest.keys(FILES) if k not in wanted]
        dest.delete(orphans)
        files_removed = len(orphans)
    return {"removed": len(gone), "files_removed": files_removed, "nights_read": nights,
            "unreadable": unreadable, "unlisted": unlisted, "files_pruned": safe}


def tampered(dest: Store, *, keep_daily: int = KEEP_DAILY, keep_monthly: int = KEEP_MONTHLY) -> Optional[int]:
    """How many nights have been hidden by something other than the ladder.

    The ladder hides only from the old end, and only once more than `keep`
    nights show. So a hidden database is somebody else's doing when it is
    newer than the oldest one still showing (a hole), or when fewer than
    `keep` show at all (the ladder would not have hidden anything yet).
    None when the bucket cannot say (it keeps no versions)."""
    count = 0
    try:
        for prefix, keep in ((DB_DAILY, keep_daily), (DB_MONTHLY, keep_monthly)):
            showing = {_stamp(k, prefix) for k in dest.keys(prefix)}
            hidden = {_stamp(k, prefix) for k in dest.hidden(prefix)} - showing
            if len(showing) < keep:
                count += len(hidden)
            else:
                count += len([x for x in hidden if x > min(showing)])
    except Exception:  # noqa: BLE001: a bucket with no version listing (R2) has nothing to report
        return None
    return count


# --- the night ----------------------------------------------------------

def run(dest: Store, *, dump: str, storage_dir: str, recipient: str, stamp: str,
        recordings: Optional[Store] = None, encrypt: Callable[[str, str, str], None] = encrypt_file,
        workdir: Optional[str] = None) -> Dict[str, Any]:
    if not recipient:
        raise RuntimeError("BACKUP_AGE_PUBLIC_KEY is not set: nothing leaves the runner unencrypted")
    with open(os.path.join(storage_dir, "manifest.json"), encoding="utf-8") as fh:
        storage_manifest = json.load(fh)
    recs = list_recordings(recordings) if recordings is not None else []
    files = night_files(storage_manifest, recs)
    have = set(dest.keys(FILES))
    month = stamp[:7]
    out: Dict[str, Any] = {"stamp": stamp, "files": len(files), "uploaded": 0, "uploaded_bytes": 0,
                           "recordings": len(recs), "recordings_checked": recordings is not None}

    db_key = f"{DB_DAILY}{stamp}{DB_SUFFIX}"
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        # Files first: a list must never name a file that is not there.
        for f in files:
            if f["stored_as"] in have:
                continue
            enc = os.path.join(tmp, "file.age")
            if f["source"] == "storage":
                src = os.path.join(storage_dir, f["bucket"], f["path"].replace("/", os.sep))
                sha = f["sha256"]
            else:
                src = os.path.join(tmp, "recording")
                recordings.get_file(f["path"], src)  # type: ignore[union-attr]
                sha = _sha256(src)
            encrypt(src, enc, recipient)
            dest.put_file(f["stored_as"], enc, sha256=sha)
            have.add(f["stored_as"])
            out["uploaded"] += 1
            out["uploaded_bytes"] += int(f["bytes"])
            os.remove(enc)
            if f["source"] != "storage":
                os.remove(src)

        # Then the night's list and manifest, and the database LAST. A night
        # with a database therefore always has its list: the ladder keeps a
        # night by its database and protects its files by its list, and a
        # database that arrived without one would lose its files to the
        # next night's cleanup.
        manifest = {"stamp": stamp, "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "database": db_key, "buckets": storage_manifest.get("buckets") or [], "files": files}
        keys_list = "\n".join(sorted({f["stored_as"] for f in files})).encode("utf-8")
        dest.put_bytes(f"{MAN_DAILY}{stamp}.keys", keys_list)
        dest.put_bytes(f"{MAN_DAILY}{stamp}.json.age",
                       encrypt_bytes(json.dumps(manifest).encode("utf-8"), recipient, encrypt))

        gz, enc = os.path.join(tmp, "db.sql.gz"), os.path.join(tmp, "db.age")
        with open(dump, "rb") as raw, gzip.open(gz, "wb", compresslevel=6) as packed:
            shutil.copyfileobj(raw, packed, 1 << 20)
        encrypt(gz, enc, recipient)
        out["db_bytes"] = os.path.getsize(enc)
        dest.put_file(db_key, enc)

    # The monthly rung is the first good night of a month, not "the 1st":
    # a job that failed on the 1st would otherwise leave the month empty.
    # Same order: list, manifest, database.
    monthly_db = f"{DB_MONTHLY}{month}{DB_SUFFIX}"
    out["monthly"] = monthly_db not in dest.keys(DB_MONTHLY)
    if out["monthly"]:
        dest.copy(f"{MAN_DAILY}{stamp}.keys", f"{MAN_MONTHLY}{month}.keys")
        dest.copy(f"{MAN_DAILY}{stamp}.json.age", f"{MAN_MONTHLY}{month}.json.age")
        dest.copy(db_key, monthly_db)

    # Read it back before believing it.
    there = set(dest.keys(FILES))
    missing = [f for f in files if f["stored_as"] not in there]
    if missing or db_key not in dest.keys(DB_DAILY):
        raise RuntimeError(f"the second place is missing {len(missing)} file(s) or tonight's database")

    # Tonight's copy is in. Before anything is removed: has something other
    # than this job's ladder hidden a kept night? Then stop, loudly, and
    # remove nothing.
    out["tampered"] = tampered(dest)
    if out["tampered"]:
        raise RuntimeError(
            f"{out['tampered']} night(s) in the second place were hidden by something other than "
            "this job. Tonight's copy is stored; nothing was removed. See docs/RESTORE.md, "
            "\"If the second place was tampered with\".")

    out["pruned"] = prune(dest)
    out["nightly_kept"] = len(dest.keys(DB_DAILY))
    out["monthly_kept"] = len(dest.keys(DB_MONTHLY))
    return out


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def latest_db_key(dest: Store) -> Optional[str]:
    keys = sorted(dest.keys(DB_DAILY))
    return keys[-1] if keys else None


def _inside(root: str, *parts: str) -> str:
    """A path under root, or an error: a manifest never writes outside the
    folder it was told to fill."""
    base = os.path.abspath(root)
    target = os.path.abspath(os.path.join(base, *[p.replace("/", os.sep) for p in parts]))
    if os.path.commonpath([target, base]) != base:
        raise RuntimeError("a file in the manifest points outside the folder")
    return target


def fetch_night(dest: Store, stamp: str, out_dir: str, identity: str,
                decrypt: Callable[[str, str, str], None] = decrypt_file) -> Dict[str, Any]:
    """Bring one kept night back to a folder, decrypted:
    out/db.sql, out/storage/<bucket>/<path>, out/recordings/<key>, and
    out/manifest.json. Each file is checked against the sha256 the backup
    recorded for it."""
    if stamp == "latest":
        key = latest_db_key(dest)
        if not key:
            raise RuntimeError("the second place holds no nightly database")
        stamp = _stamp(key, DB_DAILY)
    db_prefix, man_prefix = (DB_MONTHLY, MAN_MONTHLY) if len(stamp) == 7 else (DB_DAILY, MAN_DAILY)
    os.makedirs(out_dir, exist_ok=True)
    got = {"stamp": stamp, "files": 0, "bytes": 0, "mismatched": 0, "unchecked": 0}
    with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
        enc, plain = os.path.join(tmp, "in.age"), os.path.join(tmp, "plain")

        def bring(key: str, to: str) -> None:
            dest.get_file(key, enc)
            decrypt(enc, to, identity)
            os.remove(enc)

        bring(f"{db_prefix}{stamp}{DB_SUFFIX}", plain)
        with gzip.open(plain, "rb") as packed, open(os.path.join(out_dir, "db.sql"), "wb") as raw:
            shutil.copyfileobj(packed, raw, 1 << 20)
        os.remove(plain)
        bring(f"{man_prefix}{stamp}.json.age", os.path.join(out_dir, "manifest.json"))
        with open(os.path.join(out_dir, "manifest.json"), encoding="utf-8") as fh:
            manifest = json.load(fh)
        for f in manifest.get("files") or []:
            target = (_inside(out_dir, "storage", f["bucket"], f["path"]) if f["source"] == "storage"
                      else _inside(out_dir, "recordings", f["path"]))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            bring(f["stored_as"], target)
            got["files"] += 1
            got["bytes"] += os.path.getsize(target)
            # A Storage file's checksum is in the manifest; a recording's was
            # stored with the file when it was first uploaded.
            expected = f.get("sha256") or dest.sha256_of(f["stored_as"])
            if expected:
                got["mismatched"] += _sha256(target) != expected
            else:
                got["unchecked"] += 1
    return got


def words(out: Dict[str, Any]) -> List[str]:
    # This log is public (the repo is). It says what was stored, never how
    # many files or how large: those are in the night's encrypted manifest.
    lines = [f"second place: night {out['stamp']} stored",
             "  database: stored (encrypted)",
             "  files: stored (encrypted)",
             "  recordings: stored (encrypted)" if out["recordings_checked"]
             else "  recordings: NOT COPIED (STREAM_R2_* is not set for the job)",
             f"  ladder: {out['nightly_kept']} nightly (newest {KEEP_DAILY} kept), "
             f"{out['monthly_kept']} monthly (newest {KEEP_MONTHLY} kept)"]
    p = out["pruned"]
    if p["removed"] or p["files_removed"]:
        lines.append("  removed: nights past the ladder, and the files no kept night lists")
    if not p["files_pruned"] and (p["unreadable"] or p.get("unlisted")):
        lines.append("  NOTE: a kept night has no readable list of its files, so no file was removed tonight")
    if out.get("tampered") is None:
        lines.append("  tamper check: this bucket keeps no versions, so hidden nights cannot be looked for")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump")
    ap.add_argument("--storage")
    ap.add_argument("--stamp", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    ap.add_argument("--fetch-latest-db", metavar="OUT")
    ap.add_argument("--summary", metavar="JSON_OUT")
    ap.add_argument("--fetch-night", metavar="NIGHT", help='2026-11-30, 2026-11 (monthly) or "latest"')
    ap.add_argument("--out", help="the folder --fetch-night fills")
    ap.add_argument("--identity", help="the age private key FILE, for --fetch-night")
    args = ap.parse_args()

    dest = destination()
    if dest is None:
        print("FATAL: BACKUP_S3_BUCKET / BACKUP_S3_ACCESS_KEY_ID / BACKUP_S3_SECRET_ACCESS_KEY are required",
              file=sys.stderr)
        return 2

    if args.fetch_latest_db:
        key = latest_db_key(dest)
        if not key:
            print("FATAL: the second place holds no nightly database", file=sys.stderr)
            return 1
        dest.get_file(key, args.fetch_latest_db)
        print(f"fetched {key}")
        return 0

    if args.fetch_night:
        if not (args.out and args.identity):
            ap.error("--fetch-night needs --out and --identity")
        got = fetch_night(dest, args.fetch_night, args.out, args.identity)
        print(f"night {got['stamp']}: db.sql and {got['files']} file(s), {got['bytes']} bytes, in {args.out}")
        if got["unchecked"]:
            print(f"note: {got['unchecked']} file(s) had no checksum on record and were not checked")
        if got["mismatched"]:
            print(f"FAILED: {got['mismatched']} file(s) do not match the checksum the backup recorded",
                  file=sys.stderr)
            return 1
        return 0

    if not (args.dump and args.storage):
        ap.error("--dump and --storage are required")
    out = run(dest, dump=args.dump, storage_dir=args.storage,
              recipient=(os.environ.get("BACKUP_AGE_PUBLIC_KEY") or "").strip(), stamp=args.stamp,
              recordings=recordings_source())
    for line in words(out):
        print(line)
    if args.summary:
        with open(args.summary, "w", encoding="utf-8") as fh:
            json.dump(out, fh)
    return 0


if __name__ == "__main__":
    restoring = any(a.startswith("--fetch") for a in sys.argv[1:])
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001: an exception must never read as a stored backup
        # The log is public and an OSError's text carries a file's path.
        why = str(exc) if isinstance(exc, RuntimeError) else ""
        what = "NOTHING WAS BROUGHT BACK" if restoring else "SECOND PLACE NOT WRITTEN"
        print(f"{what}: {type(exc).__name__}{': ' + why if why else ''}", file=sys.stderr)
        sys.exit(1)
