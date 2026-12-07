---
title: What's New names the switch each update waits on, and Chief's list is best first
date: 2026-11-29
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, after the account-1 cross-review (kai/reviews/M-9-review.md): "an update for a feature still off at a church must not be shown to that church''s Chief as working. Mark each update with its switch, and filter by the church''s switches." Before CHIEF_WHATS_NEW goes on for everyone. Plus S3: rank the block instead of newest first'
status: PR open, waiting on review; SQL not applied
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-11-29-whats-new-needs.sql]
left_undone: ["Kevin applies APPLY-2026-11-29-whats-new-needs.sql (any time; before CHIEF_WHATS_NEW=on)", "the frontend whatsNew.ts type allows only needs 'sunday_hub' and its own SWITCHES map knows only that one: a future entry for another switch widens both in that PR (an unknown key hides the entry on the frontend's old paths, the safe way)", "Mission Control's editor has no needs field yet (the PATCH route takes it)", "step 4's PR-description parser must carry a needs line when it is built", "frontend-only switches have no key here: an entry for one needs a server switch first"]
decisions: ["one nullable column, platform_updates.needs, named after the frontend entry's existing needs field; a key from platform_updates.SWITCHES, each reading its feature's own mode() or enabled() so a default lives in one place", "a key the server doesn't know, a module that can't be read, or a read that fails is off: the update waits (never claimed)", "filtered in platform_updates.shown_to, so the card, Updates, mark-seen, Chief's list and the win-back note all agree", "Chief's block reads each business's switches once a clock hour beside the rows (the block still holds still for the hour); only keys the rows name are read", "reads take every column (select=*) so nothing breaks before the SQL: no row has needs and everything shows as today", "the ledger holds back a file entry that names a switch until the column answers (published without it, it would read as on everywhere and is never overwritten)", "backfilled five rows by id: sunday_hub, group_leads, support_calls, support_heard (on everywhere today, hidden only if rolled back) and funds on 2026-11-03-church-reports (FUNDS is owner: its Bookkeeping, Funds step is a page other churches don't have)", "left untagged as judgment calls: Pay staff round (one clause on housing allowance, owner) and Everyone who leads / Answers to (they work without the leaders map)", "S3: Chief's block is platform_updates.rank, best first, each line keeping its day; 'and N more changes' replaces 'older'"]
related: [2026-11-28-chief-whats-new-feed.md, 2026-11-27-whats-new-import.md, 2026-11-27-whats-new-ledger.md, solutionist-studio:worklog/2026-11-28-sunday-hub-whats-new.md]
---
Read first: this repo's What's New logs (the feed, the import, the ledger)
and solutionist-studio's (the card, the Sunday hub entry held until its
switch was on because "the server's copy ignores needs"). That held-entry
workaround is the gap this closes on the server.

`platform_updates.py`: `SWITCHES` (14 keys), `switch_mode` / `switch_on`,
`needs_ready()` (the column probe, church_map.ready's pattern), `Viewer`
takes the business id (or the hour's answers), `shown_to` checks `needs`
first, the editor takes and warns about `needs`. `chief_whats_new.py`:
`select=*`, `_switches_on` once an hour per business, `rank` instead of
newest first. `whats_new_ledger.py`: carries `needs`, holds such entries
before the column. `church_win_back.py`: passes its business id.

Production, read only: the five backfilled ids are published; the column
isn't there yet; 125 updates in the last 30 days. Checks:
`test_platform_updates.py` (23), `test_chief_whats_new.py` (18),
`test_whats_new_ledger.py` (14), `test_church_win_back.py` (11), PGlite
`whats_new_db.mjs` (23).
