---
title: "Push for every church: Church documents (CHURCH_DOCUMENTS, M-17), with under-18s off the lists to sign"
date: 2026-12-06
agent: Claude Code (Claude Opus 5.5)
asked: "KAI, on Kevin's word: merge PR 2 dark (#2279, then #1805), then one follow-up PR with the under-18 list change (the send's birthday rule, in the office's Still to sign list and counts and a team leader's list, for documents to sign) and the launch itself: CHURCH_DOCUMENTS' code default to on, with its feature_switches row, What's New and worklog, the way W5 did SUNDAY_SPLIT's push. Get it green; don't merge until Kevin has run both SQL files and says push. Don't change Railway variables."
status: shipped
prs: ["kmj-intake-server#2291 (merged 2026-12-06 on Kevin's push, f145a76e; live)", "solutionist-studio#1808 (the app's PR 2 worklog, merged)"]
migrations: []
left_undone:
  - "After the deploy, open one church that isn't Love City: /church/documents/status says enabled and ready, and Office › Church documents opens"
decisions:
  - "Straight from off to on: CHURCH_DOCUMENTS is set on neither Railway service (checked both, read-only), so the code default is what's live and it never ran at owner. Kevin's launch rule: every church at once, not a pilot"
  - "Railway is the rollback: CHURCH_DOCUMENTS=owner (the platform owner's own churches) or off, on both services. No Railway variable changed"
  - "conftest keeps the suite at off, as it was written; test_church_documents' test_the_switch pins that unset is on"
  - "feature_switches.json: intent was already every_church and owner_since stays empty (it never went to Love City only); its test line drops 'Stays off until PR 2' and keeps what to try"
  - "What's New needs no app PR: both entries (2026-12-05-church-documents and -members-sign-chief) already wait on needs: 'church_documents', so the ledger shows them at a church once the switch is on there; their words already say someone under 18 reads but never signs"
  - "Under 18, by the birthday on record: church_documents.under_18 is the one rule; expected_readers leaves them out of a document to sign, so the office's Still to sign list, its count, the library's needs line and Send for signature all follow it. The send's own birthday check (young_of) is gone with it. A team leader's list in the members app (team_reads) leaves them out the same way. No birthday on record isn't under 18 in the office (it has no youth space to go by)"
  - "A document to read still lists them: reading isn't signing"
  - "The double-tap test from PR 2 assumed the first of two simultaneous taps wins; either can, so it now asks that exactly one is refused (it failed once in a full run)"
  - "Kevin said push 2026-12-06 after running both SQL files; merged at the green head bf0a41d4. Railway deployed it (/health reports f145a76e, clean startup, no errors in the log): Church documents is on for every church"
related: [2026-12-05-church-documents-pr2.md, 2026-12-05-church-documents.md, 2026-12-05-sunday-split-push.md]
---
# Push for every church: Church documents (M-17)

**Kevin asked (through KAI):** merge PR 2 dark, server first, ahead of the Chief fixes; then one follow-up PR with
the under-18 list change and the launch, green and held until he has run both SQL files and says push.

**Done first:** #2279 merged at 7c51bf84 (squash 12dd889a; Railway deployed it, /health reports that version, no
errors in the log) and #1805 at e8309af2 (squash 56f67c59; Vercel production deployed). Kevin then ran both SQL
files in the Supabase editor, placed there whole and read back against the repo files; the read-only checks at the
bottom of file 1 and file 2's two constraints all hold.

**Built (this PR):**
- `church_documents.mode()` default `off` → `on`; the module's notes say Railway (`owner` or `off`, both services)
  is the rollback.
- `church_documents.under_18` and `expected_readers`: someone under 18 by birthday is never asked to sign, so they're
  off the office's Still to sign list, its counts and the send. `member_portal_documents.team_reads` does the same
  for a team leader's list on a document to sign.
- `conftest.py` keeps the suite at off; `test_the_switch` pins unset as on. `.env.example` gets the entry.
- `feature_switches.json`: the row's try-it line. `guidebook/church/records.md`: Chief's spoken line no longer says
  "once Church documents is on", and the under-18 line names the lists.

**Tests:** the under-18 test (office detail, the library's needs line, the leader's list, a document to read still
listing them, no birthday asked again) and the send test; each rehearsed red without its rule, and the default
rehearsed red at off.
