---
title: Book a demo opens the calendar, never the trial page (the server)
date: 2026-11-29
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin: "why does the book a demo open with this webpage https://mysolutionist.app/get-started, check it out", then "yes do both, weekdays 10am to 4pm": set up the calendar, and a PR so it cannot happen again'
status: in review
prs: [kmj-intake-server#2160, kmj-intake-server#2161]
migrations: []
left_undone: ["Jessica McCloud has no call hours yet; every call goes to Kevin until she sets hers (Mission Control, Book a call card)"]
decisions: ["the open-default day ends 23:59, not 24:00 (TimeRange refuses 24:00); a business with no hours set offers the whole day, as the engine always meant to", "Set up adds the standard booking fields to Solutionist's booking module by name and keeps everything there; it never builds a new module", "while booking isn't ready, /book-a-call shows its own short page (write to info@, with the Talk to us reply-by time), never /get-started, which promises a 7-day trial a church doesn't get"]
related: [2026-11-28-support-calls.md, 2026-11-28-support-heard.md]
---

**What Kevin saw.** Book a demo on every church page opened /get-started: the
business sign-up page with "Start free trial" and "7 days free · no card
needed", the trial wording just taken off every church page (#2145). That
page was /book-a-call's fallback while booking wasn't ready.

**Set up live (11/29, with Kevin's yes).** PLATFORM_BUSINESS_ID set (The
Solutionist System, the one platform_books row, owned by the platform owner);
the four call types added (Set up); Kevin's hours Mon–Fri 10–4 Eastern; the
booking page published. Book a demo then reached the booking page, but it
said "No services available right now". Two causes, both fixed here:

1. **The booking module couldn't list services.** Solutionist's booking module
   is an early "Demos" one (2026-09-01): no offering_ref field, no booking
   settings. Kevin ran a one-module SQL that gave it the standard booking
   fields (it had no entries). Now `support_calls.lists_calls` checks it,
   status names it as a blocker, and Set up repairs it the same way
   (`make_bookable`: missing fields added by name, settings filled only where
   empty). Redirect waits for it too.
2. **No business without hours ever got a time (since June).** The engine's
   open default built a 00:00–24:00 range; TimeRange refuses "24:00"; the
   widget caught the error and offered `[]` for every service. The day now
   ends 23:59. The old test passed its own 9–17 window, so it never ran the
   real default; the new one does (rehearsed red). Only one other business
   was affected: C13 Test Shop (a test business).

**The fallback.** `/book-a-call` while booking isn't ready shows
`support_calls.soon_page`: "Booking a call opens shortly", write to info@
(mailto with the call as subject), the Talk to us reply-by time from
support_promise, a link back to /churches. No trial, no plan names; a test
runs the church trial-word check and brand_voice on it.

**Tests.** test_support_calls (26, 7 new), test_availability_engine (13, 1
new), and the booking, booking page, availability and sample-church suites:
619 green locally. Rehearsed: lists_calls always true turns 3 red; the old
24:00 turns the engine test red.

**After #2160 went live: every hour was offered (fixed in #2161).** With the
engine fixed, the page offered all day every day, not Kevin's weekday 10–4.
The hours filter (`free_slots`) asks "is this Solutionist's business?" through
platform_suite, whose sync lookup answers "unknown" on the event loop (the
widget's async handlers) instead of reading, so the filter stood aside. Caught
within minutes; the booking page was unpublished (Book a demo shows the
write-to-info@ page) and nothing was booked. `platform_business_id` now reads
PLATFORM_BUSINESS_ID first (set and owner-checked 11/29), no read at all; the
lookup stays the fallback. Two tests, rehearsed red. Republish after deploy.
