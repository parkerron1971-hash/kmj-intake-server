---
title: "Sermon pictures and the Library, merged and looked at live (mission M-13): what held, what the live look found"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'KAI, for Kevin: "merge the Media tab in the review''s order ... Then check it live ... (Sermons with a cover, a sermon page, the website card and the app) and send screenshots."'
status: "PR open, not merged (records only, the ledger and four work log entries)"
prs: [kmj-intake-server (this PR), kmj-intake-server#2185, kmj-intake-server#2186, kmj-intake-server#2187, solutionist-studio#1758, solutionist-studio#1759, solutionist-studio#1760]
migrations: ["supabase/APPLY-2026-11-30-sermon-pictures.sql (applied 2026-11-30 by Kevin; checked after, 7 columns and 2 triggers)"]
left_undone:
  - "solutionist-studio#1760 is open: in the picture sheet, a church with many photos saw them drawn over each other under 'Choose from your library' (found in this live look; a one-line fix)."
  - "The sheet offers every picture the church has (34 at the church looked at, its website's photos among them), while the Library's Photos shelf shows only the ones added from the member app (3). Both are right about what they read; a pastor will not see why they differ. Not changed."
  - "A series cover goes on every message in the series that has no picture of its own, ahead of the video's own picture. That is the order Kevin approved, and it means one cover replaces six different video pictures. Worth his eye once he places a real cover."
  - "A stream's draft arriving named from Sunday's plan (#2187) was not seen live: it needs a stream to end."
  - "Chief's three verbs (set_series_cover, set_sermon_picture, set_current_series) were not tried live: a Chief turn is a paid call on a real church."
  - "The members' app was looked at through the office's 'Preview as a member' (read-only), at desktop width. Not on a phone."
decisions:
  - "Merged in the review's order, each after green: #2185, then Kevin ran the SQL, then #2186, #2187, solutionist-studio#1758, and #1759 with module-system brought in (three conflicts, each kept both sides)."
  - "The live look placed one cover and one message picture at the owner's own church, shot every surface, then took both off again. A read-only query after shows no cover and no picture left, so the church's pages are as they were. Choosing its real covers is the pastor's."
  - "The cross-review's first must-fix held live: placing a message's picture and then pressing Save saved it ('... is on your site'), with no 'Someone else just changed this message'."
  - "Chief impact: not needed because this PR is records only."
related: [2026-11-30-sermon-pictures-place.md, 2026-11-30-sermon-pictures-show.md, 2026-11-30-sermon-draft-named.md]
---
What was seen live, with sermon pictures on for the owner's own churches:

- **Office, Sermons:** the new room, the picture sheet (upload, library, the video's picture), the fit step
  (wide and square), a series page with its cover, a message page with the four-step order and which one is
  showing.
- **Website:** `/sermons/series/<id>` with the cover and the name set on it, each message wearing the cover
  or its own picture, a sermon page's "More in this series" cards, and the share picture (`og:image`) on all
  three. At a church with a hand-built site, `/sermons` itself is still that site's own page.
- **Members' app:** Watch leads with the cover, and every message row wears it or its own picture.
- **Library:** the row says Library; Covers & pictures, Photos, Designs, Recordings (the storage card) and
  Clips; Live says where recordings went and its link lands there.

Shots are in `kai/reviews/sermon-thumbnails/live/`; the record is in `kai/reviews/sermon-thumbnails.md`.
