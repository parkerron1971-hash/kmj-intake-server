---
title: Chief's directions on the combined church menu
date: 2026-12-12
agent: Claude Code (Claude Opus 5.5)
asked: "the combine setup 60 you did is great and I agree to that. build this."
status: in progress
prs: [kmj-intake-server#2352, solutionist-studio#1858, solutionist-studio#1861, solutionist-studio#1862, kmj-intake-server (this PR)]
migrations: []
left_undone: ["What's New, and the push for every church: CHURCH_MENU and CHURCH_PARTS from owner to on, on Kevin's word", "the planning course's coach and scheduled briefs read the menu as it was unless a chat turn binds it", "the page-visit reader for Mission Control (/platform/page-visits)"]
decisions: ["the combined map is the app's own export (church_findway_menu.json), never written by hand here", "bound per turn and per request beside REACH, so one church on it never changes another's directions", "a page a switch retired is on no menu and its answers aren't offered, as in the app's Help Center, but it still has a place when Chief opens it", "a page keeps its older name in the menu Chief reads, because people still say it", "an answer whose page is in a part that's off is still given, and says which part"]
related: [2026-12-11-church-parts.md]
---
Where CHURCH_MENU is open for a login at a church, Chief now says where a page is on the combined menu:
"Giving › Money out › Check requests", not "Office › Money out". church_findway.MENU is bound in the chat
turn and on the guidebook's routes; lay_out() turns the app's rows and tabs into the map's own shape, so the
menu in the prompt, the Help Center answers, navigate's label, THE OFFICE's places and the guidebook's
how-tos all follow from one file.

Found on the way: operate/notes and operate/timeline were in the app's page list and missing from
system_destinations.json, so Chief refused to open Notes where the menu has it. Both are in now.

After changing a row, a tab or a card in the app, export again there:
node scripts/export-church-map.mjs --menu ../kmj-intake-server/church_findway_menu.json
