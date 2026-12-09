// Over teachers on a real Postgres (PGlite): supabase/APPLY-2026-12-08-academy-lead.sql (then -2.sql) over the class tables'
// columns production has today (read from information_schema 2026-12-08). It holds what a string check can't:
// no signed-in login can call the four server-only functions or their two checks; the database refuses anyone
// who isn't the owner or an active Admin or Manager seat at the class's own church; another church's class and a
// private class the login doesn't teach stay out of reach; the writes carry the login, never the service role.
//
// Run: PGLITE_MODULE=<path to @electric-sql/pglite/dist/index.js> node __tests__/academy_lead_db.mjs
import { pathToFileURL } from 'node:url';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const { PGlite } = await import(process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href
  : '../output/marketing-qa/node_modules/@electric-sql/pglite/dist/index.js');

const db = new PGlite();
const church = '11111111-1111-4111-8111-111111111111', other = '22222222-2222-4222-8222-222222222222';
const pastor = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', lead = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const helper = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', away = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
const gone = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee', boss = 'ffffffff-ffff-4fff-8fff-ffffffffffff';
const openClass = 'c0000000-0000-4000-8000-000000000001', quiet = 'c0000000-0000-4000-8000-000000000002';
const taughtQuiet = 'c0000000-0000-4000-8000-000000000003', theirs = 'c0000000-0000-4000-8000-000000000004';
const lesson = 'a0000000-0000-4000-8000-000000000001', quietLesson = 'a0000000-0000-4000-8000-000000000002';
const seat = 'e0000000-0000-4000-8000-000000000001';

await db.exec(`CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;
  CREATE SCHEMA auth;
  CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ select nullif(current_setting('app.uid', true), '')::uuid $$;
  CREATE TABLE auth.users(id uuid PRIMARY KEY, email text, email_confirmed_at timestamptz);
  CREATE TABLE public.businesses(id uuid PRIMARY KEY, owner_id uuid);
  CREATE TABLE public.business_users(business_id uuid, user_id uuid, status text, role text);
  CREATE TABLE public.academy_courses(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), business_id uuid NOT NULL, title text,
    description text, status text NOT NULL DEFAULT 'draft', grading_mode text DEFAULT 'completion', passing_grade integer DEFAULT 70,
    private boolean NOT NULL DEFAULT false, created_at timestamptz DEFAULT now());
  CREATE TABLE public.academy_lessons(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), course_id uuid NOT NULL, business_id uuid NOT NULL,
    title text, content text, video_url text, sort_order integer DEFAULT 0, lesson_type text DEFAULT 'lesson', duration_minutes integer,
    homework text, resource_url text, drip_offset_days integer, learning_design jsonb DEFAULT '{}');
  CREATE TABLE public.academy_decks(lesson_id uuid PRIMARY KEY, course_id uuid, business_id uuid, slides jsonb, source_hash text,
    revision integer NOT NULL DEFAULT 1, updated_by uuid, updated_at timestamptz DEFAULT now());
  CREATE TABLE public.academy_authoring_requests(business_id uuid, request_key text, payload jsonb, result jsonb,
    PRIMARY KEY (business_id, request_key));
  CREATE TABLE public.academy_teachers(course_id uuid, email text, role text);
  CREATE TABLE public.academy_lesson_responses(enrollment_id uuid, lesson_id uuid, course_id uuid, answers jsonb, submitted_at timestamptz,
    assessment_signature text, feedback text, teacher_score integer, graded_by uuid, graded_at timestamptz, updated_at timestamptz);
  CREATE FUNCTION public.academy_valid_slides(p jsonb) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$ select jsonb_typeof(p) = 'array' $$;
  CREATE FUNCTION public.academy_assessment_signature(p_lesson academy_lessons) RETURNS text LANGUAGE sql IMMUTABLE
    SET search_path TO 'public', 'pg_temp' AS $$
    select md5(coalesce(p_lesson.learning_design->'questions','[]')::text || coalesce(p_lesson.learning_design->>'passing_score','70')
      || coalesce(p_lesson.homework,'') || coalesce(p_lesson.learning_design->'workbook','{}')::text) $$;

  INSERT INTO public.businesses VALUES ('${church}', '${pastor}'), ('${other}', '${away}');
  INSERT INTO public.business_users VALUES
    ('${church}', '${lead}', 'active', 'manager'), ('${church}', '${boss}', 'active', 'admin'),
    ('${church}', '${helper}', 'active', 'member'), ('${church}', '${gone}', 'removed', 'manager'),
    ('${other}', '${lead}', 'active', 'member');
  INSERT INTO auth.users VALUES ('${lead}', 'lead@example.org', now()), ('${helper}', 'helper@example.org', now());
  INSERT INTO public.academy_courses(id, business_id, title, private) VALUES
    ('${openClass}', '${church}', 'Foundations', false), ('${quiet}', '${church}', 'A private class', true),
    ('${taughtQuiet}', '${church}', 'Taught privately', true), ('${theirs}', '${other}', 'Another church''s class', false);
  INSERT INTO public.academy_teachers VALUES ('${taughtQuiet}', 'lead@example.org', 'teacher');
  INSERT INTO public.academy_lessons(id, course_id, business_id, title, sort_order) VALUES
    ('${lesson}', '${openClass}', '${church}', 'One', 0), ('${quietLesson}', '${quiet}', '${church}', 'Hidden', 0);
`);

await db.exec(await readFile(new URL('../supabase/APPLY-2026-12-08-academy-lead.sql', import.meta.url), 'utf8'));

const fns = ['academy_author_as', 'academy_inspect_as', 'academy_save_deck_as', 'academy_grade_work_as',
  'academy_lead_actor_ok', 'academy_lead_course_ok'];
const one = async (sql, params = []) => (await db.query(sql, params)).rows[0];
const refused = async (sql, params = []) => {
  try { await db.query(sql, params); } catch (e) { return String(e.message || e); }
  return null;
};

// 1. Callable by the service role only.
for (const f of fns) {
  const r = await one(`select has_function_privilege('anon', p.oid, 'execute') a, has_function_privilege('authenticated', p.oid, 'execute') b,
    has_function_privilege('service_role', p.oid, 'execute') s, p.prosecdef d from pg_proc p where p.proname = $1`, [f]);
  assert.deepEqual([r.a, r.b, r.s, r.d], [false, false, true, true], `${f}: only the service role, security definer`);
}
await db.exec(`SET ROLE authenticated; SELECT set_config('app.uid', '${lead}', false);`);
assert.match(await refused(`select public.academy_author_as($1, $2, 'k', '{}')`, [lead, church]) || '', /permission denied/);
assert.match(await refused(`select public.academy_lead_actor_ok($1, $2)`, [church, lead]) || '', /permission denied/);
await db.exec(`RESET ROLE; SELECT set_config('app.uid', '', false);`);

// 2. The seat check: the owner and an active Admin or Manager, at that church only.
const ok = async (b, u) => (await one(`select public.academy_lead_actor_ok($1, $2) v`, [b, u])).v;
assert.equal(await ok(church, pastor), true, 'the owner');
assert.equal(await ok(church, lead), true, 'an active Manager');
assert.equal(await ok(church, boss), true, 'an active Admin');
assert.equal(await ok(church, helper), false, 'a member-level login');
assert.equal(await ok(church, gone), false, 'a removed Manager');
assert.equal(await ok(other, lead), false, 'a member-level seat at another church');
assert.equal(await ok(church, away), false, 'another church\'s owner');
assert.equal(await ok(church, null), false, 'no login');

// 3. Reach: a private class only for its own teachers (and the owner); another church's class never.
const reach = async (c, u) => (await one(`select public.academy_lead_course_ok($1, $2) v`, [c, u])).v;
assert.equal(await reach(openClass, lead), true);
assert.equal(await reach(quiet, lead), false, 'a private class the Manager doesn\'t teach');
assert.equal(await reach(taughtQuiet, lead), true, 'a private class the Manager teaches');
assert.equal(await reach(quiet, pastor), true, 'the owner reaches every class');
assert.equal(await reach(theirs, lead), false, 'another church\'s class');
assert.equal(await reach(openClass, helper), false, 'a member-level login');

// 4. Chief's course writer: a new draft at the Manager's church; never another church's or a hidden class.
const doc = (extra) => JSON.stringify({ title: 'Leaders 101', lessons: [{ title: 'Welcome', content: 'Hello' }], ...extra });
const made = (await one(`select public.academy_author_as($1, $2, 'k1', $3::jsonb) v`, [lead, church, doc({})])).v;
assert.equal(made.saved, true);
assert.equal((await one(`select business_id, status from public.academy_courses where id = $1`, [made.course_id])).status, 'draft');
assert.equal((await one(`select business_id from public.academy_courses where id = $1`, [made.course_id])).business_id, church);
assert.match(await refused(`select public.academy_author_as($1, $2, 'k2', $3::jsonb)`, [helper, church, doc({})]) || '',
  /not available/, 'a member-level login is refused');
assert.match(await refused(`select public.academy_author_as($1, $2, 'k3', $3::jsonb)`, [lead, church, doc({ course_id: quiet })]) || '',
  /not available/, 'a private class the Manager doesn\'t teach');
assert.match(await refused(`select public.academy_author_as($1, $2, 'k4', $3::jsonb)`, [lead, church, doc({ course_id: theirs })]) || '',
  /not available/, 'another church\'s class, named from this church');
assert.match(await refused(`select public.academy_author_as($1, $2, 'k5', $3::jsonb)`, [lead, other, doc({})]) || '',
  /not available/, 'writing at a church where the login is only a member');
const taughtSave = (await one(`select public.academy_author_as($1, $2, 'k6', $3::jsonb) v`, [lead, church, doc({ course_id: taughtQuiet })])).v;
assert.equal(taughtSave.course_id, taughtQuiet);

// 5. The reader lists this church's classes only.
const listed = (await one(`select public.academy_inspect_as($1, null) v`, [church])).v;
assert.ok(listed.courses.every(c => c.id !== theirs));
assert.match(await refused(`select public.academy_inspect_as($1, $2)`, [church, theirs]) || '', /not available/);

// 6. Slides: saved as the login (updated_by), never on a hidden class.
const deck = (await one(`select public.academy_save_deck_as($1, $2, '[{"id":"s1"}]'::jsonb) v`, [lead, lesson])).v;
assert.equal(deck.revision, 1);
assert.equal((await one(`select updated_by from public.academy_decks where lesson_id = $1`, [lesson])).updated_by, lead);
assert.match(await refused(`select public.academy_save_deck_as($1, $2, '[]'::jsonb)`, [lead, quietLesson]) || '', /not available/);
assert.match(await refused(`select public.academy_save_deck_as($1, $2, '[]'::jsonb)`, [helper, lesson]) || '', /not available/);

// 7. Grading: the same checks as academy_grade_work, graded_by the login.
const at = '2026-12-08T12:00:00Z';
await db.query(`insert into public.academy_lesson_responses(enrollment_id, lesson_id, course_id, submitted_at, assessment_signature, updated_at)
  select $1, l.id, l.course_id, now(), public.academy_assessment_signature(l), $2 from public.academy_lessons l where l.id = $3`, [seat, at, lesson]);
await db.query(`select public.academy_grade_work_as($1, $2, $3, 88, 'Good work', $4)`, [lead, seat, lesson, at]);
const g = await one(`select teacher_score, graded_by from public.academy_lesson_responses where enrollment_id = $1`, [seat]);
assert.deepEqual([g.teacher_score, g.graded_by], [88, lead]);
assert.match(await refused(`select public.academy_grade_work_as($1, $2, $3, 90, 'x', $4)`, [lead, seat, lesson, at]) || '',
  /changed this work/, 'a stale grade is refused');
assert.match(await refused(`select public.academy_grade_work_as($1, $2, $3, 90, 'x', $4)`, [helper, seat, lesson, at]) || '',
  /Not authorized/, 'a member-level login can\'t grade');

// 8. The second file: the lesson move in one step, and the gradebook, behind the same checks.
const person = 'f0000000-0000-4000-8000-000000000001', lesson2 = 'a0000000-0000-4000-8000-000000000003';
await db.exec(`CREATE TABLE public.academy_enrollments(id uuid PRIMARY KEY, course_id uuid, business_id uuid, contact_id uuid, status text);
  CREATE TABLE public.contacts(id uuid PRIMARY KEY, name text);
  CREATE FUNCTION public.academy_grade_result(p uuid) RETURNS jsonb LANGUAGE sql STABLE AS $$ select '{"grade":"A"}'::jsonb $$;
  INSERT INTO public.contacts VALUES ('${person}', 'Ada');
  INSERT INTO public.academy_enrollments VALUES ('${seat}', '${openClass}', '${church}', '${person}', 'active');
  INSERT INTO public.academy_lessons(id, course_id, business_id, title, sort_order) VALUES ('${lesson2}', '${openClass}', '${church}', 'Two', 1);`);
await db.exec(await readFile(new URL('../supabase/APPLY-2026-12-08-academy-lead-2.sql', import.meta.url), 'utf8'));
for (const f of ['academy_move_lesson_as', 'academy_gradebook_as']) {
  const r = await one(`select has_function_privilege('anon', p.oid, 'execute') a, has_function_privilege('authenticated', p.oid, 'execute') b,
    has_function_privilege('service_role', p.oid, 'execute') s, p.prosecdef d from pg_proc p where p.proname = $1`, [f]);
  assert.deepEqual([r.a, r.b, r.s, r.d], [false, false, true, true], `${f}: only the service role, security definer`);
}
await db.exec(`SET ROLE authenticated; SELECT set_config('app.uid', '${lead}', false);`);
assert.match(await refused(`select public.academy_move_lesson_as($1, $2, $3)`, [lead, lesson, lesson2]) || '', /permission denied/);
assert.match(await refused(`select public.academy_gradebook_as($1, $2)`, [lead, openClass]) || '', /permission denied/);
await db.exec(`RESET ROLE; SELECT set_config('app.uid', '', false);`);

await db.query(`select public.academy_move_lesson_as($1, $2, $3)`, [lead, lesson, lesson2]);
const order = async (id) => (await one(`select sort_order from public.academy_lessons where id = $1`, [id])).sort_order;
assert.deepEqual([await order(lesson), await order(lesson2)], [1, 0], 'both places changed in one step');
assert.match(await refused(`select public.academy_move_lesson_as($1, $2, $3)`, [helper, lesson, lesson2]) || '',
  /Not authorized/, "a member-level login can't move lessons");
assert.match(await refused(`select public.academy_move_lesson_as($1, $2, $3)`, [lead, lesson, quietLesson]) || '',
  /Not authorized/, 'two lessons of different classes');
assert.deepEqual([await order(lesson), await order(lesson2)], [1, 0], 'a refused move changes nothing');

const book = (await one(`select public.academy_gradebook_as($1, $2) v`, [lead, openClass])).v;
assert.deepEqual(book.map(r => [r.id, r.name, r.status]), [[seat, 'Ada', 'active']]);
assert.match(await refused(`select public.academy_gradebook_as($1, $2)`, [helper, openClass]) || '', /Not authorized/);
assert.match(await refused(`select public.academy_gradebook_as($1, $2)`, [lead, quiet]) || '', /Not authorized/,
  "a private class the Manager doesn't teach");
assert.match(await refused(`select public.academy_gradebook_as($1, $2)`, [lead, theirs]) || '', /Not authorized/,
  "another church's class");

console.log('academy_lead_db: ok');
