---
title: A Member-seat leader with no role row is recognised as themselves (M-15 review, M3)
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, from the M-15 cross-review (kai/reviews/M-15-review.md): M3, a Member-seat leader with no role row is still recognised as themselves. Small PR, merged after green (Kevin confirms).'
status: shipped
prs: [kmj-intake-server#2273]
migrations: []
left_undone: []
decisions:
  - "One join in the picture, after everyone is in (church_whos_who._logins): every active seat to its person, by church_over.Church.login_person (its tied record, else the one person its sign-in email names), the same resolver THE OFFICE uses. The asker, the directory's \"you\" and teach_offer all read pic.by_login, so the one join fixes all three"
  - "The office's own join wins: a login already in the picture isn't joined again. The owner stays _office's (owner_key)"
  - "A seat whose person holds nothing is still joined, so it hears \"nothing you lead or hold is recorded yet\" instead of the false \"your login isn't tied\". A seat that names no one stays unknown: nobody is guessed"
  - "A read that fails leaves the join out (today's picture), never the picture"
related: [2026-12-04-m15-review-m2-switched-off-promises.md, 2026-12-04-m15-review-m4-manual-names.md]
---
The cross-review's M3: a login was joined to its person only through the office's list (`Jobs.everyone()`: office
seats and role holders). A group's leader or a volunteer came in by contact only, with no login. So a Member seat tied
to its record that leads a small group and serves as Greeter:

- was told its login "isn't tied to a person on the church's roll yet" (false);
- heard itself named in the third person in the directory (call 10's problem again);
- was never offered "teach me my role", which was built for exactly these people.

## What changed

- `church_whos_who._logins`, called by `picture()` once every reader has run. `_office` now returns the church it
  read, so the join reuses its kept reads.

## Proof

- `__tests__/test_church_playbooks.py::test_a_member_seat_leader_with_no_role_row_is_themselves` (made-up Grace
  Baptist). Leon is a Member seat tied to his record, leads Tuesday Bible Study and is trained as Greeter, with no role
  row. He gets "You…" with both, lesson part 1, "Tuesday Bible Study: you" in the turn's directory, and his seat. A
  seat tied to no one is still told it isn't tied. The test failed before the fix with the review's exact words.
- 166 pass across the playbooks, who's who, member app playbook, role courses, assignments, church skills, tool loop
  and sample-church files.
