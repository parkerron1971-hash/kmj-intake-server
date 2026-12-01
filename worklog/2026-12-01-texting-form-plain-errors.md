---
title: "Texting registration form: an empty State box got a raw error; every error is now plain and on its field"
date: 2026-12-01
agent: Claude Code (Claude Opus 5.5)
asked: "Elevation of Grace (a church) is trying to set up their texting phone number, and the error 'String should have at least 2 characters' shows up."
status: shipped
prs: [kmj-intake-server (this PR), solutionist-studio (the form, next PR)]
migrations: []
left_undone: ["business_identity.set_identity still keeps a typed state as its first two letters (\"Georgia\" -> \"GE\"); the registration form no longer trusts that, but About Your Business itself is another desk's (system/money) to fix"]
decisions: ["the 422 keeps FastAPI's list shape ({loc, field, msg, type}) so the screen already live, which reads detail[0].msg, shows the plain words the moment this deploys", "a state written out (Georgia) is read as its two letters; a wrong two letters (GE) is never prefilled", "blank optional boxes (website, industry, own cell) are the same as not given", "validation runs after the owner check, so a stranger gets 403 before any field talk"]
related: [2026-10-12-texting-form-from-about.md, 2026-11-13-church-texting-registration.md]
---
What failed: on 2026-12-01 18:41-18:44 UTC a church (business ed756afb…) pressed
Save on Text → gear → "Text under your own name" five times; every
`PUT /texting/registration/{id}` came back 422. The last three were the
same request and the same 146-byte body, which is exactly Pydantic's
`string_too_short` for `state` sent empty. The screen showed only
`detail[0].msg`: "String should have at least 2 characters", naming no box.

Why the box was empty: the form starts from About Your Business, which keeps a
typed state as its first two letters ("Georgia" is kept as "GE"), and the
prefill dropped anything that wasn't already two letters. The State box then
showed a grey "MI" placeholder that reads as filled in. The Title box had the
same trap with a grey "Owner".

What changed (texting_registration.py): each check sits on its own field, and
`checked()` turns every error into plain words naming the field, in the
screen's order. The EIN box gets the same treatment. `state_code()` reads
"Georgia", "Ga." and "ga" as GA, and from_about never prefills a state that
isn't one. Tests: section 6 of `__tests__/test_texting_registration.py`.

Workaround given before the fix: type the two letters in State (GA), put a
real title (Pastor) in Title, then Save details.
