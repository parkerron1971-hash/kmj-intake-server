// The owner's own suggestions stay the owner's, on a real Postgres (PGlite):
// supabase/APPLY-2026-12-07-owner-only-suggestions.sql. Before it, a seat reads every queue row and the
// playbook. The file runs twice. After it: a rule suggestion the nightly pass filed from the owner's own
// conversations is marked (the rows from before by the UPDATE, a new one by the trigger), a seat no longer reads
// it, the owner reads and approves it (with a seat or without one), every other queue row reads exactly as
// before, and no seat reads chief_playbooks. Made-up rows only.
//
// Run: PGLITE_MODULE=<path to @electric-sql/pglite/dist/index.js> node __tests__/owner_only_suggestions_db.mjs
import { pathToFileURL } from 'node:url';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const base = process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href
  : new URL('../output/marketing-qa/node_modules/@electric-sql/pglite/dist/index.js', import.meta.url).href;
const { PGlite } = await import(base);

const file = await readFile(new URL('../supabase/APPLY-2026-12-07-owner-only-suggestions.sql', import.meta.url), 'utf8');
const db = new PGlite();
const biz = '11111111-1111-4111-8111-111111111111';
const owner = '22222222-2222-4222-8222-222222222222';
const admin = '33333333-3333-4333-8333-333333333333';
const ownerWithSeat = '44444444-4444-4444-8444-444444444444';
const biz2 = '55555555-5555-4555-8555-555555555555';

await db.exec(`CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;
  CREATE SCHEMA auth;
  CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ select nullif(current_setting('app.uid', true), '')::uuid $$;
  GRANT USAGE ON SCHEMA auth TO authenticated; GRANT EXECUTE ON FUNCTION auth.uid() TO authenticated;
  CREATE TABLE public.businesses(id uuid PRIMARY KEY, owner_id uuid);
  CREATE TABLE public.business_users(business_id uuid, user_id uuid, status text);
  CREATE FUNCTION public.is_business_owner(b_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = public AS $$ SELECT EXISTS (SELECT 1 FROM public.businesses b WHERE b.id = b_id AND b.owner_id = auth.uid()) $$;
  CREATE FUNCTION public.is_business_member(b_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = public AS $$ SELECT EXISTS (SELECT 1 FROM public.business_users bu WHERE bu.business_id = b_id
      AND bu.user_id = auth.uid() AND bu.status = 'active') $$;
  CREATE TABLE public.agent_queue(id text PRIMARY KEY, business_id uuid NOT NULL, agent text, channel text,
    action_type text, subject text, body text, status text DEFAULT 'draft');
  ALTER TABLE public.agent_queue ENABLE ROW LEVEL SECURITY;
  -- The owner's own policy, as production has one of its own (a stand-in): every row of their business.
  CREATE POLICY owner_all ON public.agent_queue FOR ALL TO authenticated
    USING (public.is_business_owner(business_id)) WITH CHECK (public.is_business_owner(business_id));
  CREATE POLICY tenant_member_read ON public.agent_queue FOR SELECT TO authenticated
    USING (public.is_business_member(business_id));
  CREATE TABLE public.chief_playbooks(business_id uuid PRIMARY KEY, body text);
  ALTER TABLE public.chief_playbooks ENABLE ROW LEVEL SECURITY;
  CREATE POLICY tenant_member_read ON public.chief_playbooks FOR SELECT TO authenticated
    USING (public.is_business_member(business_id));
  GRANT SELECT, INSERT, UPDATE ON public.agent_queue, public.chief_playbooks TO authenticated;`);
await db.query('INSERT INTO businesses VALUES ($1, $2), ($3, $4)', [biz, owner, biz2, ownerWithSeat]);
await db.query(`INSERT INTO business_users VALUES ($1, $2, 'active'), ($3, $4, 'active'), ($3, $5, 'active')`,
  [biz, admin, biz2, ownerWithSeat, admin]);

// The spec line action_proposals.spec_to_body writes: actor, then surface.
const spec = (actor, surface) => `New rule: "A made-up rule."\n\nstatement: A made-up rule.\n\nProposed by ${actor}.\n\n` +
  `spec: {"action":{"type":"adopt_business_rule","statement":"A made-up rule.","polarity":"do"},"actor":"${actor}","surface":"${surface}"}`;
const row = (id, b, channel, type, body) => db.query(
  'INSERT INTO agent_queue(id, business_id, agent, channel, action_type, subject, body) VALUES ($1, $2, $3, $4, $5, $6, $7)',
  [id, b, 'chief', channel, type, 'A made-up subject', body]);
await row('rule-old', biz, 'action', 'chief_action', spec('chief:nightly', 'reflection'));
await row('rule-turn', biz, 'action', 'chief_action', spec('chief:turn', 'chat'));
await row('email', biz, 'email', 'email', 'Hello.');
await row('no-body', biz, null, null, null);
await row('rule-two', biz2, 'action', 'chief_action', spec('chief:nightly', 'reflection'));
await db.query(`INSERT INTO chief_playbooks VALUES ($1, 'A made-up playbook.'), ($2, 'Another.')`, [biz, biz2]);

let checks = 0;
const as = async (who, text, args) => {
  await db.exec(`SET app.uid = '${who}'; SET ROLE authenticated;`);
  try { return (await db.query(text, args)).rows; } finally { await db.exec(`RESET ROLE; SET app.uid = '';`); }
};
const ids = async (who, b = biz) =>
  (await as(who, 'SELECT id FROM agent_queue WHERE business_id = $1 ORDER BY id', [b])).map(r => r.id);
const eq = (a, b) => { assert.deepEqual(a, b); checks++; };

// Before: a seat reads every row, the owner's own suggestion and the playbook too.
eq(await ids(admin), ['email', 'no-body', 'rule-old', 'rule-turn']);
eq((await as(admin, 'SELECT count(*)::int AS n FROM chief_playbooks')).at(0).n, 2);

// Twice: the second run changes nothing.
await db.exec(file);
await db.exec(file);

// The mark: the nightly pass's suggestion only, in both businesses; nothing else.
const marked = (await db.query('SELECT id FROM agent_queue WHERE owner_only ORDER BY id')).rows.map(r => r.id);
eq(marked, ['rule-old', 'rule-two']);
eq((await db.query(`SELECT column_default, is_nullable FROM information_schema.columns
  WHERE table_name = 'agent_queue' AND column_name = 'owner_only'`)).rows[0], { column_default: 'false', is_nullable: 'NO' });

// A seat: every ordinary row as before, never the owner's suggestion.
eq(await ids(admin), ['email', 'no-body', 'rule-turn']);
eq(await ids(admin, biz2), []);
// The owner, with no seat row of their own: every row. One with a seat too: every row of their business.
eq(await ids(owner), ['email', 'no-body', 'rule-old', 'rule-turn']);
eq(await ids(ownerWithSeat, biz2), ['rule-two']);
// A login with nothing to do with the business: nothing.
eq(await ids('66666666-6666-4666-8666-666666666666'), []);

// The owner approves it (their own policy, untouched); a seat can't even find it to change.
eq((await as(owner, `UPDATE agent_queue SET status = 'approved' WHERE id = 'rule-old' RETURNING id`)).map(r => r.id), ['rule-old']);
eq((await as(admin, `UPDATE agent_queue SET status = 'dismissed' WHERE id = 'rule-old' RETURNING id`)).length, 0);

// A new one, filed by the server (code that doesn't know the column yet): marked on the way in.
await row('rule-new', biz, 'action', 'chief_action', spec('chief:nightly', 'reflection'));
await row('email-new', biz, 'email', 'email', 'Hi.');
eq((await db.query(`SELECT id, owner_only FROM agent_queue WHERE id IN ('rule-new', 'email-new') ORDER BY id`)).rows,
  [{ id: 'email-new', owner_only: false }, { id: 'rule-new', owner_only: true }]);
eq(await ids(admin), ['email', 'email-new', 'no-body', 'rule-turn']);

// chief_playbooks: no seat reads it, the owner's login neither (the server reads it as the service role).
eq((await as(admin, 'SELECT count(*)::int AS n FROM chief_playbooks')).at(0).n, 0);
eq((await as(owner, 'SELECT count(*)::int AS n FROM chief_playbooks')).at(0).n, 0);
eq((await db.query('SELECT count(*)::int AS n FROM chief_playbooks')).rows[0].n, 2);
eq((await db.query(`SELECT policyname FROM pg_policies WHERE tablename = 'chief_playbooks'`)).rows, []);

console.log(`owner_only_suggestions_db: ${checks} checks passed`);
