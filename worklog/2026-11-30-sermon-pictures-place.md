---
title: "Sermon pictures, server step 1: place a series cover and a sermon's picture (the columns, the upload, Chief's verbs)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin: "Under the Sermons tab there''s no way to place an image for a sermon series or the sermon itself. There should be a way to do it in the system." Then, on the mock: "This mock is good. Let''s build it." (mission M-13, through KAI: small PRs, server first, then the app)'
status: merged 2026-11-30 (kmj-intake-server#2185), after the cross-review and its fix; the SQL is applied; on for the owner's own churches (SERMON_PICTURES default owner); checked live
prs: [kmj-intake-server (this PR)]
migrations: ["supabase/APPLY-2026-11-30-sermon-pictures.sql (applied 2026-11-30 by Kevin; checked after, 7 columns and 2 triggers)"]
left_undone:
  - "Nothing a member or a visitor sees changes in this PR. The screens that show a sermon (the website's Sermons page and its link previews, the member app) read the new columns in the next server PR (one rule for which picture shows), and the Sermons page in the app gets its picture sheet in the app PR."
  - "Chief has no READ of sermons. Its three verbs place what is asked, and each result names the published messages still showing the church colour only, but 'which messages have no picture?' asked cold has no verb to answer it. A read tool is on the outside-agent surface too (mcp_server.TOOL_SCHEMAS, pinned at 39), so it is the chief desk's call."
  - "Chief places only what the church already has (a library photo, the video's own picture). It cannot take a picture attached in chat."
  - "'A moment from the video' is YouTube's own picture today. A chosen moment of a service streamed through us needs the clip service and is a later step, as is 'have one designed'."
  - "Two uploads at the same moment can lose one of the two library entries (the picture itself still saves): the gallery list is rewritten whole, as the member app's picture spots do. Left as it is."
  - "A replaced picture's old files stay in storage (an upload is also in the library, by design). Nothing sweeps them."
  - "Kevin applies the SQL file, then SERMON_PICTURES is owner by default (his own churches); on for every church is a Thursday with a What's New entry, after the app PR."
decisions:
  - "One picture, two shapes, cut on the server: wide 16:9 (at most 1600 x 900, JPEG so every link preview can read it) and square (at most 1080, WebP). The page sends each shape's box as fractions; the server trims the box to the shape, so a wrong box can't stretch a picture, and with no box it takes the middle."
  - "The seven new columns are the server's. Both tables are written straight from the app, and a published sermon's picture is on the public site and in link previews, so two triggers refuse the app's own logins setting or changing them (the house guard: current_user, SECURITY INVOKER, reads no table). A column sent back unchanged passes, so the Sermons page still saves a whole row."
  - "Who may: exactly the people who can change a sermon today. A writing seat (the tables' own rule), or the ChurchSavvy team's sermons part (Media, Admin) for a volunteer with no seat. A viewer seat and the booth read. No new role (M-7's roles are kept)."
  - "An upload is made upright, loses its camera and location data, and passes the same small-model picture check as the member app's pictures before anything is kept. A library photo and a message's own YouTube picture are the church's already and are not sent to the check, as in Settings, Member page, Pictures."
  - "Only addresses in the church's own folder of our public pictures bucket are written, and the listing shows only those (an address from anywhere else in a column is treated as no picture)."
  - "The access check is a route dependency (a plain function, so its reads run off the event loop), named so ownership_sweep sees the gate."
  - "Chief impact: three verbs, set_series_cover, set_sermon_picture, set_current_series (tags, class A), taught in the prompt beside publish_sermon, in action_registry, chief_areas (Media) and chief_impact.json. They hold to the signed-in person's seat and refuse an outside or background turn."
  - "Words: 'cover' for a series, 'picture' for a message, never 'thumbnail' (Kevin's yes on the review's question 4)."
  - "What's New knows the switch: platform_updates.SWITCHES gains sermon_pictures and church_library (both read sermon_pictures.mode), the two keys the app's entries wait on (solutionist-studio#1758, #1759), so a church is told only where it is on."
  - "After the cross-review (kai/reviews/M-13-review.md), must-fix 1: a picture write no longer stamps updated_at. The office's page saves a message only where updated_at is what it opened with, and the design has people place the picture first and publish after, so the stamp made that save match nothing and lose what they had typed."
  - "From the same review's smaller points: the too-small words match the number checked (640 wide); every message's video picture is listed, not the first 60, so the office agrees with the site, the app and Chief; GET .../pictures?probe=1 answers only {on, can} for the menu and the Library; a team part passes the same ChurchSavvy plan check as /worship/sermons; the SQL file's rollback says to switch off first."
related: [2026-11-21-watch-video-pictures.md, 2026-11-20-lumen-watch.md, 2026-11-24-service-clips.md]
---
`sermon_pictures.py` (new): `GET /sermons/{business_id}/pictures` (what is set, what each message would
fall back to, the photos to pick from, whether this login may change them), `POST …/picture` (an upload, a
library photo or the video's own picture, for a series or a sermon), `POST …/picture/remove` and
`PUT …/series/{id}/current`. `chief_sermon_pictures.py` (new): Chief's three verbs through the same `place()`.
Behind `SERMON_PICTURES` (off | owner | on, default owner); before the SQL file is applied everything answers
as if off.

Checked: `__tests__/test_sermon_pictures.py` (65) and the PGlite check `__tests__/sermon_pictures_db.mjs`
(61 checks on a real Postgres: the app's logins still save everything the Sermons page sends and can never
set a picture column; the server can; one current series a church; the file runs twice). The Chief ledger,
registry, areas, prompt-shape and access-ratchet tests pass with the new routes and verbs.

The design and the whole plan: `kai/reviews/sermon-thumbnails.md` and the mock
https://claude.ai/artifact/UXrcSaTLLbduKbfSC8hVaL.
