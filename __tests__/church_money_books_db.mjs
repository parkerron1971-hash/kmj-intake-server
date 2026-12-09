// The church money guard on the books' other ten tables, on a real Postgres
// (PGlite): supabase/APPLY-2026-12-09-church-money-books.sql over the
// 2026-09-29 money wall, the 2026-10-27 Giving keeper and the 2026-11-18
// ticks, as production has them.
//
// 1. READS. At the church: the owner, an Admin and the tick holders read the
//    same rows before and after; outbound_transfers takes the bank tick. A
//    Manager, a Member and a Viewer with no tick read none of the church's
//    rows after. The accountant reads what they read before (these ten have
//    no accountant rule today, so nothing, before and after). At the shop,
//    every login reads exactly what it read before. The signed-out role and
//    a login with no seat read nothing, before and after.
// 2. WRITES. At the church: the owner, an Admin and a Work tick write what
//    they wrote before; a See tick, a Manager or Member with no tick, and a
//    Viewer change nothing. At the shop: unchanged.
// 3. THE FILE STOPS ITSELF, with nothing applied: when the signed-out role
//    can read a row, when a login with no seat can, when a guard isn't the
//    2026-11-18 body, when the signed-in login may not run a guard, when a
//    table is missing, and when the owner, an Admin or the accountant would
//    read differently after. A read refused outright (as production refuses
//    the signed-out role) counts as reading nothing.
// 4. Run twice, it answers the same. The rollback puts every answer back.
//
// The fixture mirrors what production's catalog said on 2026-12-09: each of
// the ten tables' permissive policies by name and qual.
//
// Made-up church, made-up people.
// Run: PGLITE_MODULE=<path to @electric-sql/pglite/dist/index.js> node __tests__/church_money_books_db.mjs
import { pathToFileURL } from 'node:url';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const { PGlite } = await import(process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href
  : '../output/marketing-qa/node_modules/@electric-sql/pglite/dist/index.js');

const sql = name => readFile(new URL(`../supabase/${name}`, import.meta.url), 'utf8');
const church = '11111111-1111-4111-8111-111111111111';
const shop = '22222222-2222-4222-8222-222222222222';
const u = n => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const [owner, admin, accountant, manager, member, viewer, stranger, barber, shopHand, seer, worker, banker] =
  [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map(u);
const PEOPLE = {
  owner: [owner], admin: [admin], accountant: [accountant], manager: [manager], member: [member], viewer: [viewer],
  seer: [seer], worker: [worker], banker: [banker], stranger: [stranger], barber: [barber], shopHand: [shopHand],
  anon: ['', 'anon'], nobody: [''],
};
const TEN = ['chart_of_accounts', 'coa_external_mappings', 'accounting_periods', 'period_edit_overrides',
  'category_rules', 'gl_divergence_alarms', 'quickbooks_pushed_entries', 'outbound_transfers', 'business_budgets',
  'grant_budget_lines'];
// The eleven the earlier files guard, which the 2026-11-18 file needs to be there.
const TEAM_WRITES = ['invoices', 'bills', 'business_expenses', 'customer_ledger', 'plaid_transactions'];
const MONEY = [...TEAM_WRITES, 'journal_entries', 'ledger_entries', 'plaid_accounts', 'chief_bookkeeping_proposals'];
const BESIDE = ['events', 'chief_notifications'];
const APPLY = await sql('APPLY-2026-12-09-church-money-books.sql');
const ROLLBACK = await sql('ROLLBACK-2026-12-09-church-money-books.sql');
const HOLDERS = await sql('APPLY-2026-11-18-church-money-holders.sql');
const READINESS = await sql('APPLY-2026-09-29-ministry-readiness.sql');
const cut = (text, from, to) => {
  const a = text.indexOf(from), b = text.indexOf(to, a);
  assert.ok(a >= 0 && b > a, `the file still has ${from}`);
  return text.slice(a, b);
};
const READINESS_BLOCK = cut(READINESS, 'create or replace function public.ministry_finance_access',
  '\ncreate table if not exists public.ministry_care_requests')
  + cut(READINESS, '-- Keep financial notifications/events', '\n-- Every roster write');
const OWNER_Q = t => `EXISTS (SELECT 1 FROM businesses b WHERE b.id = ${t}.business_id AND b.owner_id = auth.uid())`;
// Production's permissive policies on the ten, 2026-12-09 (pg_policies).
const TODAY = {
  accounting_periods: [['accounting_periods_owner_read', 'SELECT', 'public', OWNER_Q('accounting_periods')],
    ['tenant_member_read', 'SELECT', 'authenticated', 'public.is_business_member(business_id)']],
  business_budgets: [['business_budgets_owner_all', 'ALL', 'public', OWNER_Q('business_budgets')],
    ['tenant_member_read', 'SELECT', 'authenticated', 'public.is_business_member(business_id)'],
    ['tenant_writer_write', 'ALL', 'authenticated', 'public.is_business_writer(business_id)']],
  category_rules: [['category_rules_owner_select', 'SELECT', 'public', OWNER_Q('category_rules')],
    ['category_rules_owner_insert', 'INSERT', 'public', OWNER_Q('category_rules')],
    ['category_rules_owner_update', 'UPDATE', 'public', OWNER_Q('category_rules')],
    ['category_rules_owner_delete', 'DELETE', 'public', OWNER_Q('category_rules')],
    ['tenant_member_read', 'SELECT', 'authenticated', 'public.is_business_member(business_id)'],
    ['tenant_writer_write', 'ALL', 'authenticated', 'public.is_business_writer(business_id)']],
  chart_of_accounts: [['chart_of_accounts_owner_read', 'SELECT', 'public', OWNER_Q('chart_of_accounts')],
    ['tenant_member_read', 'SELECT', 'authenticated', 'public.is_business_member(business_id)'],
    ['tenant_writer_write', 'ALL', 'authenticated', 'public.is_business_writer(business_id)']],
  coa_external_mappings: [['coa_ext_map_owner_select', 'SELECT', 'authenticated', OWNER_Q('coa_external_mappings')],
    ['tenant_member_read', 'SELECT', 'authenticated', 'public.is_business_member(business_id)']],
  gl_divergence_alarms: [['gl_alarms_owner_read', 'SELECT', 'public', OWNER_Q('gl_divergence_alarms')],
    ['tenant_member_read', 'SELECT', 'authenticated', 'public.is_business_member(business_id)']],
  grant_budget_lines: [['business_member_access', 'ALL', 'public',
    'business_id IN (SELECT businesses.id FROM businesses WHERE businesses.owner_id = auth.uid())'],
    ['tenant_member_read', 'SELECT', 'public', 'public.is_business_member(business_id)'],
    ['tenant_writer_write', 'ALL', 'public', 'public.is_business_writer(business_id)']],
  outbound_transfers: [['outbound_transfers_owner_read', 'SELECT', 'public', OWNER_Q('outbound_transfers')],
    ['tenant_member_read', 'SELECT', 'authenticated', 'public.is_business_member(business_id)']],
  period_edit_overrides: [['period_overrides_owner_read', 'SELECT', 'public', OWNER_Q('period_edit_overrides')],
    ['tenant_member_read', 'SELECT', 'authenticated', 'public.is_business_member(business_id)']],
  quickbooks_pushed_entries: [['qb_pushed_owner_select', 'SELECT', 'authenticated', OWNER_Q('quickbooks_pushed_entries')],
    ['tenant_member_read', 'SELECT', 'authenticated', 'public.is_business_member(business_id)']],
};
let checks = 0;

async function build({ anonReads = false, oddGuard = false, missing = null, guardShut = false } = {}) {
  const db = new PGlite();
  await db.exec(`
CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;
CREATE SCHEMA auth;
GRANT USAGE ON SCHEMA auth TO anon, authenticated, service_role;
GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
-- Supabase's auth.uid(): the sub claim, from either setting PostgREST may use.
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
  SELECT coalesce(nullif(current_setting('request.jwt.claim.sub', true), ''),
                  nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')::uuid $$;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON FUNCTIONS TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO anon, authenticated, service_role;
CREATE TABLE public.businesses(id uuid PRIMARY KEY, owner_id uuid, type text);
CREATE TABLE public.business_users(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), business_id uuid NOT NULL
  REFERENCES public.businesses(id) ON DELETE CASCADE, user_id uuid, role text, status text, joined_at timestamptz DEFAULT now());
CREATE TABLE public.business_collaborators(business_id uuid, user_id uuid, role text, status text);
CREATE TABLE public.events(id text PRIMARY KEY, business_id uuid, event_type text, note text);
CREATE TABLE public.chief_notifications(id text PRIMARY KEY, business_id uuid, data jsonb, note text, status text DEFAULT 'unread');
CREATE FUNCTION public.zz_try(q text) RETURNS text LANGUAGE plpgsql AS $$
begin
  execute q;
  return 'ok';
exception
  when insufficient_privilege then return 'refused';
  when others then return 'error: ' || sqlstate || ' ' || sqlerrm;
end $$;
CREATE FUNCTION public.is_business_owner(b_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$
  SELECT exists(SELECT 1 FROM businesses WHERE id = b_id AND owner_id = auth.uid()) $$;
CREATE FUNCTION public.is_business_member(b_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$
  SELECT exists(SELECT 1 FROM business_users WHERE business_id = b_id AND user_id = auth.uid() AND status = 'active') $$;
CREATE FUNCTION public.is_business_admin(b_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$
  SELECT exists(SELECT 1 FROM business_users WHERE business_id = b_id AND user_id = auth.uid() AND status = 'active' AND role = 'admin') $$;
CREATE FUNCTION public.is_business_collaborator(b_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$
  SELECT exists(SELECT 1 FROM business_collaborators WHERE business_id = b_id AND user_id = auth.uid() AND status = 'active') $$;
ALTER TABLE public.businesses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.business_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.business_collaborators ENABLE ROW LEVEL SECURITY;
CREATE POLICY businesses_owner ON public.businesses FOR ALL USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY businesses_member_read ON public.businesses FOR SELECT USING (public.is_business_member(businesses.id));
CREATE POLICY business_users_owner_all ON public.business_users FOR ALL USING (public.is_business_owner(business_users.business_id)) WITH CHECK (public.is_business_owner(business_users.business_id));
CREATE POLICY business_users_self_read ON public.business_users FOR SELECT USING (user_id = auth.uid());
CREATE POLICY collaborators_self_read ON public.business_collaborators FOR SELECT USING (user_id = auth.uid());
`);
  // As production: the signed-out role may not run these two, so a policy that reaches them refuses its read.
  await db.exec(`REVOKE EXECUTE ON FUNCTION public.is_business_member(uuid) FROM anon, PUBLIC;
    REVOKE EXECUTE ON FUNCTION public.is_business_owner(uuid) FROM anon, PUBLIC;`);
  const seats = await sql('APPLY-2026-07-31-seat-access-data-plane.sql');
  await db.exec(cut(seats, 'create or replace function public.is_business_writer', '\ndo $$'));
  for (const t of MONEY) {
    await db.exec(`CREATE TABLE public.${t}(id text PRIMARY KEY, business_id uuid, note text${t === 'invoices'
      ? ', is_gift boolean NOT NULL DEFAULT false, total numeric' : ''})`);
  }
  for (const t of [...MONEY, ...BESIDE]) {
    await db.exec(`ALTER TABLE public.${t} ENABLE ROW LEVEL SECURITY;
      CREATE POLICY tenant_member_read ON public.${t} FOR SELECT TO authenticated USING (public.is_business_member(business_id));`);
  }
  await db.exec(READINESS_BLOCK);
  await db.exec(await sql('APPLY-2026-10-27-church-keys.sql'));
  await db.exec(await sql('APPLY-2026-10-27-church-keys-gift-rows.sql'));
  await db.exec(HOLDERS);
  if (guardShut) {
    await db.exec(`REVOKE EXECUTE ON FUNCTION public.ministry_finance_guard(uuid) FROM authenticated, PUBLIC`);
  }
  if (oddGuard) {
    // A guard that isn't the 2026-11-18 body (one clause more).
    await db.exec(`create or replace function public.ministry_finance_bank_guard(b_id uuid)
      returns boolean language sql stable security definer set search_path=public as $$ select true or b_id is null $$;`);
  }
  for (const t of TEN) {
    if (t === missing) continue;
    await db.exec(`CREATE TABLE public.${t}(id text PRIMARY KEY, business_id uuid, note text);
      ALTER TABLE public.${t} ENABLE ROW LEVEL SECURITY;`);
    for (const [name, cmd, to, q] of TODAY[t]) {
      const using = cmd === 'INSERT' ? '' : ` USING (${q})`;
      const check = cmd === 'SELECT' || cmd === 'DELETE' ? '' : ` WITH CHECK (${q})`;
      await db.exec(`CREATE POLICY ${name} ON public.${t} FOR ${cmd} TO ${to}${using}${check}`);
    }
  }
  if (anonReads) {
    await db.exec(`CREATE POLICY zz_anyone ON public.category_rules FOR SELECT TO anon USING (true)`);
  }

  await db.query('INSERT INTO businesses VALUES ($1, $2, $3), ($4, $5, $6)', [church, owner, 'church', shop, barber, 'barber']);
  for (const [biz, who, role] of [[church, admin, 'admin'], [church, manager, 'manager'], [church, member, 'member'],
    [church, viewer, 'viewer'], [church, seer, 'manager'], [church, worker, 'member'], [church, banker, 'manager'],
    [shop, shopHand, 'member']]) {
    await db.query(`INSERT INTO business_users(business_id, user_id, role, status) VALUES ($1, $2, $3, 'active')`, [biz, who, role]);
  }
  await db.query(`INSERT INTO business_collaborators VALUES ($1, $2, 'accountant', 'active')`, [church, accountant]);
  // The owner's yes: a See tick, a Work tick, a See tick with the bank.
  for (const [who, level, bank] of [[seer, 'see', false], [worker, 'work', false], [banker, 'see', true]]) {
    await db.query('SELECT public.church_money_grant($1, $2, $3, false, $4, $5)', [church, who, level, bank, owner]);
  }
  for (const t of TEN) {
    if (t === missing) continue;
    await db.exec(`INSERT INTO ${t}(id, business_id) VALUES ('${t}-church', '${church}'), ('${t}-shop', '${shop}')`);
  }

  const SNAP = table => `SELECT coalesce(jsonb_object_agg(t.id, to_jsonb(t)), '{}'::jsonb) AS rows FROM ${table} t`;
  const rowsOf = result => Object.fromEntries(Object.entries(result.rows[0].rows).map(([k, v]) => [k, JSON.stringify(v)]));
  async function ask(who, text, table = null) {
    const [uid, role = 'authenticated'] = Array.isArray(who) ? who : [who];
    const as = `SET LOCAL ROLE ${role}; SELECT set_config('request.jwt.claim.sub', '${uid}', true)`;
    try {
      if (!table) {
        await db.exec(`BEGIN; ${as}`);
        try {
          return (await db.query(text)).rows.map(x => x.id).sort();
        } catch (e) {
          if (e.code === '42501') return 'refused';    // refused outright, as production refuses anon
          throw e;
        }
      }
      const was = rowsOf((await db.exec(`BEGIN; ${SNAP(table)}; ${as}`))[1]);
      const said = (await db.query(`SELECT public.zz_try($1) AS said`, [text])).rows[0].said;
      if (said === 'refused') return 'refused';
      assert.equal(said, 'ok', `as ${JSON.stringify(who)}: ${text}`);
      const is = rowsOf((await db.exec(`RESET ROLE; ${SNAP(table)}`))[1]);
      return [...Object.keys(is).filter(k => !(k in was)).map(k => `+${k}`),
        ...Object.keys(was).filter(k => !(k in is)).map(k => `-${k}`),
        ...Object.keys(was).filter(k => k in is && is[k] !== was[k]).map(k => `~${k}`)].sort();
    } finally { await db.exec('ROLLBACK'); }
  }
  const sees = async (who, t) => { const got = await ask(who, `SELECT id FROM ${t} ORDER BY id`); return got === 'refused' ? [] : got; };
  const writes = async (who, t, biz) => {
    const b = biz === 'church' ? church : shop, row = `${t}-${biz}`;
    return {
      insert: await ask(who, `INSERT INTO ${t}(id, business_id) VALUES ('probe', '${b}')`, t),
      update: await ask(who, `UPDATE ${t} SET note = 'probe' WHERE id = '${row}'`, t),
      delete: await ask(who, `DELETE FROM ${t} WHERE id = '${row}'`, t),
    };
  };
  const answers = async () => {
    const out = {};
    for (const [name, who] of Object.entries(PEOPLE)) {
      for (const t of TEN) {
        out[`${name} sees ${t}`] = await sees(who, t);
        for (const biz of ['church', 'shop']) {
          for (const [k, v] of Object.entries(await writes(who, t, biz))) out[`${name} ${k} ${t} @${biz}`] = v;
        }
      }
    }
    return out;
  };
  return { db, answers, sees };
}

const policies = async db => (await db.query(`SELECT tablename, policyname, permissive, cmd FROM pg_policies
  WHERE schemaname = 'public' AND policyname LIKE 'church_money_books_%' ORDER BY 1, 2`)).rows;

// ─── 1 and 2: who reads and writes, before and after ─────────────────
{
  const { db, answers } = await build();
  const before = await answers();
  await db.exec(APPLY);
  const after = await answers();
  await db.exec(APPLY);
  assert.deepEqual(await answers(), after, 'run twice, it answers the same');
  checks++;
  const rows = await policies(db);
  assert.equal(rows.length, 40);
  assert.ok(rows.every(r => r.permissive === 'RESTRICTIVE'));
  for (const t of TEN) assert.deepEqual(rows.filter(r => r.tablename === t).map(r => r.cmd).sort(),
    ['DELETE', 'INSERT', 'SELECT', 'UPDATE'], t);
  checks++;

  const KEPT_OUT = ['manager', 'member', 'viewer'];
  const changed = Object.keys(before).filter(k => JSON.stringify(before[k]) !== JSON.stringify(after[k]));
  for (const k of changed) {
    const [who] = k.split(' ');
    const atChurch = k.includes(' sees ') ? true : k.endsWith('@church');
    assert.ok(atChurch, `only the church changes: ${k}`);
    const bankOnly = k.includes('outbound_transfers') && ['seer', 'worker'].includes(who);
    const seeOnly = !k.includes(' sees ') && ['seer', 'banker'].includes(who);
    assert.ok(KEPT_OUT.includes(who) || bankOnly || seeOnly,
      `${k}: ${JSON.stringify(before[k])} -> ${JSON.stringify(after[k])}`);
  }
  checks++;

  // Reads at the church, after.
  for (const t of TEN) {
    for (const who of ['owner', 'admin']) assert.ok(after[`${who} sees ${t}`].includes(`${t}-church`), `${who} ${t}`);
    for (const who of KEPT_OUT) {
      assert.ok(before[`${who} sees ${t}`].includes(`${t}-church`), `${who} read ${t} before`);
      assert.ok(!after[`${who} sees ${t}`].includes(`${t}-church`), `${who} reads ${t} after`);
    }
    const bank = t === 'outbound_transfers';
    for (const who of ['seer', 'worker']) assert.equal(after[`${who} sees ${t}`].includes(`${t}-church`), !bank, `${who} ${t}`);
    assert.ok(after[`banker sees ${t}`].includes(`${t}-church`), `banker ${t}`);
    assert.deepEqual(after[`accountant sees ${t}`], before[`accountant sees ${t}`], `accountant ${t}`);
    for (const who of ['anon', 'nobody', 'stranger']) assert.deepEqual(after[`${who} sees ${t}`], [], `${who} ${t}`);
    for (const who of ['barber', 'shopHand']) assert.deepEqual(after[`${who} sees ${t}`], before[`${who} sees ${t}`]);
    checks += 8;
  }
  // Writes at the church, after: where a login wrote before, only the owner,
  // an Admin and the Work tick still do.
  for (const t of TEN) {
    for (const k of ['insert', 'update', 'delete']) {
      for (const who of ['owner', 'admin', 'worker']) {
        if (t === 'outbound_transfers' && who === 'worker') continue;
        assert.deepEqual(after[`${who} ${k} ${t} @church`], before[`${who} ${k} ${t} @church`], `${who} ${k} ${t}`);
      }
      for (const who of [...KEPT_OUT, 'seer', 'banker']) {
        const got = after[`${who} ${k} ${t} @church`];
        assert.ok(got === 'refused' || (Array.isArray(got) && got.length === 0), `${who} ${k} ${t}: ${JSON.stringify(got)}`);
      }
      checks++;
    }
  }
  // Somebody wrote before who doesn't now: the team policy let a Manager write.
  assert.deepEqual(before['manager insert chart_of_accounts @church'], ['+probe']);
  assert.equal(after['manager insert chart_of_accounts @church'], 'refused');
  assert.deepEqual(after['worker insert chart_of_accounts @church'], ['+probe']);
  checks++;

  // 4. The rollback puts every answer back.
  await db.exec(ROLLBACK);
  assert.deepEqual(await policies(db), []);
  assert.deepEqual(await answers(), before, 'after the rollback, every answer is the one from before');
  await db.exec(ROLLBACK);
  checks++;
  await db.close();
}

// ─── 3: the file stops itself, with nothing applied ──────────────────
for (const [what, opts, words] of [
  ['the signed-out role reads a row', { anonReads: true }, /the signed-out role reads 2 rows of public\.category_rules/],
  ['a guard is not the 2026-11-18 body', { oddGuard: true }, /ministry_finance_bank_guard\(uuid\) is not the 2026-11-18 guard/],
  ['a table is missing', { missing: 'business_budgets' }, /public\.business_budgets is missing/],
]) {
  const { db } = await build(opts);
  await assert.rejects(db.exec(APPLY), words, what);
  await db.exec('ROLLBACK').catch(() => {});
  assert.deepEqual(await policies(db), [], `${what}: nothing was applied`);
  checks++;
  await db.close();
}
{
  // A guard the signed-in login may not run would refuse every read, the owner's too: it stops the file.
  const { db } = await build({ guardShut: true });
  await assert.rejects(db.exec(APPLY), /a signed-in login may not run public\.ministry_finance_guard\(uuid\)/);
  await db.exec('ROLLBACK').catch(() => {});
  assert.deepEqual(await policies(db), []);
  checks++;
  await db.close();
}
{
  // A read rule that would change what the owner, an Admin or the accountant reads stops the file. (Made by
  // swapping the file's own read rule for one that lets nobody in: the real rule can't be made to do it.)
  const { db } = await build();
  const shut = APPLY.replace("reads := 'public.ministry_finance_guard(business_id)';", "reads := 'false';");
  assert.notEqual(shut, APPLY);
  await assert.rejects(db.exec(shut), /an owner, Admin or accountant would read public\.\w+ differently \(1 rows, then 0\)/);
  await db.exec('ROLLBACK').catch(() => {});
  assert.deepEqual(await policies(db), []);
  checks++;
  await db.close();
}
{
  // A login with no seat anywhere that can read a row stops it too.
  const { db } = await build();
  await db.exec(`CREATE POLICY zz_signed_in ON public.accounting_periods FOR SELECT TO authenticated USING (auth.uid() IS NOT NULL)`);
  // The church's row is behind the new guard; the shop's isn't, and that one stops it.
  await assert.rejects(db.exec(APPLY), /a login with no seat reads 1 rows of public\.accounting_periods/);
  await db.exec('ROLLBACK').catch(() => {});
  assert.deepEqual(await policies(db), []);
  checks++;
  await db.close();
}

console.log(`church_money_books_db: ${checks} checks passed`);
