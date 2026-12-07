-- APPLY-2026-11-30-stream-end.sql
--
-- End stream ends the stream, everywhere (stream_end.py; mission M-14;
-- Kevin, 2026-11-30, on the Live room design
-- https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC: "go with the
-- suggestions", so "End stream stops every destination").
--
-- Until now the team's "End live" closed the members' room only: the relay
-- went on recording and sending to YouTube and Facebook until someone
-- stopped the switcher. POST /stream-relay/end closes the church's stream,
-- and while it is closed the relay's calls for that church are refused,
-- which stops the recording and every copy.
--
--   church_streams.closed_until   the relay is refused until then. Pushed
--                                 out while the switcher keeps trying to
--                                 come back; lifts by itself once it has
--                                 been quiet for three minutes. Null: open.
--   church_streams.closed_at      when End was pressed.
--   church_streams.closed_by      who pressed it.
--
-- Adds three columns only. No new table, no policy, no function changed.
-- church_streams is SERVER-ONLY already (APPLY-2026-10-16-stream-relay.sql:
-- RLS on, everything revoked from anon and authenticated), so no login can
-- read or set these; the server writes them with the service role.
--
-- Until this is applied the two routes answer 404 and no stream is ever
-- refused for being closed, so the backend can merge and deploy first.
-- The columns are nullable with no default: no table rewrite.
-- One transaction, lock_timeout 5s, safe to run twice.
--
-- Check after:
--   select
--     (select count(*) from information_schema.columns
--       where table_schema = 'public' and table_name = 'church_streams'
--         and column_name in ('closed_until', 'closed_at', 'closed_by')) as end_columns,  -- 3
--     (select count(*) from public.church_streams where closed_until is not null) as closed; -- 0
--
-- Rollback (set LIVE_FLOW=off on both services FIRST):
--   alter table public.church_streams drop column if exists closed_by,
--     drop column if exists closed_at, drop column if exists closed_until;
--   notify pgrst, 'reload schema';

begin;
set local lock_timeout = '5s';

alter table public.church_streams
  add column if not exists closed_until timestamptz,
  add column if not exists closed_at timestamptz,
  add column if not exists closed_by uuid;

comment on column public.church_streams.closed_until is
  'The team ended this church''s stream: the relay is refused until then (stream_end.py). Null = open.';

commit;

notify pgrst, 'reload schema';
