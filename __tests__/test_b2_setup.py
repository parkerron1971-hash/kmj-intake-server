"""scripts/b2_setup.py: the bucket is set up so a leaked key cannot wipe it.

Backblaze is faked. What the script is held to:
  * the job's key can list, read and write, and can NOT delete a version,
    make keys or change the bucket;
  * the bucket keeps a hidden or replaced file for 90 days;
  * a public bucket is refused before anything is changed;
  * the new key goes to GitHub on stdin, never as an argument, never printed.
"""
from __future__ import annotations

import pathlib
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import scripts.b2_setup as b2  # noqa: E402


class Backblaze:
    def __init__(self, bucket_type="allPrivate", buckets=True, extra_caps=()):
        self.calls = []
        self.bucket_type, self.buckets, self.extra_caps = bucket_type, buckets, list(extra_caps)

    def __call__(self, url, body, headers):
        self.calls.append((url.rsplit("/", 1)[-1], body, headers))
        name = url.rsplit("/", 1)[-1]
        if name == "b2_authorize_account":
            assert headers["Authorization"].startswith("Basic ")
            return {"apiUrl": "https://api005.example", "authorizationToken": "tok", "accountId": "acct",
                    "s3ApiUrl": "https://s3.us-east-005.backblazeb2.com"}
        assert headers["Authorization"] == "tok"
        if name == "b2_list_buckets":
            return {"buckets": [{"bucketId": "b1", "bucketName": body["bucketName"],
                                 "bucketType": self.bucket_type}] if self.buckets else []}
        if name == "b2_update_bucket":
            return {}
        if name == "b2_create_bucket":
            return {"bucketId": "b-new", "bucketName": body["bucketName"], "bucketType": body["bucketType"]}
        if name == "b2_create_key":
            return {"applicationKeyId": "005job", "applicationKey": "K005secret",
                    "capabilities": body["capabilities"] + self.extra_caps}
        raise AssertionError(name)

    def body(self, name):
        return next(b for n, b, _ in self.calls if n == name)


def test_the_job_key_cannot_erase_and_the_bucket_keeps_hidden_files():
    bb = Backblaze()
    values = b2.setup("solutionist-backups-x", "master-id", "master-key", call=bb)
    key = bb.body("b2_create_key")
    assert key["capabilities"] == ["listBuckets", "listFiles", "readFiles", "writeFiles"]
    for never in ("deleteFiles", "writeKeys", "deleteKeys", "writeBuckets", "deleteBuckets",
                  "bypassGovernance", "writeBucketRetentions"):
        assert never not in key["capabilities"]
    assert key["bucketId"] == "b1"                       # this one bucket only
    (rule,) = bb.body("b2_update_bucket")["lifecycleRules"]
    assert rule == {"fileNamePrefix": "", "daysFromHidingToDeleting": 90, "daysFromUploadingToHiding": None}
    assert values == {"BACKUP_S3_BUCKET": "solutionist-backups-x", "BACKUP_S3_ACCESS_KEY_ID": "005job",
                      "BACKUP_S3_SECRET_ACCESS_KEY": "K005secret",
                      "BACKUP_S3_ENDPOINT": "https://s3.us-east-005.backblazeb2.com",
                      "BACKUP_S3_REGION": "us-east-005"}


def test_a_public_bucket_is_refused_before_anything_changes():
    bb = Backblaze(bucket_type="allPublic")
    with pytest.raises(RuntimeError, match="PUBLIC"):
        b2.setup("b", "i", "k", call=bb)
    assert [n for n, _, _ in bb.calls] == ["b2_authorize_account", "b2_list_buckets"]


def test_a_bucket_that_is_not_there_stops_it():
    bb = Backblaze(buckets=False)
    with pytest.raises(RuntimeError, match="no bucket named"):
        b2.setup("b", "i", "k", call=bb)
    assert "b2_create_key" not in [n for n, _, _ in bb.calls]


def test_a_key_that_came_back_with_more_rights_is_not_used():
    with pytest.raises(RuntimeError, match="more rights"):
        b2.setup("b", "i", "k", call=Backblaze(extra_caps=["deleteFiles"]))


def test_the_new_key_reaches_github_on_stdin_only():
    seen = []

    def run(cmd, input=None, text=None, capture_output=None):
        seen.append((cmd, input))
        return SimpleNamespace(returncode=0)

    values = {"BACKUP_S3_BUCKET": "b", "BACKUP_S3_SECRET_ACCESS_KEY": "K005secret"}
    b2.set_github_secrets(values, repo="o/r", run=run)
    assert [c[3] for c, _ in seen] == list(values)
    for cmd, given in seen:
        assert cmd[:3] == ["gh", "secret", "set"] and "--body" not in cmd
        assert "K005secret" not in " ".join(cmd)
    assert seen[1][1] == "K005secret"


def test_a_refused_secret_stops_it():
    with pytest.raises(RuntimeError, match="could not set"):
        b2.set_github_secrets({"A": "b"}, run=lambda *a, **k: SimpleNamespace(returncode=1))


def test_by_default_nothing_secret_is_printed(monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda *_: "master-id")
    monkeypatch.setattr(b2.getpass, "getpass", lambda *_: "master-key")
    monkeypatch.setattr(b2, "setup", lambda *a, **k: {"BACKUP_S3_SECRET_ACCESS_KEY": "K005secret"})
    sent = []
    monkeypatch.setattr(b2, "set_github_secrets", lambda values, repo: sent.append(values))
    assert b2.main(["bucket"]) == 0
    out = capsys.readouterr().out
    assert "K005secret" not in out and "master-key" not in out and sent
    assert b2.main(["bucket", "--print"]) == 0
    assert "K005secret" in capsys.readouterr().out


def test_create_makes_it_private_encrypted_and_keeping_hidden_files():
    bb = Backblaze(buckets=False)
    b2.setup("solutionist-backups-x", "i", "k", call=bb, create=True)
    made = bb.body("b2_create_bucket")
    assert made["bucketType"] == "allPrivate"
    assert made["defaultServerSideEncryption"] == {"mode": "SSE-B2", "algorithm": "AES256"}
    assert made["lifecycleRules"][0]["daysFromHidingToDeleting"] == 90
    assert bb.body("b2_create_key")["bucketId"] == "b-new"
    # Without --create a missing bucket is not made.
    with pytest.raises(RuntimeError, match="--create"):
        b2.setup("b", "i", "k", call=Backblaze(buckets=False))


def test_the_master_key_is_read_out_of_what_the_copy_button_gives():
    labelled = "keyID: 0123456789ab\napplicationKey: " + "a1" * 20 + "\n"
    assert b2.master_from(labelled) == {"id": "0123456789ab", "key": "a1" * 20}
    newer = "Master Application Key\nkeyID:\n0050123456789ab0000000001\napplicationKey:\nK005" + "Zz9+/_-a" * 4
    assert b2.master_from(newer) == {"id": "0050123456789ab0000000001", "key": "K005" + "Zz9+/_-a" * 4}
    bare = "0123456789ab " + "f0" * 20
    assert b2.master_from(bare) == {"id": "0123456789ab", "key": "f0" * 20}
    assert b2.master_from("meeting notes, nothing like a key") is None
    assert b2.master_from("") is None


def test_from_clipboard_empties_it_and_prints_nothing_of_it(monkeypatch, capsys):
    secret = "f0" * 20
    cleared = []
    monkeypatch.setattr(b2, "read_clipboard", lambda: f"keyID: 0123456789ab\napplicationKey: {secret}")
    monkeypatch.setattr(b2, "clear_clipboard", lambda: cleared.append(True))
    got = {}

    def setup(bucket, master_id, master_key, create=False):
        got.update(bucket=bucket, id=master_id, key=master_key, create=create)
        return {"BACKUP_S3_BUCKET": bucket}

    monkeypatch.setattr(b2, "setup", setup)
    monkeypatch.setattr(b2, "set_github_secrets", lambda values, repo: None)
    assert b2.main(["bucket-x", "--create", "--from-clipboard"]) == 0
    assert got == {"bucket": "bucket-x", "id": "0123456789ab", "key": secret, "create": True} and cleared
    assert secret not in capsys.readouterr().out
    # A clipboard with no key in it stops, saying only how long it was.
    monkeypatch.setattr(b2, "read_clipboard", lambda: "hello")
    with pytest.raises(RuntimeError, match="5 characters"):
        b2.main(["bucket-x", "--from-clipboard"])
