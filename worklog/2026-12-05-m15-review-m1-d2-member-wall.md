---
title: A Member seat hears who handles a duty by name and role, and who serves only on its own teams (M-15 review, M1 + D2)
date: 2026-12-05
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, with Kevin''s decisions on the M-15 cross-review (kai/reviews/M-15-review.md). D1 YES: a Member or Viewer may hear WHO handles an office duty, name and role only, like a directory, never that person''s tasks or other duties, so M1 becomes the wording and limit fix. D2 NARROW: a Member-seat person sees serving lists only for their own teams (the kids team''s volunteers especially); staff and Admins still see all. Build both with tests (a member asking about another team, the kids team, an admin).'
status: shipped
prs: [kmj-intake-server#2274]
migrations: []
left_undone:
  - "The serving page's own reads (serving_spot's day read, Who serves when) keep their own walls, the scheduler's; D2 here is the who's who and the playbooks"
decisions:
  - "One view of another person for a Member or Viewer login, church_whos_who.seen(): no office duties (who handles a duty is said on the duty, by name and role), and no serving place on a team that isn't the asker's own. The office seats and the person themselves see everything. chief_whos_who's playbook for another person goes through the same view"
  - "A duty's holder is named with their title (\"Sharon Wells, Office & Leadership (does it)\"), for every asker: the directory's name and role"
  - "Own teams (own_teams) are the teams the asker serves on or leads: a place's team, or the team's own group. A team's leader is still named to everyone (who leads what is directory); only who serves is narrowed"
  - "Where something is left out it is said, never shown as empty: a place reads \"Who serves in it is shared with its own team and the office\", and a person whose only roles were hidden reads \"Where they serve on a team that isn't yours is shared with that team and the office\", not \"nothing recorded\""
  - "The answer's tail now says the same as the wall (the review's M1: it named the holder and then said duties stay with the office), and the module's wall and the push list's test 2 say Kevin's D1 and D2"
related: [2026-12-04-m15-review-m2-switched-off-promises.md, 2026-12-04-m15-review-m3-member-leader-is-you.md, 2026-12-04-m15-review-m4-manual-names.md]
---
The cross-review's M1: a Member seat asking "who do I go to about the bulletin?" was told the office duty's holder,
and in the same reply that another person's office duties "stay with the office". Kevin decided (D1) that naming who
handles a duty is right, like a directory, as long as it's name and role only. He also decided (D2) that a Member
sees who serves only on its own teams.

## What changed

- `church_whos_who.py`:
  - `seen()` and `own_teams()`;
  - `_thing_text` names a duty's holder with their title, and leaves out who serves in a place on a team that isn't
    the asker's, saying so;
  - `_person_text` goes through `seen()`;
  - a serving role remembers its team;
  - `MEMBER_TAIL`, and the module's wall.
- `chief_whos_who.py`: another person's playbook goes through `seen()`.
- `docs/M-15-PUSH-LIST.md`: test 2 says D1 and D2.

## Proof

- `__tests__/test_church_whos_who.py` (made-up Grace Baptist, with a Kids team where Doris serves as Nursery helper):
  - D1: a Member hears "Sharon Wells, Office & Leadership (does it)" for the bulletin and the new tail. Asked about
    Sharon, it gets none of her duties; the office gets them all.
  - D2: Leon (a Greeter) asking about the nursery hears no volunteer, and asking about Doris hears nothing of the
    Kids team. His own team shows everyone by name. Della, Welcome's leader on a Member seat, sees her team and not
    the kids'. A Member on no team sees the leader and no volunteers. An Admin and a Manager see every team. Doris
    sees her own serving.
  - Through Chief's lookup: a Member asking for Doris's playbook hears nothing of the Kids team; the owner does.
- The two tests that pinned the old tail now pin the new one.
- 173 pass across the who's who, playbooks, member app playbook, role courses, church skills, tool loop and
  guidebook files.
