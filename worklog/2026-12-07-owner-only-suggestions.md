---
title: The owner's own rule suggestions show only to the owner in the approval queue, and no seat reads the playbook table
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after the overnight notes and the standing playbook went to the owner only (#2304): the rule suggestions made from the owner''s chats show only to the owner in the approval queue; and one SQL file for Kevin that stops other logins reading chief_playbooks and those rows directly. Safe in either order and safe to run twice; the existing suggestions get the mark too, without anyone reading them; the owner still sees and approves them; an ordinary queue row is untouched. Confirm first that neither the app nor the members app reads chief_playbooks. Keep the PR text low-key.'
status: Reviewed at 498f82c2; Kevin said yes to the merge 2026-12-08, and the SQL was applied the same day
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-12-07-owner-only-suggestions.sql (APPLIED 2026-12-08)]
left_undone:
  - "Rule suggestions filed inside a chat turn (chief_tool_loop and mcp_server's _file_proposal) are not marked: they come from that turn's own login, not the owner's conversations. Only the owner decides any rule (OWNER_DECISION_VERBS)."
  - "Copies already made: History (audit_log) can never be edited, so old approve and dismiss entries keep the words. A count on 2026-12-07 found no rule suggestion ever filed from an owner's chats, so there were no old copies to reword (#2308 closed unmerged)."
  - "The 12-hour limit on reminders looks for the last reminder's notification. A reminder about only the owner's own suggestion writes none, so the owner's phone may get the next reminder sooner (W7's recheck, small)."
  - "chief_week counts waiting proposals (a number, no words) and still counts a marked one."
decisions:
  - "Checked before: no screen of the app or the members app reads chief_playbooks (the app has only the settings key chief_playbook); only the server reads it, as the service role (chief_playbook.py, and account_lifecycle's export list). So its seat read rule goes, with no new rule in its place."
  - "What marks a row: channel action, action_type chief_action, and the spec line action_proposals.spec_to_body writes with actor chief:nightly and surface reflection (chief_brain_pass files every rule suggestion that way). The SQL and the code use the same pattern, and a test holds them together."
  - "Either order: the code asks action_proposals.owner_only(), the column when the row has it and the spec line otherwise, so it works before the SQL; the SQL's trigger marks a new row whichever code is running. Twice: add column if not exists, create or replace, drop ... if exists."
  - "The rows from before are marked by one UPDATE on the pattern: nothing selects or returns a row's words. The checks after give counts and policy names only."
  - "The new seat read rule: (a seat, and the row isn't marked) or the owner. The owner reads every row of their business here too, so a marked row never depends on the owner also holding a seat; their own write policies are not touched, so they approve and dismiss as before."
  - "After the PR's automated review: the SQL waits at most 5 seconds for the queue table (lock_timeout; run it again if it times out); a non-owner's waiting total, when drafts run past the page, leaves out every waiting suggestion of the owner's (one count by the same pattern; unknown if that count can't be read); approve latest looks past up to 50 of the owner's own."
  - "After W3's review (fix first, three must-fixes): the words are never copied where other logins read. action_proposals.shared_subject and shared_rows put 'A suggested rule for you to look at' in the reminder and the expiry (the activity list), the morning, midday and evening briefs, the weekly briefing, History (both routes: the summary and the subject, and what running it said is left out) and Chief's receipts for approve, dismiss, edit, save and rewrite. The reminder and expiry notification every login reads leaves them out (not even counted); the owner's phone gets them, with the words, as it already did when one was filed."
  - "'What needs me?' (responsibility_status) lists them for the owner only. Approving one needs the owner signed in (approve, its latest, edit, bulk approve): never a schedule, which keeps no one, and never another login. Autopilot never takes one, whatever it is set to. The check is in Python (owner_only), not the query, so a row with no body is never dropped."
  - "Also from the review: no login's Chief, the owner's included, gets the body read only to tell (the snapshot keeps owner_only: true instead); a non-owner's count by kind says nothing once one is taken out; a rule suggestion is never a document or a contract (doc_guard.load_document, the contract finder). The first SQL file stops after 30 seconds and lists the queue's policies to run before it."
  - "After W7's recheck at e42b3e39: Chief never edits the owner's own suggestion in place (edit, save and rewrite refuse it and ask for the rule in the owner's own words): new text would take its mark off, and approving it would save no rule. The approve route knows a suggestion from the row as loaded, before any edit. 'What needs me?' needs the owner signed in, so the background agent (its recap goes to the shared activity list) and the owner's connected assistant no longer list them; they are still in the queue."
  - "The second SQL file (old copies) moved to its own PR, after W7 found it could reword ordinary rows."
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
- After W3's review: the words stay out of the reminder, the expiry, the briefs, History, Chief's receipts and
  "What needs me?"; approving one needs the owner signed in, and Autopilot never takes one
  (`proposal_life`, `notification_engine`, `growth_engine`, `approvals_router`, `chief_responsibilities`,
  `chief_of_staff`, `doc_guard`, `chief_contract_actions`).
- After W7's recheck: edit, save and rewrite refuse the owner's own suggestion; "What needs me?" needs the owner
  signed in. Rewording old copies is its own PR.
- Tests: `__tests__/test_owner_only_suggestions.py`, a whole-turn check in
  `__tests__/test_overnight_notes_owner_only.py`, `__tests__/owner_only_suggestions_db.mjs` (PGlite: before and
  after, twice, a seat and the owner, the trigger, the playbook table).

**Applied 2026-12-08** by a worker in the SQL editor, on Kevin's word: the queue's policies were listed first (on
2026-12-08 only the rule this file replaces let staff in), then the file as reviewed at 498f82c2, then its checks after, which all passed.

Chief impact: not needed because no verb or prompt changes; a login that isn't the owner simply doesn't find the owner's own rule suggestions in the queue.
Guidebook: not needed because no chapter describes rule suggestions, and the queue works the same for everyone else.
