"""The second place: what a night stores, and what the ladder may remove.

The bucket is a dict and encryption is a marker, so these run anywhere.
What they hold the script to:

  * nothing is uploaded without the encryption key
  * a file is uploaded once, however many nights list it
  * the newest 30 nightly and 12 monthly stay, by COUNT: a job that
    stopped running removes nothing
  * a file leaves only when no kept night lists it, and never when a kept
    night's list could not be read
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import scripts.backup_offsite as bo  # noqa: E402


class FakeStore:
    def __init__(self, objects=None):
        self.objects = dict(objects or {})
        self.bucket = "fake"
        self.unreadable = set()
        self.puts = []

    def keys(self, prefix):
        return sorted(k for k in self.objects if k.startswith(prefix))

    def put_file(self, key, path):
        with open(path, "rb") as fh:
            self.objects[key] = fh.read()
        self.puts.append(key)

    def put_bytes(self, key, data):
        self.objects[key] = data
        self.puts.append(key)

    def get_bytes(self, key):
        if key in self.unreadable:
            raise OSError("no")
        return self.objects[key]

    def get_file(self, key, path):
        with open(path, "wb") as fh:
            fh.write(self.objects[key])

    def copy(self, src, dest):
        self.objects[dest] = self.objects[src]

    def delete(self, keys):
        for k in keys:
            self.objects.pop(k, None)


class FakeRecordings(FakeStore):
    """A source bucket: list_recordings talks to .client."""

    @property
    def client(self):
        return self

    def list_objects_v2(self, **kw):
        return {"Contents": [{"Key": k, "ETag": '"e-%s"' % hashlib.md5(v).hexdigest(), "Size": len(v)}
                             for k, v in sorted(self.objects.items())]}


def fake_encrypt(src, dest, recipient):
    with open(src, "rb") as a, open(dest, "wb") as b:
        b.write(b"AGE:" + a.read())


def _night(tmp_path, files):
    """A backup directory as the nightly job leaves it."""
    storage = tmp_path / "storage"
    objects = []
    for bucket, path, body in files:
        p = storage / bucket / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
        objects.append({"bucket": bucket, "path": path, "bytes": len(body),
                        "sha256": hashlib.sha256(body).hexdigest()})
    storage.mkdir(parents=True, exist_ok=True)
    (storage / "manifest.json").write_text(json.dumps({"buckets": [{"name": "proposals"}], "objects": objects}))
    dump = tmp_path / "db.sql"
    dump.write_bytes(b"CREATE TABLE t ();\n")
    return str(dump), str(storage)


def _run(dest, tmp_path, files, stamp, recordings=None, recipient="age1test"):
    dump, storage = _night(tmp_path, files)
    return bo.run(dest, dump=dump, storage_dir=storage, recipient=recipient, stamp=stamp,
                  recordings=recordings, encrypt=fake_encrypt, workdir=str(tmp_path))


def test_nothing_leaves_without_the_key(tmp_path):
    dest = FakeStore()
    with pytest.raises(RuntimeError, match="BACKUP_AGE_PUBLIC_KEY"):
        _run(dest, tmp_path, [("proposals", "a/one.pdf", b"one")], "2026-11-30", recipient="")
    assert dest.objects == {}


def test_a_night_stores_the_database_the_files_and_what_was_where(tmp_path):
    dest = FakeStore()
    out = _run(dest, tmp_path, [("proposals", "a/one.pdf", b"one"), ("site_images", "b.png", b"two")],
               "2026-11-30")
    assert "db/daily/2026-11-30.sql.gz.age" in dest.objects
    assert "db/monthly/2026-11.sql.gz.age" in dest.objects and out["monthly"]
    assert len(dest.keys("files/")) == 2 and out["uploaded"] == 2
    # Everything stored is encrypted; only the .keys lists are plain.
    for key, body in dest.objects.items():
        assert key.endswith(".keys") or body.startswith(b"AGE:"), key
    manifest = json.loads(dest.objects["manifests/daily/2026-11-30.json.age"][4:])
    assert {f["path"] for f in manifest["files"]} == {"a/one.pdf", "b.png"}
    assert manifest["database"] == "db/daily/2026-11-30.sql.gz.age"
    listed = dest.objects["manifests/daily/2026-11-30.keys"].decode().split("\n")
    assert sorted(listed) == dest.keys("files/")
    # The plain list holds hashes only: no bucket, no path.
    assert "proposals" not in "".join(listed) and "one.pdf" not in "".join(listed)


def test_a_file_is_uploaded_once(tmp_path):
    dest = FakeStore()
    files = [("proposals", "a/one.pdf", b"one")]
    _run(dest, tmp_path / "n1", files, "2026-11-29")
    dest.puts.clear()
    out = _run(dest, tmp_path / "n2", files + [("proposals", "a/two.pdf", b"two")], "2026-11-30")
    assert out["uploaded"] == 1
    assert len([k for k in dest.puts if k.startswith("files/")]) == 1
    # The second night of a month does not replace the monthly rung.
    assert not out["monthly"]


def test_recordings_only_the_lasting_copy_and_not_again(tmp_path):
    src = FakeRecordings({"live/church/s1/copy.mp4": b"movie", "live/church/s1/seg0001.ts": b"segment"})
    dest = FakeStore()
    out = _run(dest, tmp_path / "n1", [], "2026-11-29", recordings=src)
    assert out["recordings"] == 1 and out["uploaded"] == 1 and out["recordings_checked"]
    out = _run(dest, tmp_path / "n2", [], "2026-11-30", recordings=src)
    assert out["uploaded"] == 0
    # A recording replaced under the same name is a new file here.
    src.objects["live/church/s1/copy.mp4"] = b"movie, again"
    out = _run(dest, tmp_path / "n3", [], "2026-12-01", recordings=src)
    assert out["uploaded"] == 1 and len(dest.keys("files/")) == 2


def test_without_the_stream_settings_it_says_recordings_were_not_copied(tmp_path):
    out = _run(FakeStore(), tmp_path, [("proposals", "a.pdf", b"a")], "2026-11-30")
    assert not out["recordings_checked"]
    assert any("NOT COPIED" in line for line in bo.words(out))


def _seed(dest, days, months=()):
    for d in days:
        dest.objects[f"db/daily/{d}.sql.gz.age"] = b"AGE:db"
        dest.objects[f"manifests/daily/{d}.json.age"] = b"AGE:{}"
        dest.objects[f"manifests/daily/{d}.keys"] = f"files/s-{d}.age".encode()
        dest.objects[f"files/s-{d}.age"] = b"AGE:f"
    for m in months:
        dest.objects[f"db/monthly/{m}.sql.gz.age"] = b"AGE:db"
        dest.objects[f"manifests/monthly/{m}.json.age"] = b"AGE:{}"
        dest.objects[f"manifests/monthly/{m}.keys"] = f"files/s-m{m}.age".encode()
        dest.objects[f"files/s-m{m}.age"] = b"AGE:f"


def test_the_ladder_keeps_the_newest_thirty_and_twelve():
    dest = FakeStore()
    days = [f"2026-10-{d:02d}" for d in range(1, 32)] + [f"2026-11-{d:02d}" for d in range(1, 5)]   # 35
    months = [f"2025-{m:02d}" for m in range(1, 13)] + ["2026-01", "2026-02"]                        # 14
    _seed(dest, days, months)
    got = bo.prune(dest)
    kept_days = sorted(bo._stamp(k, bo.DB_DAILY) for k in dest.keys(bo.DB_DAILY))
    assert kept_days == days[-30:]
    assert sorted(bo._stamp(k, bo.DB_MONTHLY) for k in dest.keys(bo.DB_MONTHLY)) == months[-12:]
    # The files only the removed nights listed are gone; the rest stay.
    assert "files/s-2026-10-01.age" not in dest.objects
    assert "files/s-2026-10-06.age" in dest.objects
    assert "files/s-m2025-01.age" not in dest.objects and "files/s-m2026-02.age" in dest.objects
    assert got["files_removed"] == 7 and got["files_pruned"]


def test_a_job_that_stopped_removes_nothing():
    """By count, not by age: 30 nights from last spring are still 30 nights."""
    dest = FakeStore()
    _seed(dest, [f"2026-03-{d:02d}" for d in range(1, 31)], ["2026-03"])
    before = dict(dest.objects)
    bo.prune(dest)
    assert dest.objects == before


def test_a_file_a_monthly_night_lists_outlives_its_nightly():
    dest = FakeStore()
    _seed(dest, [f"2026-10-{d:02d}" for d in range(1, 32)], ["2026-10"])
    dest.objects["manifests/monthly/2026-10.keys"] = b"files/s-2026-10-01.age"
    bo.prune(dest)
    assert "db/daily/2026-10-01.sql.gz.age" not in dest.objects
    assert "files/s-2026-10-01.age" in dest.objects


def test_no_file_is_removed_when_a_kept_list_cannot_be_read():
    dest = FakeStore()
    _seed(dest, [f"2026-10-{d:02d}" for d in range(1, 32)])
    dest.unreadable.add("manifests/daily/2026-10-31.keys")
    got = bo.prune(dest)
    assert got["unreadable"] == 1 and got["files_removed"] == 0 and not got["files_pruned"]
    assert "files/s-2026-10-01.age" in dest.objects       # its night is gone, the file waits


def test_the_newest_database_is_the_one_fetched(tmp_path):
    dest = FakeStore()
    _seed(dest, ["2026-11-28", "2026-11-30", "2026-11-29"])
    assert bo.latest_db_key(dest) == "db/daily/2026-11-30.sql.gz.age"
    assert bo.latest_db_key(FakeStore()) is None


def test_the_log_never_names_a_file(tmp_path, capsys):
    out = _run(FakeStore(), tmp_path, [("proposals", "smith-family/offer.pdf", b"x")], "2026-11-30")
    text = "\n".join(bo.words(out))
    assert "smith" not in text and "offer.pdf" not in text and "proposals" not in text


def fake_decrypt(src, dest, identity):
    with open(src, "rb") as a, open(dest, "wb") as b:
        body = a.read()
        assert body.startswith(b"AGE:") and identity == "key.txt"
        b.write(body[4:])


def test_a_whole_night_comes_back_to_a_folder(tmp_path):
    src = FakeRecordings({"live/church/s1/copy.mp4": b"movie"})
    dest = FakeStore()
    _run(dest, tmp_path / "n1", [("proposals", "a/one.pdf", b"one")], "2026-11-29", recordings=src)
    _run(dest, tmp_path / "n2", [("proposals", "a/one.pdf", b"one, edited")], "2026-11-30", recordings=src)
    out = tmp_path / "restored"
    got = bo.fetch_night(dest, "latest", str(out), "key.txt", decrypt=fake_decrypt)
    assert got == {"stamp": "2026-11-30", "files": 2, "bytes": len(b"one, edited") + len(b"movie"),
                   "mismatched": 0}
    assert (out / "db.sql").read_bytes() == b"CREATE TABLE t ();\n"
    assert (out / "storage" / "proposals" / "a" / "one.pdf").read_bytes() == b"one, edited"
    assert (out / "recordings" / "live" / "church" / "s1" / "copy.mp4").read_bytes() == b"movie"
    # The night before is still whole: the file as it was then.
    old = tmp_path / "older"
    bo.fetch_night(dest, "2026-11-29", str(old), "key.txt", decrypt=fake_decrypt)
    assert (old / "storage" / "proposals" / "a" / "one.pdf").read_bytes() == b"one"
    # ...and so is the month's.
    month = tmp_path / "month"
    assert bo.fetch_night(dest, "2026-11", str(month), "key.txt", decrypt=fake_decrypt)["stamp"] == "2026-11"


def test_a_damaged_file_is_counted_not_trusted(tmp_path):
    dest = FakeStore()
    _run(dest, tmp_path / "n", [("proposals", "a.pdf", b"good")], "2026-11-30")
    (key,) = dest.keys("files/")
    dest.objects[key] = b"AGE:rotted"
    got = bo.fetch_night(dest, "latest", str(tmp_path / "out"), "key.txt", decrypt=fake_decrypt)
    assert got["mismatched"] == 1


def test_a_manifest_cannot_write_outside_the_folder(tmp_path):
    with pytest.raises(RuntimeError, match="outside"):
        bo._inside(str(tmp_path / "out"), "storage", "bucket", "../../../etc/passwd")
