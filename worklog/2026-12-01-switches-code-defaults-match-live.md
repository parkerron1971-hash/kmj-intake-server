---
title: Launched switches no longer depend on a Railway variable (code defaults match what is live)
date: 2026-12-01
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, 2026-12-01 (via KAI): "the Thursday push hasn''t worked"; then YES to the audit''s plan: "PR 1 (fix): the 9 church and 4 platform env-only switches. Make each code default match what''s live (on)"'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "ERRANDS_ENABLED was left at off on purpose: it is an allowlisted pilot (ERRANDS_BUSINESS_IDS, set on the web service only), not on for everyone. A code default of on would open Chief's computer to every business on the worker, which has no list"
  - "The Railway variables for these 12 switches now change nothing (each equals the code default). They can stay as rollback levers, or Kevin can delete them; no Railway change was made"
  - "conftest.py keeps the suite at each switch's old value (the CHURCH_MAP pattern), so CI runs the code before this change, not production. Moving the older tests onto production's values (and off the CHURCH_MAP / GROUP_LEADS / these pins) is follow-up work"
decisions:
  - "The code default is the record of what is on for every church (kai/reviews/love-city-only-switches.md, section 8). Railway is for rollback (X=owner / X=off)"
  - "INBOUND_SAFETY: the worker never had it set, so it read off there and the midday brief didn't leave out held cards. With on as the default the worker agrees with the web service"
  - "MEMBER_LUMEN and MEMBER_MINI_PLAYER were set on the web service only; the worker now reads on too"
  - "CHIEF_DECISIONS on by default still needs CHIEF_DECISIONS_BUSINESSES (an empty list is nobody)"
related: [2026-12-01-switches-push-decided.md]
---
The audit (`kai/reviews/love-city-only-switches.md`) found launched features that are on for every church only
because a Railway variable says so: deleting or mistyping it would quietly put the feature back to Love City only,
or off. `SUNDAY_HUB` (M-7's This Sunday) defaulted to `off` in code.

Each of these now defaults to `on` in code, matching what production runs: `SUNDAY_HUB` (sunday_hub.py and
church_duties.py), `GUEST_PATH`, `CHURCH_MOVE_IN`, `GIVING_SERVICES`, `CHURCHSAVVY_SUNDAY_TOOLS`, `CHURCH_STORAGE`,
`CHURCH_STORAGE_SMALL_COPY`, `MEMBER_LUMEN`, `MEMBER_MINI_PLAYER`, `INBOUND_SAFETY`, `CHIEF_DECISIONS`,
`CHIEF_COMPUTER_DECISIONS`. Docstrings and `.env.example` say so; `SUNDAY_HUB` joins `.env.example`.

Each switch's own test pins that unset is now `on`. Before merging, check Railway still has nothing set to
`owner` or `off` for these 12 (read 2026-12-01: all `on`, or unset on the worker).
