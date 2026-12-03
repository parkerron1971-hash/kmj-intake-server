---
title: On a call, "put me on" takes one yes, and the caller's own unanswered ask reads as "you"
date: 2026-12-03
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s eleventh test call: one yes for "put me on".'
status: PR open, merge on green (Kevin approved)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Only ask_to_serve for the person speaking. Other verbs keep the read-back after Chief's own question (a text to someone else is always read back from chief_of_staff's own words)."
decisions:
  - "A plain yes counts as the go-ahead for putting the caller on a spot when each of these holds: the action is ask_to_serve for the person speaking; the turn is a plain yes, heard clearly and not said over Chief; it is the very next turn after Chief's last reply ended, within 90 seconds; and that reply offered to put them on that place, that day, ending on one yes-or-no question with no choice in it."
  - "The reply is kept on the server (chief_holds.reply_said, as the turn's reply goes final), not taken from the history the app sends."
  - "Something read back and held still takes the yes first: then the put-me-on is read back with its own question, as before."
  - "The serving read says the caller's own spot as \"you (name)\", and an unanswered ask of theirs says they aren't on it until they say yes."
related: [2026-12-03-chief-call-reads-stand.md, 2026-12-03-mic-heard-in-english.md]
---
On Kevin's eleventh test call (2026-12-03) he said "Put me on the usher's team for Sunday the 13th." Chief looked
the spot up and asked in its own words: "...I'll put you in that spot with one action. Nothing has been sent or
changed yet. Should I go ahead?" He said "Yes." That wrote the action, which was held and read back again
("Should I put you on?"), and only his second "Yes." put him on. For Sunday the 6th, the read named his own ask,
not yet sent, by his own name. Chief then told him "You're already on the list."

## What changed

- `chief_serving_spots.offered_me` and `yes_to_my_question`. The gate (`_gate_class_c`) runs ask_to_serve on a
  plain yes to that offer.
- `chief_holds.reply_said` / `last_reply` / `next_after_reply`. `chief_chat` keeps the final reply.
- `chief_spoken_yes.clear_plain_yes`: a plain yes that was heard clearly and not said over Chief.
- `chief_serving_spots._spot_words`: the caller's own spot is said as "you".

## Proof

`__tests__/test_chief_put_me_on_one_yes.py` (made-up church). Call 11's offer followed by "Yes." runs at once.
Every case below is still read back and asked:
- "yes, but...";
- a turn between the offer and the yes;
- a yes too long after;
- a yes heard unclearly, typed, or said over Chief;
- someone else, another day, or another place;
- a yes that answered a held text first.

With the rule forced off, the first test fails. Every test file that uses the touched modules passes (664
locally).

Chief impact: not needed because no verb or prompt changed; Chief's own offer is now answered by one yes.
Guidebook: not needed because no page, verb or how-to changed.

Rollback: revert. No migration.
