---
title: "Every new church looks around the sample church before its plan (CHURCH_SAMPLE on by default), and a sample can never take a founding place"
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, 2026-11-28 (through KAI, M-10): "do the try-before-you-buy mock church so people can get in and try it out." Step 2: sign up, look around the sample church, then "Set up our church" goes to the plan and payment. The real account stays pay-first. Open it to everyone by code default once it is safe.'
status: in review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "PROVEN IN PRODUCTION, 2026-11-28 (the review's hold): one tester signup end to end with the switch still test (CHURCH_SAMPLE unset = test; the tester is the one address in CHURCH_SAMPLE_TESTERS on both services; no Railway change). Sign-up at mysolutionist.app/start?for=church, email confirmed from the message that landed in platform_emails, setup's three questions, 'Launch my church'. The sample (Grace Street Fellowship) was seeded and 'ready' 11 s after launch and opened with its bar, Chief's read and 10 of 10 questions. Read-only checks after: the home church (M-11 Tester Church, 7df03623) has no subscription, no Stripe customer, no trial, no founding place; the sample (459afce2) is is_sample, sample_of the home, inactive, status ready; founding places taken stayed 2 (8 of 10 left, as the sheet showed); across 33 send/message tables nothing for either business but the seed's back-dated in-app notifications and one made-up campaign; the only mail was the confirmation and 'Welcome. Look around a sample church before M-11 Tester Church starts', both to the tester's own address. Screenshots are in the session report. Checkout was not pressed: no money moved."
  - "Two things the run found, fixed in solutionist-studio#1747 (merge it BEFORE this): the AI notice opened over the sample, and its 'I've read this' was refused and opened the plan sheet; and an achievement toast fired for the made-up contacts. Merge order: #1747, then this, on a Thursday (the review: Dec 3)."
  - "Kevin, 2026-11-28: three doors, no one forced through a demo. The website's Choose a plan (#2145, intent=plan) makes the sample open on the plan sheet (#1747), so the default here never holds anyone back from paying."
  - "The test account stays in production: sample.test@mysolutionist.app, home 7df03623 'M-11 Tester Church' plus its sample. Delete it from Mission Control when done, or keep it for the next run-through."
  - "(Before the run) NO SAMPLE CHURCH HAD EVER BEEN MADE IN PRODUCTION. Read 2026-11-28 (Management API, read-only): businesses.is_sample and sample_of exist, 0 sample rows. The tester run-through planned for 2026-11-20 never happened. The guards are all tested (BE-3's 'nothing is ever sent' suite and the rest pass), but the first real seed, Chief's ten questions and the ending at checkout run for the first time on the first church that signs up after this merges. Recommended before merging: one tester signup with CHURCH_SAMPLE_TESTERS (set on both services) while the switch is still test, or check step 3 right after merge with CHURCH_SAMPLE=off ready on Railway."
  - "CHURCH_SAMPLE is not set on either Railway service today (read 2026-11-28), so this code default is what opens it. CHURCH_SAMPLE=off on both services (kmj-intake-server and kmj-intake-worker) closes it with no deploy."
  - "Step 3, a brand-new signup in the browser (no trial words, the sample opens, Start your own church reaches checkout), is after merge."
  - "The sample's way out is 'Start your own church' (the bar's button and the sheet), the wording Kevin approved in the 2026-11-14 mock. KAI's brief said 'Set up our church'. I didn't change approved wording on my own."
decisions:
  - "sample_church.mode() defaults to on. off: a new church meets its plan screen first (the module docstring said 'no-card trial', which stopped being true on 2026-11-16). test: testers only, as before."
  - "What the default opens, already built (BE-1..5, FE-1..4) and unchanged here: signup makes the church (the home) plus a private, inactive sample row seeded with Grace Street Fellowship; /billing/access answers state 'sample'; the app's bar says it is a sample church and offers 'Start your own church'; the sheet's plans run checkout for the HOME; the paid webhook ends the sample and opens the first-run arc. The real account stays pay-first: the home is locked/no_subscription and never gets a trial (no_card_trial.eligible says church_sample/church)."
  - "Nothing is sent from a sample: the write guard 409s every POST naming a sample (sample_church_guard), the send seams refuse a sample business, MADE_UP_RECIPIENT_GUARD blocks the made-up addresses, and every scheduled job is classified (test_sample_church_no_sends). The sample's welcome and its day-3 note go to the real owner about their own account, as BE-5 built them."
  - "Founding places: church_founding.taken() already skipped is_sample rows, and a place is claimed only by a paid, active church subscription (the webhook), which a sample can't have because checkout runs for the home. claim() now also refuses an is_sample row, so a sample never takes a place even if a subscription ever named one. Pinned in test_church_founding."
  - "Tests that meant 'a church outside the sample' and leaned on the old default now say CHURCH_SAMPLE=off (test_churches_no_trial's autouse fixture). conftest still starts every test with the sample columns 'not there yet', so nothing else changes in the suite."
related: [2026-11-28-church-pages-no-trial-words.md, 2026-11-15-sample-church-be1.md, 2026-11-15-sample-church-be3.md, 2026-11-15-sample-church-be5.md, 2026-11-16-churches-no-trial.md]
---
Overlaps: read `worklog/` in both repos. The sample church was built
2026-11-14..16 (BE-1..5, FE-1..4) and shipped inert at CHURCH_SAMPLE=test.
The church pages' honest words (no trial) are the sibling PR from today
(church-pages-no-trial-words). Once both are merged, the church pages' Start
buttons read "See the sample church". The app half (the What's New line, and
the signup line for when the switch is off) is a solutionist-studio PR from
the same session.
