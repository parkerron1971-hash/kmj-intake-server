---
title: On a service day, Chief's This Sunday read is today's service, with the next one named
date: 2026-12-06
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s thirteenth test call: fix C, on the day of a service the hub''s no-day this_sunday read is today''s service, plus one line naming the next one. Read only. Small PRs, proof each, don''t merge.'
status: PR open, not merged (KAI merges)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "A day with more than one service, after the first has passed three hours, still reads the coming one (as before): the read can't tell which of the day's services was meant."
decisions:
  - "Only the read changes. _service, which open_sunday_live_changes also uses, still takes the coming service; a test holds it."
  - "No new switch: a fix to the read's default, under the verb's own CHIEF_SUNDAY_HUB."
  - "The header says \"today\" and the last line names the next service as not read, so neither Chief nor the person can take one for the other."
related: [2026-12-06-call-check-keeps-what-a-lookup-showed.md]
---
On Kevin's thirteenth test call (Sunday 2026-12-06, 5:17 PM) he asked "Tell me everything that's going on this
Sunday." The This Sunday read, given no day, took the coming service counted from three hours ago. The
morning's service had passed, so it read next Sunday's (Dec 13: an empty plan, no songs, seven open spots).

## What changed

- `chief_sunday_hub._todays`: with no service, day or time said, on a day the church has a service, the read
  is that service, even after it is over.
- `_this_sunday`: says "today" in its header and adds "The next service: …, Not read here: say its day to read
  it." (`_next_after`).
- `_now()`: one place for the time, so a test can set it.
- The verb's `day` description says the new default.

## Proof

- Read only, on the church the call was made at, at 6 PM on the day (output kept off the repo):
  - main: "Sunday service, Sunday Dec 13, 11:00am:";
  - this branch: "Sunday service, today, Sunday Dec 6, 11:00am:", with Dec 13 named on the last line.
- `__tests__/test_chief_sunday_hub.py` (the hub's test church):
  - after the service and before it on the day, it is today's;
  - on the Saturday and Monday, the coming one as before;
  - a day said is the day read;
  - two services on the day read as before;
  - the shared picker is unchanged.

  6 fail on main, and 27 pass here. The other hub, impact and guidebook tests pass (143).

Chief impact: this_sunday's description now says today's service on a service day, else the coming one; no new verb.
Guidebook: not needed because the Sunday chapter describes This Sunday on the page, which is unchanged; only Chief's read of it moved.
