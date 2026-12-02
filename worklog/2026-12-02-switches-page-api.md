---
title: Mission Control Switches, the Push for every church action and the Monday reminder (Switches page, part 2)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, 2026-12-02 (via KAI): "a Mission Control Switches page (owner-only) listing every switch, its state (everyone, Love City only, off, or Railway-set) and days at Love City only, with an owner-only Push for every church button that opens the code-default PR ... and a Monday reminder of anything Love City only for more than 7 days."'
status: PR open
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Part 3: the page itself in solutionist-studio (Mission Control → Switches, nav key platform-switches, which the Today card already opens)"
  - "Keep at Love City with a reason (audit section 8) isn't a button yet: a switch is kept by setting its intent to owner_by_design in feature_switches.json"
  - "Back to Love City only and Off give the Railway words; nothing here changes Railway (no Railway token on the server, and Kevin's rule)"
  - "The page shows the web service's reading and the reminder the worker's: a Railway value set on one service only shows on that one"
decisions:
  - "The push files a GitHub issue through the existing owner-gated build bridge (chief_of_staff._fire_build_issue, backend repo), with the exact PR spelled out: the default, the conftest pin, .env.example, worklog, Chief impact line, a What's New entry, and deleting a Railway value after the deploy"
  - "It refuses a switch kept on purpose (owner_by_design, 409), one already on by its code default (409), and says so when GitHub doesn't take the request (502, nothing logged)"
  - "On for everyone only because Railway says so is pushable: the PR makes the code agree, and the checklist says to delete the variable on both services"
  - "Every press goes to platform_changelog (agent switches, done); the Monday card is a pending finding (agent switches) that Today shows with an Open Switches button, once a week"
  - "Mondays 12:30 UTC on the worker, before Kevin's morning queue"
related: [2026-12-02-switches-registry.md]
---
`platform_switches.py`: `GET /platform/switches` and `POST /platform/switches/{name}/push`
(both `require_owner`), and `switches_tick`, scheduled in `kmj_intake_automation.py`.
`platform_today.classify_finding` gives the switches card its room and button.
Checks: `test_platform_switches.py` (16), with `test_platform_today.py`,
`test_feature_switches.py` and `test_chief_impact.py` (79 in all).
