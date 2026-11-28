-- APPLY-2026-11-28-contractors-archive.sql
--
-- No longer working with a contractor (Kevin, 2026-11-28: Pay staff had no
-- Archive or Delete for a person). Archive is the normal way: the contractor
-- leaves the Contractors list and the Bills picker, and every bill, transfer
-- and 1099 of theirs stays (the 1099 summary reads bills, never this column).
--
-- contractors.archived_on date: null = current; a day = archived (their last
-- job, or the day they were archived). Written only by the server
-- (POST /contractors/{id}/archive and /restore, the owner's or an Admin's).
--
-- One nullable column, no default, no rewrite of the table, nothing dropped,
-- no existing row changed. Safe twice. The backend works before it: archive
-- and restore answer 503 "Archiving contractors is being switched on. Try
-- again shortly.", and the list shows everyone as current.

begin;

set local lock_timeout = '5s';

alter table public.contractors add column if not exists archived_on date;

commit;

notify pgrst, 'reload schema';

-- Check:
--   select column_name, data_type, is_nullable from information_schema.columns
--    where table_schema = 'public' and table_name = 'contractors' and column_name = 'archived_on';
--   -- 1 row: archived_on, date, YES
--   select count(*) filter (where archived_on is not null) from public.contractors;   -- 0
--
-- Rollback (loses which contractors were archived; no bill, transfer or 1099 changes):
--   alter table public.contractors drop column if exists archived_on;
