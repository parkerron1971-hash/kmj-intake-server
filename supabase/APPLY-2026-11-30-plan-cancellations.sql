-- APPLY-2026-11-30-plan-cancellations.sql
-- Why a church cancelled, paused or took a smaller plan (plan_cancel.py).
--
-- A cancellation asked no reason and told nobody (M-10 customer journey,
-- "money problems happen silently"). The cancel flow now asks why (a short
-- list plus a note, both optional), offers a pause or a smaller plan first,
-- and writes what happened here, so Mission Control can show the reasons.
--
-- One row per thing that happened to a subscription:
--   cancel   the plan was set to end at the period end (the app or the
--            Stripe billing portal)
--   pause    payments were paused for 1 to 3 months instead
--   smaller  the church moved to the next plan down instead
--   ended    Stripe ended the plan (the period ran out, or the card kept
--            failing)
-- undone_at marks a cancel or a pause the church took back.
--
-- PLATFORM-level, server only: RLS on with no policies and the browser
-- roles revoked, the same posture as support_team and platform_updates.
-- Kevin reads it in Mission Control through /platform/billing/cancellations
-- (require_owner). business_id carries NO foreign key on purpose: the
-- reason a church left has to outlive the church's row (deleting a
-- business erases everything that references it), so the name is kept
-- beside it.
--
-- New tables only, nothing existing touched, one transaction, safe twice.
-- The backend works before it: the cancel, Kevin's alert and Stripe's own
-- cancellation_details all still happen; only this record and Mission
-- Control's list wait (the route answers applied: false). A PAUSE does wait
-- for it: with no plan_pauses table the pause routes answer 503 "Pausing is
-- being switched on", because a pause nobody recorded would be free months.

begin;
set local lock_timeout = '5s';

create table if not exists public.plan_cancellations (
  id              uuid primary key default gen_random_uuid(),
  created_at      timestamptz not null default now(),
  business_id     uuid not null,
  business_name   text,
  subscription_id text not null check (char_length(subscription_id) between 1 and 120),
  outcome         text not null check (outcome in ('cancel', 'pause', 'smaller', 'ended')),
  -- When it takes effect: the period end for a cancel or a smaller plan,
  -- the day payments start again for a pause, the day it ended for ended.
  ends_at         timestamptz not null,
  plan            text check (plan is null or char_length(plan) <= 60),
  term            text check (term is null or term in ('monthly', 'quarterly', 'yearly')),
  -- A key from plan_cancel.REASONS (Stripe's own feedback values), or null
  -- when none was given.
  reason          text check (reason is null or char_length(reason) <= 40),
  note            text check (note is null or char_length(note) <= 1000),
  -- app: the church, from Billing. portal: Stripe's billing portal.
  -- platform: Kevin, from Mission Control. stripe: Stripe ended the plan.
  source          text not null default 'app' check (source in ('app', 'portal', 'platform', 'stripe')),
  months          integer check (months is null or months between 1 and 12),
  by_user         uuid,
  undone_at       timestamptz
);

-- One row per subscription, outcome and effective time: the app and the
-- webhook both write a cancel, and the second write lands on the first.
create unique index if not exists plan_cancellations_once
  on public.plan_cancellations (subscription_id, outcome, ends_at);
create index if not exists plan_cancellations_recent
  on public.plan_cancellations (created_at desc);

alter table public.plan_cancellations enable row level security;
revoke all on public.plan_cancellations from public, anon, authenticated;
grant all on public.plan_cancellations to service_role;

-- A paused church is read-only (plan_pause.py; Kevin 2026-11-30, "pause with
-- limits"). One row a church: the window it is read-only for, from the day
-- its paid period ends (starts_at) to the day billing starts again (until).
-- Every stopped thing asks this table through plan_pause, and time decides:
-- nothing has to run when a pause ends. Server only, so a church can't lift
-- its own pause by writing to its own row; it goes with the business.
create table if not exists public.plan_pauses (
  business_id     uuid primary key references public.businesses(id) on delete cascade,
  created_at      timestamptz not null default now(),
  subscription_id text not null check (char_length(subscription_id) between 1 and 120),
  starts_at       timestamptz not null,
  until           timestamptz not null,
  months          integer not null check (months between 1 and 12),
  -- owner: from the cancel flow. platform: Kevin, from Mission Control.
  by              text not null default 'owner' check (by in ('owner', 'platform')),
  by_user         uuid,
  -- Closed early: resumed, taken_back, plan_ended, not_started.
  ended_at        timestamptz,
  ended_why       text check (ended_why is null or char_length(ended_why) <= 40),
  check (until > starts_at)
);

alter table public.plan_pauses enable row level security;
revoke all on public.plan_pauses from public, anon, authenticated;
grant all on public.plan_pauses to service_role;

commit;

notify pgrst, 'reload schema';

-- CHECK AFTER (read only):
--   select c.relrowsecurity as rls,
--          (select count(*) from pg_policies p where p.tablename = 'plan_cancellations') as policies,
--          has_table_privilege('authenticated', 'public.plan_cancellations', 'select') as browser_reads,
--          has_table_privilege('service_role', 'public.plan_cancellations', 'insert') as server_writes
--   from pg_class c where c.oid = 'public.plan_cancellations'::regclass;
--   expect: rls true, policies 0, browser_reads false, server_writes true
--
--   and the same four for 'plan_pauses' (expect the same answers).
--
-- ROLLBACK (loses the recorded reasons; a paused church is whole again at once):
--   drop table if exists public.plan_cancellations;
--   drop table if exists public.plan_pauses;
