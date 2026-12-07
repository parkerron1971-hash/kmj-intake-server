-- APPLY-2026-12-07-retire-old-facebook-pages.sql
--
-- The old straight-to-Facebook path is retired (meta_retired.py,
-- kmj-intake-server "The old Facebook path is retired"). Nothing reads
-- social_accounts any more, but its rows still hold long-lived Facebook
-- Page tokens. A token nothing uses is only a liability, so this deletes
-- them.
--
-- RUN ONLY AFTER the PR has deployed, and only on Kevin's word: on
-- 2026-12-07 there were 2 rows, both on one business Kevin owns (a
-- "saas" business, connected 2026-08-30, untouched since). No church has
-- one. Nothing else in the app changes when they go: Getting Started
-- already stops counting them, and nothing can post through them.
--
-- The table itself stays (account_lifecycle and platform_console list
-- it for deleting and exporting a business's rows).
--
-- Afterwards, in Facebook: Settings, Business integrations, remove the
-- Solutionist app, which revokes the tokens on Facebook's side too.
-- META_APP_ID, META_APP_SECRET, META_REDIRECT_URI and
-- META_OAUTH_STATE_SECRET can then come out of Railway; nothing reads
-- them. Leave META_FRONTEND_RETURN_URL (QuickBooks still falls back to
-- it), and the META_PIXEL_ID / META_CAPI_* / META_ADS_* ads settings.

begin;

do $$
declare
  n_meta int;
  n_other int;
begin
  select count(*) into n_meta from public.social_accounts where provider = 'meta';
  select count(*) into n_other from public.social_accounts where provider is distinct from 'meta';
  raise notice 'social_accounts: % old Facebook Page rows to delete, % other rows (kept)', n_meta, n_other;
  if n_meta > 10 then
    raise exception 'expected about 2 old Page rows, found %; stop and look before deleting', n_meta;
  end if;
end $$;

delete from public.social_accounts where provider = 'meta';

do $$
begin
  if exists (select 1 from public.social_accounts where provider = 'meta') then
    raise exception 'old Facebook Page rows are still there';
  end if;
  raise notice 'done: no old Facebook Page rows remain';
end $$;

commit;
