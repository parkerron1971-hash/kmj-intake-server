-- APPLY-2026-12-09-church-texts-messaging.sql
--
-- A church's texts, email replies and member messaging, by area (M-23 step 3,
-- group 2).
--
-- At a church, each of these opens for the logins whose work it is, and for
-- the owner and the Admins:
--
--   texts            sms_messages, sms_bindings, sms_consents, sms_opt_outs,
--                    sms_keywords
--                    People & care and Office; and whoever does the weekly
--                    text or the first-time guests (church_duties)
--   email replies    email_replies
--                    People & care, Office and Messages & safety; and whoever
--                    does the church email duty
--   messaging        msg_members, msg_guardians, msg_safety_officers,
--                    msg_member_officers
--                    Messages & safety and Kids & youth; whoever does the
--                    chat rules; and the church's named safety officers
--
-- Two more, for every one of the three: a login with no area picked yet
-- keeps the whole church, as it has it today; and whoever is over the
-- office's lanes (the oversee_lanes duty) keeps all three.
--
-- A parent linked to a teen in member messaging (msg_guardians) is added,
-- changed or taken off by the owner, an Admin or a safety officer.
--
-- Worship & media's Texts page reads through the server
-- (GET /sms/list/{business_id}), which gives that lane its volunteers'
-- conversations, leaving out any text that became a prayer or care request.
--
-- The birthdate guard (msg_grant_guard, APPLY-2026-10-02-messaging.sql)
-- keeps a change to the birthdate of someone who can message to the owner,
-- an Admin or a Manager. It looks in msg_members to see whether the person
-- can message, and it looked as the caller; from this file on, a login
-- outside messaging reads no msg_members row. So the guard now looks with its
-- owner's rights (security definer), and answers as it did for everyone.
--
-- A BUSINESS THAT ISN'T A CHURCH IS UNTOUCHED. The check answers yes for a
-- business the church wall isn't in front of (ministry_finance_walled, the
-- 2026-09-29 type list), so there the rules each table has today decide
-- alone, as before.
--
-- WHAT THIS FILE ADDS. Nothing existing is dropped; one existing function
-- changes whose rights it reads with (the last line).
--   church_area_reach(b, areas, duties)   may this login reach this part of
--                                         this church? (security definer)
--   church_messaging_reach(b)             the messaging check above
--   church_guardian_writer(b)             who links a parent
-- and thirteen policies, all RESTRICTIVE (they only ever narrow what today's
-- rules allow), all TO authenticated:
--   church_reach_texts       FOR ALL on each of the five texts tables
--   church_reach_email       FOR ALL on email_replies
--   church_reach_messaging   FOR ALL on each of the four messaging tables
--   church_guardian_insert, _update, _delete   on msg_guardians
--   msg_grant_guard()   reads with its owner's rights (security definer)
--
-- THE SIGNED-OUT ROLE (anon). No policy on these ten lets it read or write a
-- row today, and the new policies are for signed-in logins only. The file
-- checks it before it commits, and stops, with nothing applied, if:
--   - anon, or a signed-in login with no seat anywhere, reads a row of any
--     of the ten;
--   - any login the new rule lets in (the owner, an Admin, and every seat
--     whose area, duty or safety-officer row opens the table) reads a
--     different number of rows than before the file;
--   - any login the new rule keeps out still reads its church's rows.
--
-- WHAT THE SERVER DOES. The server's own reads and writes of these tables
-- use the service role, which policies don't touch, after its own checks
-- (texts_reach.py for the Texts routes; messaging_router.py for member
-- messaging). Chief reads texts and email replies as the login only for the
-- logins whose lane works them (chief_areas.trim_context).
--
-- Cost: one check a row on a browser read or write of these ten tables. The
-- largest has under two thousand rows; the browser reads at most 200 at a
-- time.
--
-- Locks: CREATE POLICY takes a brief ACCESS EXCLUSIVE lock on each table
-- (catalog only, no rewrite, no scan). lock_timeout stops this file rather
-- than queueing behind a long transaction: run it again.
--
-- One transaction, safe to run twice. Undo:
-- ROLLBACK-2026-12-09-church-texts-messaging.sql.
--
-- Check before applying (read-only; stop if an answer differs and say what
-- you saw):
--   -- Q1. The ten tables' policies today. Expected (read 2026-12-09): every
--   --     one PERMISSIVE, none named church_reach_* or church_guardian_*.
--   select tablename, policyname, permissive, cmd, roles::text
--     from pg_policies
--    where schemaname = 'public'
--      and tablename in ('sms_messages','sms_bindings','sms_consents','sms_opt_outs','sms_keywords','email_replies',
--                        'msg_members','msg_guardians','msg_safety_officers','msg_member_officers')
--    order by tablename, policyname;
--   -- Q2. The church wall this file calls. Expected: one row, definer true,
--   --     body 321c7d98ccf445b54ee71c99fe5f045f (the file stops on any other).
--   select p.prosecdef as definer, md5(btrim(regexp_replace(p.prosrc, '[[:space:]]+', ' ', 'g'))) as body_md5
--     from pg_proc p where p.oid = to_regprocedure('public.ministry_finance_walled(uuid)');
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
begin
  foreach t in array array['sms_messages','sms_bindings','sms_consents','sms_opt_outs','sms_keywords','email_replies',
                           'msg_members','msg_guardians','msg_safety_officers','msg_member_officers'] loop
    if to_regclass('public.' || t) is null then
      raise exception 'church_texts_messaging: public.% is missing; nothing was applied', t;
    end if;
    if (select format_type(a.atttypid, a.atttypmod) from pg_attribute a
         where a.attrelid = to_regclass('public.' || t) and a.attname = 'business_id' and not a.attisdropped)
       is distinct from 'uuid' then
      raise exception 'church_texts_messaging: public.%.business_id is not a uuid; nothing was applied', t;
    end if;
    if not (select c.relrowsecurity from pg_class c where c.oid = to_regclass('public.' || t)) then
      raise exception 'church_texts_messaging: row level security is off on public.%; nothing was applied', t;
    end if;
  end loop;
  select p.prosecdef as definer, md5(btrim(regexp_replace(p.prosrc, '[[:space:]]+', ' ', 'g'))) as body
    into f from pg_proc p where p.oid = to_regprocedure('public.ministry_finance_walled(uuid)');
  if not found then
    raise exception 'church_texts_messaging: public.ministry_finance_walled(uuid) is missing; nothing was applied';
  end if;
  if not f.definer or f.body <> '321c7d98ccf445b54ee71c99fe5f045f' then
    raise exception 'church_texts_messaging: public.ministry_finance_walled(uuid) is not the 2026-11-18 church wall; nothing was applied';
  end if;
  if to_regprocedure('public.msg_grant_guard()') is null then
    raise exception 'church_texts_messaging: public.msg_grant_guard() is missing; nothing was applied';
  end if;
  -- The columns the checks read.
  for t in select x from unnest(array['business_users.business_id uuid', 'business_users.user_id uuid',
                                       'business_users.role text', 'business_users.status text',
                                       'business_users.areas text[]', 'business_users.revoked_at timestamp with time zone',
                                       'church_duty_holders.business_id uuid', 'church_duty_holders.user_id uuid',
                                       'church_duty_holders.duty text', 'msg_safety_officers.business_id uuid',
                                       'msg_safety_officers.user_id uuid', 'businesses.owner_id uuid']) x loop
    if (select format_type(a.atttypid, a.atttypmod) from pg_attribute a
         where a.attrelid = to_regclass('public.' || split_part(split_part(t, ' ', 1), '.', 1))
           and a.attname = split_part(split_part(t, ' ', 1), '.', 2) and not a.attisdropped)
       is distinct from substr(t, length(split_part(t, ' ', 1)) + 2) then
      raise exception 'church_texts_messaging: public.% is not a %; nothing was applied',
        split_part(t, ' ', 1), substr(t, length(split_part(t, ' ', 1)) + 2);
    end if;
  end loop;
  -- The checks read these tables with their owner's rights; a table that
  -- forces its rules on its owner would loop back into them.
  foreach t in array array['businesses','business_users','church_duty_holders','msg_safety_officers'] loop
    if (select c.relforcerowsecurity from pg_class c where c.oid = to_regclass('public.' || t)) then
      raise exception 'church_texts_messaging: public.% forces its rules on its owner; nothing was applied', t;
    end if;
  end loop;
end $$;

-- ─── What every login reads now ──────────────────────────────────────
-- Counted as each of them (the owner and every active seat, at every
-- business), before the policies go on; the last check counts again.
do $$
declare
  tabs text[] := array['sms_messages','sms_bindings','sms_consents','sms_opt_outs','sms_keywords','email_replies',
                       'msg_members','msg_guardians','msg_safety_officers','msg_member_officers'];
  t text;
  n bigint;
  who jsonb;
  seen jsonb := '{}';
begin
  for who in select * from jsonb_array_elements((
      select coalesce(jsonb_agg(jsonb_build_object('b', x.b, 'u', x.u)), '[]')
        from (select b.id as b, b.owner_id as u from public.businesses b where b.owner_id is not null
              union select u.business_id, u.user_id from public.business_users u
                     where u.status = 'active' and u.user_id is not null) x)) loop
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
  perform set_config('church_texts_messaging.before', seen::text, true);
  perform set_config('request.jwt.claim.sub', '', true);
  perform set_config('request.jwt.claims', '', true);
end $$;

-- ─── The checks ──────────────────────────────────────────────────────

-- May the signed-in login reach this part of this church: the owner; an
-- Admin; a seat with one of these areas, or with no area picked yet (the
-- whole church, as today); a seat that does one of these duties, or is over
-- the office's lanes. Yes at any business the church wall isn't in front of.
create or replace function public.church_area_reach(b_id uuid, want text[], duties text[] default '{}')
returns boolean language sql stable security definer set search_path = public as $$
  select not public.ministry_finance_walled(b_id)
      or exists (select 1 from public.businesses b where b.id = b_id and b.owner_id = auth.uid())
      or exists (
           select 1 from public.business_users u
            where u.business_id = b_id and u.user_id = auth.uid()
              and u.status = 'active' and u.revoked_at is null
              and ( u.role = 'admin'
                 or not (coalesce(u.areas, '{}') && array['worship_media','people_care','giving_money','kids_youth',
                                                          'groups_classes','messages_safety','website_outreach','office'])
                 or u.areas && want
                 or exists (select 1 from public.church_duty_holders h
                             where h.business_id = b_id and h.user_id = u.user_id
                               and (h.duty = any(duties) or h.duty = 'oversee_lanes'))))
$$;

-- Member messaging: Messages & safety, Kids & youth, the chat rules, and
-- the church's named safety officers (msg_safety_officers) on a live seat.
create or replace function public.church_messaging_reach(b_id uuid)
returns boolean language sql stable security definer set search_path = public as $$
  select public.church_area_reach(b_id, array['messages_safety','kids_youth'], array['chat_rules'])
      or exists (select 1 from public.msg_safety_officers o
                   join public.business_users u on u.business_id = o.business_id and u.user_id = o.user_id
                  where o.business_id = b_id and o.user_id = auth.uid()
                    and u.status = 'active' and u.revoked_at is null)
$$;

-- Who links a parent to a teen: the owner, an Admin, or a safety officer on a
-- live seat. Yes at any business the church wall isn't in front of.
create or replace function public.church_guardian_writer(b_id uuid)
returns boolean language sql stable security definer set search_path = public as $$
  select not public.ministry_finance_walled(b_id)
      or exists (select 1 from public.businesses b where b.id = b_id and b.owner_id = auth.uid())
      or exists (select 1 from public.business_users u
                  where u.business_id = b_id and u.user_id = auth.uid()
                    and u.status = 'active' and u.revoked_at is null and u.role = 'admin')
      or exists (select 1 from public.msg_safety_officers o
                   join public.business_users u on u.business_id = o.business_id and u.user_id = o.user_id
                  where o.business_id = b_id and o.user_id = auth.uid()
                    and u.status = 'active' and u.revoked_at is null)
$$;

revoke all on function public.church_area_reach(uuid, text[], text[]) from public, anon;
revoke all on function public.church_messaging_reach(uuid) from public, anon;
revoke all on function public.church_guardian_writer(uuid) from public, anon;
grant execute on function public.church_area_reach(uuid, text[], text[]) to authenticated;
grant execute on function public.church_messaging_reach(uuid) to authenticated;
grant execute on function public.church_guardian_writer(uuid) to authenticated;

-- The birthdate guard looks in msg_members with its owner's rights, so it
-- finds a person who can message whoever is changing the birthdate. It runs
-- only as a trigger; nobody calls it.
alter function public.msg_grant_guard() security definer set search_path = public;

-- ─── The policies ────────────────────────────────────────────────────
do $$
declare
  t text;
begin
  foreach t in array array['sms_messages','sms_bindings','sms_consents','sms_opt_outs','sms_keywords'] loop
    execute format('drop policy if exists church_reach_texts on public.%I', t);
    execute format('create policy church_reach_texts on public.%I as restrictive for all to authenticated '
                   'using (public.church_area_reach(business_id, array[''people_care'',''office''], '
                   'array[''weekly_text'',''first_guests''])) '
                   'with check (public.church_area_reach(business_id, array[''people_care'',''office''], '
                   'array[''weekly_text'',''first_guests'']))', t);
  end loop;
  drop policy if exists church_reach_email on public.email_replies;
  create policy church_reach_email on public.email_replies as restrictive for all to authenticated
    using (public.church_area_reach(business_id, array['people_care','office','messages_safety'], array['church_email']))
    with check (public.church_area_reach(business_id, array['people_care','office','messages_safety'], array['church_email']));
  foreach t in array array['msg_members','msg_guardians','msg_safety_officers','msg_member_officers'] loop
    execute format('drop policy if exists church_reach_messaging on public.%I', t);
    execute format('create policy church_reach_messaging on public.%I as restrictive for all to authenticated '
                   'using (public.church_messaging_reach(business_id)) '
                   'with check (public.church_messaging_reach(business_id))', t);
  end loop;
  drop policy if exists church_guardian_insert on public.msg_guardians;
  create policy church_guardian_insert on public.msg_guardians as restrictive for insert to authenticated
    with check (public.church_guardian_writer(business_id));
  drop policy if exists church_guardian_update on public.msg_guardians;
  create policy church_guardian_update on public.msg_guardians as restrictive for update to authenticated
    using (public.church_guardian_writer(business_id)) with check (public.church_guardian_writer(business_id));
  drop policy if exists church_guardian_delete on public.msg_guardians;
  create policy church_guardian_delete on public.msg_guardians as restrictive for delete to authenticated
    using (public.church_guardian_writer(business_id));
end $$;

-- ─── Stop unless nobody it keeps out can read past it ────────────────
-- Read as each kind of caller, inside this transaction: the signed-out role,
-- a signed-in login with no seat anywhere, and every login counted above.
-- A login the rule lets in must read what it read before; one it keeps out
-- must read none of its church's rows. Any other answer stops the file, and
-- nothing is kept. A read the database refuses outright reads nothing.
do $$
declare
  tabs text[] := array['sms_messages','sms_bindings','sms_consents','sms_opt_outs','sms_keywords','email_replies',
                       'msg_members','msg_guardians','msg_safety_officers','msg_member_officers'];
  t text;
  n bigint;
  was bigint;
  lets_in boolean;
  seat jsonb;
  stranger uuid := gen_random_uuid();
begin
  if (select count(*) from pg_policies where schemaname = 'public' and permissive = 'RESTRICTIVE'
        and tablename = any(tabs) and (policyname like 'church_reach_%' or policyname like 'church_guardian_%')) <> 13 then
    raise exception 'church_texts_messaging: the thirteen policies are not all there; nothing was applied';
  end if;
  if has_function_privilege('anon', 'public.church_area_reach(uuid,text[],text[])', 'execute')
     or has_function_privilege('anon', 'public.church_messaging_reach(uuid)', 'execute')
     or has_function_privilege('anon', 'public.church_guardian_writer(uuid)', 'execute') then
    raise exception 'church_texts_messaging: the signed-out role may run a check; nothing was applied';
  end if;
  if not (select p.prosecdef from pg_proc p where p.oid = to_regprocedure('public.msg_grant_guard()')) then
    raise exception 'church_texts_messaging: the birthdate guard doesn''t look with its owner''s rights; nothing was applied';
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
      raise exception 'church_texts_messaging: the signed-out role reads % rows of public.%; nothing was applied', n, t;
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
      raise exception 'church_texts_messaging: a login with no seat reads % rows of public.%; nothing was applied', n, t;
    end if;
  end loop;
  -- Every login counted before: the same rows if the rule lets it in, none if not.
  for seat in select to_jsonb(e) from jsonb_each(current_setting('church_texts_messaging.before')::jsonb) e loop
    t := split_part(seat->>'key', ' ', 3);
    was := (seat->>'value')::bigint;
    begin
      perform set_config('request.jwt.claim.sub', split_part(seat->>'key', ' ', 2), true);
      perform set_config('request.jwt.claims', json_build_object('sub', split_part(seat->>'key', ' ', 2),
                                                                 'role', 'authenticated')::text, true);
      execute 'set local role authenticated';
      lets_in := case
        when t like 'sms\_%' then public.church_area_reach(split_part(seat->>'key', ' ', 1)::uuid,
                                    array['people_care','office'], array['weekly_text','first_guests'])
        when t = 'email_replies' then public.church_area_reach(split_part(seat->>'key', ' ', 1)::uuid,
                                    array['people_care','office','messages_safety'], array['church_email'])
        else public.church_messaging_reach(split_part(seat->>'key', ' ', 1)::uuid) end;
      execute format('select count(*) from public.%I where business_id = $1', t)
        into n using split_part(seat->>'key', ' ', 1)::uuid;
      execute 'reset role';
    exception when insufficient_privilege then
      n := -1;
    end;
    if lets_in and n <> was then
      raise exception 'church_texts_messaging: a login the rule lets in would read public.% differently (% rows, then %); nothing was applied',
        t, was, n;
    end if;
    if not lets_in and n > 0 then
      raise exception 'church_texts_messaging: a login the rule keeps out still reads % rows of public.%; nothing was applied',
        n, t;
    end if;
  end loop;
  perform set_config('request.jwt.claim.sub', '', true);
  perform set_config('request.jwt.claims', '', true);
end $$;

commit;

-- Check:
--   select tablename, policyname, permissive, cmd from pg_policies
--    where schemaname = 'public' and (policyname like 'church_reach_%' or policyname like 'church_guardian_%')
--    order by 1, 2;
--   -- 13 rows, all RESTRICTIVE: church_reach_texts ALL on the five sms_ tables; church_reach_email ALL on
--   -- email_replies; church_reach_messaging ALL on the four msg_ tables; church_guardian_delete DELETE,
--   -- _insert INSERT, _update UPDATE on msg_guardians.
--   select p.oid::regprocedure, p.prosecdef, has_function_privilege('anon', p.oid, 'execute') as anon_runs
--     from pg_proc p where p.proname in ('church_area_reach','church_messaging_reach','church_guardian_writer');
--   -- 3 rows, each definer true, anon_runs false.
--   select prosecdef from pg_proc where oid = to_regprocedure('public.msg_grant_guard()');
--   -- true.
