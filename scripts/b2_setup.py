#!/usr/bin/env python3
"""b2_setup.py: set the Backblaze bucket up so a leaked key cannot wipe the copies.

Run ONCE:

    python scripts/b2_setup.py --create <bucket name>

It asks for the account's MASTER application key (typed at a hidden
prompt, used for these calls, kept nowhere) and does three things that
Backblaze's website cannot do, or that are easy to get wrong there:

  1. makes the bucket (--create): PRIVATE, encrypted at rest. For a bucket
     that already exists it checks it is private, and stops if it is not;
  2. sets the bucket to KEEP A HIDDEN OR REPLACED FILE FOR 90 DAYS before
     it is really gone. The nightly job only ever hides a file (a delete
     by name); nothing it does destroys one;
  3. makes the nightly job's own key with four rights and no more:
     list, read and write files in that one bucket. NOT deleteFiles (so it
     cannot erase a version), not keys, not bucket settings. The website
     only offers "Read and Write", which includes delete.

Then it puts the job's five settings straight into the GitHub repo's
secrets with `gh secret set`, so the new key is never shown on screen,
pasted, or left in a terminal's history. `--print` shows them instead,
for adding by hand.

`--from-clipboard` takes the master key from the clipboard instead of the
prompts (press "Copy to Clipboard" on Backblaze's page first), and empties
the clipboard afterwards. Nothing read from it is printed.

What that buys: if the job's key ever leaks (GitHub compromised, a
workflow tampered with), whoever has it can hide every copy and upload
junk, and cannot destroy anything for 90 days. The nightly job notices
hidden nights and fails loudly (backup_offsite.tampered), and the owner
is told (backup_watch). The master key is the one thing that can erase
the bucket: keep it out of GitHub and Railway.

Safe to run again: it sets the same rule and makes a fresh job key (delete
the old one on Backblaze's Application Keys page).
"""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Optional

AUTHORIZE = "https://api.backblazeb2.com/b2api/v2/b2_authorize_account"
KEEP_HIDDEN_DAYS = 90
JOB_KEY_NAME = "solutionist-backup-job"
# Everything the nightly job does, and nothing that destroys: a delete by
# name needs writeFiles (it hides); erasing a version needs deleteFiles.
JOB_CAPABILITIES = ["listBuckets", "listFiles", "readFiles", "writeFiles"]
REPO = "parkerron1971-hash/kmj-intake-server"

Call = Callable[[str, Optional[Dict[str, Any]], Dict[str, str]], Dict[str, Any]]


def http(url: str, body: Optional[Dict[str, Any]], headers: Dict[str, str]) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode("utf-8"),
                                 headers=headers, method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            said = json.loads(e.read().decode("utf-8")).get("message") or ""
        except ValueError:
            said = ""
        raise RuntimeError(f"Backblaze refused ({e.code}): {said[:200]}") from None


def setup(bucket_name: str, master_id: str, master_key: str, call: Call = http,
          create: bool = False) -> Dict[str, str]:
    """The three steps. Returns the job's five settings."""
    basic = base64.b64encode(f"{master_id}:{master_key}".encode("utf-8")).decode("ascii")
    auth = call(AUTHORIZE, None, {"Authorization": f"Basic {basic}"})
    api, token, account = auth["apiUrl"], auth["authorizationToken"], auth["accountId"]
    head = {"Authorization": token, "Content-Type": "application/json"}

    found = call(f"{api}/b2api/v2/b2_list_buckets", {"accountId": account, "bucketName": bucket_name}, head)
    buckets = found.get("buckets") or []
    rules = [{"fileNamePrefix": "", "daysFromHidingToDeleting": KEEP_HIDDEN_DAYS,
              "daysFromUploadingToHiding": None}]
    if not buckets and create:
        buckets = [call(f"{api}/b2api/v2/b2_create_bucket", {
            "accountId": account, "bucketName": bucket_name, "bucketType": "allPrivate",
            "defaultServerSideEncryption": {"mode": "SSE-B2", "algorithm": "AES256"},
            "lifecycleRules": rules}, head)]
    if not buckets:
        raise RuntimeError(f"no bucket named {bucket_name!r} in this account. Add --create to make it.")
    bucket = buckets[0]
    if bucket.get("bucketType") != "allPrivate":
        raise RuntimeError("that bucket is PUBLIC. Make it Private in Backblaze, then run this again.")

    call(f"{api}/b2api/v2/b2_update_bucket", {
        "accountId": account, "bucketId": bucket["bucketId"],
        "lifecycleRules": rules}, head)

    key = call(f"{api}/b2api/v2/b2_create_key", {
        "accountId": account, "capabilities": JOB_CAPABILITIES, "keyName": JOB_KEY_NAME,
        "bucketId": bucket["bucketId"]}, head)
    got = set(key.get("capabilities") or [])
    if got - set(JOB_CAPABILITIES):
        raise RuntimeError("Backblaze returned a key with more rights than asked for. Delete it and stop.")

    endpoint = auth.get("s3ApiUrl") or ""
    host = endpoint.split("//", 1)[-1]
    region = host.split(".")[1] if host.count(".") >= 2 else ""
    return {"BACKUP_S3_BUCKET": bucket_name, "BACKUP_S3_ACCESS_KEY_ID": key["applicationKeyId"],
            "BACKUP_S3_SECRET_ACCESS_KEY": key["applicationKey"], "BACKUP_S3_ENDPOINT": endpoint,
            "BACKUP_S3_REGION": region}


def set_github_secrets(values: Dict[str, str], repo: str = REPO,
                       run: Callable[..., Any] = subprocess.run) -> None:
    """Each value goes to `gh secret set` on stdin: never an argument, never printed."""
    for name, value in values.items():
        done = run(["gh", "secret", "set", name, "--repo", repo], input=value, text=True,
                   capture_output=True)
        if done.returncode != 0:
            raise RuntimeError(f"could not set the GitHub secret {name}. Is `gh` signed in?")


def read_clipboard(run: Callable[..., Any] = subprocess.run) -> str:
    got = run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], capture_output=True, text=True)
    return got.stdout or ""


def clear_clipboard(run: Callable[..., Any] = subprocess.run) -> None:
    run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ' '"], capture_output=True, text=True)


def master_from(text: str) -> Optional[Dict[str, str]]:
    """The master keyID and applicationKey out of what Backblaze's "Copy to
    Clipboard" gives: labelled lines, or failing that the two tokens that
    have a key's shape. None when they are not there. Never printed."""
    key_id = re.search(r"key\s*ID\W+([0-9A-Za-z]{12,25})\b", text, re.I)
    key = re.search(r"application\s*Key\W+([0-9A-Za-z+/_-]{25,})", text, re.I)
    if not key:
        key = re.search(r"(?<![0-9A-Za-z+/_-])(K[0-9]{3}[0-9A-Za-z+/_-]{25,}|[0-9a-f]{40})(?![0-9A-Za-z+/_-])", text)
    if not key_id:
        rest = text.replace(key.group(1), " ") if key else text
        key_id = re.search(r"(?<![0-9A-Za-z])([0-9a-f]{12}|00[0-9a-f]{23})(?![0-9A-Za-z])", rest)
    if not (key_id and key):
        return None
    return {"id": key_id.group(1), "key": key.group(1)}


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description="Set the Backblaze backup bucket up safely (run once).")
    ap.add_argument("bucket", help="the bucket's name, as created in Backblaze")
    ap.add_argument("--print", action="store_true", dest="show",
                    help="show the five settings instead of putting them in GitHub")
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--create", action="store_true", help="make the bucket if it is not there")
    ap.add_argument("--from-clipboard", action="store_true",
                    help="take the master key from the clipboard, then empty it")
    args = ap.parse_args(argv)

    if args.from_clipboard:
        text = read_clipboard()
        clear_clipboard()
        master = master_from(text)
        if not master:
            raise RuntimeError(f"the clipboard does not hold a Backblaze master key ({len(text)} characters there)")
        master_id, master_key = master["id"], master["key"]
    else:
        print("The MASTER application key (Backblaze, Application Keys, top of the page).")
        print("It is used for this run only and kept nowhere.")
        master_id = input("  keyID: ").strip()
        master_key = getpass.getpass("  applicationKey (hidden as you type or paste): ").strip()
    values = setup(args.bucket, master_id, master_key, create=args.create)

    print(f"\nBucket {args.bucket}: private, and a hidden or replaced file is kept {KEEP_HIDDEN_DAYS} days.")
    print(f"Job key made: {', '.join(JOB_CAPABILITIES)} in this bucket only. It cannot erase a file.")
    if args.show:
        print("\nAdd these as GitHub secrets (the secret is shown once, here):")
        for name, value in values.items():
            print(f"  {name} = {value}")
    else:
        set_github_secrets(values, args.repo)
        print(f"\nThe five BACKUP_S3_* secrets are set on {args.repo}. Nothing was shown.")
        print("Next: GitHub, Actions, Backup, Run workflow.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as exc:
        print(f"\nSTOPPED: {exc}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
