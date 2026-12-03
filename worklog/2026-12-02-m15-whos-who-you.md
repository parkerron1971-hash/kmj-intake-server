---
title: The who's who says "you" for the person asking (M-15, call 10)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, from call 10 (kai/reviews/chief-progress.md, "Live: call 10"): "the who''s-who answers should speak to the person as you, not in the third person, when they''re about the asker"'
status: in review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The receipts (\"Text sent to Pastor KMJ\", \"I've asked Pastor KMJ\") are the call check's and the verbs' own wording: W3's half of call 10 fix 2"
decisions:
  - "Wherever a who's-who or playbook read names the asker's own record it says \"you (the person asking)\": a thing's holders, who someone answers to (\"Yvette Long answers to you\", \"you answer to Daniel Moore\"), a person asked by their own name (\"You (the person asking): ...\"), the turn's directory line, a thing's playbook (\"Held by you\") and another person's playbook (\"Who they answer to: you\")"
  - "Everyone else stays by name; with no login (the block read without one), names as before"
  - "The asker is matched by their roll key (who's who), and an answers-to by the asker's own name"
related: [2026-12-01-m15-whos-who.md, 2026-12-02-m15-role-playbooks.md]
---

`church_whos_who.py` (`YOU`, `_is_me`, `_who`, `_up`, `_mine_first`; `directory(me=)`), `church_playbooks.py`
(`playbook(me_key=)`, `person_playbook(me_key=)`), `chief_whos_who.py` (passes the asker in). Test:
`__tests__/test_church_whos_who.py::test_the_one_asking_is_you_wherever_an_answer_names_them` (Grace Baptist:
Della, who leads the Welcome Team, asks who leads the greeters; Daniel, Yvette's overseer, asks about youth).
