#!/usr/bin/env python3
"""backup_selftest.py: the second-place copy against a real S3 API and real age.

The unit tests give backup_offsite.py a dict for a bucket and a marker for
encryption. That holds its rules, and proves nothing about boto3, the S3
API over HTTP, or age. This runs the same code against moto's S3 server
with a freshly made age key, with made-up files:

  two nights -> the ladder -> bring a night back -> the bytes are the same

and checks that nothing stored is readable without the key, that what the
job "removes" is hidden and not destroyed (the bucket keeps versions, as
the Backblaze one is set up to), and that a kept night hidden by anything
else is noticed. Run by
.github/workflows/backup-selftest.yml whenever the backup scripts change.
It touches no real data and no real bucket.

Env: SELFTEST_S3_ENDPOINT, SELFTEST_S3_KEY, SELFTEST_S3_SECRET.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import scripts.backup_offsite as bo  # noqa: E402

AGE_HEADER = b"age-encryption.org/v1"


def night(root: pathlib.Path, files: dict) -> tuple:
    storage = root / "storage"
    objects = []
    for (bucket, path), body in files.items():
        p = storage / bucket / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
        objects.append({"bucket": bucket, "path": path, "bytes": len(body),
                        "sha256": hashlib.sha256(body).hexdigest()})
    (storage / "manifest.json").write_text(json.dumps({"buckets": [{"name": "proposals"}], "objects": objects}))
    dump = root / "db.sql"
    dump.write_bytes(b"CREATE TABLE made_up (id int);\n" * 2000)
    return str(dump), str(storage)


def main() -> int:
    endpoint, key, secret = (os.environ[n] for n in
                             ("SELFTEST_S3_ENDPOINT", "SELFTEST_S3_KEY", "SELFTEST_S3_SECRET"))
    client = bo._client(endpoint, key, secret, "us-east-1")
    for name in ("selftest-backups", "selftest-recordings"):
        client.create_bucket(Bucket=name)
    # Like the Backblaze bucket: a delete by name hides, the version stays.
    client.put_bucket_versioning(Bucket="selftest-backups", VersioningConfiguration={"Status": "Enabled"})
    dest, recordings = bo.Store(client, "selftest-backups"), bo.Store(client, "selftest-recordings")
    movie = os.urandom(6 * 1024 * 1024)                # big enough for a multipart upload
    recordings.put_bytes("live/church/session/copy.mp4", movie)
    recordings.put_bytes("live/church/session/seg0001.ts", b"a segment, not kept")

    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        subprocess.run(["age-keygen", "-o", str(root / "key.txt")], check=True, capture_output=True)
        public = next(line.split(": ", 1)[1].strip() for line in (root / "key.txt").read_text().splitlines()
                      if line.startswith("# public key:"))

        one, two = b"a proposal" * 1000, b"a proposal, edited" * 1000
        for stamp, body in (("2026-11-29", one), ("2026-11-30", two)):
            (root / stamp).mkdir()
            dump, storage = night(root / stamp, {("proposals", "family/offer.pdf"): body,
                                                 ("site_images", "hero.png"): b"\x89PNG made up"})
            out = bo.run(dest, dump=dump, storage_dir=storage, recipient=public, stamp=stamp,
                         recordings=recordings, workdir=tmp)
            for line in bo.words(out):
                print(line)
        assert out["uploaded"] == 1, "the second night uploads only the file that changed"
        assert out["recordings"] == 1 and out["nightly_kept"] == 2 and out["monthly_kept"] == 1

        # Nothing stored can be read without the key; the plain lists hold hashes only.
        for k in dest.keys(""):
            body = dest.get_bytes(k)
            if k.endswith(".keys"):
                assert b"offer.pdf" not in body and b"proposals" not in body, k
            else:
                assert body.startswith(AGE_HEADER), f"{k} is not encrypted"
                assert b"a proposal" not in body and b"made_up" not in body, k

        # The ladder, by count: keep 1 nightly and the older night's own file goes.
        before = len(dest.keys(bo.FILES))
        pruned = bo.prune(dest, keep_daily=1, keep_monthly=12)
        assert dest.keys(bo.DB_DAILY) == ["db/daily/2026-11-30.sql.gz.age"], dest.keys(bo.DB_DAILY)
        # The monthly rung (made on the 29th) still lists the first version, so it stays.
        assert pruned["files_removed"] == 0 and len(dest.keys(bo.FILES)) == before
        # What the ladder removed is hidden, not destroyed, and is not "tampering".
        old = client.list_object_versions(Bucket="selftest-backups", Prefix="db/daily/2026-11-29")
        assert old.get("Versions") and old.get("DeleteMarkers"), "the old night should be hidden, with its version kept"
        assert bo.tampered(dest, keep_daily=1) == 0

        # Bring the newest night back with the private key, and compare bytes.
        back = root / "restored"
        got = bo.fetch_night(dest, "latest", str(back), str(root / "key.txt"))
        assert got["mismatched"] == 0 and got["files"] == 3 and got["unchecked"] == 0, got
        assert (back / "storage" / "proposals" / "family" / "offer.pdf").read_bytes() == two
        assert (back / "recordings" / "live" / "church" / "session" / "copy.mp4").read_bytes() == movie
        assert (back / "db.sql").read_bytes() == b"CREATE TABLE made_up (id int);\n" * 2000
        # ...and the month's, which is the first night: the file as it was then.
        month = root / "month"
        bo.fetch_night(dest, "2026-11", str(month), str(root / "key.txt"))
        assert (month / "storage" / "proposals" / "family" / "offer.pdf").read_bytes() == one

        # Someone with the job's key hides a kept night (a delete by name is
        # all that key can do). The job notices, and the copy is still there.
        dest.delete(["db/monthly/2026-11.sql.gz.age"])
        assert dest.keys(bo.DB_MONTHLY) == [] and bo.tampered(dest, keep_daily=1) == 1
        still = client.list_object_versions(Bucket="selftest-backups", Prefix="db/monthly/2026-11")
        assert still.get("Versions"), "a hidden night must still have its version"
        (root / "n3").mkdir()
        dump, storage = night(root / "n3", {("proposals", "family/offer.pdf"): two})
        try:
            bo.run(dest, dump=dump, storage_dir=storage, recipient=public, stamp="2026-12-01",
                   recordings=recordings, workdir=tmp)
        except RuntimeError as e:
            assert "hidden by something other than this job" in str(e)
        else:
            raise AssertionError("a hidden kept night did not stop the job")
        assert "db/daily/2026-12-01.sql.gz.age" in dest.keys(bo.DB_DAILY), "tonight's copy is stored first"

    print("\nself-test passed: stored encrypted, kept by count, hidden not destroyed, tampering noticed,")
    print("and a night brought back byte for byte")
    return 0


if __name__ == "__main__":
    sys.exit(main())
