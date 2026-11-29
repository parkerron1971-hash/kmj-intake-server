---
title: Chief and the one Sunday hub (M-9 step 4, the M-7 verbs)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI: M-9 step 4. Chief verbs for M-7: read This Sunday''s steps, who holds which Sunday role, give a Sunday role, and the pastor''s "approve this Sunday for live changes", through the same server checks as the page, with prompt text, registry entries, undo where it fits, and tests'
status: PR open, waiting on cross-review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["switch it on for every church (CHIEF_SUNDAY_HUB=on) on a Thursday, after a look at Love City", "chief_impact.json (kmj-intake-server#2139) still lists PUT /worship/team/{member_id} and PUT /worship/services/{service_id}/live-ok as gaps: whichever merges second moves them to give_sunday_role and open_sunday_live_changes and lowers SEEDED_GAPS", "inviting someone new to the Sunday team (POST /worship/team/invite emails them a link), team areas and the service word stay with Sunday setup", "Chief is still narrower than the page for an office login's parts: those come from duties, and Chief points to People › Duties rather than moving them"]
decisions: ["every read and write IS the hub's route as the signed-in login: sunday_summary (the hub's switch, ChurchSavvy's, the wall), worship_team.list_team and change_roles (Sunday setup's part), sunday_live.put_live_ok (owner and Admin seats)", "the roles are sunday_hub.standing asked of each office login, the same rule for each Sunday team member's parts, and each Sunday team's own leaders; never title words", "a part and the live mark are class A with paired inverses (give/take back; open/close), recorded only when the write changed something; never a member's last part", "Team leader, Ministry operations and Pastor are not parts: Chief says where each is given (set_group_lead, People › Duties, the owner's Team page)", "Media & tech is two parts, so Chief asks Booth or Media", "CHIEF_SUNDAY_HUB = owner by default; reads are mid-turn tools, writes are tags; plans never carry the writes; a tainted turn holds them"]
related: [2026-11-27-m7-sunday-hub-backend.md, 2026-11-28-chief-group-leads-verbs.md, 2026-11-28-chief-impact-rule-and-check.md]
---
New `chief_sunday_hub.py`: `this_sunday`, `sunday_roles`, `give_sunday_role`,
`take_back_sunday_role`, `open_sunday_live_changes`, wired beside event
volunteers (the M-8 PR's lines sit beside serving spots, so the two don't
touch the same lines). Checks: `__tests__/test_chief_sunday_hub.py` (18) at
the hub's own fixture; with the live mark written directly instead of
through the page's route, the owner-and-Admin test failed.
