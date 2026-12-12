---
title: Parts of your church and the combined church menu
date: 2026-12-11
agent: Claude Code (Claude Opus 5.5)
asked: "the combine setup 60 you did is great and I agree to that. build this."
status: in progress
prs: [kmj-intake-server#2352, solutionist-studio#1857, solutionist-studio#1858]
migrations: [supabase/APPLY-2026-12-11-settings-server-keys-church-parts.sql (NOT APPLIED; the server works the same before it)]
left_undone: ["the app's combined menu and the Parts page (solutionist-studio)", "Chief's map for the combined menu, and offers when an off part is needed", "push for every church: CHURCH_MENU and CHURCH_PARTS from owner to on, on Kevin's word"]
decisions: ["off only hides a part from the menu; nothing that runs asks whether a part is on", "a church that was here before keeps every part on", "a new church starts with Care & shepherding and the pages every church has", "every combined page keeps its own address and its own access rule", "church_parts is one of the server's settings keys, so an app tab saving an old copy can't undo a change"]
related: []
---
A church's menu had 101 rows on its first day. Two switches change that, both at owner: CHURCH_MENU
(pages that do one job share a row and become its tabs, 101 rows to 60) and CHURCH_PARTS (ten parts
the owner or an Admin turns on and off in Settings). This is the server half: church_parts.py holds
the setting (businesses.settings.church_parts, one key a part, missing means on), GET and PUT
/church/parts, and the starting menu a new church is made with (launch_access). Chief turns a part on
or off with set_church_part and is told what's off, so he never says an off part doesn't exist.

Before building more here: never make a route or a runner read whether a part is on
(test_off_only_hides holds that line).
