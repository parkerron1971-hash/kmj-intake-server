// Old copies of the owner's own suggestions, reworded, on a real Postgres (PGlite):
// supabase/APPLY-2026-12-07-owner-suggestion-old-copies.sql. Part 1 counts by kind of row and changes nothing.
// Part 2 changes nothing without part 1's numbers, or with numbers that don't match, and otherwise rewords exactly
// the copies: the expiry's title (cut at 120), the reminder's first line, a brief's body and suggested action, the
// weekly briefing, the expiry's activity label (cut at 120) and a receipt. It leaves every other row as it was:
// another kind of row (a task, a member's text), a receipt that only starts like a rule, another business's row, an
// ordinary rule's, an approved rule's, one written before the suggestion. Twice changes nothing. Made-up rows only.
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
const part2 = (n, a, b) => file.slice(cut)
  .replace('expected_notifications int := null;', `expected_notifications int := ${n};`)
  .replace('expected_activity      int := null;', `expected_activity      int := ${a};`)
  .replace('expected_briefings     int := null;', `expected_briefings     int := ${b};`);

const db = new PGlite();
const A = '11111111-1111-4111-8111-111111111111';       // has the owner's own suggestions
const C = '55555555-5555-4555-8555-555555555555';       // has none
const WORDS = 'A suggested rule for you to look at';
const statement = 'Leave the made-up youth helper out of every made-up email about the made-up budget for the year.';
const S = `New rule: “${statement}”`;                    // the subject, as action_proposals.describe writes it
const later = 'Ask the made-up greeters to arrive a little earlier on made-up Sundays.';
const approved = 'Send the made-up bulletin to the made-up printer every Thursday morning.';
const O = 'New rule: “An ordinary made-up rule that any login may read.”';
const spec = (actor, surface) => `spec: {"action":{"type":"adopt_business_rule"},"actor":"${actor}","surface":"${surface}"}`;

await db.exec(`
  CREATE TABLE public.agent_queue(id text PRIMARY KEY, business_id uuid, channel text, action_type text,
    subject text, body text, status text, created_at timestamptz);
  CREATE TABLE public.chief_notifications(id text PRIMARY KEY, business_id uuid, type text, title text, body text,
    suggested_action text, action_payload jsonb, created_at timestamptz);
  CREATE TABLE public.chief_activity(id text PRIMARY KEY, business_id uuid, action_type text, label text NOT NULL,
    summary text, created_at timestamptz);
  CREATE TABLE public.insights(id text PRIMARY KEY, business_id uuid, title text, body text, evidence jsonb,
    created_at timestamptz);`);
const T0 = '2026-11-01T08:00:00Z', after = '2026-11-02T08:00:00Z', before = '2026-10-01T08:00:00Z';
const T2 = '2026-11-05T08:00:00Z', after2 = '2026-11-06T08:00:00Z';
const queue = (id, subject, actor, surface, status, at) => db.query(
  'INSERT INTO agent_queue VALUES ($1, $2, $3, $4, $5, $6, $7, $8)',
  [id, A, 'action', 'chief_action', subject, spec(actor, surface), status, at]);
await queue('mine', S, 'chief:nightly', 'reflection', 'expired', T0);
await queue('ordinary', O, 'chief:turn', 'chat', 'draft', T0);
await queue('approved', `New rule: “${approved}”`, 'chief:nightly', 'reflection', 'approved', T0);
await queue('later', `New rule: “${later}”`, 'chief:nightly', 'reflection', 'dismissed', T2);
const note = (id, b, type, title, body, { dedup = null, suggested = null, at = after } = {}) => db.query(
  'INSERT INTO chief_notifications VALUES ($1, $2, $3, $4, $5, $6, $7, $8)',
  [id, b, type, title, body, suggested, dedup ? JSON.stringify({ dedup_key: dedup }) : null, at]);
const act = (id, b, type, label, summary, at = after) =>
  db.query('INSERT INTO chief_activity VALUES ($1, $2, $3, $4, $5, $6)', [id, b, type, label, summary, at]);
const insight = (id, b, kind, body, at = after) => db.query('INSERT INTO insights VALUES ($1, $2, $3, $4, $5, $6)',
  [id, b, 'Weekly Briefing', body, JSON.stringify({ kind }), at]);

// The copies, as the code wrote them.
await note('expiry', A, 'reminder', `I let this go: ${S}`.slice(0, 120), 'Nobody approved it within 48 hours.',
  { dedup: 'proposal_expired:mine' });
await note('reminder', A, 'reminder', '3 things need your hand',
  `${S.slice(0, 100)}, and 2 more. Each is one tap in your Approval Queue.`, { dedup: `needs_hand:${A}` });
await note('brief', A, 'morning_brief', 'Good morning', `One rule waits for you: ${statement} Two guests came Sunday.`,
  { suggested: `Approve “${statement}”` });
await act('expired', A, 'proposal_expired', `Let go unapproved: ${S}`.slice(0, 120), 'Nobody approved it within 48 hours.');
await act('dismissed', A, 'dismiss_draft', `Dismissed: ${S}`, 'dismissed');
await insight('weekly', A, 'weekly_briefing', `This week: ${statement} is waiting.`);
// Everything else.
await note('plain', A, 'evening_summary', 'Good evening', 'A made-up summary of a made-up day.');
await note('text', A, 'sms_inbound', 'New text from a made-up member', statement);
await note('ordinary', A, 'morning_brief', 'Good morning', `Waiting: ${O}`);
await note('approved', A, 'morning_brief', 'Good morning', `Now a rule: ${approved}`);
await note('before-later', A, 'midday_ping', 'Midday', `Somehow already: ${later}`);
await note('earlier', A, 'morning_brief', 'An old note', `Somehow already: ${S}`, { at: before });
await note('elsewhere', C, 'morning_brief', 'Good morning', `Another business: ${S}`);
await note('after-later', A, 'midday_ping', 'Midday', `Waiting: ${later}`, { at: after2 });
await act('task', A, 'create_task', '✅ Task: Leave the made-up youth helper out', 'added');
await act('other-draft', A, 'dismiss_draft', 'Dismissed: Leave the made-up youth helper out', 'dismissed');
await act('sent', A, 'approve_draft', 'Sent: A made-up email', 'approved and sent');
await act('elsewhere', C, 'dismiss_draft', `Dismissed: ${S}`, 'dismissed');
await insight('other-insight', A, 'observation', `A made-up note: ${statement}`);

let checks = 0;
const eq = (a, b) => { assert.deepEqual(a, b); checks++; };
const counts = (results) => Object.fromEntries(results.at(-1).rows.map(r => [`${r.rows_in}/${r.kind}`, r.rows_to_reword ?? r.rows_left]));
const texts = async () => ({
  notes: Object.fromEntries((await db.query('SELECT id, title, body, suggested_action FROM chief_notifications ORDER BY id')).rows
    .map(r => [r.id, [r.title, r.body, r.suggested_action]])),
  acts: Object.fromEntries((await db.query('SELECT id, label, summary FROM chief_activity ORDER BY id')).rows
    .map(r => [r.id, [r.label, r.summary]])),
  insights: Object.fromEntries((await db.query('SELECT id, body FROM insights ORDER BY id')).rows.map(r => [r.id, r.body])),
});
const refused = async (sql, says) => {
  await assert.rejects(db.exec(sql), e => says.test(String(e.message)));
  await db.exec('ROLLBACK');
  checks++;
};
const want = {
  '1 notifications/morning_brief': 1, '1 notifications/midday_ping': 1, '1 notifications/evening_summary': 0,
  '1 notifications/reminder': 1, '1 notifications/expiry': 1, '1 notifications/all of these': 4,
  '2 activity/proposal_expired': 1, '2 activity/approve_draft': 0, '2 activity/dismiss_draft': 1,
  '2 activity/edit_draft': 0, '2 activity/save_draft': 0, '2 activity/rewrite_draft': 0, '2 activity/all of these': 2,
  '3 weekly briefings/weekly_briefing': 1, '3 weekly briefings/all of these': 1,
};
const none = Object.fromEntries(Object.keys(want).map(k => [k, 0]));

// Part 1 counts each kind of row part 2 would change, and changes nothing.
const start = await texts();
eq(counts(await db.exec(part1)), want);
eq(await texts(), start);

// Part 2 without part 1's numbers, or with numbers that don't match, changes nothing.
await refused(file.slice(cut), /Run part 1 first/);
eq(await texts(), start);
await refused(part2(4, 2, 0), /Part 1 said 4, 2 and 0, but 4, 2 and 1/);
eq(await texts(), start);

// With them: exactly the copies, and what's left is 0 everywhere.
eq(counts(await db.exec(part2(4, 2, 1))), none);
const now = await texts();
eq(now.notes.expiry, [`I let this go: ${WORDS}`, start.notes.expiry[1], null]);
eq(now.notes.reminder, ['3 things need your hand', `${WORDS}, and 2 more. Each is one tap in your Approval Queue.`, null]);
eq(now.notes.brief, ['Good morning', `One rule waits for you: ${WORDS} Two guests came Sunday.`, `Approve “${WORDS}”`]);
eq(now.notes['after-later'], ['Midday', `Waiting: ${WORDS}`, null]);
eq(now.acts.expired, [`Let go unapproved: ${WORDS}`, start.acts.expired[1]]);
eq(now.acts.dismissed, [`Dismissed: ${WORDS}`, 'dismissed']);
eq(now.insights.weekly, `This week: ${WORDS} is waiting.`);
for (const id of ['plain', 'text', 'ordinary', 'approved', 'before-later', 'earlier', 'elsewhere']) eq(now.notes[id], start.notes[id]);
for (const id of ['task', 'other-draft', 'sent', 'elsewhere']) eq(now.acts[id], start.acts[id]);
eq(now.insights['other-insight'], start.insights['other-insight']);

// Twice: part 1 says 0 everywhere, part 2 with the first numbers stops, and with 0, 0 and 0 changes nothing.
eq(counts(await db.exec(part1)), none);
await refused(part2(4, 2, 1), /Part 1 said 4, 2 and 1, but 0, 0 and 0/);
eq(counts(await db.exec(part2(0, 0, 0))), none);
eq(await texts(), now);

console.log(`owner_suggestion_old_copies_db: ${checks} checks passed`);
