---
title: Chief can text the person it is talking with, and no longer reads an unstarted registration as "can't text"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his seventh test call: "Fix the church-facts line that made Chief think Love City has no texting number, and prove one real send to the owner works."'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "A business that is not a church has no record of its own login to read, so \"text me\" there says it has no number for you. Not built."
  - "Chief wrote the church's name at the start of the text it proposed in 4 of 4 runs, and the sender adds the name too. Not looked into."
  - "A church with no number of its own is told only that; whether a text from it goes out on the shared line is not said on the fact sheet. sms_status answers it."
decisions:
  - "Two causes, both fixed here, because the second only showed once the first was gone. The fact sheet said one thing about texting (where the registration stood) and Chief read it as whether texts send. And Chief had no way to address the person speaking, so it asked a pastor on a call for his own mobile number."
  - "The fact sheet now says two facts apart: whether the church's own number sends today, and where its own-name registration stands, with the plain statement that the registration is never why a text can't be sent. An approved registration is not called harmless, because once a church texts under its own name, who it may text does change."
  - "\"Text me\" is send_sms with to: me. It goes to the mobile number on the signed-in person's own record at the church, by the rule the church already uses to say which person a login is (church_over.Church.login_person). Chief never sees the number. Scheduled, it is settled into that record at the moment of scheduling, because the later run has nobody signed in."
  - "No new verb, so chief_impact.json is unchanged: send_sms is already there."
related: [2026-11-30-chief-call-short-answer-and-caution-once.md, 2026-11-30-chief-offered-lookups-run.md]
---
Kevin's seventh test call (2026-11-30): "Text me a reminder that the staff meeting is Tuesday at 10." Chief
answered "Texting isn't registered for the church yet, so I can't send you a text", three times, and set an
app reminder instead. The church had its own active number and a month of delivered texts. Chief never tried.

## What was wrong

1. **The fact sheet said one fact and Chief heard another.** `church_facts` wrote "texting is not registered
   yet" from the registration's status. That registration is the step that puts the church's own name on its
   texts with the phone companies. It has never decided whether a text sends (Kevin, 2026-11-22: an
   unregistered number never stops working), and the sender does not check it.
2. **Chief could not say "this person".** With the first cause gone, it asked for his number: "I don't have
   your cell number on file", "What number should I use?" It knows names and can text a contact, and it had
   nothing for whoever is speaking.

## What changed

- `church_facts.py`: the texting clause of "Switched on" reads the church's own number (`sms_numbers`) and
  says "texting works today: the church has its own number and a text you send goes out from it", then the
  registration in brackets, with "that registration is a separate step and never the reason a text can't be
  sent". A number being set up, paused, being given up, or absent is said as it is. A fact that could not be
  read is left out, never guessed.
- `chief_text_me.py` (new), `chief_of_staff.handle_send_sms`, `chief_strategy_actions.handle_schedule_action`:
  `"to":"me"`. Refused, in words the person can act on, when nobody is signed in, the business is not a
  church, the church can't tell which of its people the login is, or that record has no mobile number. The
  record is read inside this church only.
- `chief_prompt.py`: one line under the text actions.
- `scripts/chief_call_live_turn.py`: the measuring prompt now carries the church's fact sheet, the office
  roster and the time block, as a real turn does; a candidate file may edit the fact sheet. Without the fact
  sheet the script could not have shown this fault.

## Proof

The same sentence, on the call's own prompt and model for Kevin's church (`scripts/chief_call_live_turn.py`,
read-only, nothing sent):

| | "Can't text: not registered" | Asked him for his number | Wrote the text to him |
|---|---|---|---|
| The fact sheet as call 7 had it | 2 of 3 | 1 of 3 | 0 of 3 |
| The new fact sheet only | 0 of 3 | 3 of 3 | 0 of 3 |
| This PR (fact sheet and "text me") | 0 of 4 | 0 of 4 | 4 of 4 |

**One real send.** `send_sms` with `"to":"me"`, run once through Chief's own handler as the church's owner,
at 22:45 UTC: the provider accepted it, the message row was written against the owner's own record, and the
text went from the church's own number. The delivery receipt is in the PR.

Tests: `__tests__/test_chief_text_me.py` (23), and eight more in `__tests__/test_church_facts.py`.

Rollback: revert this PR. No migration, no switch.

Also here: a correction to `2026-11-30-chief-call-short-answer-and-caution-once.md` ("What's new" measured
again on merged main at 120 and 108 words).
