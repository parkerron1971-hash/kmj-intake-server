---
title: "A cancel flow: asked why, offered a pause or a smaller plan, Kevin told on every cancel; a paused church is read-only (server half)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: "A CANCEL FLOW. When a church cancels from Billing: ask why (a short list plus a note, optional); offer a PAUSE (1-3 months) or a smaller plan; then cancel at the period end. Record the reason, so Mission Control shows the reasons. Alert Kevin on every cancel, with the reason. Then, the same day: Kevin decided PAUSE WITH LIMITS, a paused church is essentially read-only, enforced on the server with one central check, with a banner and Resume now; Kevin can pause or unpause from Mission Control."
status: in progress
prs: [kmj-intake-server#2171]
migrations: [supabase/APPLY-2026-11-30-plan-cancellations.sql (not applied)]
left_undone: ["THE APP is solutionist-studio#1756 (open, not yet looked at in a browser): the Billing cancel sheet, the paused banner with Resume now, the app's read-only guard, and Mission Control's reasons card and pause/resume form. Mock: https://claude.ai/artifact/4o6uYt36oQQLPnqvF9QPVV", "writes the app makes straight to Supabase (not through this server) are not stopped by the server check: the app's own guard holds them (solutionist-studio#1756, lib/planPause), which a determined owner could get round; the only hard stop would be a database trigger on the tenant tables (a migration nobody has written)", "a write whose request names no business (the id only on the row it edits) passes the write wall, the same gap the sample church's wall has", "apply supabase/APPLY-2026-11-30-plan-cancellations.sql: until then a pause answers 503 and Mission Control's list is empty", "CANCEL_FLOW=on on both services on a Thursday, with the What's New entry and the Help Center card, once the screen ships (default owner)", "account-2 cross-review before merge", "not proved live: no real subscription was cancelled, paused or resumed; Resume now's charge (billing_cycle_anchor now, error_if_incomplete) and writing cancellation_details were not tried against the live Stripe API"]
decisions: ["Kevin 2026-11-30: a paused church is read-only. Still works: giving (the give page, checkout, recorded gifts, statements), the public website as it stands, reading and exporting everything, Billing. Stops: Chief and all AI, outgoing texts and emails (the platform's own billing and account mail still goes), adding or editing anything, inviting office logins, clips and live streaming, website edits, the bank-feed sync, kids check-in", "one central check, plan_pause.py, over one server-only row a church (plan_pauses): every stopped thing asks it", "the read-only window is the unpaid months: it starts the day the paid period ends and ends the day the next bill is due, by time, with nothing to run; a church that pauses mid-period keeps everything until its period ends", "the pause row is written before Stripe is asked, and a pause that can't be recorded is refused (503): a pause nobody recorded would be free months", "Resume now inside the window turns the pause off, moves the billing day to today and charges the card for a new period; nothing changes unless the card takes it (402 with plain words)", "the write wall is the sample church's ASGI layer (sample_church_guard), now asking both; a paused church's kept write paths are a short list in plan_pause.KEPT", "giving is never broken: its paths are kept, and a receipt or statement sent while handling a gift goes out (plan_pause.keep_for_this_task)", "the refusal is 409 plan_paused with the banner's own sentence and the resume link, never a 402 (the app's 402 sells credits)", "PLAN_PAUSE_LIMITS=off turns every refusal off (the rollback)", "a pause is offered only on a plan paid monthly, paid up, once in twelve months; Kevin's own pause from Mission Control skips the once-a-year limit and the CANCEL_FLOW switch", "the reasons are Stripe's own eight feedback values, in church words: one list for the app, the portal and Stripe's cancellation_details", "every cancel is recorded and alerted whichever door: the routes at once, the Stripe portal and a plan Stripe ended from the webhook", "plan_cancellations.business_id has no foreign key: the reason has to outlive the church's row (excluded from the export with that reason); plan_pauses cascades with the business", "Chief never cancels, pauses or changes the plan: the routes are in chief_impact.json not_for_chief"]
related: [2026-11-28-church-win-back.md, 2026-11-28-card-failed-notice.md, 2026-11-28-cancel-on-delete.md, 2026-11-30-renewal-reminders.md]
---
`plan_cancel.py`: routes under `/billing/cancel` (owner only): `GET
/options`, `POST` (cancel at the period end with the reason), `POST /pause`,
`POST /smaller`, `POST /keep` (take a cancel or pause back; inside a pause
it is Resume now). Behind `CANCEL_FLOW=off|owner|on`, default `owner`.
Kevin's own doors: `POST /platform/billing/pause` and `/resume`, and `GET
/platform/billing/cancellations` (the reasons).

`plan_pause.py` is the one check behind "a paused church is read-only".
Where it is asked:

- the write wall (`sample_church_guard.py`): any write that names a paused
  church, outside the kept paths, answers 409 `plan_paused`;
- AI: `billing_limits.require_units` and `chief_can_send`, `ai_proxy`,
  `chief_keep_warm`;
- sends: `twilio_sms.send_sms`, `email_sender.send_via_resend`,
  `church_mail`;
- `clip_finder`, `video_studio_worker`, the stream relay's key check,
  Plaid's `_sync_transactions_for_item`, `kids_station.station_from_token`.

`/billing/access` carries `pause` (state, dates, the banner's sentence) so
the app can show it on every page.

Every cancel, pause and smaller plan is a row in `plan_cancellations`, and
Kevin gets one alert with the plan, the day and the reason. The webhook
covers the Stripe portal, a late reason, a cancel taken back and a plan
ending (which also closes its pause). The win-back note (#2149) is
untouched.

Before building more here: read `plan_pause.KEPT` before adding a route a
paused church must still reach, and call `plan_pause.skip` or `refuse`
from any new thing that sends, spends or streams.

M-12 review, Part 2 (W5), fixed in this PR:

- Must-fix 1, child safety: a paused church could not release a child at
  pickup. The pause check is out of `station_from_token`; only the three
  routes that start a NEW check-in ask (`no_new_checkins_while_paused`),
  and the office's `/kids/checkout` and `/kids/checkins` are kept paths.
- Must-fix 2: a Stripe timeout could leave a church billed and locked, or
  paid and locked. `start_pause` and `resume` now catch every exception,
  re-read the subscription and set the row from what Stripe really holds;
  when neither answer can be read the church is left unlocked and Kevin
  gets a "Check Stripe" alert.
- Must-fix 3: background AI had no pause check. It is now in the one seam
  every job calls through (`llm_call._sample_refused` and its async twin)
  and in `spend_guard.over_budget`; the voice and speech sockets, the
  transcription upload and the member's Listen ask for themselves.
- Should-fixes done: extra logins, extra storage and the move are refused
  while paused (`plan_pause.NOT_KEPT`); pause dates count from the plan's
  billing day, so a plan billed on the 31st isn't a short month behind
  Stripe; a pause lifted early in the Stripe dashboard closes the row; the
  pause memory is bounded, keeps "no pause" five minutes and stops asking
  for two minutes after a failed read; a platform pause is recorded as
  `platform`; a cancel taken back by pausing no longer marks the new pause
  row undone.

Still open, said in the PR: the write wall also lets a write through when
its body is over 256 KB, isn't JSON, nests the business id or leaves it
out for a route that falls back to the login's own church. Real read-only
needs a database trigger or an RLS `WITH CHECK`. Not done: clip and video
jobs for a paused church fail for good rather than being held; a card that
needs 3-D Secure on Resume now reads as "didn't take"; the Stripe portal
update overwrites hand-made edits on the one configuration Solutionist
made. For Kevin to decide: push notifications are not stopped; the member
app's own writes under `/my/*` are never refused; `plan_cancellations`
keeps the owner's note after the business is deleted.

After W5's GO (Part 3), one small change for the app's must-fix ("resuming
lifts the save refusals at once"): a paused row is remembered for 5
seconds, not 30, so another replica stops refusing a resumed church within
seconds; and `/billing/access` reads the pause fresh (`describe(...,
fresh=True)`), so the app is never told "paused" from a replica's memory
right after a resume. Two lines of behaviour and a test; W5 should glance.
