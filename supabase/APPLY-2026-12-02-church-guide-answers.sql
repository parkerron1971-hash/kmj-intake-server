-- APPLY-2026-12-02-church-guide-answers.sql
--
-- A church's own answers to its guidebook's guided questions (M-15). Kevin,
-- 2026-12-02, approving the guidebook: team leaders' church notes are "yes,
-- but structured": each chapter has four guided questions, asked when a role
-- is given or the system first opens, and the answers fill the chapter's "At
-- our church" part for people and for Chief. No free-for-all editing. It is
-- the "small notes table" the playbooks planned, so one table serves both.
--
-- church_guide_answers (server-only: RLS on, no policies, browser roles
-- revoked): one row an answer.
--   chapter       the guidebook chapter's id (guidebook/church/<id>.md)
--   question_id   the question's id inside that chapter
--   for_kind      church | team | group: who the question is for
--   for_id        the team's or group's id; '' for the whole church
--   answer        the answer as kept: text (at most 300 characters), a time
--                 ("09:15"), one of the question's choices, yes/no, a
--                 number, a list of days, or a person's contacts id (never
--                 their details)
--   language      en | es (the Spanish setup, later; today always en)
--   answered_by   the login that saved it
--   answered_name the name it showed as then ("Della's answer")
--   answered_at   when
-- One answer per question per team (or the church) per language: a new
-- answer replaces the old one.
--
-- Why server-only: church_guide_answers.py checks who may answer what (the
-- pastor and Admins any chapter, a Manager its chapters, a leader only its
-- own team or group) before it reads or writes with the service role. No app
-- login reads the table, so there is no policy (docs/RLS_MODEL.md).
--
-- Until this is applied, the guidebook reads the same as today (no answers)
-- and a save answers 503 ("needs one more update"), so the backend can merge
-- first.
--
-- One new table, one trigger that keeps a team's answer inside its own
-- church, one transaction, lock_timeout 5s, safe to run twice, nothing
-- dropped, no existing table touched. Apply any time.
begin;

set local lock_timeout = '5s';

create table if not exists public.church_guide_answers(
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  chapter text not null check (chapter ~ '^[a-z]+(-[a-z]+)*$' and char_length(chapter) <= 40),
  question_id text not null check (question_id ~ '^[a-z0-9]+(-[a-z0-9]+)*$' and char_length(question_id) <= 40),
  for_kind text not null default 'church' check (for_kind in ('church', 'team', 'group')),
  for_id text not null default '' check (char_length(for_id) <= 40),
  answer jsonb not null check (octet_length(answer::text) <= 1200),
  language text not null default 'en' check (language in ('en', 'es')),
  answered_by uuid,
  answered_name text not null default '' check (char_length(answered_name) <= 80),
  answered_at timestamptz not null default now(),
  constraint church_guide_answers_for_whole check ((for_kind = 'church') = (for_id = '')),
  constraint church_guide_answers_one unique (business_id, chapter, question_id, for_id, language)
);

create index if not exists church_guide_answers_chapter on public.church_guide_answers(business_id, chapter);

-- A team's or group's answer is about one of this church's groups.
create or replace function public.church_guide_answers_same_business() returns trigger
language plpgsql set search_path = public as $$
begin
  if new.for_id <> '' and not exists (
       select 1 from public.groups g where g.id::text = new.for_id and g.business_id = new.business_id) then
    raise exception 'That group is not in this business';
  end if;
  return new;
end $$;
revoke all on function public.church_guide_answers_same_business() from public, anon, authenticated;
drop trigger if exists church_guide_answers_same_business on public.church_guide_answers;
create trigger church_guide_answers_same_business before insert or update of business_id, for_id
  on public.church_guide_answers for each row execute function public.church_guide_answers_same_business();

alter table public.church_guide_answers enable row level security;
revoke all on public.church_guide_answers from public, anon, authenticated;
grant all on public.church_guide_answers to service_role;

comment on table public.church_guide_answers is
  'church_guide_answers.py: a church''s answers to its guidebook''s guided questions (M-15). Server-only.';

commit;

notify pgrst, 'reload schema';

-- Check:
--   select c.relrowsecurity,
--          (select count(*) from pg_policies p where p.schemaname = 'public' and p.tablename = c.relname) as policies,
--          has_table_privilege('authenticated', c.oid, 'select') as browser_reads,
--          has_table_privilege('anon', c.oid, 'select') as anon_reads,
--          has_table_privilege('service_role', c.oid, 'insert') as server_writes
--     from pg_class c where c.oid = 'public.church_guide_answers'::regclass;
--   -- 1 row: true, 0, false, false, true
--   select conname from pg_constraint where conrelid = 'public.church_guide_answers'::regclass order by 1;
--   -- church_guide_answers_for_whole, church_guide_answers_one, the column checks, the primary key and
--   -- the foreign key to businesses
--   select tgname from pg_trigger where tgrelid = 'public.church_guide_answers'::regclass and not tgisinternal;
--   -- church_guide_answers_same_business
--   select count(*) from public.church_guide_answers;   -- 0
--
-- Rollback (loses every church's answers; nothing else changes):
--   drop table if exists public.church_guide_answers;
--   drop function if exists public.church_guide_answers_same_business();
