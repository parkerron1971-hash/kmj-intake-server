-- APPLY-2026-12-08-academy-lead.sql
-- Someone over teachers runs a church's classes the way the owner does (academy_lead.py; M-21 step 2; CLASS_LEADS,
-- default off). Kevin, 2026-12-08: "i want anyone over teachers to be able to do this" (start a class, publish it,
-- enroll people), "and also we oversee teachers so being able to do what I am doing is important."
--
-- Most of it needs no database change: the server checks the rule and writes with the service role. Four things
-- lean on the database's own checks, and those functions say "the owner" (academy_author, academy_inspect) or
-- "this class's teacher" (academy_save_deck, academy_grade_work) through auth.uid(), which the service role
-- doesn't have. So this adds a copy of each that takes the login as p_actor:
--
--   academy_author_as(p_actor, p_business, p_request_key, p_document)        Chief's course writer
--   academy_inspect_as(p_business, p_course)                                   Chief's course reader
--   academy_save_deck_as(p_actor, p_lesson, p_slides, p_source_hash, p_revision)   a lesson's slides
--   academy_grade_work_as(p_actor, p_enrollment, p_lesson, p_score, p_feedback, p_updated_at)   a grade
--
-- and two checks they share:
--   academy_lead_actor_ok(p_business, p_actor): the owner, or an ACTIVE Admin or Manager seat at that business
--     (the server decides "over teachers", areas and the switch included; the database refuses anyone who
--     isn't even an Admin or Manager there, so a server mistake can't hand a class to a stranger);
--   academy_lead_course_ok(p_course, p_actor): that, for the class's own business, and a private class only for
--     the owner or one of its own teachers (a confirmed email on academy_teachers), as academy_can_teach reads it.
--
-- NONE OF THEM IS CALLABLE BY A SIGNED-IN LOGIN: execute is revoked from public, anon and authenticated and
-- granted to service_role only. No policy changes; academy_author, academy_inspect, academy_save_deck,
-- academy_grade_work and every academy table are untouched. The bodies are today's (read from production
-- 2026-12-08) with only the "who" lines changed and auth.uid() replaced by p_actor; nothing else differs.
--
-- Safe to apply before the code ships, and safe to apply twice. Until CLASS_LEADS is open, nothing calls them.
--
-- CHECK BEFORE (expect: six nulls):
--   select to_regprocedure('public.academy_author_as(uuid,uuid,text,jsonb)'),
--          to_regprocedure('public.academy_inspect_as(uuid,uuid)'),
--          to_regprocedure('public.academy_save_deck_as(uuid,uuid,jsonb,text,integer)'),
--          to_regprocedure('public.academy_grade_work_as(uuid,uuid,uuid,integer,text,timestamptz)'),
--          to_regprocedure('public.academy_lead_actor_ok(uuid,uuid)'),
--          to_regprocedure('public.academy_lead_course_ok(uuid,uuid)');

begin;
set local lock_timeout = '5s';
set local statement_timeout = '30s';

create or replace function public.academy_lead_actor_ok(p_business uuid, p_actor uuid)
 returns boolean
 language sql
 stable
 security definer
 set search_path to 'public', 'pg_temp'
as $fn$
  select p_actor is not null and p_business is not null and (
    exists(select 1 from public.businesses b where b.id = p_business and b.owner_id = p_actor)
    or exists(select 1 from public.business_users bu
               where bu.business_id = p_business and bu.user_id = p_actor
                 and bu.status = 'active' and bu.role in ('admin', 'manager')))
$fn$;

create or replace function public.academy_lead_course_ok(p_course uuid, p_actor uuid)
 returns boolean
 language sql
 stable
 security definer
 set search_path to 'public', 'pg_temp'
as $fn$
  select exists(
    select 1 from public.academy_courses c join public.businesses b on b.id = c.business_id
     where c.id = p_course
       and public.academy_lead_actor_ok(c.business_id, p_actor)
       and (not coalesce(c.private, false)
            or b.owner_id = p_actor
            or exists(select 1 from public.academy_teachers t join auth.users u on lower(u.email) = t.email
                       where t.course_id = c.id and u.id = p_actor and u.email_confirmed_at is not null)))
$fn$;

create or replace function public.academy_author_as(p_actor uuid, p_business uuid, p_request_key text,
                                                    p_document jsonb)
 returns jsonb
 language plpgsql
 security definer
 set search_path to 'public', 'pg_temp'
as $fn$
declare c academy_courses; l academy_lessons; item jsonb; d jsonb; q jsonb; r jsonb;
  prior academy_authoring_requests; result jsonb; ids jsonb='[]'; next_order integer; url text;
begin
  -- The server checked the rule (academy_lead.lead_for); the database checks the login is the owner or an
  -- active Admin or Manager seat here before anything else.
  if not public.academy_lead_actor_ok(p_business, p_actor) then raise exception 'Course not available for this account'; end if;
  -- Lock the business to serialize retries and concurrent append requests.
  perform 1 from businesses where id=p_business for update;
  if not found then raise exception 'Course not available for this account'; end if;
  if length(coalesce(p_request_key,'')) not between 1 and 160 or jsonb_typeof(p_document) is distinct from 'object' or octet_length(p_document::text)>500000 then raise exception 'Invalid course request'; end if;
  select * into prior from academy_authoring_requests where business_id=p_business and request_key=p_request_key;
  if found then
    if prior.payload<>p_document then raise exception 'Request key already used for different content'; end if;
    return prior.result;
  end if;
  if p_document ? 'course_id' then
    select * into c from academy_courses where id=(p_document->>'course_id')::uuid and business_id=p_business for update;
    if not found or not public.academy_lead_course_ok(c.id, p_actor) then raise exception 'Course not available for this account'; end if;
  else
    if length(trim(coalesce(p_document->>'title',''))) not between 1 and 240 then raise exception 'Give the course a title'; end if;
    insert into academy_courses(business_id,title,description,status) values(p_business,trim(p_document->>'title'),coalesce(p_document->>'description',''),'draft') returning * into c;
  end if;
  if p_document ? 'grading_mode' or p_document ? 'passing_grade' then
    if p_document ? 'grading_mode' and coalesce(p_document->>'grading_mode','') not in ('completion','percentage','letter') then raise exception 'Choose completion, percentage or letter grading'; end if;
    if p_document ? 'passing_grade' and (coalesce(p_document->>'passing_grade','') !~ '^[0-9]+$' or (p_document->>'passing_grade')::integer not between 1 and 100) then raise exception 'Passing grade must be 1 to 100'; end if;
    update academy_courses set grading_mode=coalesce(p_document->>'grading_mode',grading_mode),passing_grade=coalesce((p_document->>'passing_grade')::integer,passing_grade) where id=c.id returning * into c;
  end if;
  if jsonb_typeof(p_document->'lessons') is distinct from 'array' or jsonb_array_length(p_document->'lessons')>24 or (jsonb_array_length(p_document->'lessons')=0 and not (p_document ? 'course_id' and (p_document ? 'grading_mode' or p_document ? 'passing_grade'))) then raise exception 'Provide between 1 and 24 lessons'; end if;
  select coalesce(max(sort_order),-1)+1 into next_order from academy_lessons where course_id=c.id;
  for item in select value from jsonb_array_elements(p_document->'lessons') loop
    if jsonb_typeof(item) is distinct from 'object' then raise exception 'Each lesson must be an object'; end if;
    if item ? 'id' then
      select * into l from academy_lessons where id=(item->>'id')::uuid and course_id=c.id and business_id=p_business for update;
      if not found then raise exception 'Lesson not available in this course'; end if;
      if coalesce(item->>'revision','')<>md5(to_jsonb(l)::text) then raise exception 'Lesson changed. Read the latest lesson before editing'; end if;
    else
      l:=null;
    end if;
    item := coalesce(to_jsonb(l),'{}') || item;
    if length(trim(coalesce(item->>'title',''))) not between 1 and 240 then raise exception 'Give each lesson a title'; end if;
    if coalesce(item->>'lesson_type','lesson') not in ('lesson','video','reading','exercise') then raise exception 'Invalid lesson type'; end if;
    if coalesce((item->>'duration_minutes')::integer,0) not between 0 and 1440 or coalesce((item->>'drip_offset_days')::integer,0) not between 0 and 3650 then raise exception 'Invalid lesson timing'; end if;
    d:=coalesce(item->'learning_design','{}');
    if jsonb_typeof(d) is distinct from 'object' then raise exception 'Invalid learning design'; end if;
    if (d ? 'module' and jsonb_typeof(d->'module')<>'string') or (d ? 'objective' and jsonb_typeof(d->'objective')<>'string') then raise exception 'Module and objective must be text'; end if;
    if d ? 'workbook' then
      if jsonb_typeof(d->'workbook') is distinct from 'object' or jsonb_typeof(d#>'{workbook,title}') is distinct from 'string' or jsonb_typeof(d#>'{workbook,introduction}') is distinct from 'string' or jsonb_typeof(d#>'{workbook,prompts}') is distinct from 'array' then raise exception 'Workbook needs a title, introduction and prompts'; end if;
      if exists(select 1 from jsonb_array_elements(d#>'{workbook,prompts}') prompt where jsonb_typeof(prompt)<>'string' or length(trim(prompt#>>'{}'))=0) then raise exception 'Workbook prompts must contain text'; end if;
    end if;
    if d ? 'session' and (jsonb_typeof(d->'session') is distinct from 'object' or jsonb_typeof(d#>'{session,starts_at}') is distinct from 'string' or jsonb_typeof(d#>'{session,url}') is distinct from 'string' or jsonb_typeof(d#>'{session,preparation}') is distinct from 'string') then raise exception 'Live class needs text date, link and preparation fields'; end if;
    for r in select value from jsonb_array_elements(coalesce(d->'resources','[]')) loop
      if jsonb_typeof(r) is distinct from 'object' or length(trim(coalesce(r->>'id','')))=0 or length(trim(coalesce(r->>'title','')))=0 or length(trim(coalesce(r->>'url','')))=0 then raise exception 'Each resource needs an ID, title and link'; end if;
    end loop;
    if coalesce((d->>'passing_score')::integer,70) not between 0 and 100 then raise exception 'Passing score must be between 0 and 100'; end if;
    for url in select value from (values(item->>'video_url'),(item->>'resource_url'),(d#>>'{session,url}')) links(value) union all select value->>'url' from jsonb_array_elements(coalesce(d->'resources','[]')) loop
      if coalesce(url,'')<>'' and url !~* '^https?://[^[:space:]/?#]+[^[:space:]]*$' then raise exception 'Use a valid http or https link'; end if;
    end loop;
    if coalesce(d#>>'{session,starts_at}','')<>'' then perform (d#>>'{session,starts_at}')::timestamptz; end if;
    if jsonb_array_length(coalesce(d->'questions','[]'))>50 then raise exception 'Use at most 50 questions'; end if;
    if (select count(*)<>count(distinct value->>'id') from jsonb_array_elements(coalesce(d->'questions','[]'))) then raise exception 'Question IDs must be unique'; end if;
    for q in select value from jsonb_array_elements(coalesce(d->'questions','[]')) loop
      if length(coalesce(q->>'id',''))=0 or length(trim(coalesce(q->>'prompt','')))=0 or coalesce(q->>'kind','') not in ('written','choice') then raise exception 'Each question needs an ID, prompt and kind'; end if;
      if q ? 'required' and jsonb_typeof(q->'required')<>'boolean' then raise exception 'Required must be true or false'; end if;
      if q->>'kind'='choice' and exists(select 1 from jsonb_array_elements(coalesce(q->'options','[]')) option where jsonb_typeof(option)<>'string' or length(trim(option#>>'{}'))=0) then raise exception 'Quiz options must contain text'; end if;
      if q->>'kind'='choice' and (jsonb_array_length(coalesce(q->'options','[]'))<2 or q->>'correct' is null or (q->>'correct')::integer not between 0 and jsonb_array_length(q->'options')-1) then raise exception 'Choose a valid correct answer for every quiz question'; end if;
    end loop;
    if l.id is null then
      insert into academy_lessons(business_id,course_id,title,sort_order) values(p_business,c.id,trim(item->>'title'),next_order) returning * into l;
      next_order:=next_order+1;
    end if;
    update academy_lessons set title=trim(item->>'title'),content=coalesce(item->>'content',''),homework=coalesce(item->>'homework',''),lesson_type=coalesce(item->>'lesson_type','lesson'),video_url=coalesce(item->>'video_url',''),resource_url=coalesce(item->>'resource_url',''),duration_minutes=coalesce((item->>'duration_minutes')::integer,0),drip_offset_days=coalesce((item->>'drip_offset_days')::integer,0),learning_design=d where id=l.id;
    ids:=ids||jsonb_build_array(l.id);
  end loop;
  result:=jsonb_build_object('course_id',c.id,'course_title',c.title,'lesson_ids',ids,'status',c.status,'saved',true);
  insert into academy_authoring_requests values(p_business,p_request_key,p_document,result);
  return result;
end $fn$;

create or replace function public.academy_inspect_as(p_business uuid, p_course uuid default null)
 returns jsonb
 language plpgsql
 security definer
 set search_path to 'public', 'pg_temp'
as $fn$
begin
  -- academy_inspect without its owner line: only the server calls this, after its own check (academy_lead.inspect
  -- leaves out a private class the login doesn't teach).
  if not exists(select 1 from businesses where id = p_business) then
    raise exception 'Course not available for this account';
  end if;
  if p_course is null then
    return jsonb_build_object('courses', coalesce((select jsonb_agg(jsonb_build_object('id', c.id, 'title', c.title, 'description', c.description, 'status', c.status) order by c.created_at desc) from academy_courses c where business_id = p_business), '[]'));
  end if;
  if not exists(select 1 from academy_courses where id = p_course and business_id = p_business) then
    raise exception 'Course not available for this account';
  end if;
  return jsonb_build_object(
    'course', (select to_jsonb(c) from academy_courses c where id = p_course),
    'lessons', coalesce((
      select jsonb_agg(
        to_jsonb(l) || jsonb_build_object('revision', md5(to_jsonb(l)::text))
          || case when d.lesson_id is null
               then jsonb_build_object('slides_saved', false)
               else jsonb_build_object('slides_saved', true, 'slides', d.slides, 'slides_revision', d.revision) end
        order by l.sort_order, l.id)
      from academy_lessons l left join academy_decks d on d.lesson_id = l.id
      where l.course_id = p_course and l.business_id = p_business), '[]'));
end $fn$;

create or replace function public.academy_save_deck_as(p_actor uuid, p_lesson uuid, p_slides jsonb,
                                                       p_source_hash text default null,
                                                       p_revision integer default null)
 returns jsonb
 language plpgsql
 security definer
 set search_path to 'public', 'pg_temp'
as $fn$
declare l academy_lessons; d academy_decks;
begin
  select * into l from academy_lessons where id = p_lesson;
  if not found or not public.academy_lead_course_ok(l.course_id, p_actor) then
    raise exception 'Slides not available for this account';
  end if;
  if not public.academy_valid_slides(p_slides) then
    raise exception 'These slides could not be saved: each needs an id and a known layout, pictures need an https link, and a deck holds up to 60 slides.';
  end if;
  if p_source_hash is not null and p_source_hash !~ '^[0-9a-f]{64}$' then
    raise exception 'Invalid lesson fingerprint';
  end if;
  select * into d from academy_decks where lesson_id = p_lesson for update;
  if found then
    if p_revision is not null and d.revision <> p_revision then
      raise exception 'These slides changed since you opened them. Reload to see the latest.';
    end if;
    update academy_decks
       set slides = p_slides, source_hash = p_source_hash, revision = d.revision + 1,
           updated_by = p_actor, updated_at = now()
     where lesson_id = p_lesson
     returning * into d;
  else
    insert into academy_decks (lesson_id, course_id, business_id, slides, source_hash, updated_by)
    values (p_lesson, l.course_id, l.business_id, p_slides, p_source_hash, p_actor)
    returning * into d;
  end if;
  return jsonb_build_object('lesson_id', d.lesson_id, 'course_id', d.course_id,
    'revision', d.revision, 'updated_at', d.updated_at);
end $fn$;

create or replace function public.academy_grade_work_as(p_actor uuid, p_enrollment uuid, p_lesson uuid,
                                                        p_score integer, p_feedback text,
                                                        p_updated_at timestamp with time zone)
 returns void
 language plpgsql
 security definer
 set search_path to 'public', 'pg_temp'
as $fn$
declare r public.academy_lesson_responses; l public.academy_lessons;
begin
  select * into r from public.academy_lesson_responses where enrollment_id=p_enrollment and lesson_id=p_lesson for update;
  if not found or not public.academy_lead_course_ok(r.course_id, p_actor) then raise exception 'Not authorized'; end if;
  if r.updated_at is distinct from p_updated_at then raise exception 'The student or another teacher changed this work. Reload before grading.'; end if;
  select * into l from public.academy_lessons where id=r.lesson_id and course_id=r.course_id;
  if r.submitted_at is null or r.assessment_signature is distinct from public.academy_assessment_signature(l) then raise exception 'The current assignment must be submitted before grading.'; end if;
  if p_score is not null and (p_score<0 or p_score>100) then raise exception 'Use a score from 0 to 100'; end if;
  if p_feedback is null or length(p_feedback)>10000 then raise exception 'Feedback must be 10000 characters or fewer'; end if;
  update public.academy_lesson_responses set teacher_score=p_score,feedback=p_feedback,graded_by=case when p_score is not null then p_actor end,
    graded_at=case when p_score is not null then now() end,updated_at=now() where enrollment_id=p_enrollment and lesson_id=p_lesson;
end;
$fn$;

-- The server's only: no signed-in login, no anonymous caller, and not public.
revoke all on function public.academy_lead_actor_ok(uuid, uuid) from public, anon, authenticated;
grant execute on function public.academy_lead_actor_ok(uuid, uuid) to service_role;
revoke all on function public.academy_lead_course_ok(uuid, uuid) from public, anon, authenticated;
grant execute on function public.academy_lead_course_ok(uuid, uuid) to service_role;
revoke all on function public.academy_author_as(uuid, uuid, text, jsonb) from public, anon, authenticated;
grant execute on function public.academy_author_as(uuid, uuid, text, jsonb) to service_role;
revoke all on function public.academy_inspect_as(uuid, uuid) from public, anon, authenticated;
grant execute on function public.academy_inspect_as(uuid, uuid) to service_role;
revoke all on function public.academy_save_deck_as(uuid, uuid, jsonb, text, integer) from public, anon, authenticated;
grant execute on function public.academy_save_deck_as(uuid, uuid, jsonb, text, integer) to service_role;
revoke all on function public.academy_grade_work_as(uuid, uuid, uuid, integer, text, timestamp with time zone) from public, anon, authenticated;
grant execute on function public.academy_grade_work_as(uuid, uuid, uuid, integer, text, timestamp with time zone) to service_role;

notify pgrst, 'reload schema';
commit;

-- CHECK AFTER
--   1. Six functions (expect six rows, each security definer):
--        select proname, prosecdef from pg_proc where pronamespace = 'public'::regnamespace
--          and proname in ('academy_author_as','academy_inspect_as','academy_save_deck_as','academy_grade_work_as',
--                          'academy_lead_actor_ok','academy_lead_course_ok') order by 1;
--   2. No signed-in login can call any of them (expect six rows, every column false but service_role):
--        select p.proname,
--               has_function_privilege('anon', p.oid, 'execute') as anon,
--               has_function_privilege('authenticated', p.oid, 'execute') as authenticated,
--               has_function_privilege('service_role', p.oid, 'execute') as service_role
--          from pg_proc p where p.pronamespace = 'public'::regnamespace
--           and p.proname in ('academy_author_as','academy_inspect_as','academy_save_deck_as','academy_grade_work_as',
--                             'academy_lead_actor_ok','academy_lead_course_ok') order by 1;
--   3. The live functions are untouched (expect the same four security-definer rows as before):
--        select proname, md5(pg_get_functiondef(oid)) from pg_proc where pronamespace = 'public'::regnamespace
--          and proname in ('academy_author','academy_inspect','academy_save_deck','academy_grade_work') order by 1;
--   4. The rule (expect true for the owner and an active Admin or Manager seat, false for anyone else):
--        select public.academy_lead_actor_ok('<business id>', '<a login id>');
--
-- ROLLBACK:
--   1. Railway, BOTH services (kmj-intake-server and kmj-intake-worker): CLASS_LEADS=off (the default). The routes
--      answer 404 and Chief runs its old code; nothing calls these functions.
--   2. Only if the functions must go as well:
--      begin;
--      drop function if exists public.academy_grade_work_as(uuid, uuid, uuid, integer, text, timestamp with time zone);
--      drop function if exists public.academy_save_deck_as(uuid, uuid, jsonb, text, integer);
--      drop function if exists public.academy_inspect_as(uuid, uuid);
--      drop function if exists public.academy_author_as(uuid, uuid, text, jsonb);
--      drop function if exists public.academy_lead_course_ok(uuid, uuid);
--      drop function if exists public.academy_lead_actor_ok(uuid, uuid);
--      notify pgrst, 'reload schema';
--      commit;
