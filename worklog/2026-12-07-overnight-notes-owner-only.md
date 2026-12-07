---
title: Chief's overnight notes are the owner's alone
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: "KAI: the overnight notes go only to the church's owner. Add the note only when the turn's login is confirmed to be the business's owner; if that can't be confirmed, leave it out. Prefer the per-login part of the prompt. Find every other reader of the saved note. The same for businesses that aren't churches."
status: waiting on Kevin
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "CHIEF_BRAIN_PASS=off stops new notes being written, but the last saved note is still read into the owner's turns. A one-line change would make off stop the read too; not made here."
  - "The overnight pass's rule proposals (a rule the owner might want, and why) are filed in the approval queue, which any active seat can read. Separate from the note; not changed here."
decisions:
  - "The note (vertical_context.overnight_notes_block) now goes in the turn's per-login tail, only when the signed-in login matches the business's owner_id (from the turn's own business row, else read as the server). Anything else, or an owner that can't be read, gets no note. chief_areas.WHO is not used: it is None both for the owner and when its read failed."
  - "The per-business segment every login shares no longer holds it, so it stays one cached version. The owner's turns carry the note uncached, a few hundred tokens."
  - "The same rule on chat and on a call (one route), at a church and at any other business."
  - "Other readers of the saved note were already the owner's alone: the What Chief knows page (/brain, owner only), the owner's export (the businesses they own), the next night's pass, and the table's own row rule (owner only). The app doesn't read the table. Nothing else in the shared segment is drawn from the owner's chats; the rules and facts there are ones the owner chose to save."
related: [2026-10-11-layer-two-foundation.md, 2026-12-03-chief-stands-by-its-lookups.md]
---
Chief's overnight notes, a short summary the nightly review writes for a business, are now given only to the
business's owner. Every other login of the business, whatever its role, works without them. The notes moved from the
part of Chief's instructions every login shares to the part made for the signed-in login.

`__tests__/test_overnight_notes_owner_only.py` covers the owner on chat and on a call, at a church and at another
business; an admin, a manager and a limited login on both; and an owner that can't be read.
