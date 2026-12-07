// Church documents, on a real Postgres (PGlite):
// supabase/APPLY-2026-12-05-church-documents.sql. A document's kind,
// audience, ask and places are the known ones; a team audience needs its
// teams and a board audience its board; a version belongs to its own
// church's document, keeps a file or typed words, and is numbered once per
// document; a version's adopting decision is its own church's; a read's
// person is its own church's, and a person (or a login) reads a version
// once; a church that leaves takes it all; the browser's roles can't read
// or write any of it; the files' bucket is private. Applying twice is safe.
//
// Run: PGLITE_MODULE=<path to @electric-sql/pglite/dist/index.js> node __tests__/church_documents_db.mjs
import { pathToFileURL } from 'node:url';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const base = process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href
  : new URL('../output/marketing-qa/node_modules/@electric-sql/pglite/dist/index.js', import.meta.url).href;
const { PGlite } = await import(base);

const sql = name => readFile(new URL(`../supabase/${name}`, import.meta.url), 'utf8');
const db = new PGlite();
const b1 = '11111111-1111-4111-8111-111111111111';
const b2 = '22222222-2222-4222-8222-222222222222';
await db.exec(`CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;
  CREATE TABLE public.businesses(id uuid PRIMARY KEY);
  CREATE TABLE public.contacts(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), business_id uuid);
  CREATE TABLE public.church_board_decisions(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), business_id uuid);
  CREATE SCHEMA storage;
  CREATE TABLE storage.buckets(id text PRIMARY KEY, name text, public boolean, file_size_limit bigint);
  INSERT INTO storage.buckets VALUES ('church-documents', 'church-documents', true, null);
  CREATE TABLE storage.objects(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bucket_id text, name text);
  ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
  GRANT USAGE ON SCHEMA storage TO anon, authenticated;
  GRANT SELECT, INSERT ON storage.objects TO anon, authenticated;`);
await db.query('INSERT INTO businesses(id) VALUES ($1), ($2)', [b1, b2]);
let checks = 0;
const refuses = async (text, args, message) => {
  await assert.rejects(db.query(text, args), e => { assert.match(e.message, message); return true; }); checks++;
};
const one = async (text, args) => (await db.query(text, args)).rows[0];

await db.exec(await sql('APPLY-2026-12-05-church-documents.sql'));
await db.exec(await sql('APPLY-2026-12-05-church-documents.sql'));   // idempotent
await db.exec(await sql('APPLY-2026-12-05-church-documents-rentals.sql'));   // PR 2: rentals
await db.exec(await sql('APPLY-2026-12-05-church-documents-rentals.sql'));   // idempotent

// The bucket is private, even one that was made public by hand before.
assert.equal((await one(`SELECT public, file_size_limit FROM storage.buckets WHERE id = 'church-documents'`)).public, false); checks++;

// And its boundary holds should a broad storage policy ever be added (the
// M-17 review's N7): a signed-in browser still reaches none of its files.
await db.exec(`CREATE POLICY everything_open ON storage.objects FOR ALL TO anon, authenticated USING (true) WITH CHECK (true);
  INSERT INTO storage.objects(bucket_id, name) VALUES ('church-documents', 'b1/doc/1-x.pdf'), ('avatars', 'me.png');`);
await db.exec('SET ROLE authenticated');
assert.equal(Number((await one(`SELECT count(*) AS n FROM storage.objects WHERE bucket_id = 'church-documents'`)).n), 0);
assert.equal(Number((await one(`SELECT count(*) AS n FROM storage.objects WHERE bucket_id = 'avatars'`)).n), 1); checks++;
await refuses(`INSERT INTO storage.objects(bucket_id, name) VALUES ('church-documents', 'b1/doc/2-y.pdf')`, [], /row-level security/);
await db.exec('RESET ROLE; DROP POLICY everything_open ON storage.objects');

// A document: a draft for the office unless it says otherwise.
const addDoc = `INSERT INTO church_documents(business_id, kind, title, audience, audience_teams, audience_board, places)
  VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING *`;
const bylaws = await one(addDoc, [b1, 'governing', 'Bylaws', 'everyone', [], null, []]);
assert.equal(bylaws.status, 'draft'); assert.equal(bylaws.ask, 'have'); assert.equal(bylaws.must_read, false);
assert.equal(bylaws.chief_answers, true); assert.equal(bylaws.short, ''); checks++;
const plain = await one(`INSERT INTO church_documents(business_id, kind, title) VALUES ($1, 'policy', 'Building Use') RETURNING *`, [b1]);
assert.equal(plain.audience, 'staff'); assert.deepEqual(plain.places, []); checks++;
await refuses(addDoc, [b1, 'memo', 'A memo', 'everyone', [], null, []], /check constraint/);
await refuses(addDoc, [b1, 'policy', '', 'everyone', [], null, []], /check constraint/);
await refuses(addDoc, [b1, 'policy', 'Odd', 'world', [], null, []], /check constraint/);
await refuses(addDoc, [b1, 'policy', 'Kids', 'teams', [], null, []], /church_documents_teams_need_teams/);
await refuses(addDoc, [b1, 'board', 'Minutes', 'board', [], null, []], /church_documents_board_needs_board/);
await refuses(addDoc, [b1, 'policy', 'Elsewhere', 'everyone', [], null, ['the_moon']], /church_documents_places/);
// An agreement goes to renters; nothing else does (PR 2).
assert.deepEqual((await one(addDoc, [b1, 'agreement', 'Facility Rental', 'staff', [], null, ['rentals']])).places, ['rentals']); checks++;
await refuses(addDoc, [b1, 'policy', 'Building Use', 'everyone', [], null, ['rentals']], /church_documents_rentals_are_agreements/);
await refuses(`INSERT INTO church_documents(business_id, kind, title, ask) VALUES ($1, 'policy', 'X', 'shout')`, [b1], /check constraint/);
await refuses(`INSERT INTO church_documents(business_id, kind, title, status) VALUES ($1, 'policy', 'X', 'lost')`, [b1], /check constraint/);
await refuses(`INSERT INTO church_documents(business_id, kind, title, review_months) VALUES ($1, 'policy', 'X', 0)`, [b1], /check constraint/);
const team = '33333333-3333-4333-8333-333333333333';
const kids = await one(addDoc, [b1, 'policy', 'Child Safety', 'teams', [team], null, ['room_requests', 'role_course']]);
assert.deepEqual(kids.audience_teams, [team]); checks++;
const theirs = await one(addDoc, [b2, 'policy', 'Their policy', 'everyone', [], null, []]);

// A version: its document is its own church's; a file or typed words;
// numbered once per document.
const addVersion = `INSERT INTO church_document_versions(business_id, document_id, n, file_path, source, body)
  VALUES ($1, $2, $3, $4, $5, $6) RETURNING *`;
const v1 = await one(addVersion, [b1, bylaws.id, 1, null, 'typed', '# Article I\nThe name.']);
assert.deepEqual(v1.outline, []); assert.equal(v1.scanned, false); assert.equal(Number(v1.size_bytes), 0); checks++;
await refuses(addVersion, [b1, bylaws.id, 1, null, 'typed', 'again'], /duplicate key/);
await refuses(addVersion, [b1, bylaws.id, 2, null, 'pdf', 'no file'], /church_document_versions_file_or_words/);
await refuses(addVersion, [b1, bylaws.id, 0, null, 'typed', 'zero'], /check constraint/);
await refuses(addVersion, [b1, theirs.id, 1, null, 'typed', 'not mine'], /foreign key/);
await refuses(addVersion, [b2, bylaws.id, 7, null, 'typed', 'not theirs'], /foreign key/);
await refuses(`INSERT INTO church_document_versions(business_id, document_id, n, outline) VALUES ($1, $2, 5, '{"a":1}')`,
  [b1, bylaws.id], /check constraint/);
const v2 = await one(addVersion, [b1, bylaws.id, 2, `${b1}/${bylaws.id}/2-${'a'.repeat(32)}.pdf`, 'pdf', 'words']);
assert.equal(v2.n, 2); checks++;

// A version's adopting decision is its own church's.
const vote = (await one('INSERT INTO church_board_decisions(business_id) VALUES ($1) RETURNING id', [b1])).id;
const theirVote = (await one('INSERT INTO church_board_decisions(business_id) VALUES ($1) RETURNING id', [b2])).id;
await db.query('UPDATE church_document_versions SET adopted_decision = $2 WHERE id = $1', [v2.id, vote]); checks++;
await refuses('UPDATE church_document_versions SET adopted_decision = $2 WHERE id = $1', [v2.id, theirVote], /not this church's/);
await refuses(`INSERT INTO church_document_versions(business_id, document_id, n, adopted_decision) VALUES ($1, $2, 3, $3)`,
  [b1, bylaws.id, theirVote], /not this church's/);

// A read: its person is its own church's; once per person, once per login,
// per version; a person and a login both reading is two reads.
const ana = (await one('INSERT INTO contacts(business_id) VALUES ($1) RETURNING id', [b1])).id;
const grace = (await one('INSERT INTO contacts(business_id) VALUES ($1) RETURNING id', [b2])).id;
const login = '44444444-4444-4444-8444-444444444444';
const addRead = `INSERT INTO church_document_reads(business_id, document_id, version_n, contact_id, user_id, name)
  VALUES ($1, $2, $3, $4, $5, $6) RETURNING *`;
const r1 = await one(addRead, [b1, kids.id, 1, ana, null, 'Ana Rivera']);
assert.equal(r1.how, 'tick'); assert.ok(r1.at); checks++;
await refuses(addRead, [b1, kids.id, 1, ana, null, 'Ana again'], /duplicate key/);
await one(addRead, [b1, kids.id, 2, ana, null, 'Ana Rivera']);                       // a new version asks again
await one(addRead, [b1, kids.id, 1, null, login, 'Olivia Office']);
await refuses(addRead, [b1, kids.id, 1, null, login, 'Olivia again'], /duplicate key/);
const upsert = await db.query(`INSERT INTO church_document_reads(business_id, document_id, version_n, user_id, name)
  VALUES ($1, $2, 1, $3, 'Olivia') ON CONFLICT (document_id, version_n, user_id) DO NOTHING RETURNING id`, [b1, kids.id, login]);
assert.equal(upsert.rows.length, 0); checks++;                                       // the server's on_conflict names it
await refuses(addRead, [b1, kids.id, 1, grace, null, 'Grace Member'], /not in this church/);
await refuses('UPDATE church_document_reads SET contact_id = $2 WHERE id = $1', [r1.id, grace], /not in this church/);
await refuses(addRead, [b1, kids.id, 1, null, null, 'Nobody'], /church_document_reads_who/);
await refuses(addRead, [b1, theirs.id, 1, ana, null, 'Ana'], /foreign key/);
await refuses(`INSERT INTO church_document_reads(business_id, document_id, version_n, user_id, how) VALUES ($1, $2, 1, $3, 'shrug')`,
  [b1, kids.id, '55555555-5555-4555-8555-555555555555'], /check constraint/);

// A document that goes takes its versions and reads; a church that leaves
// takes everything.
await db.query('DELETE FROM church_documents WHERE id = $1', [kids.id]);
assert.equal((await one('SELECT count(*)::int AS n FROM church_document_reads WHERE document_id = $1', [kids.id])).n, 0); checks++;
await db.query('DELETE FROM businesses WHERE id = $1', [b1]);
for (const t of ['church_documents', 'church_document_versions', 'church_document_reads']) {
  assert.equal((await one(`SELECT count(*)::int AS n FROM ${t} WHERE business_id = $1`, [b1])).n, 0, t); checks++;
}
assert.equal((await one('SELECT count(*)::int AS n FROM church_documents WHERE business_id = $1', [b2])).n, 1); checks++;

// The browser's roles can't read or write any of it; RLS is on with no policies.
for (const t of ['church_documents', 'church_document_versions', 'church_document_reads']) {
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`SET ROLE ${role}`);
    await assert.rejects(db.query(`SELECT * FROM ${t}`), /permission denied/); checks++;
    await db.exec('RESET ROLE');
  }
  const rls = await one(`SELECT relrowsecurity FROM pg_class WHERE relname = $1`, [t]);
  assert.equal(rls.relrowsecurity, true);
  assert.equal((await one(`SELECT count(*)::int AS n FROM pg_policies WHERE tablename = $1`, [t])).n, 0); checks++;
}
await db.exec('SET ROLE authenticated');
await assert.rejects(db.query(`SELECT church_document_same_business()`), /permission denied|trigger functions/); checks++;
await db.exec('RESET ROLE');

console.log(`church documents db: ${checks} checks passed`);
