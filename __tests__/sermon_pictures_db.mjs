// A cover for a series, a picture for a sermon, on a real Postgres (PGlite):
// supabase/APPLY-2026-11-30-sermon-pictures.sql over the sermons tables as
// production has them (APPLY-2026-09-30-sermons.sql: the owner and writing
// seats write straight from the app).
//
// What it holds: the app's own logins still save everything the Sermons page
// sends (a new series, a new sermon, a whole row sent back unchanged); they
// can never set or change one of the seven picture columns, on insert or
// update, even through a seat that may write the row; the server and the SQL
// editor can; an address must be https and a sane length; a church has at
// most one current series; and the file runs twice.
//
// Run: PGLITE_MODULE=<path to @electric-sql/pglite/dist/index.js> node __tests__/sermon_pictures_db.mjs
import { pathToFileURL } from 'node:url';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const { PGlite } = await import(process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href
  : '../output/marketing-qa/node_modules/@electric-sql/pglite/dist/index.js');

const sql = name => readFile(new URL(`../supabase/${name}`, import.meta.url), 'utf8');
const db = new PGlite();
const church = '11111111-1111-4111-8111-111111111111', other = '22222222-2222-4222-8222-222222222222';
const pastor = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', media = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const COVER = `https://proj.supabase.co/storage/v1/object/public/business-assets/brand/${church}/sermon-cover-1-wide.jpg`;
let checks = 0;

await db.exec(`CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;
  CREATE SCHEMA IF NOT EXISTS auth;
  CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ select nullif(current_setting('app.uid', true), '')::uuid $$;
  GRANT USAGE ON SCHEMA auth TO anon, authenticated, service_role;
  GRANT EXECUTE ON FUNCTION auth.uid() TO anon, authenticated, service_role;
  CREATE TABLE public.businesses(id uuid PRIMARY KEY, owner_id uuid);
  CREATE TABLE public.business_users(business_id uuid, user_id uuid, role text);
  CREATE FUNCTION public.is_business_writer(b uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
    $$ select exists (select 1 from public.business_users u where u.business_id = b and u.user_id = auth.uid() and u.role in ('member','manager','admin')) $$;
  CREATE FUNCTION public.is_business_member(b uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
    $$ select exists (select 1 from public.business_users u where u.business_id = b and u.user_id = auth.uid()) $$;
  GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
  GRANT SELECT ON public.businesses TO authenticated, service_role;`);
await db.query('INSERT INTO businesses VALUES ($1,$2),($3,$4)', [church, pastor, other, null]);
await db.query(`INSERT INTO business_users VALUES ($1,$2,'manager')`, [church, media]);
await db.exec(await sql('APPLY-2026-09-30-sermons.sql'));
// Rows from before the file, so the defaults are seen on real rows.
const old = (await db.query(`INSERT INTO sermon_series(business_id, title) VALUES ($1,'Rooted') RETURNING id`, [church])).rows[0].id;
const oldSermon = (await db.query(
  `INSERT INTO sermons(business_id, series_id, title, preached_on) VALUES ($1,$2,'Planted','2026-06-07') RETURNING id`, [church, old])).rows[0].id;

const file = await sql('APPLY-2026-11-30-sermon-pictures.sql');
await db.exec(file);
await db.exec(file);  // safe to run twice
checks++;

const as = async (role, uid, fn) => {
  await db.exec(`SET ROLE ${role}; SELECT set_config('app.uid', '${uid || ''}', false);`);
  try { return await fn(); } finally { await db.exec(`RESET ROLE; SELECT set_config('app.uid', '', false);`); }
};
const refuses = async (role, uid, text, args, message) => {
  await as(role, uid, () => assert.rejects(db.query(text, args), e => {
    assert.match(e.message, message); return true;
  }));
  checks++;
};
const one = async (text, args) => (await db.query(text, args)).rows[0];

// The rows that were there read as "no picture".
assert.deepEqual(await one('SELECT cover_url, cover_square_url, cover_has_title, is_current FROM sermon_series WHERE id=$1', [old]),
  { cover_url: '', cover_square_url: '', cover_has_title: true, is_current: false }); checks++;
assert.deepEqual(await one('SELECT picture_url, picture_square_url, picture_has_title FROM sermons WHERE id=$1', [oldSermon]),
  { picture_url: '', picture_square_url: '', picture_has_title: true }); checks++;

// Everything the Sermons page sends still saves, for the owner and for a writing seat.
for (const who of [pastor, media]) {
  const made = await as('authenticated', who, () => one(
    `INSERT INTO sermon_series(business_id, title, description) VALUES ($1,'Light Has Come','Advent') RETURNING *`, [church]));
  assert.equal(made.cover_url, ''); checks++;
  const sermon = await as('authenticated', who, () => one(
    `INSERT INTO sermons(business_id, series_id, title, preached_on, speaker, video_url, published)
     VALUES ($1,$2,'A Great Light','2026-12-06','Pastor Dana','https://youtu.be/abcdefghijk',false) RETURNING *`, [church, made.id]));
  assert.equal(sermon.picture_url, ''); checks++;
  // A whole row sent back as it was read (select=* then PATCH) is not a change.
  const saved = await as('authenticated', who, () => one(
    `UPDATE sermons SET title='A Great Light Has Dawned', picture_url=$2, picture_square_url=$3, picture_has_title=$4,
       published=true, updated_at=now() WHERE id=$1 RETURNING title, published`,
    [sermon.id, sermon.picture_url, sermon.picture_square_url, sermon.picture_has_title]));
  assert.deepEqual(saved, { title: 'A Great Light Has Dawned', published: true }); checks++;
  const renamed = await as('authenticated', who, () => one(
    `UPDATE sermon_series SET title='Light Has Come!', cover_url=$2, is_current=$3 WHERE id=$1 RETURNING title`,
    [made.id, made.cover_url, made.is_current]));
  assert.equal(renamed.title, 'Light Has Come!'); checks++;
}

// The app's logins never set or change a picture column, though they may write the row.
const FORGED = 'https://evil.example/pixel.png';
for (const who of [pastor, media]) {
  await refuses('authenticated', who, `UPDATE sermon_series SET cover_url=$2 WHERE id=$1`, [old, FORGED], /placed from Sermons.*cover_url/);
  await refuses('authenticated', who, `UPDATE sermon_series SET cover_square_url=$2 WHERE id=$1`, [old, FORGED], /placed from Sermons/);
  await refuses('authenticated', who, `UPDATE sermon_series SET cover_has_title=false WHERE id=$1`, [old], /cover_has_title/);
  await refuses('authenticated', who, `UPDATE sermon_series SET is_current=true WHERE id=$1`, [old], /is_current/);
  await refuses('authenticated', who, `UPDATE sermons SET picture_url=$2 WHERE id=$1`, [oldSermon, FORGED], /placed from Sermons.*picture_url/);
  await refuses('authenticated', who, `UPDATE sermons SET picture_square_url=$2 WHERE id=$1`, [oldSermon, FORGED], /placed from Sermons/);
  await refuses('authenticated', who, `UPDATE sermons SET picture_has_title=false WHERE id=$1`, [oldSermon], /picture_has_title/);
  await refuses('authenticated', who, `INSERT INTO sermon_series(business_id, title, cover_url) VALUES ($1,'Forged',$2)`, [church, FORGED], /cover_url/);
  await refuses('authenticated', who, `INSERT INTO sermon_series(business_id, title, is_current) VALUES ($1,'Forged',true)`, [church], /is_current/);
  await refuses('authenticated', who, `INSERT INTO sermon_series(business_id, title, cover_has_title) VALUES ($1,'Forged',false)`, [church], /cover_has_title/);
  await refuses('authenticated', who, `INSERT INTO sermons(business_id, title, preached_on, picture_url) VALUES ($1,'Forged','2026-12-06',$2)`, [church, FORGED], /picture_url/);
  await refuses('authenticated', who, `INSERT INTO sermons(business_id, title, preached_on, picture_square_url) VALUES ($1,'Forged','2026-12-06',$2)`, [church, FORGED], /picture_url/);
}
// A refusal names the column, never the value.
await as('authenticated', pastor, () => assert.rejects(
  db.query(`UPDATE sermons SET picture_url=$2 WHERE id=$1`, [oldSermon, FORGED]),
  e => { assert.ok(!e.message.includes('evil.example')); assert.equal(e.code, '42501'); return true; })); checks++;
assert.equal((await one('SELECT picture_url FROM sermons WHERE id=$1', [oldSermon])).picture_url, ''); checks++;
assert.equal((await one(`SELECT count(*)::int n FROM sermon_series WHERE title='Forged'`)).n, 0); checks++;

// The server places them, and so can the SQL editor.
await as('service_role', '', () => db.query(
  `UPDATE sermon_series SET cover_url=$2, cover_square_url=$2, cover_has_title=false, is_current=true WHERE id=$1`, [old, COVER])); checks++;
await as('service_role', '', () => db.query(
  `UPDATE sermons SET picture_url=$2, picture_square_url=$2, picture_has_title=false WHERE id=$1`, [oldSermon, COVER])); checks++;
await db.query(`UPDATE sermons SET picture_has_title=true WHERE id=$1`, [oldSermon]); checks++;
// With a cover on, the app still edits everything else, and still can't take the cover off or swap it.
const kept = await as('authenticated', media, () => one(
  `UPDATE sermon_series SET description='Colossians', cover_url=$2, is_current=true WHERE id=$1 RETURNING cover_url, description`, [old, COVER]));
assert.deepEqual(kept, { cover_url: COVER, description: 'Colossians' }); checks++;
await refuses('authenticated', media, `UPDATE sermon_series SET cover_url='' WHERE id=$1`, [old], /cover_url/);
await refuses('authenticated', media, `UPDATE sermon_series SET is_current=false WHERE id=$1`, [old], /is_current/);
// Deleting is the seat's, as before.
const gone = await as('authenticated', media, () => one(
  `INSERT INTO sermon_series(business_id, title) VALUES ($1,'To delete') RETURNING id`, [church]));
await as('authenticated', media, () => db.query('DELETE FROM sermon_series WHERE id=$1', [gone.id])); checks++;

// An address is https, has no spaces and a sane length, whoever writes it.
for (const bad of ['http://plain.example/x.jpg', 'javascript:alert(1)', '/public/site-assets/x.webp',
  'https://a.example/has space.jpg', 'https://a.example/' + 'x'.repeat(600)]) {
  await assert.rejects(db.query(`UPDATE sermon_series SET cover_url=$2 WHERE id=$1`, [old, bad]), /sermon_series_cover_addresses/); checks++;
  await assert.rejects(db.query(`UPDATE sermons SET picture_square_url=$2 WHERE id=$1`, [oldSermon, bad]), /sermons_picture_addresses/); checks++;
}

// One current series a church; another church has its own.
const second = (await db.query(`INSERT INTO sermon_series(business_id, title) VALUES ($1,'Second') RETURNING id`, [church])).rows[0].id;
await assert.rejects(db.query(`UPDATE sermon_series SET is_current=true WHERE id=$1`, [second]), /sermon_series_one_current/); checks++;
const theirs = (await db.query(`INSERT INTO sermon_series(business_id, title, is_current) VALUES ($1,'Theirs',true) RETURNING id`, [other])).rows[0].id;
assert.ok(theirs); checks++;
await db.query(`UPDATE sermon_series SET is_current=false WHERE id=$1`, [old]);
await db.query(`UPDATE sermon_series SET is_current=true WHERE id=$1`, [second]); checks++;

// The series' own rule still holds beside the guard: a sermon's series is its own church's.
await assert.rejects(db.query(`UPDATE sermons SET series_id=$2 WHERE id=$1`, [oldSermon, theirs]), /not in this business/); checks++;

// Nobody signed in reads or writes either table (anon was revoked, and stays so).
await refuses('anon', '', 'SELECT cover_url FROM sermon_series', [], /permission denied/);
await refuses('anon', '', `UPDATE sermons SET picture_url=''`, [], /permission denied/);

await db.close?.();
console.log(`sermon pictures db: ${checks} checks passed`);
