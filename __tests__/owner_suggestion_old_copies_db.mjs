// Old copies of the owner's own suggestions, reworded, on a real Postgres (PGlite):
// supabase/APPLY-2026-12-07-owner-suggestion-old-copies.sql. Part 1 counts and changes nothing. Part 2 changes
// nothing without part 1's numbers, or with numbers that don't match, and otherwise rewords exactly those rows:
// the expiry's title, the reminder's first line, a brief quoting the rule's own words, the expiry's activity
// label cut off at 120 characters and a receipt. Every other row is untouched: another business's, an ordinary
// rule's, one written before the suggestion, one that never quoted it. Twice changes nothing. Made-up rows only.
//
// Run: PGLITE_MODULE=<path to @electric-sql/pglite/dist/index.js> node __tests__/owner_suggestion_old_copies_db.mjs
import { pathToFileURL } from 'node:url';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const base = process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href
  : new URL('../output/marketing-qa/node_modules/@electric-sql/pglite/dist/index.js', import.meta.url).href;
const { PGlite } = await import(base);

const file = await readFile(new URL('../supabase/APPLY-2026-12-07-owner-suggestion-old-copies.sql', import.meta.url), 'utf8');
const cut = file.indexOf('-- ═══ Part 2');
assert.ok(cut > 0, 'part 2 is marked');
const part1 = file.slice(0, cut);
const part2 = (n, a) => file.slice(cut)
  .replace('expected_notifications int := null;', `expected_notifications int := ${n};`)
  .replace('expected_activity      int := null;', `expected_activity      int := ${a};`);

const db = new PGlite();
const A = '11111111-1111-4111-8111-111111111111';       // has the owner's own suggestion
const C = '55555555-5555-4555-8555-555555555555';       // has none
const WORDS = 'A suggested rule for you to look at';
const statement = 'Leave the made-up youth helper out of every made-up email about the made-up budget for the year.';
const S = `New rule: “${statement}”`;                    // the subject, as action_proposals.describe writes it
const O = 'New rule: “An ordinary made-up rule that any login may read.”';
const spec = (actor, surface) => `spec: {"action":{"type":"adopt_business_rule"},"actor":"${actor}","surface":"${surface}"}`;

await db.exec(`
  CREATE TABLE public.agent_queue(id text PRIMARY KEY, business_id uuid, channel text, action_type text,
    subject text, body text, created_at timestamptz);
  CREATE TABLE public.chief_notifications(id text PRIMARY KEY, business_id uuid, title text, body text,
    created_at timestamptz);
  CREATE TABLE public.chief_activity(id text PRIMARY KEY, business_id uuid, label text NOT NULL, summary text,
    created_at timestamptz);`);
const T0 = '2026-11-01T08:00:00Z', after = '2026-11-02T08:00:00Z', before = '2026-10-01T08:00:00Z';
await db.query(`INSERT INTO agent_queue VALUES ('mine', $1, 'action', 'chief_action', $2, $3, $4),
  ('ordinary', $1, 'action', 'chief_action', $5, $6, $4)`,
  [A, S, spec('chief:nightly', 'reflection'), T0, O, spec('chief:turn', 'chat')]);
const note = (id, b, title, body, at = after) =>
  db.query('INSERT INTO chief_notifications VALUES ($1, $2, $3, $4, $5)', [id, b, title, body, at]);
const act = (id, b, label, summary, at = after) =>
  db.query('INSERT INTO chief_activity VALUES ($1, $2, $3, $4, $5)', [id, b, label, summary, at]);
await note('expiry', A, `I let this go: ${S}`.slice(0, 120), 'Nobody approved it within 48 hours, so nothing was sent.');
await note('reminder', A, '3 things need your hand', `${S.slice(0, 100)}, and 2 more. Each is one tap in your Approval Queue.`);
await note('brief', A, 'Good morning', `One rule waits for you: ${statement} Two guests came Sunday.`);
await note('plain', A, 'Good evening', 'A made-up summary of a made-up day.');
await note('ordinary', A, 'Good morning', `Waiting: ${O}`);
await note('earlier', A, 'An old note', `Somehow already: ${S}`, before);
await note('elsewhere', C, 'Good morning', `Another business: ${S}`);
await act('expired', A, `Let go unapproved: ${S}`.slice(0, 120), 'Nobody approved it within 48 hours.');
await act('dismissed', A, `Dismissed: ${S}`, 'dismissed');
await act('sent', A, 'Sent: A made-up email', 'approved and sent');
await act('elsewhere', C, `Dismissed: ${S}`, 'dismissed');

let checks = 0;
const eq = (a, b) => { assert.deepEqual(a, b); checks++; };
const last = (results) => results.at(-1).rows[0];
const texts = async () => ({
  notes: Object.fromEntries((await db.query('SELECT id, title, body FROM chief_notifications ORDER BY id')).rows
    .map(r => [r.id, [r.title, r.body]])),
  acts: Object.fromEntries((await db.query('SELECT id, label, summary FROM chief_activity ORDER BY id')).rows
    .map(r => [r.id, [r.label, r.summary]])),
});
const refused = async (sql, says) => {
  await assert.rejects(db.exec(sql), e => says.test(String(e.message)));
  await db.exec('ROLLBACK');
  checks++;
};

// Part 1 counts the rows part 2 would change, and changes nothing.
const start = await texts();
eq(last(await db.exec(part1)), { notifications_to_reword: 3, activity_to_reword: 2 });
eq(await texts(), start);

// Part 2 without part 1's numbers, or with numbers that don't match, changes nothing.
await refused(file.slice(cut), /Run part 1 first/);
eq(await texts(), start);
await refused(part2(2, 2), /Part 1 said 2 and 2, but 3 and 2/);
eq(await texts(), start);

// With them: exactly those rows, and what's left is 0 and 0.
eq(last(await db.exec(part2(3, 2))), { notifications_left: 0, activity_left: 0 });
const now = await texts();
eq(now.notes.expiry, [`I let this go: ${WORDS}`, start.notes.expiry[1]]);
eq(now.notes.reminder, ['3 things need your hand', `${WORDS}, and 2 more. Each is one tap in your Approval Queue.`]);
eq(now.notes.brief, ['Good morning', `One rule waits for you: ${WORDS} Two guests came Sunday.`]);
eq(now.acts.expired, [`Let go unapproved: ${WORDS}`, start.acts.expired[1]]);
eq(now.acts.dismissed, [`Dismissed: ${WORDS}`, 'dismissed']);
for (const id of ['plain', 'ordinary', 'earlier', 'elsewhere']) eq(now.notes[id], start.notes[id]);
for (const id of ['sent', 'elsewhere']) eq(now.acts[id], start.acts[id]);
eq(JSON.stringify(now).includes(statement.slice(0, 30)), true);   // only in the rows it must not touch
eq(JSON.stringify([now.notes.expiry, now.notes.reminder, now.notes.brief, now.acts.expired, now.acts.dismissed])
  .includes(statement.slice(0, 20)), false);

// Twice: part 1 says 0 and 0, part 2 with the first numbers stops, and with 0 and 0 changes nothing.
eq(last(await db.exec(part1)), { notifications_to_reword: 0, activity_to_reword: 0 });
await refused(part2(3, 2), /Part 1 said 3 and 2, but 0 and 0/);
eq(last(await db.exec(part2(0, 0))), { notifications_left: 0, activity_left: 0 });
eq(await texts(), now);

console.log(`owner_suggestion_old_copies_db: ${checks} checks passed`);
