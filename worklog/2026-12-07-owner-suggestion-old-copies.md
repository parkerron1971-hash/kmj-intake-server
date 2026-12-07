---
title: Old copies of the owner's own rule suggestions, reworded (a SQL file for Kevin to decide on)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after W7''s recheck of #2306: take the second SQL file (old copies) out of #2306 and into its own PR. As written it could change ordinary rows, and that can''t be undone. Only the kinds of rows that held copies, text counts as cut off only at exactly 120 characters, and when unsure about a row, leave it. Part 1 shows which kinds of rows it would change and how many of each, without their words. Run no SQL and read no words.'
status: PR open; the file waits for Kevin's decision. Not applied
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-12-07-owner-suggestion-old-copies.sql (NOT APPLIED)]
left_undone:
  - "History (audit_log) can never be edited: old approve and dismiss entries keep the words."
  - "A brief that put a rule in other words is not found. For a rule longer than the 200 characters a subject keeps, the words past that cut stay."
  - "The triggers on the three tables were not read live; the file says to list them first and stop if one copies a row or writes History."
decisions:
  - "Only the rows that held copies: the briefs (type morning_brief, midday_ping, evening_summary), the reminder (dedup_key needs_hand:) and the expiry (dedup_key proposal_expired:) in chief_notifications; the expiry and Chief's receipts (proposal_expired, approve_draft, dismiss_draft, edit_draft, save_draft, rewrite_draft) in chief_activity; the weekly briefing (evidence kind weekly_briefing) in insights, which every seat reads at a business that isn't a church."
  - "A row is compared only with suggestions made before it at the same business, by the same text #2306's file marks them with. A rule the owner approved is left alone: it is already a rule every login's Chief follows."
  - "Cut off means exactly the 120 characters the code cut the expiry's title and every activity label at; anything else must hold the subject, its first 100 characters (the reminder's cut) or the rule's own words whole."
  - "W7's other additions: a brief's suggested_action is covered, the rule's own words are read from the opening curly quote (a long subject loses its closing one), part 1 counts by kind of row with no words, the top says it can't be undone, and the triggers are listed first."
  - "Part 2 runs only with part 1's three totals typed in, and stops with nothing changed if they don't match; a second run finds nothing. 5-second and 30-second limits."
related: [2026-12-07-owner-only-suggestions.md]
---
# Old copies of the owner's own rule suggestions, reworded

**KAI asked (after W7's recheck of #2306):** move the old-copies file out of #2306 into its own PR, and make it
touch only the copies.

**Built:**
- `supabase/APPLY-2026-12-07-owner-suggestion-old-copies.sql`: part 1 counts the rows it would change by kind
  (no words) and changes nothing; part 2 rewords exactly those, given part 1's three totals. The triggers query and
  what it leaves out are at the top.
- `__tests__/owner_suggestion_old_copies_db.mjs` (PGlite, made-up rows): every kind of copy is reworded, and a task,
  a member's text, a receipt that only starts like a rule, another business's row, an ordinary rule's, an approved
  rule's and a row written before the suggestion stay exactly as they were. Refusals, and twice.
- `__tests__/test_owner_suggestion_old_copies.py`: the file's text, kinds and 120-character cut match the code.

**To apply (Kevin, if he decides to):** list the triggers (top of the file), run part 1 alone, then part 2 with
part 1's three "all of these" numbers.

Chief impact: not needed because no verb, prompt or route changes; this is a one-time SQL file.
Guidebook: not needed because nothing a user does changes.
