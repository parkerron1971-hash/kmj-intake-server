-- APPLY-2026-11-29-whats-new-needs.sql
--
-- What's New: an update names the switch it waits on. The M-9 cross-review
-- (2026-11-29): an update is published when its PR merges, often while its
-- feature is still switched on only for the platform owner's own churches.
-- Chief's "what changed lately" list (chief_whats_new.py) and the Home card
-- then told every other church it "already works the new way". With `needs`
-- an update shows only where its switch is on (platform_updates.SWITCHES
-- reads each feature's own switch; a key the server doesn't know is nobody's).
--
-- platform_updates.needs   a switch key ('sunday_hub', 'funds'…), or null
--                          for an update that waits on nothing
--
-- Then the recent updates that wait on a switch today, by id:
--   2026-11-28-this-sunday-step-by-step   sunday_hub     (SUNDAY_HUB)
--   2026-11-28-who-leads-it               group_leads    (GROUP_LEADS)
--   2026-11-28-book-a-call                support_calls  (SUPPORT_CALLS)
--   2026-11-28-we-got-this                support_heard  (SUPPORT_HEARD)
--   2026-11-03-church-reports             funds          (FUNDS, owner: its
--     "Spending comes from Bookkeeping, Funds" is a page other churches
--     don't have yet)
-- The first four are on for everyone today, so nothing changes for anyone
-- until a switch goes back; the last is the one other churches stop seeing.
--
-- One new nullable column and five one-row updates, one transaction,
-- lock_timeout 5s, safe to run twice, ends with NOTIFY pgrst. Before this
-- file the code reads every column and finds no `needs`, so everything
-- shows as it did. Checked on PGlite by __tests__/whats_new_db.mjs.

begin;

set local lock_timeout = '5s';

alter table public.platform_updates add column if not exists needs text;

alter table public.platform_updates drop constraint if exists platform_updates_needs_shape;
alter table public.platform_updates add constraint platform_updates_needs_shape
  check (needs is null or needs ~ '^[a-z0-9_]{1,40}$');

comment on column public.platform_updates.needs is
  'The switch this update waits on (platform_updates.SWITCHES): shown only where it is on. Null: waits on nothing.';

update public.platform_updates set needs = 'sunday_hub'    where id = '2026-11-28-this-sunday-step-by-step' and needs is null;
update public.platform_updates set needs = 'group_leads'   where id = '2026-11-28-who-leads-it' and needs is null;
update public.platform_updates set needs = 'support_calls' where id = '2026-11-28-book-a-call' and needs is null;
update public.platform_updates set needs = 'support_heard' where id = '2026-11-28-we-got-this' and needs is null;
update public.platform_updates set needs = 'funds'         where id = '2026-11-03-church-reports' and needs is null;

commit;

notify pgrst, 'reload schema';

-- ── CHECK AFTER ─────────────────────────────────────────────────────────
-- Five rows, each with its switch:
--
-- select id, needs from public.platform_updates where needs is not null order by id;
--
-- Rollback (every update shows everywhere again, as before this file; the
-- code reads every column and simply finds no needs):
--   alter table public.platform_updates drop column if exists needs;
