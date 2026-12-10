// How a class looks to its students, on a real Postgres (PGlite): supabase/APPLY-2026-12-10-class-look.sql.
//
// After the file: a class can hold a small look object and nothing else; the student's classroom reads the
// look by its class link with the signed-out key (it can read no table), and only for an active or completed
// enrollment in a published class; any other link answers null, never an error. Running the file twice
// changes nothing.
//
// Run: PGLITE_MODULE=<path to @electric-sql/pglite/dist/index.js> node __tests__/class_look_db.mjs
import { pathToFileURL } from 'node:url';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const base = process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href
  : new URL('../output/marketing-qa/node_modules/@electric-sql/pglite/dist/index.js', import.meta.url).href;
const { PGlite } = await import(base);

const db = new PGlite();
const biz = '11111111-1111-4111-8111-111111111111';
const pub = '22222222-2222-4222-8222-222222222222';     // published, with a look
const draft = '33333333-3333-4333-8333-333333333333';   // draft, with a look
const plain = '44444444-4444-4444-8444-444444444444';   // published, no look
const link = (n) => `aaaaaaaa-aaaa-4aaa-8aaa-${String(n).padStart(12, '0')}`;

await db.exec(`CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;
  CREATE TABLE public.academy_courses(id uuid PRIMARY KEY, business_id uuid NOT NULL, title text, status text NOT NULL DEFAULT 'draft');
  CREATE TABLE public.academy_enrollments(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), course_id uuid NOT NULL REFERENCES public.academy_courses(id),
    business_id uuid NOT NULL, portal_token uuid NOT NULL, status text NOT NULL);
  ALTER TABLE public.academy_courses ENABLE ROW LEVEL SECURITY;
  ALTER TABLE public.academy_enrollments ENABLE ROW LEVEL SECURITY;
  REVOKE ALL ON public.academy_courses, public.academy_enrollments FROM anon;`);

const sql = await readFile(new URL('../supabase/APPLY-2026-12-10-class-look.sql', import.meta.url), 'utf8');
await db.exec(sql);
await db.exec(sql); // safe twice

const one = async (q, params = []) => (await db.query(q, params)).rows[0];
let checks = 0;
const ok = (cond, what) => { assert.ok(cond, what); checks++; };
// jsonb keeps its own key order.
const same = (a, b) => { try { assert.deepStrictEqual(a, b); return true; } catch { return false; } };

ok((await one(`select data_type from information_schema.columns where table_name = 'academy_courses' and column_name = 'look'`)).data_type === 'jsonb', 'look is jsonb');
ok(Number((await one(`select count(*) from pg_constraint where conname = 'academy_courses_look_shape'`)).count) === 1, 'one shape check after two runs');

const paper = { style: 'paper', text: 'large', student_switch: true };
await db.query(`insert into public.academy_courses(id, business_id, title, status, look) values
  ($1, $4, 'New Members', 'published', $5), ($2, $4, 'Draft class', 'draft', $5), ($3, $4, 'Plain class', 'published', null)`,
  [pub, draft, plain, biz, JSON.stringify(paper)]);
await db.query(`insert into public.academy_enrollments(course_id, business_id, portal_token, status) values
  ($1, $4, $5, 'active'), ($1, $4, $6, 'completed'), ($1, $4, $7, 'dropped'), ($2, $4, $8, 'active'), ($3, $4, $9, 'active')`,
  [pub, draft, plain, biz, link(1), link(2), link(3), link(4), link(5)]);

for (const bad of ['[]', '"paper"', '42', JSON.stringify({ style: 'paper', pad: 'x'.repeat(2000) })]) {
  let refused = false;
  try { await db.query(`update public.academy_courses set look = $1::jsonb where id = $2`, [bad, plain]); } catch { refused = true; }
  ok(refused, `refused look ${bad.slice(0, 20)}`);
}

await db.exec(`SET ROLE anon`);
let blocked = false;
try { await db.query(`select look from public.academy_courses`); } catch { blocked = true; }
ok(blocked, 'the signed-out key reads no class row');
const look = async (n) => (await one(`select public.academy_class_look($1) as l`, [link(n)])).l;
ok(same(await look(1), paper), 'an active student reads the look');
ok(same(await look(2), paper), 'a finished student reads the look');
ok((await look(3)) === null, 'a dropped student reads null');
ok((await look(4)) === null, 'a draft class reads null');
ok((await look(5)) === null, 'a class with no look reads null');
ok((await look(99)) === null, 'an unknown link reads null, not an error');
await db.exec(`RESET ROLE`);

console.log(`class look: ${checks} checks passed`);
