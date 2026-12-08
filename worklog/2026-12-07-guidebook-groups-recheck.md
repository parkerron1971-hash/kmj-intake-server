---
title: Guidebook, the groups chapter re-read against what's live
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI: a small guidebook PR. Re-read the groups chapter against what''s live, including Chief naming group leaders, and fix what''s out of date. Don''t merge it.'
status: PR open, not to merge until Kevin or KAI says
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: []
decisions:
  - "The chapter was last checked 2026-12-02, and three What's New entries point at it since: who leads it (11-28, no chapter named), Add someone saves again (12-06) and Chief names group leaders (12-07). The What's New sync listed it as stale."
  - "Only words changed: what the page does today (who leads, who belongs, meetings, how people join, the chat), Who leads it? and who may name leaders, the office view, and what Chief can do there. The verbs, routes, pages and questions already matched the live code, so they stay."
  - "Two off-limits lines added from the code: a group's own leader changes only their co-leaders (church_group_leads), and the office sees a group's chat as a count, never a word (church_groups_office)."
related: [2026-12-07-group-leads-sunday-hub-push.md, 2026-11-28-m8-group-leads.md, 2026-11-28-chief-group-leads-verbs.md]
---
# Guidebook: the groups chapter re-read

**Asked (KAI):** re-read the groups chapter against what's live, including Chief naming group leaders, and fix what's
out of date.

**Built:** `guidebook/church/groups.md`:
- `checked` moves to 2026-12-07, so the What's New sync no longer reports it as stale.
- The spoken version names the leader, up to four co-leaders and the one person a group answers to, and the four
  things Chief can do there.
- What it is: the page as it is today, Who leads it? (and Who teaches it? for a class), who may name leaders, the
  office view, and asking Chief, with the same two examples as What's New.
- Off-limits: two lines added (a group's own leader changes only co-leaders; the office never reads a group's chat).

Chief impact: not needed because Chief already has these verbs at every church; Chief reads the chapter's new words
through the guidebook.
Guidebook: groups (re-read against the live page and Chief's verbs; checked 2026-12-07).
