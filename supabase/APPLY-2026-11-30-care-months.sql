-- APPLY-2026-11-30-care-months.sql
-- The care month: a month on us for a church in a hard season (care_month.py).
--
-- Kevin, 2026-11-30: a church that says money is tight and has paid 12 or
-- more months gets its next month free, automatically; at 6 to 11 months a
-- person on the team decides. One in any twelve months. Every care month is
-- logged here: who, when, what it cost us (the bill it waived), whether it
-- was automatic or a person's decision, and by whom. Whether the church
-- stayed is read live from its plan, never stored.
--
-- The row is also the claim that makes granting idempotent: one per church
-- per bill (business_id, bill_date). A second tap or a retry lands on the
-- first row and changes nothing.
--
-- PLATFORM-level, server only: RLS on with no policies and the browser
-- roles revoked, like plan cancellations and the support team. Kevin and
-- the support team read it in Mission Control (/platform/billing/care).
-- business_id carries NO foreign key on purpose: the log of what we gave has
-- to outlive the church's row, so the name is kept beside it.
--
-- New table only, nothing existing touched, one transaction, safe twice.
-- The backend works before it: the church's screen reads "Tell us what's
-- happening" (eligibility can't be read, so nothing is automatic), a note
-- still becomes a ticket, and granting answers 503 "Care months are being
-- switched on".

begin;
set local lock_timeout = '5s';

create table if not exists public.care_months (
  id              uuid primary key default gen_random_uuid(),
  business_id     uuid not null,
  business_name   text,
  subscription_id text not null check (char_length(subscription_id) between 1 and 120),
  -- The day of the bill the care month covers.
  bill_date       date not null,
  granted_at      timestamptz not null default now(),
  granted_by      text not null check (granted_by in ('auto', 'person')),
  granted_by_user uuid,
  note            text check (note is null or char_length(note) <= 2000),
  -- What that bill would have been, in cents: what the care month cost us.
  cost_cents      integer not null default 0 check (cost_cents >= 0),
  plan            text check (plan is null or char_length(plan) <= 60),
  paid_months     integer check (paid_months is null or paid_months >= 0)
);

create unique index if not exists care_months_once
  on public.care_months (business_id, bill_date);
create index if not exists care_months_recent
  on public.care_months (granted_at desc);

alter table public.care_months enable row level security;
revoke all on public.care_months from public, anon, authenticated;
grant all on public.care_months to service_role;

commit;

notify pgrst, 'reload schema';

-- CHECK AFTER (read only):
--   select c.relrowsecurity as rls,
--          (select count(*) from pg_policies p where p.tablename = 'care_months') as policies,
--          has_table_privilege('authenticated', 'public.care_months', 'select') as browser_reads,
--          has_table_privilege('service_role', 'public.care_months', 'insert') as server_writes
--   from pg_class c where c.oid = 'public.care_months'::regclass;
--   expect: rls true, policies 0, browser_reads false, server_writes true
--
-- ROLLBACK (loses the log; a church could then be given a second care month
-- inside twelve months):
--   drop table if exists public.care_months;
