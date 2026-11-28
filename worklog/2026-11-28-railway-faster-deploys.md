---
title: Railway deploys reuse the pip and Chromium layers, and both services get a healthcheck
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI for Kevin ("Kevin says yes"): do the Railway side of the faster built-to-live proposals; change Railway settings only if Kevin says so directly'
status: shipped
prs: ["kmj-intake-server#2128", "kmj-intake-server (this log update)"]
migrations: []
left_undone:
  - "Railway dashboard settings for Kevin (not changed by me): turn on Wait for CI on kmj-intake-server and kmj-intake-worker (Settings > Source)."
  - "The warm-cache numbers come from the deploy of this log update (the first after #2128); they are in its PR and the session's report, not here."
decisions:
  - "#2128 merged 19:27:03 (49d1060d). Its own deploy was the cold one (the cache was written under the old layout): pip 40-41 s and Chromium 16-18 s ran once more. Server: build 19:27:18-19:28:48, container 19:29:05, healthcheck passed 19:29:16 = 2 min 13 s merge to serving. Worker: healthcheck passed 19:29:07 = 2 min 04 s. The new layout is in the log: step 6 copies only requirements.txt, the Chromium step copies nothing, and 'Healthcheck succeeded' on both, 11 s after the container started."
  - "Measured before (merge 31eb92ab at 18:55:53): server 1 min 53 s merge to serving, worker 2 min 03 s. Per build: source upload ~14 s, pip install 33 s, Playwright + Chromium 17-24 s, image export + push 24-28 s, container start 9-19 s, app ready 8-9 s."
  - "nixpacks copied the whole repo before the install phase, so every code change re-ran pip and Chromium. nixpacks.toml now sets onlyIncludeFiles = [requirements.txt] on install and [] on the Chromium phase (checked against nixpacks v1.41.0's source: those phases then COPY only those files, and the user's setting replaces the provider's default while keeping its pip command). The code arrives in the final COPY . /app as before."
  - "Healthcheck /health with a 120 s timeout in railway.toml, which both services read. Not /health/ready: it asks Supabase, and a database blip mid-deploy would fail the deploy. Before there was none, so traffic could reach a container ~9 s before the app was up."
  - "No watch paths: both services run the same image, so neither can skip a code change, and deploy-check.yml expects every main push to go live (a skipped docs-only deploy would raise its alarm after 25 min). The clipper service already has its own (/clipper_worker/**)."
  - "No .dockerignore trim: the final layer is ~135 MB, mostly static/ that the app serves; folders like worklog/ are read at runtime. A few seconds at most, not worth the risk."
  - "__tests__/test_railway_build_config.py pins the layers, that requirements.txt needs no other repo file, the healthcheck, and that /health answers under every PROCESS_ROLE without the database."
related: [2026-11-28-faster-ci.md]
---
Deploys spent ~55 s of every build reinstalling Python packages and
Chromium that hadn't changed. Those layers now come from Railway's build
cache unless requirements.txt changes. Both services also wait for /health
before taking traffic.
