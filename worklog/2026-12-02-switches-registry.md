---
title: Every switch on one list, held by CI (the Switches page, part 1)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, 2026-12-02 (via KAI): "the SWITCHES PAGE build Kevin approved, per your audit''s section 8: a Mission Control Switches page (owner-only) listing every switch, its state and days at Love City only, with an owner-only Push for every church button that opens the code-default PR. Add a CI-checked list every switch must be on, and a Monday reminder of anything Love City only for more than 7 days. Small PRs."'
status: PR open
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Part 2 (next backend PR): GET /platform/switches (require_owner), the Push for every church action through the build bridge, and the Monday reminder into platform_changelog (Today)"
  - "Part 3: the Mission Control Switches page in solutionist-studio"
  - "No frontend file may hardcode a server switch's state (audit section 8): a cross-repo check, not in this PR. Today's copy is SERVING_SPOTS in chiefGoStarts.ts"
  - "Plain on/off kill switches aren't listed (the audit's appendix B, about 145): only three-way switches wait on a push"
decisions:
  - "feature_switches.py finds a switch by reading the code (ast): an env read whose fallback is off / owner / preview / on, inside a function that accepts owner or preview itself (or through a MODES tuple). That finds 71 today; a kill switch in a module that says owner elsewhere isn't one"
  - "The code default is read from the code, never copied into the list, so a push PR changes one place"
  - "owner_since is the day the switch went to Love City only (the audit's ship dates); a switch already on for every church has none"
  - "intent: every_church | owner_by_design | opt_in | not_yet. Owner by design today: CHURCH_COVENANT, CHIEF_LOG_REFUSED, STUDIO_LIGHT_TABLE. Not yet: CHURCH_MONEY_TICKS"
  - "needs, only where the audit or the code says so: GUEST_PATH needs NEW_HERE, CHURCH_SCHEDULE needs CHURCH_ASSIGNMENTS, CHIEF_SUNDAY_HUB needs SUNDAY_HUB, CHIEF_GROUP_LEADS needs GROUP_LEADS"
  - "CLAUDE.md: 'Features switch on on Thursdays' is replaced by the rule (owner, Kevin tries it, a code-default PR on his word, Railway only to roll back)"
related: [2026-12-01-switches-code-defaults-match-live.md, 2026-12-01-switches-push-decided.md, 2026-12-01-switches-push-proven.md, 2026-11-29-chief-whats-new-switches.md]
---
Read first: the three 2026-12-01 switch pushes and the 11-29 What's New
`needs` map (`platform_updates.SWITCHES`); nothing in either repo listed the
switches themselves.

`feature_switches.json` has 71 rows, one per three-way switch. `feature_switches.py`
holds the scanner, the state a page shows (this process's Railway value, or else
the code default; days at Love City only), the needs warnings and the over-a-week
list the Monday reminder will read. `__tests__/test_feature_switches.py` (18)
fails a PR that adds a switch without a row, leaves a row for a removed switch,
reads one switch with two defaults, or turns on a switch whose needs aren't.

On 2026-12-02, with the web service's Railway values, 18 switches are Love City
only. Six are meant for every church and have waited over a week: CHIEF_TONE_NOTES
(45 days, set by Railway; its code default is off), SITE_KIT, CHURCH_ASSIGNMENTS,
CHURCH_SCHEDULE, CHURCH_WEEK and SERVICE_CLIPS.
