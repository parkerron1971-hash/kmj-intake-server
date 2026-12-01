-- APPLY-2026-11-30-stream-hold.sql
--
-- A church's stream waits for a check before it goes out (stream_hold.py;
-- mission M-14; Kevin, 2026-11-30, on the Live room design
-- https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC: "go with the
-- suggestions", so "hold video for a check before live").
--
-- Until now the first frame from a church's switcher was public: "Live now"
-- in the members' app, and copies to YouTube and Facebook. With a church's
-- hold on, a stream that arrives is held for the team, and goes on air when
-- someone presses Go live or a service planned for today starts.
--
--   church_streams.hold_for_check   the church's setting. false (the
--                                   default) is exactly today's behaviour.
--   church_streams.checked_at       when a held stream last arrived, so the
--                                   Live room can say "the check passed".
--   stream_sessions.held            this stream was held when it arrived.
--   stream_sessions.on_air_at       when it went on air. Null while held.
--   stream_sessions.on_air_by       who pressed Go live. Null when it went
--                                   on air by itself, at the service's time.
--
-- Adds columns only. No new table, no policy, no function changed. Both
-- tables are SERVER-ONLY already (APPLY-2026-10-16-stream-relay.sql: RLS on,
-- everything revoked from anon and authenticated), so no login can read or
-- set any of these; the server writes them with the service role.
--
-- The stream's own database functions (stream_relay_claim and the rest)
-- are untouched: they return the whole session row, so they carry the new
-- columns without a change.
--
-- Nothing reads or writes these until stream_hold.ready() sees them, so the
-- backend can merge and deploy first. The defaults need no table rewrite.
-- One transaction, lock_timeout 5s, safe to run twice.
--
-- Check after:
--   select
--     (select count(*) from information_schema.columns
--       where table_schema = 'public' and table_name = 'church_streams'
--         and column_name in ('hold_for_check', 'checked_at')) as church_columns,   -- 2
--     (select count(*) from information_schema.columns
--       where table_schema = 'public' and table_name = 'stream_sessions'
--         and column_name in ('held', 'on_air_at', 'on_air_by')) as session_columns, -- 3
--     (select count(*) from public.church_streams where hold_for_check) as holding;  -- 0
--
-- Rollback (set LIVE_FLOW=off on both services FIRST, so nothing reads them):
--   alter table public.stream_sessions drop column if exists on_air_by,
--     drop column if exists on_air_at, drop column if exists held;
--   alter table public.church_streams drop column if exists checked_at,
--     drop column if exists hold_for_check;
--   notify pgrst, 'reload schema';

begin;
set local lock_timeout = '5s';

alter table public.church_streams
  add column if not exists hold_for_check boolean not null default false,
  add column if not exists checked_at timestamptz;

alter table public.stream_sessions
  add column if not exists held boolean not null default false,
  add column if not exists on_air_at timestamptz,
  add column if not exists on_air_by uuid;

comment on column public.church_streams.hold_for_check is
  'Hold this church''s stream for a check: nothing goes out until Go live or a planned service''s start (stream_hold.py).';
comment on column public.stream_sessions.held is
  'This stream was held for a check when it arrived. Held and never on air = a check, not a service.';
comment on column public.stream_sessions.on_air_at is
  'When a held stream went on air. Null while it is held.';

commit;

notify pgrst, 'reload schema';
