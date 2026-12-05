---
title: "Church documents (M-17 step 1): bylaws, policies, agreements and board papers with versions, audiences and reads"
date: 2026-12-05
agent: Claude Code (Claude Opus 5.5)
asked: "Kevin approved your design, with the upgraded library, so build it. This is mission M-17; you do step 1. Use your suggested answers for all 8 questions. Build it dark behind one switch, as small PRs (server first, migrations in APPLY files for Kevin), with tests, mobile and the guidebook chapter updated. Keep it light: no background jobs."
status: in progress
prs: [kmj-intake-server#2275, solutionist-studio#1804]
migrations: [supabase/APPLY-2026-12-05-church-documents.sql (not applied; Kevin applies)]
left_undone:
  - "Kevin applies supabase/APPLY-2026-12-05-church-documents.sql (three tables + the private church-documents bucket); until then status says ready false and the routes answer 503"
  - "CHURCH_DOCUMENTS stays off (dark). For Kevin's try: CHURCH_DOCUMENTS=owner on BOTH Railway services (web and worker)"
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
  - "Who manages: owner, admins, a login whose areas include the Office (every staff login while Who sees what is off); viewers never"
  - "The version in effect is the newest whose day has come, worked out on read: no background job flips it. Needs you (reviews due within 60 days, people who haven't read) is computed on read too"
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
