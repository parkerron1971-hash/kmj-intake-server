---
title: Railway builds survive Ubuntu's archive being down (Chromium's apt step falls back to an official mirror)
date: 2026-11-30
agent: Claude Code (Claude Opus 5.5)
asked: "KAI: production is still on #2168; two builds failed at archive.ubuntu.com. Check the failed build log; if it's repeatable, make the build not depend on archive.ubuntu.com reachability, only where it's needed, keeping W12's railway.toml and nixpacks setup otherwise. A small PR, fast-tracked."
status: in progress
prs: [kmj-intake-server#PENDING]
migrations: []
left_undone: ["the setup phase's aptPkgs (ffmpeg) is nixpacks' own apt step and is cached today; if that layer is ever rebuilt while the archive is down it would fail the same way (nixpacks gives no hook before it)", "after merge: watch /health for the new commit (it carries #2169 and #2167 too)"]
decisions: ["the cause was Ubuntu's archive, not Railway: archive.ubuntu.com and security.ubuntu.com failed from the build (IPv6 'Network is unreachable' AND IPv4 'Connection failed', 185.125.190.x / 91.189.91.x) and from this machine too, while azure.archive.ubuntu.com, kernel.org and Princeton mirrors answered; so forcing IPv4 would not have helped and a Redeploy would hit the same wall", "fix only the playwright phase (the one that failed twice): if the archive doesn't answer within a hard 15 s, rewrite archive/security to http://azure.archive.ubuntu.com/ubuntu (official mirror, security pocket included) in sources.list and sources.list.d before `playwright install --with-deps chromium`; if the install still fails, switch and try once more; when the archive is up nothing changes", "a hard `timeout 15`: urllib's own timeout is per address and archive.ubuntu.com has many, so the bare probe took over two minutes to fail here", "railway.toml untouched; nixpacks.toml otherwise unchanged (W12's layer setup kept)"]
related: [2026-11-28-railway-faster-deploys.md]
---
`nixpacks.toml` `[phases.playwright]` now runs two commands (probe and
switch, then the install with one retry on the mirror). Tested:
`__tests__/test_railway_build_config.py` (5 passed) pins both commands and
runs the real sed with bash over a noble deb822 file and an old
sources.list (archive and security rewritten, a PPA left alone). The probe
was rehearsed here while the archive was down: "unreachable" in 15 s.
Proven only by the next Railway build.
