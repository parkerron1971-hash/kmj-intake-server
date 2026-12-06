---
title: "Church documents PR 2 (M-17): the members app, e-signature, room requests and role courses, Chief's lookup"
date: 2026-12-05
agent: Claude Code (Claude Opus 5.5)
asked: "Please carry on with the rest as PR 2, on branches stacked on PR 1's (server and app), dark, without merging. Then, after the cross-review and Kevin's K1-K7: fix PR 1, report when it's green, then carry on with PR 2. Launch rule: when it goes on, it goes on for every church at once, not a Love City pilot. Don't merge."
status: in progress
prs: ["kmj-intake-server#2279 (on main after #2275 merged)", "solutionist-studio#1805 (draft, on module-system after #1804 merged)"]
migrations: ["supabase/APPLY-2026-12-05-church-documents-rentals.sql (not applied; Kevin applies it AFTER PR 1's APPLY-2026-12-05-church-documents.sql)"]
left_undone:
  - "Merge order: #2275 and #1804 (PR 1) merged dark 2026-12-05 on Kevin's go; then this PR's server, then its app. Not merged by me: W8 reviews PR 2"
  - "Kevin applies supabase/APPLY-2026-12-05-church-documents-rentals.sql after PR 1's SQL: it lets a document's places include rentals (agreements only). Until then marking an agreement Sent to renters is refused by the database"
  - "CHURCH_DOCUMENTS stays off until Kevin says so; then on for every church at once (his launch rule). PR 2 is what K5 waited for"
  - "Not in PR 2 (as announced): the Board shelf fed from approved minutes, Chief drafting In short or reading scans, texting reminders, the covenant's words, parents in Kids, new board members and staff being asked automatically"
  - "A role course built before a document was placed in role courses doesn't get the new lesson (courses are built once per role and never written over); the office adds it in Course Studio, or a new role's course has it"
  - "The office's own booking sheet shows a room's documents in short (the app PR); it doesn't ask the office login to tick them, since the office books for other people"
  - "N7's claim is per server: two taps landing on different Railway replicas could still make two requests. A unique claim across replicas needs a constraint on esign_documents, which is new SQL for Kevin"
  - "K2 and the office's list: someone under 18 on a team stays under Still to sign on a document to sign (the send skips them, saying why). Leaving them off the list is Kevin's call"
decisions:
  - "The members app (member_portal_documents.py): /my/documents (Waiting on you, For everyone, each team they serve on and board they sit on; ?q= searches with their own wall), /my/documents/{id} (the version in effect only: In short, part jumps, the words or Open the PDF, the tick), POST /my/documents/{id}/read. Entered from Connect's More and Me, only when there's something for them (kept two minutes per member). Never in Kids"
  - "Who a member sees is church_documents.person_sees: in effect only; everyone; a team's when they serve on one of its teams; a board's when they sit on it; never the office's papers. A failed board read shows fewer documents, never more"
  - "Waiting on you is a team's or board's document that asks something and they haven't said yes to; a must-read one first. Everyone documents are counted, not chased"
  - "K4: for a document to sign, the members app's tick is the signature (\"I agree to this\", the church keeps the name, version and time). The self-serve DocuSeal page for a login (POST /{id}/sign, my_link) is gone: nobody is sent to sign what they've agreed to. E-signature is what the office sends: Send for signature to a list (skips anyone who already said yes) and, new, Send to the renter from a rental booking"
  - "A renter's signature: source_ref church_doc:<doc>:<n>:b:<booking>; their esign_documents row is the record (a renter isn't one of the church's people, so no church_document_reads row); the signed copy is kept at <church>/<doc>/<n>-signed-<booking>.pdf and opens from the document or the booking. The Facility Rental sample stays ask \"have\" (the template the office sends)"
  - "N8: one person, two ways in (the same email on their record and their login) is counted once on an Everyone document: whichever way they said yes counts the other way (twin_read), in the office's detail, its tick, the members app's reader and its tick"
  - "A team's leader (group_members role leader) sees, on a team document they lead, each person on that team and whether they've read it: names and a day, nothing else"
  - "Role courses: each document in effect placed in role courses, for everyone or for the role's team, is a reading lesson before the questions (its In short, resource_url /my/documents/<id>); left out of the fingerprints so it never reads as the church's edit"
  - "Chief: church_documents {q}, a chief_only read walled by the library's own _access and login_sees; only documents the office lets Chief answer from, only the version in effect; the result quotes each passage with its document, version, day and part. Wired like the guidebook (action_registry, chief_areas, chief_lean_brief, chief_of_staff, chief_tool_loop, church_room_lookups operate:documents, guidebook verb + plain words); the Records chapter's two not_yet lines are gone"
  - "Send for signature and Send to the renter are not_for_chief (chief_impact.json): asking someone outside the conversation to sign is the office's"
  - "Per-person reads (person_reads) instead of every read of a document, so a member's page never pages through the church's reads"
  - "Which agreement goes to renters is the office's mark, a third place beside room requests and role courses: rentals, agreements only (server check + a database check). Found in the browser check: offering every agreement in effect put the insurance policy and the volunteer covenant on a rental. The Facility Rental sample is marked; /for-place stays for the church's people (room_requests, role_course)"
  - "A rental by someone on the roll (contact_id, no renter email of its own) goes to their record's email"
  - "Replayed onto main after #2275 merged. #2280 (a role course's lessons written with return=minimal read as failed, so courses were made again and again) landed in between: build keeps #2280's writes and records (_keep, _drop, taking over a left-over course, no return=minimal) and adds this PR's document lessons before the questions; both sets of tests kept, and each rehearsed red"
  - "Review M1: every role-course lesson row has the same keys (resource_url None when there isn't one): PostgREST refuses a bulk insert whose rows' keys differ (PGRST102), and the test's fake now refuses it too"
  - "Review M2: build() is #2280's whole (return=representation, _keep, _drop, _left_over) with only the document lessons added before the questions"
  - "Review S1: the members app looks up the owner when its church row has none, and a room request checks the twin read on an Everyone document, so the pastor and a login on the roll are counted once"
  - "Review S2: a completed DocuSeal request whose read was never filed counts as signed, is never sent again, and is filed (with when they signed) the next time the page is opened or someone sends"
  - "Review S3: the owner's own /esign/send refuses a church_doc: reference"
  - "Review S4: Send for signature holds at most 5 requests at DocuSeal at once (SEND_AT_ONCE)"
  - "Review S5: Connect reads the documents inside its gather, and a church with nothing in effect reads no teams or boards"
  - "Review S6: the Life event form reads the building's documents with asyncio.to_thread"
  - "Review N1: a board member seated as a person and a login who agreed in the office isn't waited on in the members app. N2: outside the office a document with no version in effect isn't found by its summary. N3: search reads only the versions in effect, grouped by number. N6: a signed copy that wasn't kept is fetched from DocuSeal when opened, and kept. N7: a double tap sends a renter one request (claimed per server). N8: Chief's tool at a business that isn't a church never says church documents"
  - "Kevin K1: team leaders keep seeing who on their team has read a team document (names and dates only)"
  - "Kevin K2: under 18 (by birthday; in the youth space with none on record) reads a document to sign but never agrees: no I agree, the tick is refused on the server, it isn't Waiting on you, and the office's send skips them"
  - "Kevin K3: church documents' signature requests show only on the document and the booking, never in Other files' Out for signature (/esign/list leaves out church_doc: rows)"
  - "Kevin K4: a church document's signature doesn't fire contract_signed for the background agent (the audit row stays)"
related: [2026-12-05-church-documents.md, 2026-10-27-church-board.md, 2026-12-02-m15-role-courses-classes.md]
---
PR 2 of Church documents. PR 1 (#2275) merged dark on 2026-12-05, and this PR now sits on main. The cross-review's M1, M2, S1-S8 and N1-N3, N6-N8 are fixed, with Kevin's K1-K4; N4 and N5 became K3 and K4.

- `member_portal_documents.py` (new) and its wiring: `member_portal._serve_page`, Me's door (both looks),
  Connect's More row (`member_lumen_connect.more_rows`, `member_portal_lumen.connect_data`), `TAB_OF`, the router in
  `kmj_intake_automation`.
- `church_documents.py`: person_teams / person_boards / person_sees / person_reads / record_read / for_place /
  unread_at / twin_read, search's `sees`, the detail's sent status, the rental routes.
- `church_documents_sign.py` (new): send to a list, send to a renter, on_signed, signed copies.
  `docuseal_router`: files a church document's signature; its completed copy goes to the signer only.
- `member_asks.py`: room requests show the documents placed there, with "We've read it and agree".
- `church_role_courses.py`: document lessons.
- `chief_church_documents.py` (new) and its wiring.

Tests: `test_church_documents_members.py` (25), `test_church_documents_sign.py` (9), role courses +1, the
toolbox list +1, `church_documents_db.mjs` (rentals: agreements only); rehearsed red: the members' wall, N8, the
renter's sent-twice guard, the already-agreed skip, renters' agreements only (server filter and database check).

Browser check (Playwright, the real pages): the members app's list, reader, agreement, a leader's team list,
search, Connect and Me, both looks, at 390 and 1280, no sideways scroll.
