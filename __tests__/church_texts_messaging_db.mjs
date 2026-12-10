// A church's texts, email replies and member messaging, by area, on a real
// Postgres (PGlite): supabase/APPLY-2026-12-09-church-texts-messaging.sql over
// the 2026-11-18 church wall, with each table's policies as production has them.
//
// 1. READS. At the church, each login reads the same rows before and after
//    when its areas, duties or safety-officer row open the table, and none of
//    the church's rows after when they don't:
//      texts        People & care, Office; the weekly text and first-time
//                   guests duties
//      replies      People & care, Office, Messages & safety; the church email
//                   duty
//      messaging    Messages & safety, Kids & youth; the chat rules duty; a
//                   safety officer
//    The owner, an Admin, a login with no area picked (or none the church
//    knows), and whoever is over the lanes keep all three. A revoked seat and
//    an unrelated duty open nothing. At the shop, every login reads exactly
//    what it read before. The signed-out role and a login with no seat read
//    nothing, before and after.
// 2. WRITES. At the church, a login writes what it wrote before only where
//    it still reads; a parent link (msg_guardians) is added, changed or taken
//    off only by the owner, an Admin or a safety officer. At the shop:
//    unchanged. The birthdate guard (production's msg_grant_guard, from its
//    own file) still keeps a Member-role seat outside messaging from changing
//    the birthdate of someone who can message, before, after and after the
//    rollback.
// 3. THE FILE STOPS ITSELF, with nothing applied: when the signed-out role
//    can read a row, when a login with no seat can, when the church wall
//    isn't the 2026-11-18 body, when a table or the birthdate guard is missing, when a table the
//    checks read forces its rules on its owner, when a login the rule lets in
//    would read differently, and when one it keeps out still reads.
// 4. Run twice, it answers the same. The rollback puts every answer back.
//
// Made-up church, made-up people.
// Run: PGLITE_MODULE=<path to @electric-sql/pglite/dist/index.js> node __tests__/church_texts_messaging_db.mjs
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
const TEXTS = ['sms_messages', 'sms_bindings', 'sms_consents', 'sms_opt_outs', 'sms_keywords'];
const MAIL = ['email_replies'];
const MSG = ['msg_members', 'msg_guardians', 'msg_safety_officers', 'msg_member_officers'];
const TEN = [...TEXTS, ...MAIL, ...MSG];
const APPLY = await sql('APPLY-2026-12-09-church-texts-messaging.sql');
const ROLLBACK = await sql('ROLLBACK-2026-12-09-church-texts-messaging.sql');
const HOLDERS = await sql('APPLY-2026-11-18-church-money-holders.sql');
const cut = (text, from, to) => {
  const a = text.indexOf(from), b = text.indexOf(to, a);
  assert.ok(a >= 0 && b > a, `the file still has ${from}`);
  return text.slice(a, b);
};
const WALL = cut(HOLDERS, 'create or replace function public.ministry_finance_walled', '\n-- The tick, for the caller.');
// Production's birthdate guard and the role it asks, each from its own file.
const GUARD = cut(await sql('APPLY-2026-10-02-messaging.sql'), 'create or replace function public.msg_grant_guard()',
  'drop trigger if exists msg_grant_guard on public.msg_members;');
const ROLE = cut(await readFile(new URL('../__migrations__/2026_06_10_categoryd_roles_accountant.sql', import.meta.url), 'utf8'),
  'CREATE OR REPLACE FUNCTION public.business_role(b_id uuid)', 'REVOKE ALL ON FUNCTION public.business_role(uuid) FROM anon;');
const BIRTHDAY = `UPDATE contacts SET birthdate = '2000-01-01' WHERE id = 'teen-church'`;

// The church's logins: [role, areas, duty rows, safety officer, revoked].
const SEATS = {
  admin: ['admin', ['office']],
  care: ['manager', ['people_care']],
  office: ['manager', ['messages_safety', 'office']],
  safety: ['manager', ['messages_safety']],
  kids: ['manager', ['kids_youth']],
  media: ['manager', ['worship_media']],
  teacher: ['manager', ['groups_classes']],
  open: ['manager', null],
  odd: ['manager', ['somewhere_else']],
  texter: ['manager', ['worship_media'], ['weekly_text']],
  greeter: ['manager', ['website_outreach'], ['first_guests']],
  mailer: ['manager', ['website_outreach'], ['church_email']],
  rules: ['manager', ['website_outreach'], ['chat_rules']],
  overseer: ['manager', ['groups_classes'], ['oversee_lanes']],
  officer: ['manager', ['worship_media'], [], true],
  gone: ['manager', ['people_care'], [], false, true],
  devo: ['manager', ['worship_media'], ['devotionals']],
  viewer: ['viewer', ['people_care']],
  member: ['member', ['office']],
};
const NAMES = ['owner', ...Object.keys(SEATS), 'stranger', 'barber', 'shopHand'];
const ID = Object.fromEntries(NAMES.map((n, i) => [n, u(i + 1)]));
const PEOPLE = { ...Object.fromEntries(NAMES.map(n => [n, [ID[n]]])), anon: ['', 'anon'], nobody: [''] };
// Who the rule lets in at the church, per part.
const KEEPS_ALL = ['owner', 'admin', 'open', 'odd', 'overseer'];
const OPENS = {
  texts: [...KEEPS_ALL, 'care', 'office', 'texter', 'greeter', 'viewer', 'member'],
  mail: [...KEEPS_ALL, 'care', 'office', 'safety', 'mailer', 'viewer', 'member'],
  msg: [...KEEPS_ALL, 'office', 'safety', 'kids', 'rules', 'officer'],
};
const partOf = t => (TEXTS.includes(t) ? 'texts' : MAIL.includes(t) ? 'mail' : 'msg');
const LINKS_PARENTS = ['owner', 'admin', 'officer'];

const OWNER_EXISTS = t => `EXISTS (SELECT 1 FROM businesses b WHERE b.id = ${t}.business_id AND b.owner_id = auth.uid())`;
const OWNER_IN = 'business_id IN (SELECT businesses.id FROM businesses WHERE businesses.owner_id = auth.uid())';
const MEMBER = 'public.is_business_member(business_id)';
const WRITER = 'public.is_business_writer(business_id)';
// Production's permissive policies on the ten, 2026-12-09 (pg_policies): [name, cmd, using/check].
const TODAY = {
  sms_messages: [['sms_messages_owner_select', 'SELECT', OWNER_EXISTS('sms_messages')],
    ['sms_messages_owner_update', 'UPDATE', OWNER_EXISTS('sms_messages')], ['tenant_member_read', 'SELECT', MEMBER]],
  sms_bindings: [['business_owner_read', 'SELECT', 'public.is_business_owner(business_id)'],
    ['tenant_member_read', 'SELECT', MEMBER]],
  sms_consents: [['tenant_member_read', 'SELECT', MEMBER]],
  sms_opt_outs: [['business_owner_read', 'SELECT', 'public.is_business_owner(business_id)'],
    ['tenant_member_read', 'SELECT', MEMBER]],
  sms_keywords: [['business_owner_read', 'SELECT', 'public.is_business_owner(business_id)'],
    ['tenant_member_read', 'SELECT', MEMBER]],
  email_replies: [['business_member_access', 'ALL', OWNER_IN], ['tenant_member_read', 'SELECT', MEMBER],
    ['tenant_writer_write', 'ALL', WRITER]],
  msg_members: [['business_member_access', 'ALL', OWNER_IN], ['tenant_member_read', 'SELECT', MEMBER],
    ['tenant_writer_write', 'ALL', WRITER]],
  msg_guardians: [['business_member_access', 'ALL', OWNER_IN], ['tenant_member_read', 'SELECT', MEMBER],
    ['tenant_writer_write', 'ALL', WRITER]],
  msg_safety_officers: [['owner_manages', 'ALL', OWNER_IN], ['tenant_member_read', 'SELECT', MEMBER]],
  msg_member_officers: [['business_owner_read', 'SELECT', OWNER_IN], ['tenant_member_read', 'SELECT', MEMBER]],
};
let checks = 0;

async function build({ anonReads = false, strangerReads = false, oddWall = false, missing = null, forced = null,
  noGuard = false } = {}) {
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
  REFERENCES public.businesses(id) ON DELETE CASCADE, user_id uuid, role text, status text, areas text[], lane text,
  revoked_at timestamptz, joined_at timestamptz DEFAULT now());
CREATE TABLE public.church_duty_holders(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), business_id uuid NOT NULL,
  user_id uuid NOT NULL, duty text NOT NULL, given_by uuid, given_at timestamptz DEFAULT now());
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
  SELECT exists(SELECT 1 FROM business_users bu WHERE bu.business_id = b_id AND bu.user_id = auth.uid() AND bu.status = 'active') $$;
CREATE FUNCTION public.is_business_writer(b_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$
  SELECT exists(SELECT 1 FROM business_users bu WHERE bu.business_id = b_id AND bu.user_id = auth.uid()
    AND bu.status = 'active' AND bu.role IN ('member', 'manager', 'admin')) $$;
ALTER TABLE public.businesses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.business_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.church_duty_holders ENABLE ROW LEVEL SECURITY;
CREATE POLICY businesses_owner ON public.businesses FOR ALL USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY businesses_member_read ON public.businesses FOR SELECT USING (public.is_business_member(businesses.id));
CREATE POLICY business_users_owner_all ON public.business_users FOR ALL USING (public.is_business_owner(business_users.business_id)) WITH CHECK (public.is_business_owner(business_users.business_id));
CREATE POLICY business_users_self_read ON public.business_users FOR SELECT USING (user_id = auth.uid());
`);
  // As production: the signed-out role may not run these two, so a policy that reaches them refuses its read.
  await db.exec(`REVOKE EXECUTE ON FUNCTION public.is_business_member(uuid) FROM anon, PUBLIC;
    REVOKE EXECUTE ON FUNCTION public.is_business_owner(uuid) FROM anon, PUBLIC;`);
  if (oddWall) {
    // A church wall that isn't the 2026-11-18 body (one clause more).
    await db.exec(`create or replace function public.ministry_finance_walled(b_id uuid)
      returns boolean language sql stable security definer set search_path=public as $$ select b_id is not null $$;`);
  } else {
    await db.exec(WALL);
  }
  for (const t of TEN) {
    if (t === missing) continue;
    const cols = t === 'msg_guardians' ? 'teen_contact_id text, guardian_contact_id text'
      : t === 'msg_safety_officers' ? 'user_id uuid' : t === 'msg_members' ? 'note text, contact_id text, enabled boolean'
      : 'note text';
    await db.exec(`CREATE TABLE public.${t}(id text PRIMARY KEY, business_id uuid, ${cols});
      ALTER TABLE public.${t} ENABLE ROW LEVEL SECURITY;`);
    for (const [name, cmd, q] of TODAY[t]) {
      const using = cmd === 'INSERT' ? '' : ` USING (${q})`;
      const check = cmd === 'SELECT' || cmd === 'DELETE' ? '' : ` WITH CHECK (${q})`;
      await db.exec(`CREATE POLICY ${name} ON public.${t} FOR ${cmd} TO authenticated${using}${check}`);
    }
  }
  if (missing !== 'msg_guardians') {
    // As production (APPLY-2026-10-02-messaging.sql): a parent link is the owner's, an admin's or a manager's.
    await db.exec(`
CREATE FUNCTION public.zz_guardian_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
begin
  if auth.uid() is null then return new; end if;
  if not exists (select 1 from businesses where id = new.business_id and owner_id = auth.uid())
     and not exists (select 1 from business_users where business_id = new.business_id and user_id = auth.uid()
                      and status = 'active' and role in ('admin', 'manager')) then
    raise exception 'Only a manager or the owner can turn on messaging, link a parent, or change the birthdate of someone who can message';
  end if;
  return new;
end $$;
CREATE TRIGGER zz_guardian_guard BEFORE INSERT OR UPDATE ON public.msg_guardians FOR EACH ROW EXECUTE FUNCTION public.zz_guardian_guard();`);
  }
  // A person's record, as production lets the church's seats read and write it, and its birthdate guard.
  await db.exec(`CREATE TABLE public.contacts(id text PRIMARY KEY, business_id uuid, birthdate date);
    ALTER TABLE public.contacts ENABLE ROW LEVEL SECURITY;
    CREATE POLICY contacts_owner ON public.contacts FOR ALL TO authenticated USING (${OWNER_IN}) WITH CHECK (${OWNER_IN});
    CREATE POLICY tenant_member_read ON public.contacts FOR SELECT TO authenticated USING (${MEMBER});
    CREATE POLICY tenant_writer_write ON public.contacts FOR ALL TO authenticated USING (${WRITER}) WITH CHECK (${WRITER});
    ${ROLE}`);
  if (!noGuard) {
    await db.exec(`${GUARD}
      CREATE TRIGGER msg_grant_guard BEFORE UPDATE ON public.contacts FOR EACH ROW EXECUTE FUNCTION public.msg_grant_guard();`);
  }
  if (anonReads) await db.exec(`CREATE POLICY zz_anyone ON public.sms_keywords FOR SELECT TO anon USING (true)`);
  if (strangerReads) {
    await db.exec(`CREATE POLICY zz_signed_in ON public.msg_member_officers FOR SELECT TO authenticated USING (auth.uid() IS NOT NULL)`);
  }
  if (forced) await db.exec(`ALTER TABLE public.${forced} FORCE ROW LEVEL SECURITY`);

  await db.query('INSERT INTO businesses VALUES ($1, $2, $3), ($4, $5, $6)',
    [church, ID.owner, 'Church', shop, ID.barber, 'barber']);
  for (const [name, [role, areas, duties = [], officer = false, revoked = false]] of Object.entries(SEATS)) {
    await db.query(`INSERT INTO business_users(business_id, user_id, role, status, areas, revoked_at)
      VALUES ($1, $2, $3, 'active', $4, $5)`, [church, ID[name], role, areas, revoked ? new Date().toISOString() : null]);
    for (const duty of duties) {
      await db.query('INSERT INTO church_duty_holders(business_id, user_id, duty) VALUES ($1, $2, $3)', [church, ID[name], duty]);
    }
    if (officer && missing !== 'msg_safety_officers') {
      await db.query(`INSERT INTO msg_safety_officers(id, business_id, user_id) VALUES ($1, $2, $3)`, [`officer-${name}`, church, ID[name]]);
    }
  }
  await db.query(`INSERT INTO business_users(business_id, user_id, role, status, areas) VALUES ($1, $2, 'member', 'active', $3)`,
    [shop, ID.shopHand, ['worship_media']]);
  for (const t of TEN) {
    if (t === missing || t === 'msg_safety_officers') continue;
    await db.exec(`INSERT INTO ${t}(id, business_id) VALUES ('${t}-church', '${church}'), ('${t}-shop', '${shop}')`);
  }
  if (missing !== 'msg_safety_officers') {
    await db.exec(`INSERT INTO msg_safety_officers(id, business_id) VALUES ('msg_safety_officers-church', '${church}'),
      ('msg_safety_officers-shop', '${shop}')`);
  }
  // A teen at the church who can message.
  await db.exec(`INSERT INTO contacts VALUES ('teen-church', '${church}', '2012-05-01')`);
  if (missing !== 'msg_members') {
    await db.exec(`UPDATE msg_members SET contact_id = 'teen-church', enabled = true WHERE id = 'msg_members-church'`);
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
      if (said === 'refused' || said.startsWith('error: P0001 Only a manager')) return 'refused';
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
    const set = t === 'msg_guardians' ? `teen_contact_id = 'probe'` : t === 'msg_safety_officers' ? `user_id = '${u(999)}'` : `note = 'probe'`;
    return {
      insert: await ask(who, `INSERT INTO ${t}(id, business_id) VALUES ('probe', '${b}')`, t),
      update: await ask(who, `UPDATE ${t} SET ${set} WHERE id = '${row}'`, t),
      delete: await ask(who, `DELETE FROM ${t} WHERE id = '${row}'`, t),
    };
  };
  const answers = async () => {
    const out = {};
    for (const [name, who] of Object.entries(PEOPLE)) {
      for (const t of TEN) {
        if (t === missing) continue;
        out[`${name} sees ${t}`] = await sees(who, t);
        for (const biz of ['church', 'shop']) {
          for (const [k, v] of Object.entries(await writes(who, t, biz))) out[`${name} ${k} ${t} @${biz}`] = v;
        }
      }
    }
    return out;
  };
  // Who may change the teen's birthdate: a Member-role seat may not, as the guard has it.
  const birthdays = async () => {
    const out = {};
    for (const name of ['owner', 'admin', 'care', 'kids', 'member']) out[name] = await ask(PEOPLE[name], BIRTHDAY, 'contacts');
    return out;
  };
  return { db, answers, birthdays };
}
const guardDefiner = async db => (await db.query(
  `SELECT prosecdef FROM pg_proc WHERE oid = to_regprocedure('public.msg_grant_guard()')`)).rows[0].prosecdef;
const BIRTHDAYS = { owner: ['~teen-church'], admin: ['~teen-church'], care: ['~teen-church'], kids: ['~teen-church'],
  member: 'refused' };

const policies = async db => (await db.query(`SELECT tablename, policyname, permissive, cmd FROM pg_policies
  WHERE schemaname = 'public' AND (policyname LIKE 'church_reach_%' OR policyname LIKE 'church_guardian_%') ORDER BY 1, 2`)).rows;
const checksThere = async db => (await db.query(`SELECT proname FROM pg_proc
  WHERE proname IN ('church_area_reach', 'church_messaging_reach', 'church_guardian_writer') ORDER BY 1`)).rows.map(r => r.proname);
const nothing = got => got === 'refused' || (Array.isArray(got) && got.length === 0);

// ─── 1 and 2: who reads and writes, before and after ─────────────────
{
  const { db, answers, birthdays } = await build();
  const before = await answers();
  assert.deepEqual(await birthdays(), BIRTHDAYS, 'the birthdate guard, before');
  assert.equal(await guardDefiner(db), false);
  await db.exec(APPLY);
  const after = await answers();
  // The Member-role seat (Office only) no longer reads msg_members, and the guard still finds the teen.
  assert.deepEqual(after['member sees msg_members'], []);
  assert.deepEqual(await birthdays(), BIRTHDAYS, 'the birthdate guard, after');
  assert.equal(await guardDefiner(db), true);
  checks++;
  await db.exec(APPLY);
  assert.deepEqual(await answers(), after, 'run twice, it answers the same');
  checks++;
  const rows = await policies(db);
  assert.equal(rows.length, 13);
  assert.ok(rows.every(r => r.permissive === 'RESTRICTIVE'));
  for (const t of TEXTS) assert.deepEqual(rows.filter(r => r.tablename === t).map(r => `${r.policyname} ${r.cmd}`), ['church_reach_texts ALL'], t);
  // Worship & media read no text at all here, a prayer or care one included: their volunteers' texts come
  // through the server, which leaves those out (texts_reach.shown).
  for (const t of TEXTS) assert.deepEqual(after[`media sees ${t}`].filter(id => id.endsWith('-church')), [], `media ${t}`);
  assert.deepEqual(rows.filter(r => r.tablename === 'email_replies').map(r => `${r.policyname} ${r.cmd}`), ['church_reach_email ALL']);
  assert.deepEqual(rows.filter(r => r.tablename === 'msg_guardians').map(r => `${r.policyname} ${r.cmd}`),
    ['church_guardian_delete DELETE', 'church_guardian_insert INSERT', 'church_guardian_update UPDATE', 'church_reach_messaging ALL']);
  assert.deepEqual(await checksThere(db), ['church_area_reach', 'church_guardian_writer', 'church_messaging_reach']);
  checks++;

  // The signed-out role may run none of the three checks.
  for (const fn of ['church_area_reach(uuid,text[],text[])', 'church_messaging_reach(uuid)', 'church_guardian_writer(uuid)']) {
    assert.equal((await db.query(`SELECT has_function_privilege('anon', 'public.${fn}', 'execute') AS ok`)).rows[0].ok, false, fn);
    assert.equal((await db.query(`SELECT has_function_privilege('authenticated', 'public.${fn}', 'execute') AS ok`)).rows[0].ok, true, fn);
  }
  checks++;

  // Reads, after: at the church, the same rows where the part opens for the login, none where it doesn't.
  for (const t of TEN) {
    const opens = OPENS[partOf(t)];
    for (const name of [...Object.keys(SEATS), 'owner']) {
      const k = `${name} sees ${t}`;
      // Every seat read every table before (the member read); the owner, all but sms_consents, which has
      // no owner rule today (so nothing, before and after).
      assert.equal(before[k].includes(`${t}-church`), !(name === 'owner' && t === 'sms_consents'), `${name} read ${t} before`);
      if (opens.includes(name)) assert.deepEqual(after[k], before[k], `${name} reads ${t} as before`);
      else assert.ok(!after[k].includes(`${t}-church`), `${name} reads ${t} after: ${JSON.stringify(after[k])}`);
      checks++;
    }
    for (const who of ['anon', 'nobody', 'stranger']) assert.deepEqual(after[`${who} sees ${t}`], [], `${who} ${t}`);
    for (const who of ['barber', 'shopHand']) assert.deepEqual(after[`${who} sees ${t}`], before[`${who} sees ${t}`], `${who} ${t}`);
    checks++;
  }

  // Only the church changes, and only where the part closed for a login.
  for (const k of Object.keys(before)) {
    if (JSON.stringify(before[k]) === JSON.stringify(after[k])) continue;
    const [name, verb, t] = k.split(' ');
    assert.ok(verb === 'sees' || k.endsWith('@church'), `only the church changes: ${k}`);
    const closed = !OPENS[partOf(t)].includes(name);
    const parentLink = t === 'msg_guardians' && verb !== 'sees' && !LINKS_PARENTS.includes(name);
    assert.ok(closed || parentLink, `${k}: ${JSON.stringify(before[k])} -> ${JSON.stringify(after[k])}`);
    assert.ok(verb === 'sees' || nothing(after[k]), `${k} writes nothing now: ${JSON.stringify(after[k])}`);
  }
  checks++;

  // Writes at the church, after: where a login wrote before and the part still opens for it, the same.
  for (const t of TEN) {
    for (const op of ['insert', 'update', 'delete']) {
      for (const name of [...Object.keys(SEATS), 'owner']) {
        const k = `${name} ${op} ${t} @church`;
        const keeps = OPENS[partOf(t)].includes(name) && (t !== 'msg_guardians' || LINKS_PARENTS.includes(name));
        if (keeps) assert.deepEqual(after[k], before[k], k);
        else assert.ok(nothing(after[k]), `${k}: ${JSON.stringify(after[k])}`);
      }
      checks++;
    }
  }
  // A parent link: a Manager with Messages & safety linked one before, and doesn't now; the officer and an Admin still do.
  assert.deepEqual(before['safety insert msg_guardians @church'], ['+probe']);
  assert.equal(after['safety insert msg_guardians @church'], 'refused');
  assert.deepEqual(after['officer insert msg_guardians @church'], ['+probe']);
  assert.deepEqual(after['admin delete msg_guardians @church'], ['-msg_guardians-church']);
  assert.ok(nothing(after['safety delete msg_guardians @church']), 'a Manager takes no parent link off');
  // The member switch keeps to who reads it: Messages & safety still turns it on, People & care no longer.
  assert.deepEqual(after['safety insert msg_members @church'], ['+probe']);
  assert.deepEqual(before['care insert msg_members @church'], ['+probe']);
  assert.equal(after['care insert msg_members @church'], 'refused');
  checks++;

  // 4. The rollback puts every answer back.
  await db.exec(ROLLBACK);
  assert.deepEqual(await policies(db), []);
  assert.deepEqual(await checksThere(db), []);
  assert.deepEqual(await answers(), before, 'after the rollback, every answer is the one from before');
  assert.equal(await guardDefiner(db), false);
  assert.deepEqual(await birthdays(), BIRTHDAYS, 'the birthdate guard, after the rollback');
  await db.exec(ROLLBACK);
  checks++;
  await db.close();
}

// ─── 3: the file stops itself, with nothing applied ──────────────────
const stops = async (what, opts, words, file = APPLY) => {
  const { db } = await build(opts);
  await assert.rejects(db.exec(file), words, what);
  await db.exec('ROLLBACK').catch(() => {});
  assert.deepEqual(await policies(db), [], `${what}: nothing was applied`);
  assert.deepEqual(await checksThere(db), [], `${what}: no check was made`);
  checks++;
  await db.close();
};
await stops('the signed-out role reads a row', { anonReads: true }, /the signed-out role reads 2 rows of public\.sms_keywords/);
// The church's row is behind the new rule; the shop's isn't, and that one stops it.
await stops('a login with no seat reads a row', { strangerReads: true }, /a login with no seat reads 1 rows of public\.msg_member_officers/);
await stops('the church wall is not the 2026-11-18 body', { oddWall: true }, /ministry_finance_walled\(uuid\) is not the 2026-11-18 church wall/);
await stops('a table is missing', { missing: 'sms_keywords' }, /public\.sms_keywords is missing/);
await stops('the birthdate guard is missing', { noGuard: true }, /public\.msg_grant_guard\(\) is missing/);
await stops('a table the checks read forces its rules', { forced: 'business_users' }, /public\.business_users forces its rules on its owner/);
{
  // A policy that would change what a login the rule lets in reads stops the file. (Made by swapping the
  // texts policy for one that lets nobody in: the real one can't be made to do it.)
  const shut = APPLY.replace(/create policy church_reach_texts on public\.%I as restrictive for all to authenticated '\s*'using \(public\.church_area_reach\(business_id, array\[''people_care'',''office''\], '\s*'array\[''weekly_text'',''first_guests''\]\)\) '/,
    "create policy church_reach_texts on public.%I as restrictive for all to authenticated using (false) '");
  assert.notEqual(shut, APPLY);
  await stops('a login the rule lets in reads differently', {}, /a login the rule lets in would read public\.sms_\w+ differently \(1 rows, then 0\)/, shut);
  // And one that lets everybody in, a login it keeps out.
  const open = APPLY.replace("'using (public.church_messaging_reach(business_id)) '", "'using (true) '");
  assert.notEqual(open, APPLY);
  await stops('a login the rule keeps out still reads', {}, /a login the rule keeps out still reads 1 rows of public\.msg_\w+/, open);
}

console.log(`church_texts_messaging_db: ${checks} checks passed`);
