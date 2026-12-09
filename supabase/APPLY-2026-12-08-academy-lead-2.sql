-- Someone over teachers runs a church's classes: the lesson move in one step, and the gradebook
-- (M-21 step 2, second part; CLASS_LEADS). NOT APPLIED: Kevin applies it.
--
-- Needs supabase/APPLY-2026-12-08-academy-lead.sql first (applied 2026-12-08): both functions below use its
-- academy_lead_course_ok(p_course, p_actor) check.
--
-- Two server-only copies of today's functions, with the login passed in (p_actor) in place of auth.uid(), the way
-- the first file's four copies are made. Only the "who is asking" line changes; the bodies are the live ones, read
-- from production on 2026-12-08:
--   academy_move_lesson_as(p_actor, p_lesson, p_other)   two lessons of one class swap places, in one step
--   academy_gradebook_as(p_actor, p_course)              the gradebook Course Studio reads
-- The server (academy_lead.py) decides who is over teachers before it calls them. The database still refuses anyone
-- who isn't the owner or an active Admin or Manager seat at the class's own church, and a private class the login
-- doesn't teach (academy_lead_course_ok).
--
-- Nothing else changes: no table, rule, row or existing function. Only the service role may run the new functions;
-- the transaction stops before commit if anon or a signed-in login could run any of them.
--
-- CHECK BEFORE (expect two nulls, then two names):
--   select to_regprocedure('public.academy_move_lesson_as(uuid,uuid,uuid)'),
--          to_regprocedure('public.academy_gradebook_as(uuid,uuid)');
--   select to_regprocedure('public.academy_lead_course_ok(uuid,uuid)'), to_regprocedure('public.academy_grade_result(uuid)');

begin;
set local lock_timeout = '5s';
set local statement_timeout = '30s';

create or replace function public.academy_move_lesson_as(p_actor uuid, p_lesson uuid, p_other uuid)
 returns void
 language plpgsql
 security definer
 set search_path to 'public', 'pg_temp'
as $fn$
declare a public.academy_lessons; b public.academy_lessons;
begin
  if p_lesson=p_other then return; end if;
  perform 1 from public.academy_lessons where id in (p_lesson,p_other) order by id for update;
  select * into a from public.academy_lessons where id=p_lesson;
  select * into b from public.academy_lessons where id=p_other;
  if a.id is null or b.id is null or a.course_id<>b.course_id or a.business_id<>b.business_id
     or not public.academy_lead_course_ok(a.course_id, p_actor) then raise exception 'Not authorized'; end if;
  update public.academy_lessons set sort_order=case when id=a.id then b.sort_order else a.sort_order end where id in(a.id,b.id);
end;
$fn$;

create or replace function public.academy_gradebook_as(p_actor uuid, p_course uuid)
 returns jsonb
 language plpgsql
 stable security definer
 set search_path to 'public', 'pg_temp'
as $fn$
begin
  if not public.academy_lead_course_ok(p_course, p_actor) then raise exception 'Not authorized'; end if;
  return coalesce((select jsonb_agg(jsonb_build_object('id',e.id,'name',coalesce(ct.name,'Student'),'status',e.status,'result',public.academy_grade_result(e.id)) order by ct.name,e.id)
    from public.academy_enrollments e join public.academy_courses c on c.id=e.course_id and c.business_id=e.business_id join public.contacts ct on ct.id=e.contact_id where e.course_id=p_course),'[]');
end;
$fn$;

revoke all on function public.academy_move_lesson_as(uuid, uuid, uuid) from public, anon, authenticated;
grant execute on function public.academy_move_lesson_as(uuid, uuid, uuid) to service_role;
revoke all on function public.academy_gradebook_as(uuid, uuid) from public, anon, authenticated;
grant execute on function public.academy_gradebook_as(uuid, uuid) to service_role;

-- Stop before commit if anon or a signed-in login can run any server-only class function (these two and the
-- first file's six).
do $$
declare open_to text;
begin
  select string_agg(p.proname, ', ' order by p.proname) into open_to
    from pg_proc p
   where p.pronamespace = 'public'::regnamespace
     and p.proname in ('academy_move_lesson_as', 'academy_gradebook_as', 'academy_author_as', 'academy_inspect_as',
                       'academy_save_deck_as', 'academy_grade_work_as', 'academy_lead_actor_ok', 'academy_lead_course_ok')
     and (has_function_privilege('anon', p.oid, 'execute') or has_function_privilege('authenticated', p.oid, 'execute'));
  if open_to is not null then
    raise exception 'Open to signed-in logins, nothing changed: %', open_to;
  end if;
end $$;

notify pgrst, 'reload schema';
commit;

-- CHECK AFTER
--   1. Only the service role (expect two rows: anon false, authenticated false, service_role true):
--        select p.proname,
--               has_function_privilege('anon', p.oid, 'execute') as anon,
--               has_function_privilege('authenticated', p.oid, 'execute') as authenticated,
--               has_function_privilege('service_role', p.oid, 'execute') as service_role
--          from pg_proc p where p.pronamespace = 'public'::regnamespace
--           and p.proname in ('academy_move_lesson_as', 'academy_gradebook_as') order by 1;
--   2. The live functions are untouched (the same md5 as before you ran this):
--        select proname, md5(pg_get_functiondef(oid)) from pg_proc where pronamespace = 'public'::regnamespace
--          and proname in ('academy_move_lesson', 'academy_gradebook') order by 1;
--
-- ROLLBACK:
--   The server answers "not ready yet" for the move and the gradebook without these, so dropping them is safe:
--      begin;
--      drop function if exists public.academy_gradebook_as(uuid, uuid);
--      drop function if exists public.academy_move_lesson_as(uuid, uuid, uuid);
--      notify pgrst, 'reload schema';
--      commit;
