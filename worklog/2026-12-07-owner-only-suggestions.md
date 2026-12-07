---
title: The owner's own rule suggestions show only to the owner in the approval queue, and no seat reads the playbook table
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after the overnight notes and the standing playbook went to the owner only (#2304): the rule suggestions made from the owner''s chats show only to the owner in the approval queue; and one SQL file for Kevin that stops other logins reading chief_playbooks and those rows directly. Safe in either order and safe to run twice; the existing suggestions get the mark too, without anyone reading them; the owner still sees and approves them; an ordinary queue row is untouched. Confirm first that neither the app nor the members app reads chief_playbooks. Keep the PR text low-key.'
status: PR open; the SQL waits for Kevin. Not to merge without review
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-12-07-owner-only-suggestions.sql (NOT APPLIED)]
left_undone:
  - "Rule suggestions filed inside a chat turn (chief_tool_loop and mcp_server's _file_proposal) are not marked: they come from that turn's own login, not the owner's conversations. Only the owner decides any rule (OWNER_DECISION_VERBS)."
  - "The morning brief (notification_engine) and the weekly growth briefing read waiting proposals' subjects into the business's notifications, which every login's Chief reads when unread. That is the owner's brief reaching other logins in general, wider than the queue, and not changed here."
  - "chief_week counts waiting proposals (a number, no words) and still counts a marked one."
decisions:
  - "Checked before: no screen of the app or the members app reads chief_playbooks (the app has only the settings key chief_playbook); only the server reads it, as the service role (chief_playbook.py, and account_lifecycle's export list). So its seat read rule goes, with no new rule in its place."
  - "What marks a row: channel action, action_type chief_action, and the spec line action_proposals.spec_to_body writes with actor chief:nightly and surface reflection (chief_brain_pass files every rule suggestion that way). The SQL and the code use the same pattern, and a test holds them together."
  - "Either order: the code asks action_proposals.owner_only(), the column when the row has it and the spec line otherwise, so it works before the SQL; the SQL's trigger marks a new row whichever code is running. Twice: add column if not exists, create or replace, drop ... if exists."
  - "The rows from before are marked by one UPDATE on the pattern: nothing selects or returns a row's words. The checks after give counts and policy names only."
  - "The new seat read rule: (a seat, and the row isn't marked) or the owner. The owner reads every row of their business here too, so a marked row never depends on the owner also holding a seat; their own write policies are not touched, so they approve and dismiss as before."
  - "After the PR's automated review: the SQL waits at most 5 seconds for the queue table (lock_timeout; run it again if it times out); a non-owner's waiting total, when drafts run past the page, leaves out every waiting suggestion of the owner's (one count by the same pattern; unknown if that count can't be read); approve latest looks past up to 50 of the owner's own."
  - "Server reads (the service role, past RLS): Chief's snapshot queue and its last-day activity for a login that isn't the owner, Chief's queue verbs (approve or edit or dismiss by id, approve latest, bulk approve and dismiss), and the app's approve and dismiss routes (manager and up) leave a marked row out, as if it weren't there (404 for the routes). A run with nobody signed in acts for the owner."
related: [2026-12-07-overnight-notes-owner-only.md]
---
# The owner's own rule suggestions stay the owner's

**KAI asked:** after #2304 made the overnight notes and the standing playbook the owner's alone, close the same
kind of gap in two more places: the nightly pass's rule suggestions waiting in the approval queue, and direct
reads of the playbook table.

**Built:**
- `supabase/APPLY-2026-12-07-owner-only-suggestions.sql` (one file, for Kevin): `agent_queue.owner_only`, the
  mark on the rows from before, a trigger for new ones, the seat read rule that skips marked rows for anyone but
  the owner, and no seat read of `chief_playbooks`. Its checks after and its undo are in the file.
- `action_proposals.owner_only()` and `for_login()`: the one test for a marked row, by the column or the spec
  line.
- `chief_of_staff`: the snapshot's queue, the last day's activity and the waiting total for a login that isn't
  the owner; every queue verb's read (`_queue_rows`); bulk approve and dismiss.
- `approvals_router`: approve and dismiss find a marked row only for the owner.
- Tests: `__tests__/test_owner_only_suggestions.py`, a whole-turn check in
  `__tests__/test_overnight_notes_owner_only.py`, and `__tests__/owner_only_suggestions_db.mjs` (PGlite: before and
  after, twice, a seat and the owner, the trigger, the playbook table).

**To apply (Kevin):** run the SQL file in the SQL editor; its checks after are at the bottom.

Chief impact: not needed because no verb or prompt changes; a login that isn't the owner simply doesn't find the owner's own rule suggestions in the queue.
Guidebook: not needed because no chapter describes rule suggestions, and the queue works the same for everyone else.
