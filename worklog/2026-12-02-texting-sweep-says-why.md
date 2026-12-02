---
title: "The texting sweep says what it did in Railway's log, and a run that starts late still runs"
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI, after a church''s brand was approved and its campaign never sent: "open the small logging PR now (each sweep run logs what it checked and why it stopped, with no phone numbers or secrets), and fix the reason it silently skips that church if you can find it. DON''T submit the campaign by hand yet."'
status: PR open, merge on green with Kevin's confirm
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Why the campaign wasn't sent is not proven yet. Two causes fit, and this PR covers both: every 15-minute run missed APScheduler's one-second start window (sixteen jobs fire at that instant; the texting sweep is fifteenth), or Twilio refused the campaign and said so only to the worker's memory. The first run after deploy prints which: 'texting sweep: ed756afb brand_pending -> ...: <why>'."
  - "Merging this lets the sweep send that church's campaign on its next run if Twilio accepts it (the ~$15 vetting step). Kevin's yes on that comes first."
  - "Every other module logger with no handler of its own is just as invisible (platform_watchdog's ring on the root logger stops Python's last-resort printer). Only the texting loggers are fixed here; a root stream handler would surface them all and is its own change."
  - "The other fifteen 15-minute jobs keep APScheduler's one-second grace."
decisions:
  - "texting_isv.visible_logger(): the texting loggers get their own stderr handler, INFO and up, phone numbers masked to the last four in the formatter. They still propagate, so Mission Control's error ring keeps getting the warnings."
  - "advance() and _check() take a notes list; every way out adds why (couldn't read, no registration, sample church, a send under way, no brand on record, Twilio refused / paused / still in review / campaign sent / approved / not approved with Twilio's reasons, number set up or not)."
  - "_advance_and_say(): one line per registration per sweep run or status ping; a failure is said, never raised, and ends where it began (never counted as moved). sweep_tick says how many it found every run, so a run that never happens shows as a gap."
  - "The sweep job: misfire_grace_time=600, coalesce=True, max_instances=1, as the devotional jobs already do (a busy loop once cost a day's texts)."
related: [2026-11-13-church-texting-registration.md, 2026-10-11-isv-step-3.md, 2026-12-01-texting-form-plain-errors.md]
---
## What was found (2026-12-01/02, read-only)

- A church (ed756afb…) sent the first texting registration ever made through this code, 12-01 19:10 UTC.
  Twilio approved the business profile, the trust product and the brand at 19:11. The row stayed
  `brand_pending`, no campaign was made, and the worker's log said nothing about it for seven hours.
- Run from a laptop against production with every write blocked, the same sweep finds the registration and goes
  straight to sending the campaign. The worker has the same Twilio and Supabase keys as the web service, and its
  other jobs run. The campaign words pass Twilio's limits, and both policy pages answer 200.
- Why nothing showed: `platform_watchdog.attach_error_buffer()` puts a handler on the root logger, so Python's
  last-resort printer never runs. `texting_registration` and `texting_isv` had no handler of their own, so
  every warning (a refused campaign, a paused check, a failed sweep) reached only the worker's memory. APScheduler's
  own "run time ... was missed" warning goes the same way.

## What changed

- `texting_isv.py`: `masked()` and `visible_logger()`.
- `texting_registration.py`: notes in `advance()` / `_check()`, `_advance_and_say()`, one line per sweep run and
  per registration, the status ping logs the same way.
- `kmj_intake_automation.py`: the sweep job's misfire grace, coalesce and one instance at a time.

## Proof

`__tests__/test_texting_sweep_says_why.py` (new): the loggers print for themselves and still propagate; numbers
masked (ids, dates and Twilio codes left alone); a refused campaign, a sent one, a brand in review, an empty run, an
unreadable list, and every way out of `advance()` each say why; a failure is said and not counted; the ping says
what it did; the job's misfire settings. Two older stubs take the new `notes` argument
(`test_texting_registration.py`, `test_texting_own_number.py`). Every test file that touches the texting
modules, the scheduler or the watchdog: 777 passed.

After deploy: the worker's log shows `texting sweep: N registration(s) on their way` every 15 minutes and one
line for that church (ed756afb) saying where it went and why.

Rollback: revert this PR. No migration, no setting.
