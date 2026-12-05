---
title: "Church documents (M-17 step 1): bylaws, policies, agreements and board papers with versions, audiences and reads"
date: 2026-12-05
agent: Claude Code (Claude Opus 5.5)
asked: "Kevin approved your design, with the upgraded library, so build it. This is mission M-17; you do step 1. Use your suggested answers for all 8 questions. Build it dark behind one switch, as small PRs (server first, migrations in APPLY files for Kevin), with tests, mobile and the guidebook chapter updated. Keep it light: no background jobs."
status: merged
prs: ["kmj-intake-server#2275 (merged 2026-12-05 dark, Kevin's go, 4d139a79)", "solutionist-studio#1804 (merged 2026-12-05 dark, 1e1a892f)"]
migrations: [supabase/APPLY-2026-12-05-church-documents.sql (not applied; Kevin applies)]
left_undone:
  - "Kevin applies supabase/APPLY-2026-12-05-church-documents.sql (three tables + the private church-documents bucket); until then status says ready false and the routes answer 503"
  - "CHURCH_DOCUMENTS stays off until PR 2's members app is merged (Kevin, K5). Then it goes on for every church at once, not a Love City pilot (Kevin's launch rule). To try it first: CHURCH_DOCUMENTS=owner on BOTH Railway services opens it to every login at Kevin's own churches (K1)"
  - "Members app (/my/documents under More, with its own search; a team leader's who-has-read list; a Home card for what's waiting) is the next server PR, after this one merges"
  - "In context: team membership asks, the must-read flag for schedulers, room requests showing documents placed there, board members seeing the bylaws, role courses: after the members app"
  - "Send for signature from a document version (DocuSeal; office logins with the Office area) and completions shown as reads: not started"
  - "Chief's read verb church_documents_search (chief desk; needs chief_truth evidence): not started. The guidebook's Records chapter now covers Church documents and lists answering from one as not yet"
  - "The Board shelf fed from approved minutes and decisions (church_board): not started"
  - "doc_templates.py's nonprofit set (conflict of interest, whistleblower, retention) is fill-in contract templates for e-sign; church_document_samples.py writes church versions instead, not wired to doc_templates"
decisions:
  - "Three tables, server-only (RLS on, no policies): church_documents, church_document_versions (file or typed words, the words read out for the reader and search, headings, what changed, effective day, adopting board decision), church_document_reads (a person from the members app or a login; tick, e-signature or with a room request)"
  - "Files go in a new private bucket church-documents with no policy; the server checks the audience, then signs a link for ten minutes. business-documents would let every office login read board papers"
  - "Audiences: everyone at church, teams (groups of kind team), office & staff, one board. Board papers follow Board & minutes' own wall (owner, admins, the meetings keeper, that board's members)"
  - "Who manages (Kevin, K7): owner, admins, and a Manager whose areas include the Office (every Manager while Who sees what is off); Member-level logins and viewers only read"
  - "The version in effect is the newest whose day has come, worked out on read: no background job flips it. A version with no day is a draft (Kevin, K6): a new version waits until someone presses Put it in effect, and a draft document's versions take the day it goes in effect (N1). Needs you (reviews due within 60 days, people who haven't read) is computed on read too"
  - "Search is ilike over the version in effect's words (church scale; no index); passages only from documents in effect"
  - "Word files read with the standard library (zipfile + ElementTree, DOCTYPE refused); PDFs with pypdf, a scan says so"
  - "Samples are fixed words (no model), the not-legal-advice note travels with the sample and shows on a version that started as one; it isn't written into the church's policy"
  - "The office's write routes are not_for_chief in chief_impact.json, each with its reason (the office decides on the document's page; I've read this is the person's own act); /church/documents belongs to the Records chapter"
  - "A login is asked to read only where its yes counts: everyone at church, or a login on the document's list (the office's logins, a board member). A team's people say so in the members app, so a login's tick on a team document is refused rather than counted nowhere"
  - "Wording from the browser check of the real page against the real router: a document to sign says who hasn't signed; a draft's card says it's a draft; every 24 months reads every two years; an overdue review in the history says was due; a search passage is the plain line from its own part (no # or dash, never running into the next heading)"
related: [2026-10-27-church-board.md, 2026-11-06-covenant-popup.md, 2026-12-02-m15-role-courses-classes.md]
---
The server half of Church documents (design: artifact EPABofNuLStyP34qRoJPpC; frontend worklog
`2026-12-04-church-documents-design.md`). `church_documents.py` serves the office library, one document with its
versions and who has read it, adding and changing documents and versions, reads, reviews, search and samples
(`church_document_samples.py`, eleven policies and agreements). Switched by `CHURCH_DOCUMENTS` (off | owner | on,
default off). Tests: `__tests__/test_church_documents.py` and `__tests__/church_documents_db.mjs` (PGlite).

## Cross-review fixes (W3's review, `M-17-review.md`, and Kevin's K1-K7), same PR

- **M2, past 1,000 rows:** `reads_of` reads only each document's version in effect, page by page
  (`sb_get_all_as_service`, strict: a failed page is a 503, never a short list); an Everyone document's number and
  the year's reads are `count=exact`; a team's people page by person (`group_members` has no id); board members and
  versions page too. The test fake now returns at most 1,000 rows and keeps `order`, as PostgREST does. A 1,200-read
  test was rehearsed red on the old code (838 of 1,000 read) and is green now.
- **M1 / K2 / K3:** outside the office, a document shows the version in effect and older ones, never one still to
  start or a draft (404 for any other number); `versions`, `coming` and future history steps are trimmed; nothing in
  effect yet gives `reading: null` and `until` ("Nothing to read until March 1, 2027"). A board's drafts are the
  office's (`login_sees` checks in effect before the board).
- **K1 / S5:** at `owner`, every login at Kevin's own churches (`church_open` through `member_asks.platform_church`,
  as church_duties); every other church stays closed.
- **K4 / S1:** the Facility Rental sample is ask "have" (a template) until renters e-sign in PR 2; for staff and
  volunteer agreements a tick counts as signing. **K5 / S2:** the switch row's `test` says it stays off until PR 2.
- **K6:** a new version is a draft; `PATCH /{id}/versions/{n}` with `put_in_effect` (and an optional day) puts it in
  effect; a day once given can be changed, never removed. **K7:** `WRITERS` is owner, admin, manager.
- **S3:** a team archived since stays on a document until the office unticks it (only a new unknown team is
  refused), and the document's page names it (`audience.archived`). **S4:** a document that left draft never goes
  back. **S6:** the Records chapter says only what's true. **S7:** the board wall is `church_board.sees_every_board`
  and `boards_of_login` (one helper, used by Board & minutes too). **N1, N5, N7** (a restrictive boundary on
  storage.objects for the bucket, with a PGlite check rehearsed red), **N9** (counting teams, never
  "Accountability").
- Held for PR 2 as the review says: N8 (a person both a login and on the roll counted twice).
- Tests: 46 in test_church_documents (12 new), 204 in the neighbours, 50 PGlite checks.
