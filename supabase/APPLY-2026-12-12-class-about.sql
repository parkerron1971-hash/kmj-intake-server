-- What kind of class this is (2026-12-12). Kevin: "when classes are seen
-- through the link, there is details of the type of class it is. make sure
-- that the system is properly flowing to reveal that level of information."
--
-- academy_courses.about: the three things the church picks in Course setup
-- (solutionist-studio src/core/lib/classAbout.ts; academy_site.about_of):
--   {"type": "Discipleship",                      -- the kind of class, 60 characters
--    "meets": "online_self" | "online_live" | "in_person" | "hybrid",
--    "where": "Fellowship Hall",                   -- when it meets in person, 200
--    "for": "New believers"}                       -- who it's for, 160
-- Every key is optional. Null (every class today) says only what the class
-- itself shows: its lessons, minutes, workbook pages and checks, how it's
-- finished and how people join. The owner writes it through the owner's own
-- policies, like every other Course setup choice; someone over teachers
-- through academy_lead (_about checks the shape). A small object only.
--
-- academy_class_about(token): the student's classroom reads it by its class
-- link, beside academy_classroom, which is left exactly as it is. The same
-- rule as academy_classroom (an active or completed enrollment in a published
-- class); anything else answers null, never an error, so a classroom always
-- opens. Until this file is applied the classroom shows what it already
-- knows (the call fails and is ignored). Apply it BEFORE the backend change
-- merges: the server's class pages and Course setup read the column.
--
-- No policy is added or changed. One transaction, lock_timeout 5s, safe to
-- run twice, ends with NOTIFY pgrst. Applied by hand like every APPLY file.
--
-- Check after (expected: jsonb | true | true | true):
--   select (select data_type from information_schema.columns
--            where table_schema = 'public' and table_name = 'academy_courses' and column_name = 'about') as about_type,
--          exists (select 1 from pg_constraint where conname = 'academy_courses_about_shape') as shape_check,
--          has_function_privilege('anon', 'public.academy_class_about(uuid)', 'execute') as anon_reads_about,
--          public.academy_class_about('00000000-0000-0000-0000-000000000000') is null as unknown_link_is_null;
--
-- Rollback:
--   drop function if exists public.academy_class_about(uuid);
--   alter table public.academy_courses drop column if exists about;

begin;
set local lock_timeout = '5s';

alter table public.academy_courses add column if not exists about jsonb;
comment on column public.academy_courses.about is
  'What kind of class it is (Course setup; solutionist-studio lib/classAbout.ts): {type, meets, where, for}. Null = only what the class shows.';

do $$
begin
  if not exists (select 1 from pg_constraint
                  where conname = 'academy_courses_about_shape'
                    and conrelid = 'public.academy_courses'::regclass) then
    alter table public.academy_courses add constraint academy_courses_about_shape
      check (about is null or (jsonb_typeof(about) = 'object' and pg_column_size(about) <= 1024));
  end if;
end $$;

create or replace function public.academy_class_about(p_token uuid)
returns jsonb language sql stable security definer set search_path to 'public', 'pg_temp' as $$
  select jsonb_build_object('about', c.about, 'private', coalesce(c.private, false),
                            'self_join', c.self_join, 'drip_mode', c.drip_mode,
                            'passing_grade', c.passing_grade)
    from public.academy_enrollments e
    join public.academy_courses c on c.id = e.course_id and c.business_id = e.business_id
   where e.portal_token = p_token
     and e.status in ('active', 'completed')
     and c.status = 'published'
   limit 1
$$;
revoke all on function public.academy_class_about(uuid) from public;
grant execute on function public.academy_class_about(uuid) to anon, authenticated, service_role;

commit;

notify pgrst, 'reload schema';
