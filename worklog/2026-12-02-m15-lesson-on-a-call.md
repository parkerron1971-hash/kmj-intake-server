---
title: Teach me my role on a call, each part said, not read (M-15, call 10)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, from call 10 (kai/reviews/chief-progress.md, "Live: call 10"): "teach me my role part 1 runs too long on a call: keep each part to a natural spoken length, by judgment and not cut"'
status: in review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Parts 3 to 5 were not measured live (only shaped the same way and tested); Kevin's next call is their measure"
  - "The live runs leave out the church skills from the prompt (the script's own limit), so the skill's new step 1 wording was tested, not measured"
decisions:
  - "No count anywhere, as for every call answer since 2026-11-30: the part's own line said 'on a call two or three sentences' and the church skill too; both now say to tell the heart of it face to face, the lines being for Chief, not for reading out. A test holds that no part and no skill step names a count"
  - "On a call part 1 hands over the role at the heart of it (a senior pastor's own role, else the first) and the others only as a number ('they also hold 6 other roles; the parts to come cover them'). Handing their names drew every one explained (90-105 words in 3 live runs); the number drew 63-73"
  - "Part 2 on a call: the week's first lines, where it's done the first two, what isn't theirs the first two; and say what matters in the plate read, not each item"
  - "Found on the way: part 2 offered my_work to everyone, but it is the office's own list (Manager, Admin) and refuses the owner, Members and Viewers. On the live runs the owner's refusal was said aloud. Now offered only to an office login"
  - "Typed chat: unchanged, every role and line"
related: [2026-12-02-m15-teach-me-my-role.md, 2026-11-30-chief-call-length-judgment.md]
---

Measured with `scripts/chief_call_live_turn.py` on Love City's real call prompt (read-only, about $1.55 in all;
the replies stay off the PR): part 1 went from 112 words on call 10 to 63-73 in 3 runs; part 2 from 94 to
58-69 in 3 runs. `church_playbooks.lesson(call=)` reads the turn's own mark (`chief_of_staff._on_a_call`).
Test: `__tests__/test_church_playbooks.py::test_on_a_call_each_part_is_said_not_read_and_never_given_a_count`.
