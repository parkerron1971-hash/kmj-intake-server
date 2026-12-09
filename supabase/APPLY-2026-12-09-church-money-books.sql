-- APPLY-2026-12-09-church-money-books.sql
--
-- The church money guard on the books' other ten tables (M-23 step 3,
-- group 1: money and books).
--
-- A church's money rows open for four kinds of login, and nobody else: the
-- owner, an active Admin seat, the outside accountant, and a login the owner
-- gave Giving & money on its sheet (a tick). Eleven tables already keep to
-- that (APPLY-2026-09-29-ministry-readiness.sql,
-- APPLY-2026-11-18-church-money-holders.sql). This file puts the same guard
-- on the ten other tables the books keep:
--
--   chart_of_accounts           the accounts
--   coa_external_mappings       how the accounts map to QuickBooks
--   accounting_periods          the periods, open and closed
--   period_edit_overrides       a change let into a closed period
--   category_rules              how a bank line is filed by its merchant
--   gl_divergence_alarms        the books' own consistency checks
--   quickbooks_pushed_entries   what was sent to QuickBooks
--   outbound_transfers          money sent out of the church's bank
--   business_budgets            the budget
--   grant_budget_lines          a grant's budget lines
--
-- THE RULE, the one the eleven already have (nothing new is invented):
--   reading      ministry_finance_guard: the owner, an Admin, the accountant,
--                or any tick. outbound_transfers is the bank: it reads by
--                ministry_finance_bank_guard (the bank tick).
--   changing     ministry_finance_write_guard: the owner, an Admin, the
--                accountant, or a tick at Work or Lead on a seat that isn't a
--                Viewer. outbound_transfers also needs the bank guard.
-- Money never opens through an area: a login's areas don't enter it. A
-- login with no area picked reads no money here, as it reads none in the
-- eleven today.
--
-- A BUSINESS THAT ISN'T A CHURCH IS UNTOUCHED. Each guard answers yes for a
-- business the money wall isn't in front of (the 2026-09-29 type list:
-- churches, ministries, nonprofits), so there the rules each table has today
-- decide alone, as before.
--
-- POLICIES. Nothing existing is dropped or changed. Added, all RESTRICTIVE
-- (they only ever narrow what today's rules allow), all TO authenticated,
-- four on each table:
--   church_money_books_read     FOR SELECT  the read guard
--   church_money_books_insert   FOR INSERT  the write guard
--   church_money_books_update   FOR UPDATE  the write guard (USING and CHECK)
--   church_money_books_delete   FOR DELETE  the write guard
--
-- THE SIGNED-OUT ROLE (anon). No policy on these ten lets it read or write a
-- row today: every permissive one is TO authenticated, or names the
-- signed-in login (auth.uid()), which anon doesn't have (on most of the ten
-- its read is refused outright). The file checks that before it commits, and
-- stops, with nothing applied, if:
--   - anon, or a signed-in login with no seat anywhere, reads a row of any
--     of the ten;
--   - any church login the guard keeps out still reads its church's rows;
--   - the owner, an Admin or the accountant of any church reads a different
--     number of rows of any of the ten than before the file.
--
-- WHAT THE SERVER AND THE APP DO. Every server read and write of these ten
-- tables is the server's own (the service role, which the policies don't
-- touch), after its own check (church_money_gate). The one page that reads
-- one of them with the login's own token is a grant's budget on a matter
-- page (grant_budget_lines). It moves to the server's routes
-- (grant_budget_router.py) before this file runs, so a login the guard keeps
-- out is told so in words rather than shown an empty budget.
--
-- Cost: one guard call a row on a browser read or write of these ten tables.
-- They're small (the largest has a few hundred rows).
--
-- Locks: CREATE POLICY takes a brief ACCESS EXCLUSIVE lock on each of the
-- ten tables (catalog only, no rewrite, no scan). lock_timeout stops this
-- file rather than queueing behind a long transaction: run it again.
--
-- One transaction, safe to run twice. Undo:
-- ROLLBACK-2026-12-09-church-money-books.sql.
--
-- Check before applying (read-only; stop if an answer differs and say what
-- you saw):
--   -- Q1. The ten tables: there, business_id uuid, RLS on, and their
--   --     policies. Expected (read 2026-12-09): every one PERMISSIVE, none
--   --     RESTRICTIVE, none named church_money_books_*, none with a qual of
--   --     `true`.
--   select tablename, policyname, permissive, cmd, roles::text, qual, with_check
--     from pg_policies
--    where schemaname = 'public'
--      and tablename in ('chart_of_accounts','coa_external_mappings','accounting_periods','period_edit_overrides',
--                        'category_rules','gl_divergence_alarms','quickbooks_pushed_entries','outbound_transfers',
--                        'business_budgets','grant_budget_lines')
--    order by tablename, policyname;
--   -- Q2. The guards this file calls, as production has them. Expected (the
--   --     2026-11-18 file's bodies; the file itself stops on any other):
--   --       ministry_finance_access(uuid)        d70537830d8607c5cd1d3393cebd8bbd
--   --       ministry_finance_guard(uuid)         915b65f7a2c110f86ae1b950e374553f
--   --       ministry_finance_write_guard(uuid)   abf2c840ef4f90a876cdb91cc01b1a31
--   --       ministry_finance_bank_guard(uuid)    d1b2c4ffe0bb3d552835903007009eab
--   --       ministry_finance_walled(uuid)        321c7d98ccf445b54ee71c99fe5f045f
--   --       church_money_tick(uuid,text)         536ac8be9b89e69c9b7c8a83429d4cae
--   --     each SECURITY DEFINER; guard, write guard and bank guard run by
--   --     authenticated (the file checks), none by anon.
--   select p.oid::regprocedure::text as fn, p.prosecdef as definer,
--          has_function_privilege('authenticated', p.oid, 'execute') as browser_runs,
--          has_function_privilege('anon', p.oid, 'execute') as anon_runs,
--          md5(btrim(regexp_replace(p.prosrc, '[[:space:]]+', ' ', 'g'))) as body_md5
--     from pg_proc p join pg_namespace n on n.oid = p.pronamespace
--    where n.nspname = 'public'
--      and p.proname in ('ministry_finance_access','ministry_finance_guard','ministry_finance_write_guard',
--                        'ministry_finance_bank_guard','ministry_finance_walled','church_money_tick')
--    order by 1;
--   -- Q3. Nothing long is open (the file waits 5 seconds for a lock, then
--   --     stops). Expected: no rows.
--   select pid, usename, state, now() - xact_start as open_for, left(query, 80) as query
--     from pg_stat_activity
--    where xact_start is not null and pid <> pg_backend_pid() and now() - xact_start > interval '15 seconds'
--    order by xact_start;
begin;

set local lock_timeout = '5s';

-- ─── Stop unless the ground is what this file was written for ────────
do $$
declare
  t text;
  f record;
  want jsonb := '{"ministry_finance_access(uuid)": "d70537830d8607c5cd1d3393cebd8bbd",
                  "ministry_finance_guard(uuid)": "915b65f7a2c110f86ae1b950e374553f",
                  "ministry_finance_write_guard(uuid)": "abf2c840ef4f90a876cdb91cc01b1a31",
                  "ministry_finance_bank_guard(uuid)": "d1b2c4ffe0bb3d552835903007009eab",
                  "ministry_finance_walled(uuid)": "321c7d98ccf445b54ee71c99fe5f045f",
                  "church_money_tick(uuid,text)": "536ac8be9b89e69c9b7c8a83429d4cae"}';
  k text;
begin
  foreach t in array array['chart_of_accounts','coa_external_mappings','accounting_periods','period_edit_overrides',
                           'category_rules','gl_divergence_alarms','quickbooks_pushed_entries','outbound_transfers',
                           'business_budgets','grant_budget_lines'] loop
    if to_regclass('public.' || t) is null then
      raise exception 'church_money_books: public.% is missing; nothing was applied', t;
    end if;
    if (select format_type(a.atttypid, a.atttypmod) from pg_attribute a
         where a.attrelid = to_regclass('public.' || t) and a.attname = 'business_id' and not a.attisdropped)
       is distinct from 'uuid' then
      raise exception 'church_money_books: public.%.business_id is not a uuid; nothing was applied', t;
    end if;
    if not (select c.relrowsecurity from pg_class c where c.oid = to_regclass('public.' || t)) then
      raise exception 'church_money_books: row level security is off on public.%; nothing was applied', t;
    end if;
  end loop;
  for k in select jsonb_object_keys(want) loop
    select p.prosecdef as definer,
           md5(btrim(regexp_replace(p.prosrc, '[[:space:]]+', ' ', 'g'))) as body
      into f
      from pg_proc p where p.oid = to_regprocedure('public.' || k);
    if not found then
      raise exception 'church_money_books: public.% is missing (APPLY-2026-11-18-church-money-holders.sql first); nothing was applied', k;
    end if;
    if not f.definer or f.body <> want ->> k then
      raise exception 'church_money_books: public.% is not the 2026-11-18 guard this file was written for; nothing was applied', k;
    end if;
  end loop;
  -- The policies call these three as the signed-in login.
  foreach k in array array['ministry_finance_guard(uuid)','ministry_finance_write_guard(uuid)',
                           'ministry_finance_bank_guard(uuid)'] loop
    if not has_function_privilege('authenticated', to_regprocedure('public.' || k), 'execute') then
      raise exception 'church_money_books: a signed-in login may not run public.%; nothing was applied', k;
    end if;
  end loop;
end $$;

-- ─── What the owner, each Admin and the accountant read now ──────────
-- Counted as each of them, at each church, before the policies go on; the
-- last check below counts again and stops the file if any answer moved.
do $$
declare
  tabs text[] := array['chart_of_accounts','coa_external_mappings','accounting_periods','period_edit_overrides',
                       'category_rules','gl_divergence_alarms','quickbooks_pushed_entries','outbound_transfers',
                       'business_budgets','grant_budget_lines'];
  t text;
  n bigint;
  who jsonb;
  seen jsonb := '{}';
begin
  for who in select * from jsonb_array_elements((
      select coalesce(jsonb_agg(jsonb_build_object('b', x.b, 'u', x.u)), '[]')
        from (select b.id as b, b.owner_id as u from public.businesses b where b.owner_id is not null
              union select u.business_id, u.user_id from public.business_users u
                     where u.status = 'active' and u.role = 'admin' and u.user_id is not null
              union select c.business_id, c.user_id from public.business_collaborators c
                     where c.status = 'active' and c.role = 'accountant' and c.user_id is not null) x
       where public.ministry_finance_walled(x.b))) loop
    foreach t in array tabs loop
      begin
        perform set_config('request.jwt.claim.sub', who->>'u', true);
        perform set_config('request.jwt.claims', json_build_object('sub', who->>'u', 'role', 'authenticated')::text, true);
        execute 'set local role authenticated';
        execute format('select count(*) from public.%I where business_id = $1', t) into n using (who->>'b')::uuid;
        execute 'reset role';
      exception when insufficient_privilege then
        n := -1;
      end;
      seen := seen || jsonb_build_object((who->>'b') || ' ' || (who->>'u') || ' ' || t, n);
    end loop;
  end loop;
  perform set_config('church_money_books.before', seen::text, true);
  perform set_config('request.jwt.claim.sub', '', true);
  perform set_config('request.jwt.claims', '', true);
end $$;

-- ─── The guard, on each of the ten ───────────────────────────────────
do $$
declare
  t text;
  reads text;
  writes text;
begin
  foreach t in array array['chart_of_accounts','coa_external_mappings','accounting_periods','period_edit_overrides',
                           'category_rules','gl_divergence_alarms','quickbooks_pushed_entries','outbound_transfers',
                           'business_budgets','grant_budget_lines'] loop
    if t = 'outbound_transfers' then
      reads := 'public.ministry_finance_bank_guard(business_id)';
      writes := 'public.ministry_finance_write_guard(business_id) and public.ministry_finance_bank_guard(business_id)';
    else
      reads := 'public.ministry_finance_guard(business_id)';
      writes := 'public.ministry_finance_write_guard(business_id)';
    end if;
    execute format('drop policy if exists church_money_books_read on public.%I', t);
    execute format('create policy church_money_books_read on public.%I as restrictive for select to authenticated using (%s)', t, reads);
    execute format('drop policy if exists church_money_books_insert on public.%I', t);
    execute format('create policy church_money_books_insert on public.%I as restrictive for insert to authenticated with check (%s)', t, writes);
    execute format('drop policy if exists church_money_books_update on public.%I', t);
    execute format('create policy church_money_books_update on public.%I as restrictive for update to authenticated using (%s) with check (%s)', t, writes, writes);
    execute format('drop policy if exists church_money_books_delete on public.%I', t);
    execute format('create policy church_money_books_delete on public.%I as restrictive for delete to authenticated using (%s)', t, writes);
  end loop;
end $$;

-- ─── Stop unless nobody it keeps out can read past it ────────────────
-- Read as each kind of caller, inside this transaction: the signed-out role,
-- a signed-in login with no seat anywhere, and every active church seat the
-- guard keeps out (not the owner, not an Admin, not the accountant, no
-- tick). Any row any of them can read stops the file, and nothing is kept.
-- A read the database refuses outright (a policy that calls a function the
-- caller may not run) reads nothing, and counts as none.
do $$
declare
  tabs text[] := array['chart_of_accounts','coa_external_mappings','accounting_periods','period_edit_overrides',
                       'category_rules','gl_divergence_alarms','quickbooks_pushed_entries','outbound_transfers',
                       'business_budgets','grant_budget_lines'];
  t text;
  n bigint;
  seat jsonb;
  seats jsonb;
  stranger uuid := gen_random_uuid();
begin
  if (select count(*) from pg_policies where schemaname = 'public' and policyname like 'church_money_books_%'
        and permissive = 'RESTRICTIVE' and tablename = any(tabs)) <> 40 then
    raise exception 'church_money_books: the forty policies are not all there; nothing was applied';
  end if;
  foreach t in array tabs loop
    -- The signed-out role.
    begin
      perform set_config('request.jwt.claim.sub', '', true);
      perform set_config('request.jwt.claims', '{"role":"anon"}', true);
      execute 'set local role anon';
      execute format('select count(*) from public.%I', t) into n;
      execute 'reset role';
    exception when insufficient_privilege then
      n := 0;                            -- refused outright: reads nothing
    end;
    if n > 0 then
      raise exception 'church_money_books: the signed-out role reads % rows of public.%; nothing was applied', n, t;
    end if;
    -- A signed-in login with no seat anywhere.
    begin
      perform set_config('request.jwt.claim.sub', stranger::text, true);
      perform set_config('request.jwt.claims', json_build_object('sub', stranger, 'role', 'authenticated')::text, true);
      execute 'set local role authenticated';
      execute format('select count(*) from public.%I', t) into n;
      execute 'reset role';
    exception when insufficient_privilege then
      n := 0;
    end;
    if n > 0 then
      raise exception 'church_money_books: a login with no seat reads % rows of public.%; nothing was applied', n, t;
    end if;
  end loop;
  -- Every active church seat the guard keeps out reads none of its church's
  -- rows. The seats are read first, as the file's own role.
  select coalesce(jsonb_agg(jsonb_build_object('b', x.business_id, 'u', x.user_id)), '[]') into seats
    from (select distinct u.business_id, u.user_id
            from public.business_users u join public.businesses b on b.id = u.business_id
           where u.status = 'active' and u.user_id is not null and u.user_id is distinct from b.owner_id
             and public.ministry_finance_walled(u.business_id)) x;
  for seat in select * from jsonb_array_elements(seats) loop
    foreach t in array tabs loop
      begin
        perform set_config('request.jwt.claim.sub', seat->>'u', true);
        perform set_config('request.jwt.claims', json_build_object('sub', seat->>'u', 'role', 'authenticated')::text, true);
        execute 'set local role authenticated';
        if public.ministry_finance_guard((seat->>'b')::uuid) then
          n := 0;                        -- the guard lets this login in: not one it keeps out
        else
          execute format('select count(*) from public.%I where business_id = $1', t) into n using (seat->>'b')::uuid;
        end if;
        execute 'reset role';
      exception when insufficient_privilege then
        n := 0;
      end;
      if n > 0 then
        raise exception 'church_money_books: a church login without money access reads % rows of public.%; nothing was applied', n, t;
      end if;
    end loop;
  end loop;
  -- The owner, each Admin and the accountant read what they read before.
  for seat in select to_jsonb(e) from jsonb_each(current_setting('church_money_books.before')::jsonb) e loop
    begin
      perform set_config('request.jwt.claim.sub', split_part(seat->>'key', ' ', 2), true);
      perform set_config('request.jwt.claims', json_build_object('sub', split_part(seat->>'key', ' ', 2),
                                                                 'role', 'authenticated')::text, true);
      execute 'set local role authenticated';
      execute format('select count(*) from public.%I where business_id = $1', split_part(seat->>'key', ' ', 3))
        into n using split_part(seat->>'key', ' ', 1)::uuid;
      execute 'reset role';
    exception when insufficient_privilege then
      n := -1;
    end;
    if n <> (seat->>'value')::bigint then
      raise exception 'church_money_books: an owner, Admin or accountant would read public.% differently (% rows, then %); nothing was applied',
        split_part(seat->>'key', ' ', 3), seat->>'value', n;
    end if;
  end loop;
  perform set_config('request.jwt.claim.sub', '', true);
  perform set_config('request.jwt.claims', '', true);
end $$;

commit;

-- Check:
--   select tablename, count(*) as policies,
--          count(*) filter (where permissive = 'RESTRICTIVE') as restrictive
--     from pg_policies
--    where schemaname = 'public' and policyname like 'church_money_books_%'
--    group by 1 order by 1;
--   -- 10 rows: each 4 policies, 4 restrictive.
--   select policyname, cmd, count(*) from pg_policies
--    where schemaname = 'public' and policyname like 'church_money_books_%'
--    group by 1, 2 order by 1;
--   -- church_money_books_delete DELETE 10; _insert INSERT 10; _read SELECT 10; _update UPDATE 10
