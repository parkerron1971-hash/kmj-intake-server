-- APPLY-2026-11-28-support-team.sql
-- The support team: the people who answer tickets, and who has which one.
--
-- Support was one person, so nothing needed a name. Kevin's wife is joining
-- (Kevin, 2026-11-28), and two people answering one queue need two things
-- the queue didn't have: a list of who is on the team (every new ticket
-- emails each of them), and a mark on each ticket saying who has it.
--
-- support_team is PLATFORM-level, not per-business: these are Solutionist's
-- own people, not a church's staff. Service-role only, RLS on with no
-- policies, the same posture as support_triage and dev_tasks: the owner
-- manages it in Mission Control through /platform/support/team
-- (require_owner), and no tenant login can read a support person's email.
--
-- The assignment lives on support_triage (operator-only), NOT on
-- support_tickets: that row is tenant-readable, and who on our side has a
-- ticket is ours to know.
--
-- Idempotent; apply after merge.

create table if not exists public.support_team (
  id          uuid primary key default gen_random_uuid(),
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  name        text not null check (char_length(btrim(name)) between 1 and 80),
  email       text not null check (email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  -- Off = kept on old assignments, but gets no new-ticket emails and is not
  -- offered when assigning.
  active      boolean not null default true
);

create unique index if not exists support_team_email_key
  on public.support_team (lower(email));

alter table public.support_team enable row level security;
revoke all on public.support_team from anon, authenticated;

-- updated_at, with the shared trigger function (redefined safely so apply
-- order cannot matter; the support-tickets migration defines it too).
create or replace function public.set_updated_at_timestamp()
returns trigger language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists support_team_updated_at on public.support_team;
create trigger support_team_updated_at
  before update on public.support_team
  for each row execute function public.set_updated_at_timestamp();

-- Who has the ticket. A person removed from the team lets go of their
-- tickets (set null) rather than blocking the removal.
alter table public.support_triage
  add column if not exists assigned_to uuid
    references public.support_team(id) on delete set null,
  add column if not exists assigned_at timestamptz;

create index if not exists support_triage_assigned_idx
  on public.support_triage (assigned_to)
  where assigned_to is not null;
