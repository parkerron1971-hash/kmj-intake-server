// A login's own timed events, one login's apart from every other's, on a real Postgres (PGlite):
// supabase/APPLY-2026-12-07-own-events.sql.
//
// After the file: a signed-in login reads its own rows and nothing else, not the business owner's, not a
// teammate's, not another business's; no login inserts, changes or deletes a row through the API (the server
// writes them all with the service role); an end before the start is refused; the rows go with the business and
// with the person. Running the file twice changes nothing.
//
// Run: PGLITE_MODULE=<path to @electric-sql/pglite/dist/index.js> node __tests__/own_events_db.mjs
import { pathToFileURL } from 'node:url';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const base = process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href
  : new URL('../output/marketing-qa/node_modules/@electric-sql/pglite/dist/index.js', import.meta.url).href;
const { PGlite } = await import(base);

const db = new PGlite();
const b1 = '11111111-1111-4111-8111-111111111111';
const b2 = '22222222-2222-4222-8222-222222222222';
const owner = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';      // owns b1
const seat = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';       // a seat at b1
const other = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';      // owns b2

await db.exec(`CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;
  CREATE SCHEMA auth;
  CREATE TABLE auth.users(id uuid PRIMARY KEY);
  CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ select nullif(current_setting('app.uid', true), '')::uuid $$;
  GRANT USAGE ON SCHEMA auth TO authenticated, anon;
  GRANT EXECUTE ON FUNCTION auth.uid() TO authenticated, anon;
  CREATE TABLE public.businesses(id uuid PRIMARY KEY, owner_id uuid NOT NULL);
  GRANT SELECT ON public.businesses TO authenticated;`);
await db.query('INSERT INTO auth.users(id) VALUES ($1), ($2), ($3)', [owner, seat, other]);
await db.query('INSERT INTO businesses(id, owner_id) VALUES ($1, $2), ($3, $4)', [b1, owner, b2, other]);

let checks = 0;
const as = async (role, who, fn) => {
  await db.exec(`SET app.uid = '${who}'; SET ROLE ${role};`);
  try { return await fn(); } finally { await db.exec(`RESET ROLE; SET app.uid = '';`); }
};
const sees = (who) => as('authenticated', who, async () => (await db.query(
  'SELECT title FROM own_events ORDER BY title')).rows.map(r => r.title));
const refused = async (role, who, text, args) => {
  await as(role, who, () => assert.rejects(db.query(text, args), /row-level security|permission denied/)); checks++;
};

assert.deepEqual((await db.query(`SELECT to_regclass('public.own_events') AS t`)).rows, [{ t: null }]); checks++;
const file = await readFile(new URL('../supabase/APPLY-2026-12-07-own-events.sql', import.meta.url), 'utf8');
await db.exec(file);
await db.exec(file);                                       // safe to run twice

const policies = (await db.query(`SELECT policyname, cmd FROM pg_policies
  WHERE schemaname='public' AND tablename='own_events' ORDER BY 1`)).rows;
assert.deepEqual(policies, [{ policyname: 'own_events_own_read', cmd: 'SELECT' }]); checks++;
assert.deepEqual((await db.query(`SELECT relrowsecurity FROM pg_class WHERE oid = 'public.own_events'::regclass`)).rows,
  [{ relrowsecurity: true }]); checks++;
// The three indexes: the login's window (not cancelled), and one each for the business and login cascades.
assert.deepEqual((await db.query(`SELECT indexname FROM pg_indexes WHERE schemaname='public' AND tablename='own_events'
  AND indexname <> 'own_events_pkey' ORDER BY 1`)).rows.map(r => r.indexname),
  ['own_events_business', 'own_events_login_window', 'own_events_user']); checks++;

// The server writes, as the service role, for the login it verified.
const add = (b, u, title, at, end = null) => as('service_role', '', () => db.query(
  `INSERT INTO own_events(business_id, user_id, title, starts_at, ends_at) VALUES ($1, $2, $3, $4, $5) RETURNING id`,
  [b, u, title, at, end]));
const mine = (await add(b1, owner, 'Owner: staff meeting', '2026-12-09T00:00:00Z')).rows[0].id;
await add(b1, seat, 'Seat: dentist', '2026-12-09T15:00:00Z', '2026-12-09T16:00:00Z');
await add(b2, other, 'Other church: board', '2026-12-09T18:00:00Z');

// Each login reads its own and nothing else: the owner never reads a seat's, a seat never the owner's.
assert.deepEqual(await sees(owner), ['Owner: staff meeting']); checks++;
assert.deepEqual(await sees(seat), ['Seat: dentist']); checks++;
assert.deepEqual(await sees(other), ['Other church: board']); checks++;
assert.deepEqual(await sees('99999999-9999-4999-8999-999999999999'), []); checks++;
await refused('anon', '', 'SELECT title FROM own_events', []);

// No login writes through the API, not even its own row.
await refused('authenticated', owner,
  `INSERT INTO own_events(business_id, user_id, title, starts_at) VALUES ($1, $2, 'by the API', now())`, [b1, owner]);
await refused('authenticated', owner, `UPDATE own_events SET title = 'changed' WHERE id = $1`, [mine]);
await refused('authenticated', owner, `DELETE FROM own_events WHERE id = $1`, [mine]);
await refused('anon', '', `INSERT INTO own_events(business_id, user_id, title, starts_at) VALUES ($1, $2, 'x', now())`,
  [b1, owner]);

// An end before its start, and an empty title, are refused even for the server.
await assert.rejects(add(b1, owner, 'Backwards', '2026-12-09T16:00:00Z', '2026-12-09T15:00:00Z'),
  /own_events_ends_after_start/); checks++;
await assert.rejects(add(b1, owner, '   ', '2026-12-09T16:00:00Z'), /check constraint/); checks++;

// A cancel keeps the row (the server's PATCH sets cancelled_at); it stays the owner's to read.
await as('service_role', '', () => db.query(`UPDATE own_events SET cancelled_at = now() WHERE id = $1`, [mine]));
assert.deepEqual(await sees(owner), ['Owner: staff meeting']); checks++;

// The rows go with the person and with the business.
await db.query('DELETE FROM auth.users WHERE id = $1', [seat]);
assert.deepEqual((await db.query(`SELECT count(*)::int AS n FROM own_events WHERE user_id = $1`, [seat])).rows,
  [{ n: 0 }]); checks++;
await db.query('DELETE FROM businesses WHERE id = $1', [b2]);
assert.deepEqual((await db.query(`SELECT count(*)::int AS n FROM own_events WHERE business_id = $1`, [b2])).rows,
  [{ n: 0 }]); checks++;

console.log(`own events: ${checks} checks passed`);
