---
title: "Church documents: a PDF reads the way it was written (the bylaws looked mashed together)"
date: 2026-12-06
agent: Claude Code (Claude Opus 5.5)
asked: "Kevin: \"can you do me a favor and go and update the view of the church bylaws that I put into there. it looks mashed to gether. you would hvae to see it from chrome to know what I am talking about\""
status: shipped
prs: ["kmj-intake-server#2293 (merged 2026-12-07 as cd63dc64, live on Railway)", "solutionist-studio#1810 (merged 2026-12-07 as 11f21d86, live on Vercel)"]
migrations: []
left_undone:
  - "Phone width was checked in the harness on the real components before merge, not on the live site: the live app refuses to load in a frame, and Kevin's Chrome window wasn't resized"
  - "test_celebrations::test_home_strip_and_the_celebration_page fails locally on clean main too (a birthday strip that depends on the day); not this change"
decisions:
  - "Live check 2026-12-07 in Kevin's Chrome, Office › Church documents › Love City Church Bylaws: 13 parts, 64 headings inside them, 121 numbered items (52 nested), no sideways scroll, the same counts as the local harness. The first open mended the stored outline: the library's Contents now lists the bylaws' own parts (Name, Business Location, Purpose/Vision, ...)"
  - "#2293 also carried a test fix outside church documents: from 2026-12-07, test_sunday_split::test_on_a_sunday_the_pastor_opened_media_may_change_the_order_as_before failed on clean main (its service had the fixed date 2026-12-06, and opening a Sunday lasts only until that day ends on the church's clock). The test now puts its service an hour from now; with the pastor not opening the Sunday it is red"
  - "Fixed where the words are served, not where they're kept: church_documents.reflow shapes a PDF's words for reading every time they're shown (the office's reader, the members app, search, and the page sent to sign when the PDF itself can't be fetched). The record keeps the words as read from the file, so nothing in the database is rewritten and an old version reads the new way at once"
  - "The diagnosis, from Kevin's Chrome and the stored version (read-only): an 18-page PDF read a printed line at a time, 587 lines, no heading marked, 59 blank lines. The office's reader joined every line between blank lines into one paragraph (headings, numbered items and paragraphs ran together); the members app made every printed line its own paragraph"
  - "reflow joins a paragraph's printed lines (a line counts as full at 80% of the document's 90th-percentile line width; a short line that finished its sentence ends the paragraph), marks a part '# ' (ALL CAPS, ARTICLE, a roman numeral) and a heading inside one '## ' ('A. Membership:', a short numbered title, a short Title Case line before a paragraph), keeps each numbered item on its own line, turns any printed bullet (Symbol font's too) into '- ', and moves a page break to the end of a paragraph the page cut. A lone I, V or X is a letter only right after the letter before it, so 'I. Church Council' after 'H.' stays inside its part"
  - "Every word is kept: on the real bylaws the reflowed words are the read words, in order (checked locally on a scratch copy, never committed). One fix of the words themselves: the PDF lost a curly apostrophe (the replacement mark in the Elder Board's possessive); that mark between a letter and an s reads as an apostrophe"
  - "A PDF's source stays 'pdf' in what the app is sent; its outline is now the reflowed parts ('# ') when there are headings inside them, else every heading. The library's Contents and the members app's jumps show the parts"
  - "The library's Contents comes from the outline kept with the version. A new upload keeps the reflowed one; a PDF kept before this keeps it the first time anyone opens it (_keep_outline: one write, then it matches). Kevin's bylaws mend the first time the office opens them"
  - "The members app: sub-heads are h3 under the parts' h2, a numbered item hangs its number, and when a document has both the jumps are the parts only. Search reads a PDF reflowed and only its '#' lines as headings, so a hit's link lands on a heading the reader has"
  - "Tests are made-up words only (a fictional Cedar Hill Fellowship); every piece of the wiring was broken in turn and turned a test red (13 rehearsals)"
related: [2026-12-05-church-documents.md, 2026-12-05-church-documents-pr2.md, 2026-12-06-church-documents-push.md]
---
# Church documents: a PDF reads the way it was written

**Kevin asked:** fix the view of the bylaws he uploaded; it looked mashed together in Chrome.

**What was wrong:** a PDF hands back its words a printed line at a time, with no mark on a heading and no blank
line between paragraphs. The office's reader ran all of it into a few walls of text ("Preamble This Constitution
and Bylaws are made to: 1. Preserve … 2. Preserve … I. Name The name of this church …").

**What changed (server):** `church_documents.reflow` and `reading_of` rebuild paragraphs, parts, sub-heads,
numbered items, bullets and page breaks from the printed lines, at read time. The office's document detail,
the members app reader, search and the HTML signing fallback all show a PDF that way. A new upload keeps the
reflowed outline, and an older PDF's outline mends the first time it's opened.

**What changed (app, its own PR):** the office reader shows a sub-head (`##`) as a smaller heading, doesn't
number a file's headings again (they carry their own), hangs a numbered item's number, and the library's Contents
drops a document's own "II." before its own numeral.

**Order:** server first, then the app. The app alone would still show the old walls of text, and the server alone
shows the right paragraphs with every heading the same size, numbered.
