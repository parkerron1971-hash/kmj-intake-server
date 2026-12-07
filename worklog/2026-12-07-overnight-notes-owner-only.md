---
title: Chief's overnight notes and standing playbook are the owner's alone
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: "KAI: the overnight notes go only to the church's owner. Add the note only when the turn's login is confirmed to be the business's owner; if that can't be confirmed, leave it out. Prefer the per-login part of the prompt. Find every other reader of the saved note. The same for businesses that aren't churches."
status: waiting on Kevin
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "CHIEF_BRAIN_PASS=off stops new notes being written, but the last saved note is still read into the owner's turns. A one-line change would make off stop the read too; not made here."
  - "The overnight pass's rule proposals (a rule the owner might want, and why) are filed in the approval queue, which any active seat can read. Separate from the note; not changed here (next, a separate small PR)."
  - "Any active login can still read the chief_playbooks table directly (its seat read rule). A SQL file for Kevin to drop that rule comes in the same next PR, once the app is checked not to need it."
  - "Still shared, Kevin's call (W3's review): the owner's saved memories for admins, full-access managers and every login at a business that isn't a church; business knowledge saved from the owner's answers for every login."
decisions:
  - "The note (vertical_context.overnight_notes_block) now goes in the turn's per-login tail, only when the signed-in login matches the business's owner_id (from the turn's own business row, else read as the server). Anything else, or an owner that can't be read, gets no note. chief_areas.WHO is not used: it is None both for the owner and when its read failed."
  - "The per-business segment every login shares no longer holds it, so it stays one cached version. The owner's turns carry the note uncached, a few hundred tokens."
  - "The same rule on chat and on a call (one route), at a church and at any other business."
  - "Other readers of the saved note were already the owner's alone: the What Chief knows page (/brain, owner only), the owner's export (the businesses they own), the next night's pass, and the table's own row rule (owner only). The app doesn't read the table. The shared segment had one more summary of the owner's own words, missed in the first version of this PR and found in review: the standing playbook (below)."
  - "The standing playbook (chief_playbook), written about once a week from the owner's saved memories, is the owner's alone too: chief_chat blanks it in the turn's context for any login that isn't the business's owner_id, so the prompt and the answer check never have it; no owner on the row, nobody gets it. It sits in the per-business snapshot, so the owner's turns and everyone else's now cache as two versions of it."
related: [2026-10-11-layer-two-foundation.md, 2026-12-03-chief-stands-by-its-lookups.md]
---
Chief's overnight notes, a short summary the nightly review writes for a business, are now given only to the
business's owner. Every other login of the business, whatever its role, works without them. The notes moved from the
part of Chief's instructions every login shares to the part made for the signed-in login.

The standing playbook, the weekly summary Chief writes from the owner's saved memories, is now the owner's alone as
well.

`__tests__/test_overnight_notes_owner_only.py` covers the owner on chat and on a call, at a church and at another
business; an admin, a manager and a limited login on both, at both; an owner that can't be read; and the playbook for
each of them, with no owner on the row meaning nobody gets it.
