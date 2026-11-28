---
title: No longer on staff - archive, restore and delete for a person and a contractor (server)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, via KAI, 2026-11-28: "Pay staff has no Archive or Delete for a person. ARCHIVE (the normal one): No longer on staff. Ask for the last day worked, then mark them inactive... every past run, stub, W-2 and 1099 stays... You can Restore them. DELETE only when they have NO pay runs, stubs or paid bills... The same for Contractors... Owner and admin only, through the existing money gate; tests for both and for the refusal."'
status: in review
prs: [kmj-intake-server (this PR), solutionist-studio (the app half)]
migrations: [supabase/APPLY-2026-11-28-contractors-archive.sql (NOT APPLIED)]
left_undone:
  - "APPLY-2026-11-28-contractors-archive.sql is staged for Kevin, not applied. Until he runs it, archiving a contractor answers 503 'Archiving contractors is being switched on.' Archiving a person on staff needs nothing new."
decisions:
  - "A person: POST /payroll/employees/{id}/archive {last_day} marks them 'terminated' (the existing status) with termination_date = their last day. They leave new pay runs (create_run takes status=active) and the year-end not-paid-yet check (_unpaid_staff takes active), and their runs, lines, statements and W-2 stay. The last day must be a real date, not before their first day, and not in the future (tomorrow is allowed, for a church west of UTC). POST .../restore puts them back (active, no last day)."
  - "DELETE /payroll/employees/{id} only for someone added by mistake: never on any pay run (a draft too: a pay line goes with its person, pay_run_items ON DELETE CASCADE), and no Housing allowance names them (that's a board designation, kept). The refusal says: 'They've been paid, so archive them instead: pay records must be kept.' (approved or paid run), or 'They're on a pay run, so archive them instead.' A check that can't be read is a 503, never a delete. Housing not switched on (table missing) counts as no housing record."
  - "A contractor: POST /contractors/{id}/archive {last_day?} sets contractors.archived_on (today when no day is given); /restore clears it. DELETE /contractors/{id} is refused when they were paid (a paid bill or any outbound transfer), when a bill still names them (bills.contractor_id is ON DELETE SET NULL, so deleting would quietly drop that bill from their 1099), or when they have a Stripe payout account. The 1099 summary reads bills, never archived_on, so an archived contractor's 1099 is unchanged."
  - "All six doors are the owner's or an Admin's: _access at 'admin', through church_money_gate.require_pay_records first, so a manager (even with a Work tick), a viewer, the accountant and a stranger are refused. The existing PATCH /payroll/employees/{id} now asks admin too when it changes status, so a manager can't take someone off staff through the edit."
  - "docs/MIGRATIONS.md: APPLY-2026-11-19-payroll-deposits.sql is APPLIED 2026-11-28 (Kevin ran it in the SQL editor; checked after, read-only: both tables, RLS on, 0 policies, no browser reads, service role writes, the key check takes the 941 and 944 keys, 0 rows, guard at 45 with payroll). Its test now finds its own row (it used to find the 11-20 row that also names the file)."
related: [2026-11-19-payroll-free-version.md, 2026-11-27-accountant-reads-payroll.md, 2026-11-27-bills-linked-to-contractors.md]
---
`payroll_router.py` (archive, restore, delete, PATCH status at admin),
`contractors_router.py` (archive, restore, delete), the migration, the ledger.
Tests: `__tests__/test_staff_archive.py` (27: archive keeps every line and
the W-2, leaves new runs and the not-paid-yet check, restore, the last-day
checks, delete for someone never paid, refused once paid, on a draft run, with
a housing allowance, on a failed read; the owner or an Admin only, a manager
with a Work tick refused through the edit too; another church's person; ids;
the contractor archive keeps their bills; delete refused when paid, a transfer,
a bill names them, a Stripe account; before the column; the migration is one
safe column). Rehearsed: removing the PATCH status gate turns the manager
test red.
