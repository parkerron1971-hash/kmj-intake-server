-- APPLY-2026-12-07-own-events.sql
-- A login's own timed events: a meeting of their own on their calendar at its time (own_events.py; OWN_EVENTS,
-- default off). Kevin's fourteenth test call (2026-12-07): "Put a staff meeting on my calendar for tomorrow at
-- 7 PM" made a task, which the calendar shows all day at midnight with the time only in its title. Kevin said yes
-- to the proposal (KAI's review chief-progress.md, "Live: call 14").
--
-- One new table, public.own_events:
--   * the server writes every row with the service role and the login it verified on the turn; no login writes
--     through the API (insert, update and delete are not granted to anon or authenticated);
--   * a signed-in login reads ITS OWN rows and nothing else: user_id = auth.uid(). There is no cross-table check in
--     the policy, so it cannot recurse (docs/RLS_MODEL.md rule 2) and nothing is open to everyone (rule 3);
--   * a cancel keeps the row (cancelled_at), so it can be undone; ends_at may be empty (an hour on the calendar);
--   * a business's or a person's rows go with them (cascade).
--
-- Safe to apply before the code ships and safe to apply twice. Until OWN_EVENTS is on, nothing reads or writes it.
--
-- CHECK BEFORE (expect: no table):
--   select to_regclass('public.own_events');

begin;
set local lock_timeout = '5s';
set local statement_timeout = '30s';

create table if not exists public.own_events (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null check (char_length(btrim(title)) between 1 and 200),
  starts_at timestamptz not null,
  ends_at timestamptz,
  location text check (location is null or char_length(location) <= 300),
  notes text check (notes is null or char_length(notes) <= 2000),
  cancelled_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint own_events_ends_after_start check (ends_at is null or ends_at > starts_at)
);

comment on table public.own_events is
  'A login''s own timed events (own_events.py, OWN_EVENTS): written by the server only, with the login it verified; '
  'each login reads its own rows and nothing else. A cancel keeps the row (cancelled_at); no end time is an hour.';

-- The one read: a login's events in a window, not cancelled. The other two serve the cascades: a business deleted,
-- and a login removed (its cancelled rows too, which the partial index leaves out).
create index if not exists own_events_login_window
  on public.own_events (user_id, business_id, starts_at) where cancelled_at is null;
create index if not exists own_events_business
  on public.own_events (business_id);
create index if not exists own_events_user
  on public.own_events (user_id);

alter table public.own_events enable row level security;
revoke all on public.own_events from anon, authenticated;
grant select on public.own_events to authenticated;
grant all on public.own_events to service_role;

drop policy if exists own_events_own_read on public.own_events;
create policy own_events_own_read on public.own_events
  for select to authenticated using (user_id = (select auth.uid()));

notify pgrst, 'reload schema';
commit;

-- CHECK AFTER (expect: the table; one policy, own_events_own_read SELECT; RLS on; authenticated may only select):
--   select to_regclass('public.own_events');
--   select policyname, cmd, roles from pg_policies where schemaname = 'public' and tablename = 'own_events';
--   select relrowsecurity from pg_class where oid = 'public.own_events'::regclass;
--   select grantee, privilege_type from information_schema.role_table_grants
--    where table_schema = 'public' and table_name = 'own_events' order by 1, 2;
--   select indexname from pg_indexes where schemaname = 'public' and tablename = 'own_events' order by 1;
--     (expect four: own_events_business, own_events_login_window, own_events_pkey, own_events_user)
--
-- ROLLBACK:
--   1. Railway, BOTH services (kmj-intake-server and kmj-intake-worker): OWN_EVENTS=off (the default). Chief has
--      no verbs, the read route answers 404 and the app shows none; the rows stay, unread.
--   2. Only if the table must go as well (every login's own events with it):
--      begin; drop table if exists public.own_events; notify pgrst, 'reload schema'; commit;
