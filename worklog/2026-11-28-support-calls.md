---
title: Book a call with the Solutionist support team (the server)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, Kevin: a booking calendar for Solutionist itself so people can book a call with the support team (onboarding, the move, questions before signing up, help), reusing the practitioner booking on the platform business, respecting each person''s hours; Book a call wherever the journey needs a person; bookings alert the team and confirm to the church'
status: in progress
prs: [kmj-intake-server#2151]
migrations: [supabase/APPLY-2026-11-28-support-calls.sql (NOT APPLIED; apply after merge, after APPLY-2026-11-28-support-team.sql)]
left_undone: ["Mission Control: each person's hours, Set up, the links (solutionist-studio)", "the booking widget reads ?service= so the call type is picked (solutionist-studio)", "Book a call buttons: Move-in room, Chief's Write to us / Help Center (solutionist-studio)", "the church pages' Talk to us: W21 places the button with https://mysolutionist.app/book-a-call?type=before (or a tiny PR after W21 merges)", "the We got this message offers a call for money and account topics: a follow-up to kmj-intake-server#2147 after it merges", "Kevin: set PLATFORM_BUSINESS_ID if not set, make sure the platform business has its booking calendar and published booking page, set his hours, press Set up"]
decisions: ["the booking engine is unchanged: three seams in support_calls.py, all no-ops for every other business", "per-person hours live on support_team.hours; a person with no hours takes no calls; while nobody has hours the page works as before", "a booking goes to the first free person (oldest on the team first); nobody free is a 409 like any taken time", "one stable public link, /book-a-call?type=onboarding|move|before|help, that falls back to Talk to us while booking isn't ready", "call types are free offerings on the platform business: 45 minutes for onboarding and the move, 30 for the others"]
related: [2026-11-28-support-team.md, 2026-11-28-support-heard.md]
---
The practitioner booking feature already works on Solutionist's own business
(`platform_suite.books_business`). It had one set of hours per business, so
`support_calls.py` adds each support person's own: the engine's slots are
kept only where someone is free (`free_slots`, in the widget config and
`/availability/{biz}/slots`), the booking is stamped with the person who
takes it (`assign`, in book-anon and book), and the team is emailed
(`tell_team`, from the booking's notify step). The church gets the booking
feature's own confirmation with a calendar file. Owner endpoints:
`GET /platform/support/calls`, `POST /platform/support/calls/setup` (adds
the four call types, one seat per person with hours),
`PUT /platform/support/team/{id}/hours`. Tests:
`__tests__/test_support_calls.py`; the booking and availability suites pass.

**After the M-11 review (Kevin's decisions).** Questions before you sign up is
now **Book a demo** (key `demo`; `?type=before` still lands on it), the way a
church inside the sample church reaches a person. Platform staff
(`support_staff.require_support`, the same file as kmj-intake-server#2143,
byte-identical so neither PR needs the other) see the status, the bookings
list (`GET /platform/support/calls/bookings`) and set their OWN hours; setup
and anyone else's hours stay the owner's. Review nits: settings written by
key (`business_settings.merge`, under availability), the email task kept
until done. No new switches.

**M-11 re-check (W22) must-fix 1, 11/29: staff needs a CONFIRMED address.**
`support_staff.staff_for` counts a login as staff only when its support_team
row matches AND `confirmed_email(user.id)` (the office-login door's own
`business_users_router._confirmed_email`, #2058) returns the same address.
One admin read per staff request, only for someone already on the list; the
owner path never reads. Fails closed. support_staff.py stays byte-identical in
#2143 and #2151. Rehearsed: dropping the check turns the new tests red.
