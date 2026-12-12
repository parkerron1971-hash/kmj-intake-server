---
title: The combined church menu and Parts of your church, on for every church
date: 2026-12-12
agent: Claude Code (Claude Opus 5.5)
asked: "turn the new menu on for every church make sure that it is shared as an update"
status: shipped
prs: [kmj-intake-server#2357, kmj-intake-server (this PR), solutionist-studio#1866]
migrations: []
left_undone: ["a signed-in look at a church that isn't Kevin's", "a 90-second video a part, offered beside Tell me and Show me", "the page-visit reader for Mission Control (/platform/page-visits)"]
decisions: ["CHURCH_MENU and CHURCH_PARTS default to on; CHURCH_MENU=off in Railway puts every church's menu back as it was", "churches that were here before keep every part on; a church made from now on starts with Care & shepherding, 27 pages", "the update waits on church_menu, so a rollback hides it too", "an entry in whatsNew.ts may say weight big, so a change everyone meets leads the card on Home", "an entry may name roles, so Parts of your church is news to the owner and Admins only"]
related: [2026-12-11-church-parts.md, 2026-12-12-chiefs-map-combined-menu.md]
---
The two switches went from owner to on in church_parts.py, with their rows, .env.example, the guidebook's
account chapter and the tests. Nothing else had to change: the app draws the menu from GET /church/parts,
and Chief's directions follow the same switch.

What's New: platform_updates knows church_menu (church_parts.business_open: every church, never another
business), and whats_new_ledger carries an entry's weight onto its row. Before this every imported entry
was normal, so news about a page someone used lately could push a launch like this one off the card.
