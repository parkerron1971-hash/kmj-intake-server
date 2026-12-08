-- APPLY 2026-12-07 — the owner's own suggestions stay the owner's
--
-- Two things, one file. Safe to run twice, and safe before or after the code that goes with it.
--
-- 1. agent_queue.owner_only. The nightly pass (chief_brain_pass) reads the owner's own conversations and may
--    suggest a standing rule for how Chief works ("adopt_business_rule"). That suggestion waits in the Approval
--    Queue, and until now every signed-in seat at the business could read the queue (tenant_member_read,
--    APPLY-2026-07-31-trust-seat-visibility.sql). Now such a row carries owner_only = true:
--      - every existing one is marked by a pattern on the row's own spec line, in one UPDATE: nothing here
--        selects or returns any row's words;
--      - a new one is marked as it is inserted (a trigger), so the mark is there whether or not the server code
--        that sets it has deployed yet;
--      - the seat read rule skips marked rows for anyone but the business's owner. The owner sees, approves and
--        dismisses them as before (their own policies are not touched), and the server (service role) is not
--        affected by RLS at all.
--    Every other queue row is untouched: owner_only defaults to false, and the read rule for those is the same
--    as before.
--
-- 2. chief_playbooks. The standing playbook sums up the owner's own memories. No app or member-app screen reads
--    the table (only the server, as the service role), so the seat read rule on it
--    (APPLY-2026-07-31-seat-access-data-plane.sql) is dropped. RLS stays on, with no policy for signed-in
--    logins: the server still reads and writes it.
--
-- Uses public.is_business_member and public.is_business_owner (SECURITY DEFINER, __migrations__/
-- 2026_06_10_hotfix_rls_recursion.sql), never an inline EXISTS across tables (docs/RLS_MODEL.md, 42P17).
--
-- Before running it, list the queue's policies (names and rules only, no rows):
--   select policyname, permissive, cmd, roles, qual from pg_policies
--    where schemaname = 'public' and tablename = 'agent_queue' order by 1;
-- Permissive SELECT policies add up: if one besides tenant_member_read lets any member read every row of a
-- business, this file hides nothing until that one is changed too. Stop and say so.

begin;
set local lock_timeout = '5s';   -- never queue behind a long transaction on the approval queue: if it times out, run it again
set local statement_timeout = '30s';   -- and if any step ever runs long, it stops and the whole file undoes itself

-- 1a. The column.
alter table public.agent_queue add column if not exists owner_only boolean not null default false;

comment on column public.agent_queue.owner_only is
  'True: only the business''s owner may read this row (a rule suggestion made from the owner''s own conversations). '
  'Set on insert by agent_queue_mark_owner_only; the seat read rule (tenant_member_read) skips it.';

-- 1b. What marks a row: a rule suggestion the nightly pass filed (action_proposals.spec_to_body writes the spec
--     line with actor chief:nightly and surface reflection, in that order).
create or replace function public.agent_queue_is_owners_own(p_channel text, p_action_type text, p_body text)
returns boolean
language sql immutable set search_path = public as $$
  select coalesce(p_channel, '') = 'action'
     and coalesce(p_action_type, '') = 'chief_action'
     and coalesce(p_body, '') like '%"actor":"chief:nightly","surface":"reflection"%';
$$;

-- 1c. Existing rows: one UPDATE, by the pattern alone.
update public.agent_queue
   set owner_only = true
 where not owner_only
   and public.agent_queue_is_owners_own(channel, action_type, body);

-- 1d. New rows: marked as they go in, whichever code is running.
create or replace function public.agent_queue_mark_owner_only()
returns trigger
language plpgsql set search_path = public as $$
begin
  if public.agent_queue_is_owners_own(new.channel, new.action_type, new.body) then
    new.owner_only := true;
  end if;
  return new;
end;
$$;

drop trigger if exists agent_queue_mark_owner_only on public.agent_queue;
create trigger agent_queue_mark_owner_only
  before insert on public.agent_queue
  for each row execute function public.agent_queue_mark_owner_only();

-- 1e. The seat read rule, again, without marked rows for anyone but the owner. The owner reads every row of their
--     own business here too (as their own policies already allow), so a marked row never depends on the owner
--     also holding a seat.
drop policy if exists tenant_member_read on public.agent_queue;
create policy tenant_member_read on public.agent_queue
  for select to authenticated
  using ((public.is_business_member(business_id) and not owner_only)
         or public.is_business_owner(business_id));

-- 2. chief_playbooks: no seat read.
drop policy if exists tenant_member_read on public.chief_playbooks;

commit;

notify pgrst, 'reload schema';

-- ─── Checks after (counts and names only) ─────────────────────────────
--
-- The column is there:
--   select count(*) from information_schema.columns
--    where table_schema = 'public' and table_name = 'agent_queue' and column_name = 'owner_only';      -- 1
--
-- How many rows carry the mark (a number only):
--   select count(*) from public.agent_queue where owner_only;
--
-- Every policy left on the two tables. agent_queue's tenant_member_read should mention owner_only, and no other
-- SELECT policy should let a seat read every row of a business (if one does, say so before going on: it would
-- let seats read marked rows too, since permissive policies add up). chief_playbooks should have no
-- tenant_member_read:
--   select tablename, policyname, cmd, roles, qual from pg_policies
--    where schemaname = 'public' and tablename in ('agent_queue', 'chief_playbooks') order by 1, 2;
--
-- The trigger:
--   select tgname from pg_trigger where tgrelid = 'public.agent_queue'::regclass and not tgisinternal;
--
-- ─── To undo ──────────────────────────────────────────────────────────
--   drop trigger if exists agent_queue_mark_owner_only on public.agent_queue;
--   drop policy if exists tenant_member_read on public.agent_queue;
--   create policy tenant_member_read on public.agent_queue for select to authenticated
--     using (public.is_business_member(business_id));
--   create policy tenant_member_read on public.chief_playbooks for select to authenticated
--     using (public.is_business_member(business_id));
--   (owner_only can stay: false everywhere it isn't set, and the code reads it only when it is there.)
