-- APPLY-2026-12-02-church-role-courses.sql
--
-- Which course is which role's (M-15 PR 6, role courses). Kevin, 2026-12-02:
-- when someone is given a role, the system makes a short course from that
-- role's playbook in Classes & discipleship and enrolls them; built once per
-- role, per church; an edited course is never written over, and the course
-- list says when the playbook it came from has changed.
--
-- The course itself lives where every course does (academy_courses,
-- academy_lessons, academy_enrollments: no change to them). This table only
-- keeps, per church and role, the course made for it and a fingerprint of
-- what was written.
--
-- church_role_courses (server-only: RLS on, no policies, browser roles
-- revoked): one row a role.
--   role_key    the role at this church: role:<role key>, group:<group id>,
--               place:<serving position id>
--   course_id   the course made for it (deleting the course deletes the row,
--               so the next person given the role gets a fresh one)
--   kind        role | group | place
--   role_title  the playbook's title for it ("the role “Greeter”")
--   built_hash  a fingerprint of the lessons as written; the lessons reading
--               differently is the church's own edit, never written over
--   built_at    when
--
-- Why server-only: church_role_courses.py (a sweep every 30 minutes, and
-- GET /church/role-courses for Admins) reads and writes it with the service
-- role. No app login reads the table, so there is no policy
-- (docs/RLS_MODEL.md).
--
-- Until this is applied, nothing is built or enrolled (the sweep counts the
-- roles as waiting), so the backend can merge first.
--
-- One new table, one trigger that keeps a course inside its own church, one
-- transaction, lock_timeout 5s, safe to run twice, nothing dropped, no
-- existing table touched. Apply any time.
begin;
set local lock_timeout = '5s';

create table if not exists public.church_role_courses(
  business_id uuid not null references public.businesses(id) on delete cascade,
  role_key text not null check (role_key ~ '^(role|group|place):[A-Za-z0-9_-]+$' and char_length(role_key) <= 80),
  course_id uuid not null references public.academy_courses(id) on delete cascade,
  kind text not null check (kind in ('role', 'group', 'place')),
  role_title text not null default '' check (char_length(role_title) <= 200),
  built_hash text not null default '' check (char_length(built_hash) <= 64),
  built_at timestamptz not null default now(),
  primary key (business_id, role_key)
);

create index if not exists church_role_courses_course on public.church_role_courses(course_id);

-- The course is one of this church's.
create or replace function public.church_role_courses_same_business() returns trigger
language plpgsql set search_path = public as $$
begin
  if not exists (select 1 from public.academy_courses c where c.id = new.course_id and c.business_id = new.business_id) then
    raise exception 'That course is not in this business';
  end if;
  return new;
end $$;
revoke all on function public.church_role_courses_same_business() from public, anon, authenticated;
drop trigger if exists church_role_courses_same_business on public.church_role_courses;
create trigger church_role_courses_same_business before insert or update of business_id, course_id
  on public.church_role_courses for each row execute function public.church_role_courses_same_business();

alter table public.church_role_courses enable row level security;
revoke all on public.church_role_courses from public, anon, authenticated;
grant all on public.church_role_courses to service_role;

comment on table public.church_role_courses is
  'church_role_courses.py: the course made from each role''s playbook, per church (M-15). Server-only.';

commit;

notify pgrst, 'reload schema';

-- Check:
--   select c.relrowsecurity,
--          (select count(*) from pg_policies p where p.schemaname = 'public' and p.tablename = c.relname) as policies,
--          has_table_privilege('authenticated', c.oid, 'select') as browser_reads,
--          has_table_privilege('anon', c.oid, 'select') as anon_reads,
--          has_table_privilege('service_role', c.oid, 'insert') as server_writes
--     from pg_class c where c.oid = 'public.church_role_courses'::regclass;
--   -- 1 row: true, 0, false, false, true
--   select tgname from pg_trigger where tgrelid = 'public.church_role_courses'::regclass and not tgisinternal;
--   -- church_role_courses_same_business
--   select count(*) from public.church_role_courses;   -- 0
