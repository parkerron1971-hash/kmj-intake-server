-- APPLY-2026-11-30-stream-health.sql
--
-- What a church's stream looks like right now (stream_health.py; mission
-- M-14; Kevin, 2026-11-30, on the Live room design
-- https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC: "go with the
-- suggestions").
--
-- The relay measures how fast a stream arrives and supervises each copy it
-- sends, but it only ever told the backend how many seconds it had
-- recorded. It now reports what it sees, and the Live room's pre-flight
-- check and health view read the last report.
--
--   stream_sessions.health      the relay's last report, cleaned on the way
--                               in: {mbps, up, up_s, reconnects, tracks,
--                               recording: {up, restarts, stopped},
--                               copies: {youtube: {up, restarts}, ...}}
--   stream_sessions.health_at   when it came
--
-- Adds two nullable columns. No new table, no policy, no function changed.
-- stream_sessions is SERVER-ONLY already (APPLY-2026-10-16-stream-relay.sql:
-- RLS on, everything revoked from anon and authenticated).
--
-- Why a column and not memory: the web tier runs several replicas, and the
-- relay's report and the screen that reads it land on different ones. The
-- write is one small update on the live session, about every ten seconds
-- while a church is streaming, and nothing between services.
--
-- Until this is applied the relay's reports are accepted and dropped and
-- the Live room shows no health, so the backend can merge and deploy first.
-- One transaction, lock_timeout 5s, safe to run twice.
--
-- Check after:
--   select count(*) as health_columns        -- 2
--     from information_schema.columns
--    where table_schema = 'public' and table_name = 'stream_sessions'
--      and column_name in ('health', 'health_at');
--
-- Rollback (set LIVE_FLOW=off on both services FIRST):
--   alter table public.stream_sessions drop column if exists health_at,
--     drop column if exists health;
--   notify pgrst, 'reload schema';

begin;
set local lock_timeout = '5s';

alter table public.stream_sessions
  add column if not exists health jsonb,
  add column if not exists health_at timestamptz;

comment on column public.stream_sessions.health is
  'The relay''s last report of what this stream looks like (stream_health.py): speed, tracks, the recording and each copy.';

commit;

notify pgrst, 'reload schema';
