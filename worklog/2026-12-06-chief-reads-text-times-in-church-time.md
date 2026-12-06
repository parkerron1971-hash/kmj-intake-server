---
title: Chief reads a text's time on the church's own clock
date: 2026-12-06
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s thirteenth test call: fix B, text-message times shown in the church''s own time zone. Small PRs, proof each, don''t merge.'
status: PR open, not merged (KAI merges)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Other context blocks that print a stored time (email replies, the mailbox) were not on this call and are left as they are."
decisions:
  - "The zone is read once per turn in _gather_context (off the event loop, through _business_clock and its ten-minute keep) and carried as a name, so the context stays plain data."
  - "When the church's clock can't be read, the time is labelled UTC, never a bare 17:02 that reads as the church's 5 PM."
related: [2026-12-06-call-check-keeps-what-a-lookup-showed.md]
---
On Kevin's thirteenth test call (Sunday 2026-12-06), thank-you texts that went out at 12:02 PM in Michigan were
listed in Chief's TEXT MESSAGES block as `2026-12-06T17:02` (the stored UTC time). Chief told him they went
out "around 5 PM".

## What changed

- `chief_of_staff._gather_context` reads the church's clock (`_business_clock`, the one chain the time block
  uses) and puts its name in the context as `clock_zone`.
- `chief_of_staff._text_when` says a text's time as the church lives it ("Sun Dec 6, 12:02 PM"). Without the
  clock it says "2026-12-06 17:02 UTC".
- `_format_sms_block` uses it, and says which clock the times are on.

## Proof

`__tests__/test_chief_texts_in_church_time.py` (a made-up church):
- the time on the church's clock, across midnight and in summer;
- UTC labelled when there is no clock or an unknown one;
- the block names the clock;
- the real `_gather_context` carries the clock from the turn's own business row;
- a clock that can't be read leaves the turn whole.

All 5 fail on main and pass here. `test_chief_reply_to_text.py` now expects the labelled UTC form. The other
context, prompt and text tests pass (295).

Chief impact: not needed because no verb changed; Chief's own text block now says the church's time.
Guidebook: not needed because no page, verb or how-to changed.
