-- How a class looks to its students (2026-12-10). Kevin, on the four looks
-- drawn for the student view: "keep these options you made as what a church
-- can choose from as style and then they can change colors if they want.
-- for our church specific, use paper for new members".
--
-- academy_courses.look: the look the owner picks in Course setup
-- (solutionist-studio src/core/lib/classLook.ts):
--   {"style": "brand" | "paper" | "glass" | "gold",
--    "accent": "#rrggbb" (optional), "ground": "#rrggbb" (optional),
--    "text": "regular" | "large", "student_switch": true | false}
-- Null is the brand look every class wore before, so nothing changes for any
-- class until its owner picks one. The owner writes it through the owner's
-- own policies, like every other Course setup choice; a small object only.
--
-- academy_class_look(token): the student's classroom reads the look by its
-- class link, beside academy_classroom, which is left exactly as it is. The
-- same rule as academy_classroom (an active or completed enrollment in a
-- published class), but anything else answers null, never an error, so a
-- classroom always opens; the app then wears the brand look. Until this file
-- is applied the app does the same (the call fails and is ignored, and
-- Course setup doesn't show the setting), so the frontend can merge first.
--
-- No policy is added or changed. One transaction, lock_timeout 5s, safe to
-- run twice, ends with NOTIFY pgrst. Applied by hand like every APPLY file.
--
-- Check after (expected: jsonb | true | true | false):
--   select (select data_type from information_schema.columns
--            where table_schema = 'public' and table_name = 'academy_courses' and column_name = 'look') as look_type,
--          exists (select 1 from pg_constraint where conname = 'academy_courses_look_shape') as shape_check,
--          has_function_privilege('anon', 'public.academy_class_look(uuid)', 'execute') as anon_reads_look,
--          public.academy_class_look('00000000-0000-0000-0000-000000000000') is not null as unknown_link_has_look;
--
-- Rollback:
--   drop function if exists public.academy_class_look(uuid);
--   alter table public.academy_courses drop column if exists look;

begin;
set local lock_timeout = '5s';

alter table public.academy_courses add column if not exists look jsonb;
comment on column public.academy_courses.look is
  'How the class looks to its students (Course setup; solutionist-studio lib/classLook.ts). Null = the brand look.';

do $$
begin
  if not exists (select 1 from pg_constraint
                  where conname = 'academy_courses_look_shape'
                    and conrelid = 'public.academy_courses'::regclass) then
    alter table public.academy_courses add constraint academy_courses_look_shape
      check (look is null or (jsonb_typeof(look) = 'object' and pg_column_size(look) <= 1024));
  end if;
end $$;

create or replace function public.academy_class_look(p_token uuid)
returns jsonb language sql stable security definer set search_path to 'public', 'pg_temp' as $$
  select c.look
    from public.academy_enrollments e
    join public.academy_courses c on c.id = e.course_id and c.business_id = e.business_id
   where e.portal_token = p_token
     and e.status in ('active', 'completed')
     and c.status = 'published'
   limit 1
$$;
revoke all on function public.academy_class_look(uuid) from public;
grant execute on function public.academy_class_look(uuid) to anon, authenticated, service_role;

commit;

notify pgrst, 'reload schema';
