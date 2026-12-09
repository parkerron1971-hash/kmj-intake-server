-- ROLLBACK-2026-12-09-church-texts-messaging.sql
--
-- Undoes APPLY-2026-12-09-church-texts-messaging.sql: drops its thirteen
-- policies and its three checks, and the birthdate guard (msg_grant_guard)
-- reads as the caller again, as it did before. Every policy that was there
-- before the file is left as it is, so each table answers as it did before.
-- Safe to run twice, and on a database where the file never ran.
begin;

set local lock_timeout = '5s';

do $$
declare
  t text;
begin
  foreach t in array array['sms_messages','sms_bindings','sms_consents','sms_opt_outs','sms_keywords'] loop
    if to_regclass('public.' || t) is not null then
      execute format('drop policy if exists church_reach_texts on public.%I', t);
    end if;
  end loop;
  if to_regclass('public.email_replies') is not null then
    drop policy if exists church_reach_email on public.email_replies;
  end if;
  foreach t in array array['msg_members','msg_guardians','msg_safety_officers','msg_member_officers'] loop
    if to_regclass('public.' || t) is not null then
      execute format('drop policy if exists church_reach_messaging on public.%I', t);
    end if;
  end loop;
  if to_regclass('public.msg_guardians') is not null then
    drop policy if exists church_guardian_insert on public.msg_guardians;
    drop policy if exists church_guardian_update on public.msg_guardians;
    drop policy if exists church_guardian_delete on public.msg_guardians;
  end if;
end $$;

drop function if exists public.church_guardian_writer(uuid);
drop function if exists public.church_messaging_reach(uuid);
drop function if exists public.church_area_reach(uuid, text[], text[]);

do $$
begin
  if to_regprocedure('public.msg_grant_guard()') is not null then
    alter function public.msg_grant_guard() security invoker;
  end if;
end $$;

do $$
begin
  if exists (select 1 from pg_policies where schemaname = 'public'
              and (policyname like 'church_reach_%' or policyname like 'church_guardian_%')) then
    raise exception 'church_texts_messaging rollback: a policy is still there; nothing was undone';
  end if;
  if exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
              where n.nspname = 'public'
                and p.proname in ('church_area_reach','church_messaging_reach','church_guardian_writer')) then
    raise exception 'church_texts_messaging rollback: a check is still there; nothing was undone';
  end if;
  if coalesce((select p.prosecdef from pg_proc p where p.oid = to_regprocedure('public.msg_grant_guard()')), false) then
    raise exception 'church_texts_messaging rollback: the birthdate guard still reads with its owner''s rights; nothing was undone';
  end if;
end $$;

commit;
