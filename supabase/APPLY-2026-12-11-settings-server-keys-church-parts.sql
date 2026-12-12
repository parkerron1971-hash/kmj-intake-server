-- APPLY-2026-12-11-settings-server-keys-church-parts.sql
--
-- The settings guard holds one more key: church_parts, which parts of the
-- church are on its menu (church_parts.py, PUT /church/parts, the owner or an
-- Admin). Without it an app tab that loaded the settings an hour ago and saves
-- something else writes its old copy back, and a part the church just turned
-- on goes off again with nobody having touched it.
--
-- The list function alone, replaced in the same signature with all 46 keys of
-- business_settings.SERVER_KEYS, so the trigger and the merge function pick it
-- up at once. The same shape as APPLY-2026-11-20-settings-server-keys-refresh
-- (45 keys, applied 2026-11-22): no table, no data, no trigger change. Safe to
-- run twice. The app never writes this key itself, so nothing of its is kept out.

begin;
set local lock_timeout = '5s';

create or replace function public.business_settings_server_keys() returns text[]
language sql immutable parallel safe set search_path = public as $$
  select array[
    -- money, plans and offers
    'founding_church', 'no_card_trial', 'sample_church', 'church_move', 'extra_logins',
    'extra_storage', 'church_texts_bill', 'stripe', 'churchsavvy_only', 'platform_books',
    -- gates the API holds behind the owner, a role or a step-up unlock
    'computer', 'email_domain', 'autonomy', 'content_autonomy', 'automations_paused',
    'church_owner_contact_id',
    -- the server's own records
    'lifecycle_emails', 'chief_insights', 'chief_playbook', 'maturity',
    'church_leaders_note', 'church_team_rollup', 'interview_events',
    -- settings with their own checked endpoint
    'availability', 'booking_page', 'business_picture', 'church_serving', 'churchsavvy',
    'client_sources', 'concierge', 'doc_defaults', 'giving', 'journeys', 'member_portal',
    'messaging', 'new_here', 'news', 'reading_plan', 'site_prefs', 'sms_replies', 'studio',
    'superbill', 'texting_hours',
    'payroll',
    'guest_calls',
    'church_parts'
  ]::text[]
$$;

revoke all on function public.business_settings_server_keys() from public, anon;
grant execute on function public.business_settings_server_keys() to authenticated, service_role;

notify pgrst, 'reload schema';
commit;

-- Checks (read-only):
--   select cardinality(public.business_settings_server_keys());                  -- 46
--   select 'church_parts' = any(public.business_settings_server_keys());         -- true
--
-- Rollback: run APPLY-2026-11-20-settings-server-keys-refresh.sql again (45 keys).
